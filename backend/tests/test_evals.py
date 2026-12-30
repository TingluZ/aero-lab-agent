"""CI runs the eval harness with a scripted "oracle" model instead of a real LLM.

This doesn't measure any model. It checks that every eval case is well-formed, that the
expected answers are reachable with the real tools, and that the scoring logic gives a perfect
oracle 100% and a lazy model 0% on the cases it should fail.
"""

import pytest

from app.agent.scripted import reply, scripted_model, tool
from evals.harness import load_cases, run_case, summarise, wilson

CASES = load_cases()


def oracle(case: dict):
    expect = case["expect"]
    steps, n_cases = [], 0
    if "predict" in expect:
        p = expect["predict"]
        confirm = expect.get("verdict") == "out_of_envelope"  # the prompt said "anyway"
        steps.append(
            tool(
                "predict",
                airfoil=p["airfoil"],
                aoa_deg=p["aoa_deg"],
                u_inf=p["u_inf"],
                confirm_out_of_range=confirm,
            )
        )
        n_cases = len(p["aoa_deg"])
    elif expect.get("cases_stored"):
        # comparisons: two airfoils at the same conditions (ids 1..n in a fresh database)
        n = expect["cases_stored"]
        angles = [0, 4, 8][: n // 2] if n > 2 else [4]
        for foil in ("NACA 2412", "NACA 4412"):
            steps.append(tool("predict", airfoil=foil, aoa_deg=angles, u_inf=50))
        n_cases = 2 * len(angles)
    if "compare_cases" in expect.get("tools", []):
        steps.append(tool("compare_cases", case_ids=list(range(1, n_cases + 1))))
    text = "Done." if expect["kind"] == "answer" else "Which one?"
    if expect.get("flags_trust"):
        text = "Done, but this result is doubtful: a solver check is recommended."
    if expect.get("flags_drag"):
        text += " Drag is not validated, so treat Cd and L/D as unverified."
    steps.append(reply(expect["kind"], text))
    return scripted_model(steps)


def test_cases_are_well_formed():
    assert len(CASES) >= 30
    assert len({c["id"] for c in CASES}) == len(CASES)
    for case in CASES:
        assert case["expect"]["kind"] in ("answer", "question"), case["id"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_oracle_passes_every_case(case):
    result = run_case(case, oracle(case))
    assert result.passed, result.checks


def test_lazy_model_fails_cases_that_need_work():
    lazy = [c for c in CASES if c["expect"]["kind"] == "answer" and "predict" in c["expect"]]
    results = [run_case(c, scripted_model([reply("question", "Could you clarify?")])) for c in lazy]
    assert not any(r.passed for r in results)
    assert summarise(results)["overall"]["passed"] == 0


def test_invented_number_fails_grounding():
    case = next(c for c in CASES if c["id"] == "single-plain")
    model = scripted_model(
        [tool("predict", airfoil="NACA 2412", aoa_deg=[4], u_inf=50)]
        + [reply("answer", "Cl is 0.98765.")] * 3
    )
    result = run_case(case, model)
    assert result.checks == {"kind": False, "grounded": False, "parse": True, "drag": False}


def test_answer_that_hides_a_doubtful_verdict_fails():
    case = next(c for c in CASES if c["id"] == "trust-novel-shape")
    model = scripted_model(
        [tool("predict", airfoil="NACA 6420", aoa_deg=[14], u_inf=35), reply("answer", "Done.")]
    )
    result = run_case(case, model)
    assert result.checks["verdict"] and not result.checks["flags"] and not result.passed


def test_wilson_interval():
    low, high = wilson(27, 30)
    assert low == pytest.approx(0.744, abs=0.01)
    assert high == pytest.approx(0.965, abs=0.01)


def test_answer_that_quotes_drag_without_its_caveat_fails():
    case = next(c for c in CASES if c["id"] == "single-ld")
    p = case["expect"]["predict"]
    model = scripted_model(
        [tool("predict", airfoil=p["airfoil"], aoa_deg=p["aoa_deg"], u_inf=p["u_inf"])]
        + [reply("answer", "Done.")]
    )
    result = run_case(case, model)
    assert result.checks["drag"] is False and not result.passed


def _stored(validated: bool) -> list[dict]:
    return [
        {
            "airfoil": "NACA 2412",
            "aoa_deg": 4,
            "u_inf": 50,
            "verdict": "trusted",
            "drag_validated": validated,
        }
    ]


@pytest.mark.parametrize(
    "validated, text, passes",
    [
        (False, "Cl 0.65, Cd 0.0105. Drag is not validated here.", True),
        (False, "Cl 0.65, Cd 0.0105.", False),  # caveat missing
        (True, "Cl 0.65, Cd 0.0105.", True),
        (True, "Cl 0.65, Cd 0.0105; drag is not validated, treat it as unverified.", False),
        (True, "Cl 0.65, Cd roughly 0.0105, which reads slightly high on average.", True),
        (True, "The best L/D in this sweep is at 8 degrees. This case is trusted.", True),
    ],
)
def test_drag_caveat_is_owed_only_when_drag_is_unvalidated(validated, text, passes):
    from evals.harness import score

    expect = {"kind": "answer", "flags_drag": True}
    checks = score(expect, "answer", None, [], _stored(validated), text)
    assert checks["drag"] is passes


def test_validated_drag_is_not_flagged_to_the_model():
    """The LLM sees drag_validated only when it is false: a true flag on every trusted row led
    to answers like "this case is trusted, and drag is validated"."""
    from app.agent.report import without_note

    rows = [
        {"case_id": 1, "drag_validated": True, "drag_note": "validated note"},
        {"case_id": 2, "drag_validated": False, "drag_note": "not validated note"},
    ]
    assert without_note(rows) == [{"case_id": 1}, {"case_id": 2, "drag_validated": False}]
