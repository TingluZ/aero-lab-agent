"""The solver worker as a Cloud Run job (decision 0026): the API starts an execution when a run
is queued, the worker drains the queue and exits, unsettled runs survive as archives on the
bucket, and each run is charged for the time it took."""

import shutil
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.models.case import Job
from app.models.usage import UsageEvent
from app.services import solver_launcher
from app.services.job_service import prune_saved_states, requeue_stale_jobs
from app.worker import OpenFoamSolver, main, run_once
from tests.test_cfd import FakeRunner, _queued_case
from tests.test_progress import fake_openfoam  # noqa: F401, F811 (fixture)


def _study_case(client, auth):
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    url = f"/api/studies/{study['id']}/cases"
    body = {"airfoil": "NACA 2412", "aoa_deg": 4, "u_inf": 50}
    case_id = client.post(url, json=body, headers=auth).json()["data"]["id"]
    return url, f"/api/cases/{case_id}/verify"


# --- starting the job -------------------------------------------------------------------------
def test_queueing_a_run_starts_the_worker_job(client, auth, monkeypatch):
    started = []
    monkeypatch.setattr(settings, "OPENFOAM_JOB", "projects/p/locations/r/jobs/aero-openfoam")
    monkeypatch.setattr(solver_launcher, "_run_job", started.append)
    _, verify = _study_case(client, auth)
    job = client.post(verify, json={}, headers=auth).json()["data"]
    assert job["status"] == "queued"
    assert started == ["projects/p/locations/r/jobs/aero-openfoam"]


def test_no_job_configured_starts_nothing(client, auth, monkeypatch):
    monkeypatch.setattr(solver_launcher, "_run_job", lambda job: pytest.fail("started a job"))
    _, verify = _study_case(client, auth)
    assert client.post(verify, json={}, headers=auth).json()["data"]["status"] == "queued"


def test_a_job_that_cannot_start_fails_the_run_and_costs_nothing(client, auth, db, monkeypatch):
    def refuse(job):
        raise OSError("403 Forbidden")

    monkeypatch.setattr(settings, "OPENFOAM_JOB", "projects/p/locations/r/jobs/aero-openfoam")
    monkeypatch.setattr(solver_launcher, "_run_job", refuse)
    url, verify = _study_case(client, auth)
    job = client.post(verify, json={}, headers=auth).json()["data"]
    assert job["status"] == "failed" and "could not be started" in job["error"]
    assert client.get(url, headers=auth).json()["data"][0]["status"] == "verify_failed"
    assert not db.scalars(select(UsageEvent).where(UsageEvent.kind == "openfoam")).all()


# --- drain mode -------------------------------------------------------------------------------
def test_drain_mode_runs_the_queue_then_exits(db, tmp_path, monkeypatch):
    case = _queued_case(db)
    monkeypatch.setattr(settings, "OPENFOAM_ARCHIVE_DIR", tmp_path / "archive")
    monkeypatch.setattr(
        "app.worker.get_solver",
        lambda name: OpenFoamSolver(runner=FakeRunner(0.7, 0.01), fields_dir=tmp_path),
    )
    main(drain=True)  # returns instead of polling for ever
    db.refresh(case)
    assert case.jobs[0].status == "done" and case.status == "verified"


def test_drain_mode_leaves_a_live_run_of_another_execution_alone(db):
    case = _queued_case(db)
    job = case.jobs[0]
    job.status, job.attempts = "running", 1
    db.commit()
    idle = timedelta(minutes=15)
    assert requeue_stale_jobs(db, idle_for=idle) == []  # written just now: someone runs it
    old = datetime.now(UTC) - timedelta(minutes=20)
    db.execute(update(Job).where(Job.id == job.id).values(update_time=old))
    db.commit()
    assert [j.id for j in requeue_stale_jobs(db, idle_for=idle)] == [job.id]
    db.refresh(job)
    assert job.status == "queued"


# --- unsettled runs on the bucket -------------------------------------------------------------
def test_continue_works_from_an_archive_in_a_fresh_worker(
    client,
    auth,
    db,
    fake_openfoam,  # noqa: F811 (the fixture imported above)
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("CLIMB", "1100")
    keep = fake_openfoam.keep_dir = tmp_path / "kept"
    archive = tmp_path / "archive"
    solver = OpenFoamSolver(runner=fake_openfoam, archive_dir=archive)
    solver.fields_dir = None  # the fake writes no fields
    url, verify = _study_case(client, auth)

    client.post(verify, json={"max_iterations": 1000}, headers=auth)
    run_once(db, solver)
    prune_saved_states(db, archive, 5)
    job = client.get(url, headers=auth).json()["data"][0]["jobs"][-1]
    assert job["can_continue"]
    assert [p.name for p in archive.iterdir()] == [f"{job_state(db)}.tar.gz"]
    assert not list(keep.iterdir())  # only the archive outlives the execution

    shutil.rmtree(tmp_path / "runs", ignore_errors=True)  # the next execution starts empty
    client.post(verify, json={"continue_by": 500}, headers=auth)
    db.expire_all()
    run_once(db, solver)
    prune_saved_states(db, archive, 5)
    case = client.get(url, headers=auth).json()["data"][0]
    assert case["status"] == "verified" and case["results"][-1]["cl"] == pytest.approx(1.6)
    assert not list(archive.iterdir()) and not list(keep.iterdir())


def job_state(db) -> str:
    return db.scalars(select(Job.saved_state).where(Job.saved_state.is_not(None))).one()


def test_prune_drops_archives_nobody_can_continue(db, tmp_path):
    case = _queued_case(db)
    case.jobs[0].status, case.jobs[0].saved_state = "failed", "case-a"
    db.commit()
    for name in ("case-a.tar.gz", "case-orphan.tar.gz"):
        (tmp_path / name).write_bytes(b"x")
    prune_saved_states(db, tmp_path, 5)
    assert [p.name for p in tmp_path.iterdir()] == ["case-a.tar.gz"]


# --- cost -------------------------------------------------------------------------------------
def test_a_run_is_charged_for_its_duration(client, auth, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "COST_OPENFOAM_PER_S", 0.000088)
    _, verify = _study_case(client, auth)
    client.post(verify, json={}, headers=auth)
    event = db.scalars(select(UsageEvent).where(UsageEvent.kind == "openfoam")).one()
    assert event.cost_usd == settings.COST_OPENFOAM_RUN_USD  # the estimate, until it has run
    run_once(db, OpenFoamSolver(runner=FakeRunner(0.7, 0.01), fields_dir=tmp_path))
    db.refresh(event)
    assert event.meta["estimate"] is False and event.meta["solver_s"] >= 0
    assert event.cost_usd == pytest.approx(event.meta["solver_s"] * 0.000088, abs=1e-5)


def test_a_local_worker_keeps_the_estimate(client, auth, db, tmp_path):
    _, verify = _study_case(client, auth)
    client.post(verify, json={}, headers=auth)
    run_once(db, OpenFoamSolver(runner=FakeRunner(0.7, 0.01), fields_dir=tmp_path))
    event = db.scalars(select(UsageEvent).where(UsageEvent.kind == "openfoam")).one()
    assert event.cost_usd == settings.COST_OPENFOAM_RUN_USD and "estimate" not in event.meta
