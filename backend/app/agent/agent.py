"""The study agent: an LLM that turns a request into tool calls, and tools that do the work.

Division of labour (see docs/decisions/0007):
- The LLM parses the request ("NACA 2412 from 0 to 10 degrees at Re 3 million"), picks tools,
  asks back when an input is missing or outside the training range, and writes the prose.
- The tools validate inputs, run the surrogate through case_service (so each prediction is a
  stored Result), and compute every derived number (L/D, differences, best angle).
- An output validator rejects any answer whose numbers don't trace back to a tool or the user
  (grounding.py). The model gets told which number to fix and tries again.

The model itself comes from app.llm.get_model(), chosen by the AGENT_MODEL setting.
"""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, RunContext
from sqlalchemy.orm import Session

from app.agent.grounding import flatten_numbers, numbers_in, ungrounded_numbers
from app.agent.report import case_row, compare
from app.config import settings
from app.models.case import Case
from app.models.study import Study
from app.models.user import User
from app.schemas.case import CaseCreate
from app.services import case_service
from app.surrogate.envelope import (
    AOA_MAX_DEG,
    AOA_MIN_DEG,
    CHORD,
    NU,
    U_MAX,
    U_MIN,
    check_envelope,
)
from app.surrogate.naca import parse_naca4

MAX_CASES_PER_CALL = 25
TRAINING_RANGE = {
    "aoa_deg": [AOA_MIN_DEG, AOA_MAX_DEG],
    "u_inf": [U_MIN, U_MAX],
    "reynolds": [U_MIN * CHORD / NU, U_MAX * CHORD / NU],
}

INSTRUCTIONS = f"""\
You are the assistant of an airfoil aerodynamics lab. A surrogate model predicts lift (Cl) and
drag (Cd) coefficients of NACA 4-digit airfoils from angle of attack and inflow speed.
Your tools run it and store every result.

How to work:
1. Read the request. A prediction needs three inputs: the airfoil (NACA 4-digit code), one or
   more angles of attack in degrees, and the flow: either inflow speed in m/s or a Reynolds
   number (chord 1 m). For a sweep like "0 to 10 degrees in steps of 2", list every angle.
   If any input is missing or ambiguous, do not guess: reply with kind="question" and ask for it.
2. The surrogate was trained on angles {AOA_MIN_DEG:g} to {AOA_MAX_DEG:g} degrees and speeds
   {U_MIN:.1f} to {U_MAX:.1f} m/s (Reynolds 2 to 6 million). If a request is outside this range,
   say so and ask whether to go ahead anyway (results will be flagged as untrusted). Only call
   predict with confirm_out_of_range=true after the user said yes.
3. Use compare_cases for any comparison, difference, percentage or "best" angle. Never do
   arithmetic yourself.
4. Answer briefly, in plain sentences, with kind="answer" and the case_ids the answer is about.
   The app shows a table of those cases, so quote only the few numbers that answer the question.

Every number you write must be copied from a tool result or from the user's message. Answers are
checked, and an answer with a number that no tool returned is rejected.
Predictions currently come from {settings.PREDICTOR!r}; if it is 'thin-airfoil', mention once
that it is a textbook placeholder without stall, not the trained surrogate.
"""


@dataclass
class AgentDeps:
    db: Session
    user: User
    study: Study
    # Numbers the answer may contain: filled from the user's words and from every tool result.
    allowed_numbers: set[float] = field(default_factory=set)
    case_ids: list[int] = field(default_factory=list)  # cases touched in this run

    def allow(self, obj) -> None:
        self.allowed_numbers.update(flatten_numbers(obj))

    def allow_text(self, text: str) -> None:
        self.allowed_numbers.update(value for _, value, _ in numbers_in(text))

    def touch(self, case_ids: list[int]) -> None:
        self.case_ids.extend(i for i in case_ids if i not in self.case_ids)


class AgentReply(BaseModel):
    kind: Literal["answer", "question"] = Field(
        description="'question' when you need more input from the user, else 'answer'"
    )
    text: str = Field(description="What the user reads. Numbers only from tool results.")
    case_ids: list[int] = Field(default_factory=list, description="Cases this answer is about")


def _study_cases(deps: AgentDeps) -> list[Case]:
    deps.db.refresh(deps.study)
    return list(deps.study.cases)


def name_study(ctx: RunContext[AgentDeps], name: str, description: str) -> str:
    """Give the current study a short name and a one-line description of the question it answers.
    Call this once at the start of a new study, when the study is still called 'New study'."""
    ctx.deps.study.name = name[:100]
    ctx.deps.study.description = description
    ctx.deps.db.commit()
    return f"Study renamed to {ctx.deps.study.name!r}."


def check_training_range(
    ctx: RunContext[AgentDeps],
    aoa_deg: list[float],
    u_inf: float | None = None,
    reynolds: float | None = None,
) -> dict:
    """Check angles of attack (degrees) and flow (speed in m/s, or Reynolds number) against the
    surrogate's training range, without predicting anything."""
    try:
        speed = _speed(u_inf, reynolds)
    except ValueError as exc:
        return {"error": str(exc)}
    checks = [{"aoa_deg": a, **check_envelope(a, speed).to_dict()} for a in aoa_deg]
    out = {
        "u_inf": speed,
        "reynolds": speed * CHORD / NU,
        "all_in_range": all(c["in_envelope"] for c in checks),
        "cases": checks,
        "training_range": TRAINING_RANGE,
    }
    ctx.deps.allow(out)
    return out


def predict(
    ctx: RunContext[AgentDeps],
    airfoil: str,
    aoa_deg: list[float],
    u_inf: float | None = None,
    reynolds: float | None = None,
    confirm_out_of_range: bool = False,
) -> dict:
    """Predict Cl, Cd and L/D for one airfoil at one or more angles of attack (degrees).
    Give the flow as u_inf (m/s) or reynolds (chord 1 m). Results are stored in the study.
    Set confirm_out_of_range only after the user agreed to predict outside the training range."""
    try:
        parse_naca4(airfoil)
        speed = _speed(u_inf, reynolds)
    except ValueError as exc:
        return {"error": f"{exc}. Only NACA 4-digit airfoils are supported. Ask the user."}
    if not aoa_deg:
        return {"error": "No angle of attack given. Ask the user."}
    if len(aoa_deg) > MAX_CASES_PER_CALL:
        return {"error": f"At most {MAX_CASES_PER_CALL} angles per call. Ask the user to narrow."}
    outside = [a for a in aoa_deg if not check_envelope(a, speed).in_envelope]
    if outside and not confirm_out_of_range:
        reasons = check_envelope(outside[0], speed).reasons
        out = {
            "error": "outside_training_range",
            "message": "Not predicted. Tell the user why and ask whether to go ahead anyway.",
            "reasons": reasons,
            "angles_outside": outside,
            "training_range": TRAINING_RANGE,
        }
        ctx.deps.allow(out)
        return out

    existing = {(c.airfoil, c.aoa_deg, c.u_inf): c for c in _study_cases(ctx.deps)}
    rows = []
    for angle in aoa_deg:
        data = CaseCreate(airfoil=airfoil, aoa_deg=angle, u_inf=speed)
        case = existing.get((data.airfoil, data.aoa_deg, data.u_inf))
        if case is None:  # reuse a stored prediction rather than duplicate it
            case = case_service.create_case(ctx.deps.db, ctx.deps.user, ctx.deps.study.id, data)
        rows.append(case_row(case))
    ctx.deps.touch([r["case_id"] for r in rows])
    out = {"predictor": settings.PREDICTOR, "cases": rows}
    ctx.deps.allow(out)
    return out


def list_cases(ctx: RunContext[AgentDeps]) -> dict:
    """List every case already predicted in this study, with its stored results."""
    out = {"cases": [case_row(c) for c in _study_cases(ctx.deps)]}
    ctx.deps.allow(out)
    return out


def compare_cases(ctx: RunContext[AgentDeps], case_ids: list[int]) -> dict:
    """Compare stored cases: per airfoil the best L/D and its angle, max Cl in the set and lift
    slope; between airfoils, differences and % changes at matching angle and speed."""
    by_id = {c.id: c for c in _study_cases(ctx.deps)}
    missing = [i for i in case_ids if i not in by_id]
    if missing:
        return {"error": f"Cases {missing} are not in this study. Call list_cases."}
    rows = [case_row(by_id[i]) for i in case_ids]
    ctx.deps.touch(case_ids)
    out = {"cases": rows, **compare(rows)}
    ctx.deps.allow(out)
    return out


def _speed(u_inf: float | None, reynolds: float | None) -> float:
    if u_inf is None and reynolds is None:
        raise ValueError("Neither inflow speed nor Reynolds number given")
    if u_inf is not None and reynolds is not None:
        if abs(u_inf - reynolds * NU / CHORD) > 0.01 * u_inf:
            raise ValueError("Inflow speed and Reynolds number disagree")
    speed = u_inf if u_inf is not None else reynolds * NU / CHORD
    if not 0 < speed <= 340:
        raise ValueError(f"Inflow speed {speed:g} m/s is not a subsonic flow")
    return round(speed, 3)


def check_grounding(ctx: RunContext[AgentDeps], reply: AgentReply) -> AgentReply:
    """Reject answers with numbers no tool returned, and case ids outside this study."""
    allowed = set(ctx.deps.allowed_numbers)
    for case in _study_cases(ctx.deps):
        allowed.update(flatten_numbers(case_row(case)))
    bad = ungrounded_numbers(reply.text, allowed)
    if bad:
        raise ModelRetry(
            f"These numbers are not in any tool result: {', '.join(bad)}. Rewrite the answer "
            "using only values returned by tools (call compare_cases for differences)."
        )
    study_ids = {c.id for c in _study_cases(ctx.deps)}
    cited = dict.fromkeys(reply.case_ids or ctx.deps.case_ids)
    reply.case_ids = [i for i in cited if i in study_ids]
    return reply


def build_agent(model=None) -> Agent[AgentDeps, AgentReply]:
    """`model` defaults to AGENT_MODEL at run time; tests and evals pass their own."""
    agent = Agent(
        model,
        deps_type=AgentDeps,
        output_type=AgentReply,
        instructions=INSTRUCTIONS,
        tools=[name_study, check_training_range, predict, list_cases, compare_cases],
        retries=2,
        max_tool_concurrency=1,  # tools share one database session
        defer_model_check=True,
    )
    agent.output_validator(check_grounding)
    return agent
