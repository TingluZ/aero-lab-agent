"""Cost estimates on usage rows, the monthly budget switch and the admin report (decision 0025)."""

import pytest

from app.agent.scripted import reply, scripted_model, tool
from app.config import settings
from app.models.study import Study
from app.models.usage import UsageEvent
from app.models.user import User
from app.services import chat_service, usage_service
from tests.conftest import register_and_login


def make_user(db, name, role="user"):
    user = User(username=name, password="x", name=name, role=role)
    db.add(user)
    db.commit()
    return user


def test_chat_turn_is_charged_for_tokens_and_time_not_its_predictions(db):
    user = make_user(db, "ada")
    study = Study(owner_id=user.id, name="s")
    db.add(study)
    db.commit()
    model = scripted_model(
        [tool("predict", airfoil="NACA 2412", aoa_deg=[2, 4], u_inf=50), reply("answer", "Done.")]
    )
    msg = chat_service.chat(db, user, study.id, "NACA 2412 at 2 and 4 degrees, 50 m/s", model=model)

    chat = db.query(UsageEvent).filter_by(kind="chat").one()
    expected = usage_service.llm_cost(
        msg.meta["input_tokens"], msg.meta["output_tokens"]
    ) + usage_service.compute_cost(msg.meta["latency_s"])
    assert chat.cost_usd == pytest.approx(expected)
    assert chat.meta["input_tokens"] == msg.meta["input_tokens"]
    predictions = db.query(UsageEvent).filter_by(kind="prediction").all()
    assert len(predictions) == 2 and all(p.cost_usd == 0 for p in predictions)


def test_direct_prediction_and_openfoam_run_are_charged(client, auth, db):
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    case = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "NACA 2412", "aoa_deg": 4, "u_inf": 50},
        headers=auth,
    ).json()["data"]
    client.post(f"/api/cases/{case['id']}/verify", headers=auth)
    prediction = db.query(UsageEvent).filter_by(kind="prediction").one()
    assert 0 < prediction.cost_usd < usage_service.compute_cost(1.0)  # thin-airfoil: < 1 s
    run = db.query(UsageEvent).filter_by(kind="openfoam").one()
    assert run.cost_usd == settings.COST_OPENFOAM_RUN_USD


def test_budget_pauses_everyone_but_admins(db, monkeypatch):
    monkeypatch.setattr(settings, "MONTHLY_BUDGET_USD", 1.0)
    guest, member, admin = (
        make_user(db, n, r) for n, r in [("g", "guest"), ("m", "user"), ("root", "admin")]
    )
    usage_service.check_chat(db, member, None)
    usage_service.record(db, admin, "chat", cost_usd=1.0)  # admin use counts too
    for user in (guest, member):
        with pytest.raises(Exception, match="budget"):
            usage_service.check_chat(db, user, None)
        with pytest.raises(Exception, match="budget"):
            usage_service.check_prediction(db, user)
    assert "budget" in usage_service.openfoam_refusal(db, member)
    usage_service.check_chat(db, admin, None)
    assert usage_service.openfoam_refusal(db, admin) is None


def test_cost_report_is_admin_only_with_a_row_per_guest(client, db):
    headers = register_and_login(client, "root", "admin-password-1")
    db.query(User).filter_by(username="root").update({"role": "admin"})
    db.commit()
    root = db.query(User).filter_by(username="root").one()
    member = register_and_login(client, "eve", "another-password")
    assert client.get("/api/admin/costs", headers=member).json()["code"] == 403
    g1, g2, ada = (
        make_user(db, "guest-1", "guest"),
        make_user(db, "guest-2", "guest"),
        make_user(db, "ada"),
    )
    usage_service.record(db, g1, "chat", ip_hash="abcdef0123", cost_usd=0.002)
    usage_service.record(db, g1, "chat", ip_hash="abcdef0123", cost_usd=0.001)
    usage_service.record(db, g2, "chat", ip_hash="abcdef0123", cost_usd=0.003)
    gone = make_user(db, "guest-3", "guest")
    usage_service.record(db, gone, "chat", cost_usd=0.004)
    db.delete(gone)  # purged: its usage stays, without an account (last id, so not reused)
    db.commit()
    usage_service.record(db, ada, "openfoam", cost_usd=0.05)
    usage_service.record(db, root, "prediction", cost_usd=0.001)

    data = client.get("/api/admin/costs", headers=headers).json()["data"]
    assert data["total_usd"] == pytest.approx(0.061)
    assert data["guest_accounts"] == 2
    rows = {r["name"]: r for r in data["by_user"]}
    first = rows[f"Guest {g1.id}"]
    assert first["chat"] == 2 and first["cost_usd"] == pytest.approx(0.003)
    assert first["networks"] == rows[f"Guest {g2.id}"]["networks"] == ["abcdef"]
    assert rows["Deleted guests"]["cost_usd"] == pytest.approx(0.004)
    assert rows["ada"]["openfoam"] == 1
    assert first["first_seen"] <= first["last_seen"]
    assert all(r["last_seen"] for r in data["by_user"])
    assert {k["kind"]: k["count"] for k in data["by_kind"]} == {
        "chat": 4,
        "openfoam": 1,
        "prediction": 1,
    }
    assert len(data["by_day"]) == 1 and data["by_day"][0]["chat"] == 4
    assert client.get("/api/admin/costs?month=2026-13", headers=headers).json()["code"] == 422
    other = client.get("/api/admin/costs?month=2020-01", headers=headers).json()["data"]
    assert other["total_usd"] == 0 and other["month"] == "2020-01"


def test_user_list_shows_when_each_account_last_used_the_demo(client, db):
    headers = register_and_login(client, "root", "admin-password-1")
    db.query(User).filter_by(username="root").update({"role": "admin"})
    db.commit()
    guest = make_user(db, "guest-9", "guest")
    make_user(db, "idle")  # never used the demo
    usage_service.record(db, guest, "guest")
    later = usage_service.record(db, guest, "chat")

    items = client.get("/api/user/list?page_size=50", headers=headers).json()["data"]["list"]
    seen = {u["username"]: u["last_seen"] for u in items}
    assert seen["idle"] is None
    assert seen["guest-9"].startswith(later.create_time.strftime("%Y-%m-%dT%H:%M"))
