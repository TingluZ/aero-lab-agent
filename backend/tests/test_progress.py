"""Following a solver run: the log monitor, the runner's progress callback, the worker storing
it on the job, and the API serving it. A fake OpenFOAM (shell scripts on PATH) stands in for the
real one, so this runs everywhere; test_cfd.py has the real-solver test."""

import json
import stat
import textwrap

import pytest

from app.cfd.mesh import LEVELS
from app.cfd.monitor import Monitor, decimate
from app.cfd.openfoam import STATE_FILE, OpenFoamRunner, SolverError
from app.models.case import Case, Job
from app.services.job_service import prune_saved_states, requeue_stale_jobs
from app.surrogate.naca import parse_naca
from app.worker import NotConfiguredSolver, OpenFoamSolver, run_once
from tests.test_cfd import FakeRunner, _queued_case

LOG = """\
Time = 1

smoothSolver:  Solving for Ux, Initial residual = 1, Final residual = 0.01, No Iterations 2
smoothSolver:  Solving for Uy, Initial residual = 0.9, Final residual = 0.01, No Iterations 2
GAMG:  Solving for p, Initial residual = 0.5, Final residual = 0.004, No Iterations 4
GAMG:  Solving for p, Initial residual = 0.2, Final residual = 0.001, No Iterations 4
smoothSolver:  Solving for omega, Initial residual = 0.3, Final residual = 0.001, No Iterations 2
smoothSolver:  Solving for k, Initial residual = 0.8, Final residual = 0.001, No Iterations 2
ExecutionTime = 0.1 s

Time = 2

smoothSolver:  Solving for Ux, Initial residual = 0.1, Final residual = 0.001, No Iterations 2
smoothSolver:  Solving for Uy, Initial residual = 0.09, Final residual = 0.001, No Iterations 2
GAMG:  Solving for p, Initial residual = 0.05, Final residual = 0.0004, No Iterations 4
smoothSolver:  Solving for omega, Initial residual = 0.03, Final residual = 0.0001, No Iterations 2
smoothSolver:  Solving for k, Initial residual = 0.08, Final residual = 0.0001, No Iterations 2
"""


def test_monitor_parses_residuals_split_across_reads(tmp_path):
    monitor = Monitor(tmp_path, cap=100)
    # feed in awkward pieces: mid-line, mid-number
    for i in range(0, len(LOG), 37):
        monitor.feed(LOG[i : i + 37])
    snap = monitor.snapshot()
    r = snap["residuals"]
    assert r["it"] == [1, 2]
    assert r["Ux"] == [1, 0.1] and r["p"] == [0.5, 0.05]  # first p solve of each iteration
    assert r["k"] == [0.8, 0.08] and r["omega"] == [0.3, 0.03]
    assert snap["iteration"] == 2 and snap["forces"] == {"it": [], "cl": [], "cd": []}


def test_monitor_drops_rows_a_continued_segment_repeats(tmp_path):
    monitor = Monitor(tmp_path, cap=100)
    monitor.feed(LOG)
    monitor.feed("\nTime = 2\n\nsmoothSolver:  Solving for Ux, Initial residual = 0.2, F\n")
    monitor.feed("Time = 3\n")
    snap = monitor.snapshot()
    assert snap["residuals"]["it"] == [1, 2]
    assert snap["residuals"]["Ux"] == [1, 0.2]


def test_decimate_keeps_ends_and_caps_points():
    idx = decimate(3000, 400)
    assert len(idx) <= 400 and idx[0] == 0 and idx[-1] == 2999
    assert list(decimate(5, 400)) == [0, 1, 2, 3, 4]


# --- the runner, against a fake OpenFOAM -------------------------------------------------------
FAKE_SIMPLEFOAM = r"""#!/usr/bin/env bash
# continue from the newest time directory up to controlDict's endTime, like simpleFoam does
end=$(sed -n 's/^endTime \([0-9]*\);/\1/p' system/controlDict)
start=$(ls -d [0-9]* | sort -n | tail -1)
mkdir -p postProcessing/forceCoeffs/$start
dat=postProcessing/forceCoeffs/$start/coefficient.dat
echo "# Time Cd Cl" > $dat
echo "/*---- OpenFOAM fake ----*/"
for ((t=start+1; t<=end; t++)); do
  r=$(awk -v t=$t 'BEGIN{printf "%.3g", 1/t}')
  echo "Time = $t"
  echo ""
  echo "smoothSolver:  Solving for Ux, Initial residual = $r, Final residual = 0, No Iterations 1"
  echo "GAMG:  Solving for p, Initial residual = $r, Final residual = 0, No Iterations 1"
  # Cl climbs through the first segment, so the runner needs a second one to see it settle
  # (CLIMB: how many iterations it climbs for)
  cl=$(awk -v t=$t -v n=${CLIMB:-200} 'BEGIN{print 0.5 + (t < n ? t : n) * 0.001}')
  echo "$t 0.012 $cl" >> $dat
  if (( t % 40 == 0 )); then sleep 0.15; fi
done
mkdir -p $end
"""


@pytest.fixture
def fake_openfoam(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tools = {
        "simpleFoam": FAKE_SIMPLEFOAM,
        "checkMesh": "#!/usr/bin/env bash\necho 'Mesh OK.'\n",
        "potentialFoam": "#!/usr/bin/env bash\nmkdir -p 0\n",
        "postProcess": "#!/usr/bin/env bash\ntrue\n",
    }
    for name, body in tools.items():
        path = bin_dir / name
        path.write_text(textwrap.dedent(body))
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    bashrc = tmp_path / "bashrc"
    bashrc.write_text(f'export PATH="{bin_dir}:$PATH"\n')
    return OpenFoamRunner(
        bashrc=str(bashrc),
        level=LEVELS["coarse"],
        iterations=400,
        first_segment=200,
        segment=100,
        average_window=50,
        work_dir=tmp_path / "runs",
        poll_seconds=0.05,
    )


def test_runner_reports_progress_while_simplefoam_runs(fake_openfoam):
    snapshots = []
    run = fake_openfoam.run(parse_naca("NACA 0012"), 2.0, 30.0, progress=snapshots.append)
    assert run.converged and run.cl == pytest.approx(0.7)
    stages = [s["stage"] for s in snapshots]
    assert stages[0] == "meshing" and "checkMesh" in stages and stages[-1] == "saving fields"
    during = [s for s in snapshots if s["stage"] == "simpleFoam"]
    # several reports while it ran, each further along, ending with the full history
    iterations = [s["iteration"] for s in during]
    assert len(set(iterations)) >= 3 and iterations == sorted(iterations)
    last = during[-1]
    # two segments (1-200, 201-300), every iteration once, in order
    assert last["iteration"] == 300 and last["residuals"]["it"] == list(range(1, 301))
    assert last["forces"]["cl"][-1] == 0.7 and last["cap"] == 400 and last["end"] == 300
    assert snapshots[-1]["max_cl_drift"] == fake_openfoam.max_cl_drift  # the stopping test


# --- a run that stops unsettled, and continuing it ---------------------------------------------
def test_an_unsettled_run_is_kept_and_resumes(fake_openfoam, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIMB", "450")  # still climbing at the 400 cap, flat from 450
    fake_openfoam.keep_dir = tmp_path / "kept"
    foil = parse_naca("NACA 0012")
    first = fake_openfoam.run(foil, 2.0, 30.0)
    assert not first.converged and first.meta["iterations"] == 400 and first.state
    kept = tmp_path / "kept" / first.state
    assert not list((tmp_path / "runs").iterdir())  # moved out, not copied
    assert {p.name for p in kept.iterdir() if p.name.isdigit()} == {"0", "400"}

    snapshots = []
    second = fake_openfoam.resume(
        first.state, foil, 30.0, iterations=700, progress=snapshots.append
    )
    assert second.converged and second.cl == pytest.approx(0.95) and second.state is None
    assert second.meta["iterations"] == 600  # 500 still drifts; stops before the new cap
    assert second.meta["wall_time_s"] > first.meta["wall_time_s"]
    # the curves carry on from the first run's, from the very first report
    assert snapshots[0]["iteration"] == 400 and snapshots[0]["cap"] == 700
    history = json.loads((kept / STATE_FILE).read_text())["monitor"]
    assert history["iterations"] == list(range(1, 601))


def test_an_unsettled_run_leaves_nothing_without_a_keep_dir(fake_openfoam, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIMB", "9999")
    run = fake_openfoam.run(parse_naca("NACA 0012"), 2.0, 30.0, iterations=300)
    assert not run.converged and run.meta["iterations"] == 300 and run.state is None
    assert not list((tmp_path / "runs").iterdir())


def test_resuming_a_missing_state_says_so(fake_openfoam, tmp_path):
    fake_openfoam.keep_dir = tmp_path / "kept"
    with pytest.raises(SolverError, match="from the start"):
        fake_openfoam.resume("case-gone", parse_naca("NACA 0012"), 30.0, iterations=700)


def test_continue_from_the_api_to_a_stored_result(
    client, auth, db, fake_openfoam, tmp_path, monkeypatch
):
    monkeypatch.setenv("CLIMB", "1100")
    keep = fake_openfoam.keep_dir = tmp_path / "kept"
    solver = OpenFoamSolver(runner=fake_openfoam)
    solver.fields_dir = None  # the fake writes no fields
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    url = f"/api/studies/{study['id']}/cases"
    body = {"airfoil": "NACA 2412", "aoa_deg": 4, "u_inf": 50}
    case_id = client.post(url, json=body, headers=auth).json()["data"]["id"]
    verify = f"/api/cases/{case_id}/verify"

    refused = client.post(verify, json={"continue_by": 500}, headers=auth).json()
    assert refused["code"] != 200  # nothing to continue yet
    client.post(verify, json={"max_iterations": 1000}, headers=auth)
    run_once(db, solver)
    prune_saved_states(db, keep, 5)
    job = client.get(url, headers=auth).json()["data"][0]["jobs"][-1]
    assert job["status"] == "failed" and job["can_continue"] and job["progress"]["cap"] == 1000

    queued = client.post(verify, json={"continue_by": 500}, headers=auth).json()["data"]
    assert queued["max_iterations"] == 1500 and queued["progress"]["iteration"] == 1000
    db.expire_all()
    prune_saved_states(db, keep, 0)  # over the limit, but about to be resumed: must stay
    run_once(db, solver)
    prune_saved_states(db, keep, 5)
    case = client.get(url, headers=auth).json()["data"][0]
    assert case["status"] == "verified" and case["results"][-1]["cl"] == pytest.approx(1.6)
    assert not any(j["can_continue"] for j in case["jobs"]) and not list(keep.iterdir())


@pytest.mark.parametrize(
    "body",
    [
        {"max_iterations": 50},
        {"max_iterations": 10**6},
        {"max_iterations": 3000, "continue_by": 500},
    ],
)
def test_bad_run_options_are_refused(client, auth, body):
    assert client.post("/api/cases/1/verify", json=body, headers=auth).status_code == 422


def test_prune_keeps_the_newest_states_and_drops_orphans(db, tmp_path):
    first = _queued_case(db)
    cases = [first]
    for _ in range(2):
        case = Case(study_id=first.study_id, airfoil="NACA 2412", aoa_deg=1, u_inf=50, trust={})
        case.jobs.append(Job(status="queued"))
        db.add(case)
        db.commit()
        cases.append(case)
    for i, case in enumerate(cases):
        case.jobs[0].status, case.jobs[0].saved_state = "failed", f"case-{i}"
    db.commit()
    for name in ("case-0", "case-1", "case-2", "case-orphan"):
        (tmp_path / name).mkdir()
    prune_saved_states(db, tmp_path, 2)
    assert {p.name for p in tmp_path.iterdir()} == {"case-1", "case-2"}
    assert [c.jobs[0].can_continue for c in cases] == [False, True, True]


# --- the worker and the API --------------------------------------------------------------------
def test_worker_keeps_progress_on_the_job(db, tmp_path):
    case = _queued_case(db)
    run_once(db, OpenFoamSolver(runner=FakeRunner(0.7, 0.01), fields_dir=tmp_path))
    db.refresh(case)
    job = case.jobs[0]
    assert job.status == "done" and job.progress["stage"] == "done"
    assert job.progress["residuals"] == {"it": [900]}


def test_failed_run_keeps_its_progress_and_says_failed(db, tmp_path):
    case = _queued_case(db)
    solver = OpenFoamSolver(runner=FakeRunner(0.7, 0.01, converged=False), fields_dir=tmp_path)
    run_once(db, solver)
    db.refresh(case)
    job = case.jobs[0]
    assert job.status == "failed" and job.progress["stage"] == "failed"
    assert job.progress["iteration"] == 900


def test_worker_restart_requeues_a_cut_off_run(db):
    case = _queued_case(db)
    job = case.jobs[0]
    job.status, job.attempts, job.progress = "running", 1, {"stage": "simpleFoam"}
    db.commit()
    assert [j.id for j in requeue_stale_jobs(db)] == [job.id]
    db.refresh(job)
    assert job.status == "queued" and job.progress is None
    job.status, job.attempts = "running", 3
    db.commit()
    requeue_stale_jobs(db)
    db.refresh(job)
    assert job.status == "failed" and case.status == "verify_failed"


def test_api_serves_progress_summary_and_full_convergence(client, auth, db):
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    case = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "NACA 2412", "aoa_deg": 4, "u_inf": 50},
        headers=auth,
    ).json()["data"]
    none = client.get(f"/api/cases/{case['id']}/convergence", headers=auth).json()
    assert none["code"] == 404
    client.post(f"/api/cases/{case['id']}/verify", headers=auth)
    job = db.query(Job).one()
    job.status = "running"
    job.progress = {
        "stage": "simpleFoam",
        "iteration": 120,
        "cap": 3000,
        "residuals": {"it": [1, 120], "Ux": [1, 0.01]},
        "forces": {"it": [120], "cl": [0.4], "cd": [0.01]},
    }
    db.commit()
    listed = client.get(f"/api/studies/{study['id']}/cases", headers=auth).json()["data"][0]
    summary = listed["jobs"][0]["progress"]
    assert summary == {"stage": "simpleFoam", "iteration": 120, "cap": 3000}
    full = client.get(f"/api/cases/{case['id']}/convergence", headers=auth).json()["data"]
    assert full["status"] == "running" and full["progress"]["residuals"]["Ux"] == [1, 0.01]


def test_not_configured_solver_still_takes_a_progress_argument(db):
    case = _queued_case(db)
    run_once(db, NotConfiguredSolver())
    db.refresh(case)
    assert case.jobs[0].status == "failed" and "SOLVER=openfoam" in case.jobs[0].error
