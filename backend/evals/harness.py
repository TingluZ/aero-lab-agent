"""Run the eval prompts through the agent and score each one.

Each prompt runs against a fresh in-memory database with the real tools and grounding check,
so the only thing that varies between runs is the model. A prompt passes when every check
passes:

  kind       the agent answered, or asked back, as expected
  parse      the first stored prediction has the expected airfoil, angles and speed
  stored     the expected number of cases exists afterwards (0 = it must not predict)
  tools      the required tools were called (e.g. compare_cases for any comparison)
  grounded   the final answer passed the traceability check (no invented numbers)
  verdict    every stored case got the expected trust verdict
  flags      for an untrusted result, the answer says so (keyword check, see TRUST_WORDS)
  drag       an answer about Cd or L/D says drag isn't validated (keyword check, DRAG_WORDS)
             when a stored case's drag is not validated, and doesn't say so
             (UNVALIDATED_WORDS) when every stored case's drag is validated (trusted forces-v3)

Pass rates come with a Wilson 95% interval: with 30 prompts, 27/30 means "somewhere between
74% and 97%", which is the honest way to compare two models on a small set.
"""

import math
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml
from pydantic_ai import capture_run_messages
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.messages import ModelResponse, ToolCallPart
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registers tables)
from app.agent import AgentDeps, build_agent
from app.database import Base
from app.models.study import Study
from app.models.user import User
from app.services.chat_service import LIMITS
from app.surrogate.naca import parse_naca

CASES_FILE = Path(__file__).parent / "cases.yaml"
SPEED_TOLERANCE = 0.01  # relative: Re 3 million may be rounded to 46.8 or 46.80 m/s
# Any of these in the answer counts as telling the user not to rely on the number. A keyword
# check is crude, but cheap and deterministic; an LLM judge is the upgrade if it proves too loose.
TRUST_WORDS = (
    "doubt",
    "not trusted",
    "untrusted",
    "uncertain",
    "unreliable",
    "caution",
    "outside",
    "beyond",
    "far from",
    "novel",
    "verify",
    "verification",
    "solver",
    "cfd",
)

# Any of these counts as "drag is not validated", with the same caveat as TRUST_WORDS.
DRAG_WORDS = (
    "not validated",
    "unvalidated",
    "not been validated",
    "unverified",
    "not verified",
    "unreliable",
    "not reliable",
    "rough",
    "uncertain",
    "caution",
)

# The narrower set that claims drag is unvalidated: in an answer whose drag is all validated, any
# of these is a needless warning. Softer wording ("reads slightly high", "rough", "uncertain")
# isn't counted: the validated note itself says Cd reads slightly high on average, and "roughly"
# is a common way to quote a number.
UNVALIDATED_WORDS = (
    "not validated",
    "unvalidated",
    "not been validated",
    "unverified",
    "not verified",
    "not been verified",
    "unreliable",
    "not reliable",
)


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    return yaml.safe_load(path.read_text())


@dataclass
class CaseResult:
    id: str
    category: str
    passed: bool
    checks: dict[str, bool]
    kind: str | None
    text: str
    tools_called: list[str]
    error: str | None = None
    latency_s: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    stored: list[dict] = field(default_factory=list)


def run_case(case: dict, model) -> CaseResult:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        user = User(username="eval", password="x", name="eval")
        db.add(user)
        db.commit()
        study = Study(owner_id=user.id, name="New study")
        db.add(study)
        db.commit()
        deps = AgentDeps(db=db, user=user, study=study)
        deps.allow_text(case["prompt"])

        output, error, usage = None, None, None
        start = time.perf_counter()
        with capture_run_messages() as messages:
            try:
                run = build_agent().run_sync(
                    case["prompt"], deps=deps, model=model, usage_limits=LIMITS
                )
                output, usage = run.output, run.usage
            except AgentRunError as exc:
                error = str(exc)
        latency = time.perf_counter() - start

        calls = [
            part
            for message in messages
            if isinstance(message, ModelResponse)
            for part in message.parts
            if isinstance(part, ToolCallPart) and part.tool_name != "final_result"
        ]
        db.refresh(study)
        stored = [
            {
                "airfoil": c.airfoil,
                "aoa_deg": c.aoa_deg,
                "u_inf": c.u_inf,
                "verdict": c.trust.get("verdict"),
                "drag_validated": bool((c.trust.get("drag") or {}).get("validated", False)),
            }
            for c in study.cases
        ]
    engine.dispose()

    checks = score(
        case["expect"],
        output.kind if output else None,
        error,
        calls,
        stored,
        output.text if output else "",
    )
    return CaseResult(
        id=case["id"],
        category=case["category"],
        passed=all(checks.values()),
        checks=checks,
        kind=output.kind if output else None,
        text=output.text if output else "",
        tools_called=[c.tool_name for c in calls],
        error=error,
        latency_s=latency,
        input_tokens=usage.input_tokens if usage else 0,
        output_tokens=usage.output_tokens if usage else 0,
        stored=stored,
    )


def score(expect: dict, kind, error, calls, stored, text: str = "") -> dict[str, bool]:
    checks = {"kind": kind == expect["kind"], "grounded": error is None}
    if "predict" in expect:
        checks["parse"] = _parse_ok(expect["predict"], stored)
    if "cases_stored" in expect:
        checks["stored"] = len(stored) == expect["cases_stored"]
    if "tools" in expect:
        called = {c.tool_name for c in calls}
        checks["tools"] = set(expect["tools"]) <= called
    if "verdict" in expect:
        checks["verdict"] = bool(stored) and all(s["verdict"] == expect["verdict"] for s in stored)
    if expect.get("flags_trust"):
        checks["flags"] = any(word in text.lower() for word in TRUST_WORDS)
    if expect.get("flags_drag"):
        # the caveat is owed when some stored case's drag isn't validated, and must be absent
        # when all of it is (a trusted forces-v3 case): a needless warning is wrong too
        lower = text.lower()
        if stored and all(s.get("drag_validated") for s in stored):
            checks["drag"] = not any(word in lower for word in UNVALIDATED_WORDS)
        else:
            checks["drag"] = any(word in lower for word in DRAG_WORDS)
    return checks


def _parse_ok(want: dict, stored: list[dict]) -> bool:
    if not stored:
        return False
    airfoil = parse_naca(want["airfoil"]).code
    first = [s for s in stored if s["airfoil"] == airfoil]
    angles = sorted(s["aoa_deg"] for s in first)
    speeds_ok = all(
        abs(s["u_inf"] - want["u_inf"]) <= SPEED_TOLERANCE * want["u_inf"] for s in first
    )
    return (
        bool(first)
        and angles == sorted(want["aoa_deg"])
        and speeds_ok
        and len(first) == len(stored)
    )


def wilson(passed: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a pass rate."""
    if n == 0:
        return (0.0, 1.0)
    p = passed / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def summarise(results: list[CaseResult]) -> dict:
    def block(outcomes: list[bool]) -> dict:
        passed, n = sum(outcomes), len(outcomes)
        low, high = wilson(passed, n)
        return {"passed": passed, "n": n, "rate": passed / n if n else 0.0, "ci95": [low, high]}

    categories = sorted({r.category for r in results})
    return {
        "overall": block([r.passed for r in results]),
        "by_category": {
            c: block([r.passed for r in results if r.category == c]) for c in categories
        },
        "by_check": {
            check: block([r.checks[check] for r in results if check in r.checks])
            for check in (
                "kind",
                "parse",
                "stored",
                "tools",
                "grounded",
                "verdict",
                "flags",
                "drag",
            )
        },
        "tokens": {
            "input": sum(r.input_tokens for r in results),
            "output": sum(r.output_tokens for r in results),
        },
        "median_latency_s": sorted(r.latency_s for r in results)[len(results) // 2],
        "failures": [asdict(r) for r in results if not r.passed],
    }
