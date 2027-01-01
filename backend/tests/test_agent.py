"""The agent with a scripted LLM: real tools, real database, real grounding check."""

import pytest

from app.agent.grounding import round_for_model, ungrounded_numbers
from app.agent.scripted import reply, scripted_model, tool
from app.llm import LLMConfigError, get_model, split_model_spec
from app.models.study import Study
from app.models.user import User
from app.services import chat_service


@pytest.fixture
def study(db):
    user = User(username="ada", password="x", name="ada")
    db.add(user)
    db.commit()
    study = Study(owner_id=user.id, name="New study")
    db.add(study)
    db.commit()
    return study


def run(db, study, text, steps):
    user = study_owner(db, study)
    return chat_service.chat(db, user, study.id, text, model=scripted_model(steps))


def study_owner(db, study):
    return db.get(User, study.owner_id)


def test_sweep_is_predicted_stored_and_reported(db, study):
    reply_msg = run(
        db,
        study,
        "NACA 2412 from 0 to 4 degrees in steps of 2 at 50 m/s",
        [
            tool("name_study", name="NACA 2412 sweep", description="Cl vs alpha at 50 m/s"),
            tool("predict", airfoil="NACA 2412", aoa_deg=[0, 2, 4], u_inf=50),
            reply("answer", lambda out: f"At 4 degrees Cl is {out['cases'][2]['cl']:.3f}."),
        ],
    )
    assert reply_msg.kind == "answer"
    assert reply_msg.meta["grounding"] == "passed"
    assert len(reply_msg.case_ids) == 3  # defaults to the cases the tools touched
    db.refresh(study)
    assert study.name == "NACA 2412 sweep"
    assert [c.aoa_deg for c in study.cases] == [0, 2, 4]
    report = chat_service.report_for(reply_msg)
    assert [r["aoa_deg"] for r in report["rows"]] == [0, 2, 4]
    assert report["rows"][0]["l_over_d"] == pytest.approx(
        report["rows"][0]["cl"] / report["rows"][0]["cd"]
    )
    assert [m.role for m in study.messages] == ["user", "assistant"]
    # each tool call is listed for the UI, without the structured-output tool
    steps = reply_msg.meta["steps"]
    assert [s["tool"] for s in steps] == ["name_study", "predict"]
    assert steps[1]["args"]["aoa_deg"] == [0, 2, 4]
    assert all(s["ok"] for s in steps)


def test_repeated_case_is_reused_not_duplicated(db, study):
    steps = [tool("predict", airfoil="2412", aoa_deg=[4], reynolds=3e6), reply("answer", "Done.")]
    run(db, study, "NACA 2412 at 4 degrees, Re 3 million", list(steps))
    run(db, study, "again please", list(steps))
    db.refresh(study)
    assert len(study.cases) == 1


def test_invented_number_is_rejected_and_stored_results_shown(db, study):
    steps = [tool("predict", airfoil="NACA 0012", aoa_deg=[5], u_inf=50)]
    steps += [reply("answer", "Cl is 0.987654.")] * 3  # the first try plus two retries
    reply_msg = run(db, study, "NACA 0012 at 5 degrees, 50 m/s", steps)
    assert reply_msg.kind == "error"
    assert "trace back" in reply_msg.content
    assert len(reply_msg.case_ids) == 1  # the table still shows the real result


def test_out_of_range_is_not_predicted_without_confirmation(db, study):
    seen = {}

    def note(out):
        seen.update(out)
        return "20 degrees is outside the training range of -5 to 15 degrees. Go ahead anyway?"

    reply_msg = run(
        db,
        study,
        "NACA 2412 at 20 degrees, 50 m/s",
        [tool("predict", airfoil="NACA 2412", aoa_deg=[20], u_inf=50), reply("question", note)],
    )
    assert seen["error"] == "outside_training_range"
    assert reply_msg.kind == "question"
    db.refresh(study)
    assert study.cases == []

    run(
        db,
        study,
        "yes, go ahead",
        [
            tool("predict", airfoil="NACA 2412", aoa_deg=[20], u_inf=50, confirm_out_of_range=True),
            reply("answer", "Predicted, but flagged as outside the training range."),
        ],
    )
    db.refresh(study)
    assert study.cases[0].trust["in_envelope"] is False


def test_unsupported_airfoil_comes_back_as_an_error_to_the_model(db, study):
    seen = {}
    run(
        db,
        study,
        "NACA 64-212 at 4 degrees",
        [
            tool("predict", airfoil="NACA 64-212", aoa_deg=[4], u_inf=50),
            reply("question", lambda out: seen.update(out) or "Only NACA 4/5-digit. Another?"),
        ],
    )
    assert "4- and 5-digit" in seen["error"]
    assert not study.cases


def test_airfoil_outside_the_training_family_needs_confirmation(db, study):
    seen = {}
    run(
        db,
        study,
        "NACA 0025 at 4 degrees, 50 m/s",
        [
            tool("predict", airfoil="NACA 0025", aoa_deg=[4], u_inf=50),
            reply("question", lambda out: seen.update(out) or "That is thicker than trained. Go?"),
        ],
    )
    assert seen["error"] == "outside_training_range"
    assert any("XX = 25" in r for r in seen["reasons"])
    assert not study.cases


def test_tool_results_reach_the_model_rounded(db, study):
    seen = {}

    def answer(out):
        seen.update(out)
        return f"Cl is {out['cases'][0]['cl']} and L/D is {out['cases'][0]['l_over_d']}."

    reply_msg = run(
        db,
        study,
        "NACA 2412 at 4 degrees, 50 m/s",
        [tool("predict", airfoil="NACA 2412", aoa_deg=[4], u_inf=50), reply("answer", answer)],
    )
    row = seen["cases"][0]
    for key in ("cl", "cd", "l_over_d"):
        assert row[key] == float(f"{row[key]:.4g}")
    assert isinstance(row["case_id"], int)
    assert reply_msg.meta["grounding"] == "passed"
    # the stored result keeps full precision
    assert chat_service.report_for(reply_msg)["rows"][0]["cl"] == pytest.approx(row["cl"], 1e-3)


def test_round_for_model():
    out = round_for_model({"cl": 1.34317566391271, "id": 7, "ok": True, "xs": [81.0349, 0.0120351]})
    assert out == {"cl": 1.343, "id": 7, "ok": True, "xs": [81.03, 0.01204]}


def test_comparison_differences_come_from_code(db, study):
    reply_msg = run(
        db,
        study,
        "Compare NACA 2412 and 4412 at 4 degrees, 50 m/s",
        [
            tool("predict", airfoil="NACA 2412", aoa_deg=[4], u_inf=50),
            tool("predict", airfoil="NACA 4412", aoa_deg=[4], u_inf=50),
            tool("compare_cases", case_ids=[1, 2]),
            reply(
                "answer",
                lambda out: "NACA 4412 has {:.2f} more lift ({:.0f}% more).".format(
                    out["differences"][0]["cl_b_minus_a"], out["differences"][0]["cl_change_pct"]
                ),
            ),
        ],
    )
    assert reply_msg.meta["grounding"] == "passed"
    assert "more lift" in reply_msg.content


def test_missing_key_is_a_clear_error(db, study, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("app.llm.dotenv_values", lambda path: {})
    get_model.cache_clear()
    with pytest.raises(LLMConfigError, match="OPENAI_API_KEY"):
        get_model("openai:gpt-6-luna")


def test_model_spec_resolves_each_provider(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    get_model.cache_clear()
    assert get_model("openai:gpt-6-luna").model_name == "gpt-6-luna"
    assert get_model("anthropic:claude-sonnet-5-5").model_name == "claude-sonnet-5-5"
    with pytest.raises(LLMConfigError, match="Unknown LLM provider"):
        get_model("acme:big-model")
    with pytest.raises(LLMConfigError):
        split_model_spec("gpt-6-luna")


def test_chat_endpoint_without_key_explains_what_to_set(client, auth, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("app.llm.dotenv_values", lambda path: {})
    get_model.cache_clear()
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    res = client.post(f"/api/studies/{study['id']}/chat", json={"message": "hi"}, headers=auth)
    assert res.json()["code"] == 503
    assert "OPENAI_API_KEY" in res.json()["message"]


def test_chat_endpoint_round_trip(client, auth, monkeypatch):
    model = scripted_model(
        [tool("predict", airfoil="NACA 2412", aoa_deg=[2], u_inf=50), reply("answer", "Done.")]
    )
    monkeypatch.setattr("app.services.chat_service.get_model", lambda: model)
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    url = f"/api/studies/{study['id']}/chat"
    data = client.post(url, json={"message": "NACA 2412, 2 deg, 50 m/s"}, headers=auth).json()
    assert data["code"] == 200
    assert data["data"]["report"]["rows"][0]["airfoil"] == "NACA 2412"
    messages = client.get(f"/api/studies/{study['id']}/messages", headers=auth).json()["data"]
    assert [m["role"] for m in messages] == ["user", "assistant"]


@pytest.mark.parametrize(
    ("text", "allowed", "bad"),
    [
        ("Cl is 0.512 at 4 degrees", [0.51238, 4], []),
        ("L/D is about 85", [84.6], []),
        ("Cl is 0.52", [0.51238], ["0.52"]),
        ("NACA 2412 at Re 3 million", [3e6], []),
        ("Re 3.2M", [3.2e6], []),
        ("46.8 m/s", [46.8], []),  # "m/s" is not "million"
        ("NACA 2412 gives 3 cases", [], []),  # airfoil codes and small counts are not checked
        ("about 12% more lift", [11.8], []),
        ("about 15% more lift", [11.8], ["15"]),
    ],
)
def test_grounding_check(text, allowed, bad):
    assert ungrounded_numbers(text, allowed) == bad


def test_project_env_file_key_beats_shell_key(monkeypatch):
    """A key exported in the shell for another project must not replace this project's key."""
    from app.llm import _secret

    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-shell")
    monkeypatch.setattr("app.llm.dotenv_values", lambda path: {"OPENAI_API_KEY": "sk-from-file"})
    assert _secret("OPENAI_API_KEY") == "sk-from-file"
    monkeypatch.setattr("app.llm.dotenv_values", lambda path: {})
    assert _secret("OPENAI_API_KEY") == "sk-from-shell"  # falls back when the file has none
