"""The public demo's access rules (decision 0023): closed sign-up, guests, daily limits, OpenFOAM
for accounts only, upload rules and the sign-in attempt limit."""

import io
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.agent.agent import AgentDeps, _queue_solver_checks
from app.api.auth import login_failures
from app.config import settings
from app.models.case import Case
from app.models.study import Study
from app.models.usage import UsageEvent
from app.models.user import User
from app.services import guest_service, usage_service
from app.utils.password import hash_password
from tests.conftest import register_and_login


@pytest.fixture(autouse=True)
def _clear_login_failures():
    login_failures._hits.clear()


def guest_headers(client):
    data = client.post("/api/auth/guest", json={}).json()
    assert data["code"] == 200, data
    return {"Authorization": f"Bearer {data['data']['token']}"}


def new_case(client, headers, aoa=4):
    study = client.post("/api/studies", json={"name": "s"}, headers=headers).json()["data"]
    return client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "NACA 2412", "aoa_deg": aoa, "u_inf": 50},
        headers=headers,
    ).json()


# --- sign-up and guests ------------------------------------------------------------------------


def test_signup_closed(client, monkeypatch):
    monkeypatch.setattr(settings, "SIGNUP_OPEN", False)
    res = client.post("/api/auth/register", json={"username": "eve", "password": "long-enough"})
    assert res.json()["code"] == 403 and "closed" in res.json()["message"]
    config = client.get("/api/auth/config").json()["data"]
    assert config["signup_open"] is False and config["guest_enabled"] is True


def test_guest_session_is_isolated_and_surrogate_only(client, auth):
    guest = guest_headers(client)
    me = client.get("/api/user/me", headers=guest).json()["data"]
    assert me["role"] == "guest" and me["username"].startswith("guest-")

    # an account's study is invisible to the guest, and the guest's to another guest
    member_case = new_case(client, auth)["data"]
    assert client.get("/api/studies", headers=guest).json()["data"] == []
    assert client.get(f"/api/cases/{member_case['id']}", headers=guest).json()["code"] == 404
    guest_case = new_case(client, guest)
    assert guest_case["code"] == 200
    other_guest = guest_headers(client)
    res = client.get(f"/api/cases/{guest_case['data']['id']}", headers=other_guest)
    assert res.json()["code"] == 404

    # no OpenFOAM, no uploads, no profile edits
    res = client.post(f"/api/cases/{guest_case['data']['id']}/verify", headers=guest).json()
    assert res["code"] == 403 and "account" in res["message"]
    files = {"file": ("a.png", io.BytesIO(b"x"), "image/png")}
    assert client.post("/api/files/upload", files=files, headers=guest).json()["code"] == 403
    assert client.put("/api/user/me", json={"name": "x"}, headers=guest).json()["code"] == 403

    usage = client.get("/api/user/usage", headers=guest).json()["data"]
    assert usage["can_run_openfoam"] is False
    assert usage["chat_limit_per_day"] == settings.GUEST_CHAT_PER_DAY


def test_guest_signups_per_address(client, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_SIGNUPS_PER_IP_PER_DAY", 2)
    guest_headers(client)
    guest_headers(client)
    res = client.post("/api/auth/guest", json={}).json()
    assert res["code"] == 429


def test_turnstile_is_checked_when_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", "secret")
    assert client.post("/api/auth/guest", json={}).json()["code"] == 400

    sent = {}

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout):
        sent["body"] = req.data.decode()
        return Reply(json.dumps({"success": "good" in sent["body"]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    bad = client.post("/api/auth/guest", json={"turnstile_token": "bad"}).json()
    assert bad["code"] == 400
    ok = client.post("/api/auth/guest", json={"turnstile_token": "good"}).json()
    assert ok["code"] == 200 and "secret=secret" in sent["body"]


def test_expired_guests_are_purged_with_their_studies(db):
    old = User(username="guest-old", password="x", name="Guest", role="guest")
    old.create_time = datetime.now(UTC) - timedelta(days=settings.GUEST_RETENTION_DAYS + 1)
    db.add(old)
    db.commit()
    db.add(Study(owner_id=old.id, name="s"))
    usage_service.record(db, old, "chat")
    db.commit()

    guest_service.create_guest(db, ip_hash=None)  # creating a guest purges expired ones
    assert db.query(User).filter(User.username == "guest-old").first() is None
    assert db.query(Study).count() == 0
    assert db.query(UsageEvent).filter(UsageEvent.kind == "chat").count() == 1  # counts kept


def test_guest_cannot_fill_the_database_with_studies(client, auth, monkeypatch):
    guest = guest_headers(client)
    long = {"name": "s", "description": "x" * 501}
    assert client.post("/api/studies", json=long, headers=guest).status_code == 422
    study = client.post("/api/studies", json={"name": "s"}, headers=guest).json()["data"]
    res = client.put(f"/api/studies/{study['id']}", json={"description": "x" * 501}, headers=guest)
    assert res.status_code == 422

    monkeypatch.setattr(settings, "GUEST_STUDIES_MAX", 2)
    assert client.post("/api/studies", json={"name": "s2"}, headers=guest).json()["code"] == 200
    res = client.post("/api/studies", json={"name": "s3"}, headers=guest).json()
    assert res["code"] == 429 and "Delete one" in res["message"]
    # accounts are not capped
    for name in ("a", "b", "c"):
        assert client.post("/api/studies", json={"name": name}, headers=auth).json()["code"] == 200


# --- daily limits ------------------------------------------------------------------------------


def test_guest_chat_limit_stops_before_the_llm(client, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_CHAT_PER_DAY", 0)
    called = []
    monkeypatch.setattr("app.services.chat_service.get_model", lambda: called.append(1))
    guest = guest_headers(client)
    study = client.post("/api/studies", json={"name": "s"}, headers=guest).json()["data"]
    res = client.post(f"/api/studies/{study['id']}/chat", json={"message": "hi"}, headers=guest)
    assert res.json()["code"] == 429 and settings.LIMIT_CONTACT in res.json()["message"]
    assert called == []


def test_guest_limits_per_guest_address_and_pool(db, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_CHAT_PER_DAY", 2)
    monkeypatch.setattr(settings, "GUEST_CHAT_PER_IP_PER_DAY", 3)
    monkeypatch.setattr(settings, "GUEST_CHAT_POOL_PER_DAY", 5)
    guests = [User(username=f"guest-{i}", password="x", name="G", role="guest") for i in range(4)]
    db.add_all(guests)
    db.commit()
    a, b, c, d = guests

    for _ in range(2):
        usage_service.check_chat(db, a, "net1")
        usage_service.record(db, a, "chat", "net1")
    with pytest.raises(Exception, match="Guests can send 2"):
        usage_service.check_chat(db, a, "net1")

    usage_service.check_chat(db, b, "net1")  # a new guest on the same network: one left there
    usage_service.record(db, b, "chat", "net1")
    with pytest.raises(Exception, match="this network"):
        usage_service.check_chat(db, b, "net1")

    for _ in range(2):  # another network, until the pool for all guests is used
        usage_service.record(db, c, "chat", "net2")
    with pytest.raises(Exception, match="guest demo"):
        usage_service.check_chat(db, d, "net3")

    # yesterday's messages don't count
    db.query(UsageEvent).update({"create_time": datetime.now(UTC) - timedelta(days=1)})
    db.commit()
    usage_service.check_chat(db, a, "net1")


def test_guest_prediction_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_PREDICTIONS_PER_DAY", 1)
    guest = guest_headers(client)
    assert new_case(client, guest, aoa=2)["code"] == 200
    assert new_case(client, guest, aoa=3)["code"] == 429


def test_admin_has_no_chat_limit(db, monkeypatch):
    monkeypatch.setattr(settings, "MEMBER_CHAT_PER_DAY", 0)
    admin = User(username="root", password="x", name="root", role="admin")
    user = User(username="ada", password="x", name="ada", role="user")
    db.add_all([admin, user])
    db.commit()
    usage_service.check_chat(db, admin, None)
    with pytest.raises(Exception, match="Accounts can send"):
        usage_service.check_chat(db, user, None)


# --- OpenFOAM ----------------------------------------------------------------------------------


def test_openfoam_one_at_a_time_daily_and_monthly(client, auth, db, monkeypatch):
    monkeypatch.setattr(settings, "OPENFOAM_PER_USER_PER_DAY", 2)
    first = new_case(client, auth, aoa=2)["data"]
    second = new_case(client, auth, aoa=3)["data"]
    third = new_case(client, auth, aoa=5)["data"]

    assert client.post(f"/api/cases/{first['id']}/verify", headers=auth).json()["code"] == 200
    res = client.post(f"/api/cases/{second['id']}/verify", headers=auth).json()
    assert res["code"] == 429 and "one at a time" in res["message"]

    db.query(Case).filter(Case.id == first["id"]).one().jobs[-1].status = "done"
    db.commit()
    assert client.post(f"/api/cases/{second['id']}/verify", headers=auth).json()["code"] == 200
    db.query(Case).filter(Case.id == second["id"]).one().jobs[-1].status = "done"
    db.commit()
    res = client.post(f"/api/cases/{third['id']}/verify", headers=auth).json()
    assert res["code"] == 429 and "2 OpenFOAM runs a day" in res["message"]

    monkeypatch.setattr(settings, "OPENFOAM_PER_USER_PER_DAY", 10)
    monkeypatch.setattr(settings, "OPENFOAM_PER_MONTH", 2)
    res = client.post(f"/api/cases/{third['id']}/verify", headers=auth).json()
    assert res["code"] == 429 and "month" in res["message"]


def test_agent_queues_no_solver_check_for_guests(db):
    guest = User(username="guest-a", password="x", name="G", role="guest")
    db.add(guest)
    db.commit()
    study = Study(owner_id=guest.id, name="s")
    db.add(study)
    db.commit()
    case = Case(study_id=study.id, airfoil="NACA 2412", aoa_deg=4, u_inf=50, status="predicted")
    db.add(case)
    db.commit()
    deps = AgentDeps(db=db, user=guest, study=study)
    rows = [{"case_id": case.id, "trust_verdict": "doubtful", "status": "predicted"}]
    assert _queue_solver_checks(deps, rows) == []
    assert case.jobs == []


# --- uploads, sign-in, addresses -----------------------------------------------------------------


def test_upload_needs_an_account_and_only_images_are_served(client, auth):
    files = {"file": ("a.png", io.BytesIO(b"png"), "image/png")}
    assert client.post("/api/files/upload", files=files).status_code == 401
    image = client.post("/api/files/upload", files=files, headers=auth).json()["data"]
    assert client.get(image["url"]).content == b"png"

    files = {"file": ("notes.pdf", io.BytesIO(b"pdf"), "application/pdf")}
    doc = client.post("/api/files/upload", files=files, headers=auth).json()["data"]
    assert client.get(doc["url"]).status_code == 404


def test_failed_sign_ins_are_limited(client, db, monkeypatch):
    db.add(User(username="ada", password=hash_password("correct-horse-1"), name="ada"))
    db.commit()
    for _ in range(settings.LOGIN_FAILURES_PER_15_MIN):
        bad = client.post("/api/auth/login", json={"username": "ada", "password": "wrong-pw"})
        assert bad.json()["code"] == 500
    good = client.post("/api/auth/login", json={"username": "ada", "password": "correct-horse-1"})
    assert good.json()["code"] == 429


def test_successful_sign_in_resets_the_count(client):
    register_and_login(client, "ada", "correct-horse-1")
    for _ in range(settings.LOGIN_FAILURES_PER_15_MIN - 1):
        client.post("/api/auth/login", json={"username": "ada", "password": "wrong-pw"})
    register_and_login(client, "ada", "correct-horse-1")
    for _ in range(settings.LOGIN_FAILURES_PER_15_MIN - 1):
        client.post("/api/auth/login", json={"username": "ada", "password": "wrong-pw"})
    good = client.post("/api/auth/login", json={"username": "ada", "password": "correct-horse-1"})
    assert good.json()["code"] == 200


def test_client_address_behind_a_proxy(monkeypatch):
    class Req:
        headers = {"x-forwarded-for": "6.6.6.6, 1.2.3.4"}

        class client:
            host = "10.0.0.1"

    assert usage_service.client_ip(Req) == "10.0.0.1"
    monkeypatch.setattr(settings, "FORWARDED_HOPS", 1)
    assert usage_service.client_ip(Req) == "1.2.3.4"  # the spoofable left entry is ignored


def test_address_hash_changes_daily_and_hides_the_address():
    h = usage_service.hash_ip("1.2.3.4", day="2026-12-30")
    assert h == usage_service.hash_ip("1.2.3.4", day="2026-12-30")
    assert h != usage_service.hash_ip("1.2.3.4", day="2026-12-31")
    assert "1.2.3.4" not in h and len(h) == 32


# --- deployment settings -------------------------------------------------------------------------


def test_openfoam_can_be_switched_off_for_everyone(client, auth, db, monkeypatch):
    monkeypatch.setattr(settings, "OPENFOAM_ENABLED", False)
    case = new_case(client, auth)["data"]
    res = client.post(f"/api/cases/{case['id']}/verify", headers=auth).json()
    assert res["code"] == 403 and "deployment" in res["message"]
    admin = User(username="root", password="x", name="root", role="admin")
    db.add(admin)
    db.commit()
    assert usage_service.openfoam_refusal(db, admin) is not None
    usage = client.get("/api/user/usage", headers=auth).json()["data"]
    assert usage["can_run_openfoam"] is False and "deployment" in usage["openfoam_note"]


@pytest.mark.parametrize(
    ("given", "used"),
    [
        (
            "postgresql://u:p%40x@host:5432/postgres",
            "postgresql+psycopg://u:p%40x@host:5432/postgres",
        ),
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("sqlite:///x.db", "sqlite:///x.db"),
    ],
)
def test_database_url_accepts_the_hosts_plain_string(given, used):
    assert type(settings)(DATABASE_URL=given).DATABASE_URL == used


def test_health_checks_the_database(client):
    assert client.get("/health").json()["database"] == "ok"


def test_warm_up_is_open_to_guests_and_uses_no_allowance(client):
    """The Studio warms the surrogate for every visitor; that must not spend a guest's messages
    or predictions. The thin-airfoil predictor has nothing to prepare, so no cost row either."""
    guest = guest_headers(client)
    res = client.post("/api/warm", headers=guest).json()
    assert res["code"] == 200 and res["data"] == {"state": "ready", "prepared": 0}
    usage = client.get("/api/user/usage", headers=guest).json()["data"]
    assert usage["chat_used_today"] == 0
    assert client.post("/api/warm").status_code == 401  # signed-in callers only
