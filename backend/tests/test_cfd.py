"""The OpenFOAM side: the C-grid, the polyMesh files, the case files, the readers, the worker.

Everything except the last test runs without OpenFOAM. The last one runs a real coarse case when
an OpenFOAM install is found (the `openfoam` CI job runs it in OpenCFD's container image).
"""

import os
import re
from pathlib import Path

import numpy as np
import pytest

from app.cfd.case import inflow, write_case
from app.cfd.foam_io import final_residuals, patch_cells, read_field, read_force_coeffs
from app.cfd.mesh import LEVELS, build_grid, geometric, two_sided, write_polymesh
from app.cfd.openfoam import OpenFoamRunner, SolverRun, _check_mesh
from app.models.case import Case, Job, Result
from app.surrogate.naca import parse_naca
from app.worker import OpenFoamSolver, run_once, score_surrogate

# A thin symmetric, a cambered and a reflex airfoil: the shapes most likely to fold a grid.
FOILS = ["NACA 0006", "NACA 7215", "NACA 23112"]


def cell_corners(xy):
    return xy[:-1, :-1], xy[1:, :-1], xy[1:, 1:], xy[:-1, 1:]


def cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


@pytest.mark.parametrize("code", FOILS)
def test_grid_cells_are_convex_and_consistently_oriented(code):
    grid = build_grid(parse_naca(code), LEVELS["coarse"])
    q = cell_corners(grid.xy)
    turns = [cross(q[(k + 1) % 4] - q[k], q[(k + 2) % 4] - q[(k + 1) % 4]) for k in range(4)]
    signs = np.sign(np.stack(turns))
    assert np.all(signs == signs[0, 0, 0])  # every corner of every cell turns the same way


def test_grid_wall_spacing_wake_cut_and_far_field():
    level = LEVELS["coarse"]
    grid = build_grid(parse_naca("NACA 2412"), level)
    xy, nw = grid.xy, grid.n_wake
    ni = len(xy)
    # first cell off the wall is wall_spacing thick, and leaves the wall at a right angle
    wall = slice(nw, ni - nw)
    first = np.linalg.norm(xy[wall, 1] - xy[wall, 0], axis=1)
    assert np.allclose(first, level.wall_spacing, rtol=1e-6)
    # the two wake halves meet node for node on the cut
    assert np.array_equal(xy[:nw, 0], xy[ni - 1 : ni - 1 - nw : -1, 0])
    # the far field is 200 chords out
    r = np.linalg.norm(xy[:, -1] - xy[nw, 0], axis=1)
    assert r.min() == pytest.approx(level.radius, rel=1e-6)


def test_wall_normal_spacing_is_the_same_on_every_line_near_the_wall():
    """Where cells are long and thin, neighbouring lines must have the same heights, or the
    cells become trapezoids that OpenFOAM sees as ~90 deg non-orthogonal (it diverged)."""
    grid = build_grid(parse_naca("NACA 2412"), LEVELS["coarse"])
    d = np.linalg.norm(grid.xy[:, 1:20] - grid.xy[:, :1], axis=2)
    wake = slice(0, grid.n_wake)
    assert np.allclose(d[wake], d[0], rtol=1e-6)


def test_distributions_hit_their_ends():
    nodes = geometric(200.0, 2e-6, 76)
    assert nodes[0] == 0 and nodes[-1] == pytest.approx(200.0)
    assert nodes[1] == pytest.approx(2e-6, rel=1e-6)
    s = two_sided(1.0, 0.001, 0.002, 0.01, 1.1)
    steps = np.diff(s)
    assert s[-1] == pytest.approx(1.0) and steps.min() > 0
    assert steps[0] == pytest.approx(0.001, rel=0.1) and steps[-1] == pytest.approx(0.002, rel=0.1)


def _read_list(path: Path) -> list[str]:
    text = path.read_text()
    body = text[text.index("}") + 1 :]
    start = body.index("(")
    n = int(body[:start].split()[-1])
    items = body[start + 1 : body.rindex(")")].split("\n")
    items = [s for s in items if s.strip()]
    assert len(items) == n
    return items


def test_polymesh_is_closed_and_upper_triangular(tmp_path):
    grid = build_grid(parse_naca("NACA 4412"), LEVELS["coarse"])
    write_polymesh(grid, tmp_path)
    mesh = tmp_path / "constant" / "polyMesh"
    points = np.array(
        [list(map(float, s.strip("()").split())) for s in _read_list(mesh / "points")]
    )
    faces = [list(map(int, re.findall(r"\d+", s)[1:])) for s in _read_list(mesh / "faces")]
    owner = np.array(_read_list(mesh / "owner"), dtype=int)
    neighbour = np.array(_read_list(mesh / "neighbour"), dtype=int)
    n_cells = owner.max() + 1
    assert n_cells == grid.info["cells"]
    # upper-triangular: internal faces sorted by owner then neighbour, owner < neighbour
    assert np.all(owner[: len(neighbour)] < neighbour)
    pairs = list(zip(owner[: len(neighbour)], neighbour, strict=True))
    assert pairs == sorted(pairs)
    # every cell is closed: its outward face area vectors sum to zero
    total = np.zeros((n_cells, 3))
    largest = 0.0
    for k, f in enumerate(faces):
        p = points[f]
        area = 0.5 * np.cross(p[2] - p[0], p[3] - p[1])
        largest = max(largest, float(np.linalg.norm(area)))
        total[owner[k]] += area
        if k < len(neighbour):
            total[neighbour[k]] -= area
    assert np.abs(total).max() < 1e-9 * largest
    # boundary: the airfoil patch is the airfoil's surface
    boundary = (mesh / "boundary").read_text()
    n_wall = int(re.search(r"airfoil\s*\{[^}]*nFaces (\d+)", boundary).group(1))
    assert n_wall == grid.info["surface_cells"]
    # the wall cells are the first layer: j = 0 of the C-grid, one per surface face
    wall_cells = patch_cells(mesh, "airfoil")
    assert len(wall_cells) == n_wall == len(set(wall_cells.tolist()))
    assert set(patch_cells(mesh, "freestream")).isdisjoint(wall_cells)


def test_case_files_follow_airfrans_inflow(tmp_path):
    info = write_case(
        tmp_path, parse_naca("NACA 2412"), 4.0, 50.0, LEVELS["coarse"], iterations=100, procs=2
    )
    flow = inflow(50.0, 4.0)
    assert flow["k"] == pytest.approx(1e-3 * 50**2 / info["reynolds"])
    assert flow["omega"] == pytest.approx(5 * 50.0)
    u = (tmp_path / "0" / "U").read_text()
    assert "freestreamVelocity" in u and "noSlip" in u
    control = (tmp_path / "system" / "controlDict").read_text()
    assert "kOmegaSST" in (tmp_path / "constant" / "turbulenceProperties").read_text()
    assert "endTime 100;" in control and "magUInf 50;" in control
    assert "numberOfSubdomains 2;" in (tmp_path / "system" / "decomposeParDict").read_text()


def test_readers(tmp_path):
    field = tmp_path / "p"
    field.write_text(
        "FoamFile { class volScalarField; object p; }\n"
        "dimensions [0 2 -2 0 0 0 0];\n"
        "internalField nonuniform List<scalar> 3\n(\n1\n2.5\n-3e-2\n)\n;\n"
        "boundaryField\n{\n"
        "    airfoil\n    {\n        type zeroGradient;\n"
        "        value nonuniform List<scalar> 2\n(\n4\n5\n)\n;\n    }\n"
        "    freestream\n    {\n        type freestreamPressure;\n        value uniform 0;\n    }\n"
        "    frontAndBack\n    {\n        type empty;\n    }\n}\n"
    )
    internal, patches = read_field(field)
    assert internal.tolist() == [1, 2.5, -0.03]
    assert patches["airfoil"].tolist() == [4, 5] and patches["freestream"] == 0.0
    assert "frontAndBack" not in patches

    vec = tmp_path / "U"
    vec.write_text(
        "FoamFile {}\ninternalField nonuniform List<vector> 2\n(\n(1 2 0)\n(3 -4 0)\n)\n;\n"
        "boundaryField\n{\n}\n"
    )
    assert read_field(vec)[0].tolist() == [[1, 2, 0], [3, -4, 0]]

    out = tmp_path / "postProcessing" / "forceCoeffs" / "0"
    out.mkdir(parents=True)
    (out / "coefficient.dat").write_text(
        "# Force coefficients\n# Time Cd Cd(f) Cd(r) Cl Cl(f) Cl(r)\n"
        "1 0.02 0 0 0.5 0 0\n2 0.012 0 0 0.71 0 0\n"
    )
    coeffs = read_force_coeffs(tmp_path)
    assert coeffs["Cl"].tolist() == [0.5, 0.71] and coeffs["Time"][-1] == 2
    # a run continued from iteration 2 writes a second table; they are joined in time order
    more = tmp_path / "postProcessing" / "forceCoeffs" / "2"
    more.mkdir()
    (more / "coefficient.dat").write_text(
        "# Time Cd Cd(f) Cd(r) Cl Cl(f) Cl(r)\n3 0.011 0 0 0.72 0 0\n"
    )
    assert read_force_coeffs(tmp_path)["Time"].tolist() == [1, 2, 3]

    log = "Time = 1\nSolving for Ux, Initial residual = 0.5, Final\nTime = 2\n" + (
        "smoothSolver:  Solving for Ux, Initial residual = 1e-05, Final residual = 1e-7\n"
        "GAMG:  Solving for p, Initial residual = 0.002, Final residual = 1e-5\n"
    )
    assert final_residuals(log) == {"Ux": 1e-05, "p": 0.002}


def test_settled_compares_window_means_and_tolerates_a_wobble():
    runner = OpenFoamRunner(average_window=100)
    t = np.arange(1, 601)
    wobble = 0.2 + 0.03 * np.sin(2 * np.pi * t / 50)  # steady mean, periodic wobble
    settled, stats = runner._settled({"Cl": wobble, "Cd": np.full(600, 0.01)})
    assert settled and stats["cl_oscillation"] > 0.05
    creeping = 0.2 + 1e-4 * t  # still climbing: windows differ by 0.01
    assert not runner._settled({"Cl": creeping, "Cd": np.full(600, 0.01)})[0]
    assert not runner._settled({"Cl": wobble[:150], "Cd": np.full(150, 0.01)})[0]


def test_check_mesh_report():
    out = (
        "    cells:            13224\n"
        " ***High aspect ratio cells found, Max aspect ratio: 20134474, number of cells 2065\n"
        "    Mesh non-orthogonality Max: 38.879359 average: 8.73798\n"
        "    Max skewness = 1.9510873 OK.\n"
        "Failed 1 mesh checks.\n"
    )
    assert _check_mesh(out) == {
        "checked_cells": 13224,
        "max_aspect_ratio": 20134474.0,
        "max_non_orthogonality": 38.879359,
        "max_skewness": 1.9510873,
        "mesh_ok": False,
    }


# --- the worker -------------------------------------------------------------------------------
class FakeRunner:
    def __init__(self, cl, cd, converged=True):
        self.out = SolverRun(cl, cd, converged, None, {"iterations": 900, "cl_drift": 0.001})
        self.calls = []

    def run(self, foil, aoa_deg, u_inf, *, iterations=None, fields_dir=None, progress=None):
        self.calls.append((foil.code, aoa_deg, u_inf))
        if progress:
            progress({"stage": "simpleFoam", "iteration": 900, "residuals": {"it": [900]}})
        return self.out


def _queued_case(db, verdict="doubtful", cl=0.9):
    from app.models.study import Study
    from app.models.user import User

    user = User(username="worker-test", password="x", name="w")
    db.add(user)
    db.flush()
    study = Study(name="s", owner_id=user.id)
    db.add(study)
    db.flush()
    case = Case(
        study_id=study.id,
        airfoil="NACA 2412",
        aoa_deg=4,
        u_inf=50,
        status="verifying",
        trust={"verdict": verdict, "drag": {"validated": False, "detail": "not yet"}},
    )
    case.results.append(Result(source="gnn", cl=cl, cd=0.004, meta={}))
    case.jobs.append(Job(status="queued"))
    db.add(case)
    db.commit()
    return case


def test_worker_stores_solver_result_and_scores_the_surrogate(db, tmp_path):
    case = _queued_case(db, verdict="doubtful", cl=0.9)
    runner = FakeRunner(0.70, 0.0095)
    assert run_once(db, OpenFoamSolver(runner=runner, fields_dir=tmp_path)) is True
    db.refresh(case)
    assert runner.calls == [("NACA 2412", 4.0, 50.0)]
    assert case.status == "verified" and case.jobs[0].status == "done"
    solved = case.results[-1]
    assert (solved.source, solved.cl, solved.cd) == ("openfoam", 0.70, 0.0095)
    score = case.trust["solver"]
    assert score["cl_error"] == pytest.approx(0.2) and score["bad"] is True
    assert score["gate_right"] is True  # doubtful, and it was bad
    assert case.trust["drag"]["validated"] is True


def test_worker_refuses_an_unconverged_run(db, tmp_path):
    case = _queued_case(db)
    solver = OpenFoamSolver(runner=FakeRunner(0.7, 0.01, converged=False), fields_dir=tmp_path)
    run_once(db, solver)
    db.refresh(case)
    assert case.status == "verify_failed" and "did not settle" in case.jobs[0].error
    assert [r.source for r in case.results] == ["gnn"]  # no unconverged numbers stored


def test_score_counts_a_trusted_good_answer_as_right(db):
    case = _queued_case(db, verdict="trusted", cl=0.72)
    score = score_surrogate(case, Result(source="openfoam", cl=0.70, cd=0.01))
    assert score["bad"] is False and score["gate_right"] is True


# --- a real run -------------------------------------------------------------------------------
BASHRC = os.environ.get("OPENFOAM_BASHRC", "/usr/lib/openfoam/openfoam2606/etc/bashrc")


@pytest.mark.skipif(
    not Path(BASHRC).exists() and not os.environ.get("OPENFOAM_PREFIX"),
    reason="OpenFOAM not installed (the openfoam CI job runs this)",
)
def test_openfoam_coarse_case_runs_and_gives_plausible_forces(tmp_path):
    runner = OpenFoamRunner(
        bashrc=BASHRC,
        prefix=os.environ.get("OPENFOAM_PREFIX", ""),
        procs=1,
        level=LEVELS["coarse"],
        iterations=600,
        first_segment=300,
        segment=300,
        average_window=100,
        work_dir=Path(os.environ.get("OPENFOAM_TEST_DIR", tmp_path)),
    )
    run = runner.run(parse_naca("NACA 2412"), 4.0, 50.0, fields_dir=tmp_path / "fields")
    # thin-airfoil theory gives 0.69; a coarse viscous run sits a little under it
    assert 0.5 < run.cl < 0.8
    assert 0.005 < run.cd < 0.03
    assert run.meta["mesh"]["max_non_orthogonality"] < 60
    assert run.fields_path and (tmp_path / "fields" / run.fields_path).exists()
    # 300 iterations is too few to settle on any mesh, so the run was continued once
    assert run.meta["iterations"] > 300
