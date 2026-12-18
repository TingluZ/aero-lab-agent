from app.models.case import Job
from app.worker import NotConfiguredSolver, run_once
from tests.conftest import register_and_login


def make_study(client, auth, name="Wing section trade-off"):
    return client.post("/api/studies", json={"name": name}, headers=auth).json()["data"]


def test_create_case_stores_prediction(client, auth):
    study = make_study(client, auth)
    res = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "naca2412", "aoa_deg": 4, "u_inf": 50},
        headers=auth,
    )
    case = res.json()["data"]
    assert case["airfoil"] == "NACA 2412"  # normalised
    assert case["trust"]["in_envelope"] is True
    assert case["trust"]["verdict"] == "trusted"
    checks = {r["check"]: r["passed"] for r in case["trust"]["reasons"]}
    assert checks == {"envelope": True, "geometry_family": True, "novelty": True}
    (result,) = case["results"]
    assert result["source"] == "thin-airfoil"
    assert result["cl"] > 0 and result["l_over_d"] == result["cl"] / result["cd"]


def test_out_of_envelope_case_is_flagged_not_refused(client, auth):
    study = make_study(client, auth)
    case = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "NACA 0012", "aoa_deg": 20, "u_inf": 50},
        headers=auth,
    ).json()["data"]
    assert case["trust"]["in_envelope"] is False


def test_unsupported_airfoil_is_422(client, auth):
    study = make_study(client, auth)
    res = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "S1223", "aoa_deg": 4, "u_inf": 50},
        headers=auth,
    )
    assert res.status_code == 422


def test_users_cannot_see_each_others_studies(client, auth):
    study = make_study(client, auth)
    other = register_and_login(client, "mallory", "another-password")
    assert client.get("/api/studies", headers=other).json()["data"] == []
    res = client.get(f"/api/studies/{study['id']}/cases", headers=other)
    assert res.json()["code"] == 404


def test_verify_queues_one_job_and_worker_fails_it_honestly(client, auth, db):
    study = make_study(client, auth)
    case = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "NACA 2412", "aoa_deg": 4, "u_inf": 50},
        headers=auth,
    ).json()["data"]

    job = client.post(f"/api/cases/{case['id']}/verify", headers=auth).json()["data"]
    assert job["status"] == "queued"
    again = client.post(f"/api/cases/{case['id']}/verify", headers=auth).json()
    assert again["code"] == 500 and "already queued" in again["message"]

    assert run_once(db, NotConfiguredSolver()) is True
    assert run_once(db, NotConfiguredSolver()) is False  # queue now empty
    stored = db.get(Job, job["id"])
    assert stored.status == "failed" and "No CFD solver" in stored.error

    case = client.get(f"/api/cases/{case['id']}", headers=auth).json()["data"]
    assert case["status"] == "verify_failed"
    assert len(case["results"]) == 1  # no invented solver result
