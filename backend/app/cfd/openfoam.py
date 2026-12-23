"""The CFD solver behind the jobs table: OpenFOAM's simpleFoam on a generated C-grid.

One `run()` takes an airfoil, angle and speed through the whole chain:

    write case and mesh (case.py, mesh.py) -> checkMesh -> potentialFoam (initial field)
    -> [decomposePar] -> simpleFoam [-parallel] -> [reconstructPar]
    -> forces from forceCoeffs, fields for the viewer, convergence record

Every OpenFOAM command runs as `bash -c "source <bashrc>; <command>"` in the case directory,
optionally behind `prefix` (for example `chroot /some/root` in a test sandbox). In the worker
container (backend/Dockerfile.worker) the bashrc is the OpenCFD image's.

The answer is the mean of Cl and Cd over the last `average_window` iterations; their spread
over that window is the convergence measure stored with the result. A run that has not settled
(spread above `max_cl_spread`) still returns its numbers but is marked not converged, and the
caller decides what to do with it: the worker records the result and says so, it does not
present an unconverged run as a verification.
"""

import logging
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.cfd.case import write_case
from app.cfd.foam_io import final_residuals, patch_cells, read_field, read_force_coeffs
from app.cfd.mesh import LEVELS, MeshLevel
from app.surrogate import fields as field_store
from app.surrogate.forces import pressure_coefficient
from app.surrogate.morph import Outline
from app.surrogate.naca import NacaAirfoil

log = logging.getLogger("openfoam")


class SolverError(RuntimeError):
    """An OpenFOAM step failed; the message names the step and the end of its log."""


@dataclass
class SolverRun:
    cl: float
    cd: float
    converged: bool
    fields_path: str | None
    meta: dict = field(default_factory=dict)


@dataclass
class OpenFoamRunner:
    bashrc: str = "/usr/lib/openfoam/openfoam2606/etc/bashrc"
    prefix: str = ""  # e.g. "chroot /opt/ofroot" for a sandboxed install
    procs: int = 1
    level: MeshLevel = LEVELS["medium"]
    iterations: int = 3000
    average_window: int = 200
    max_cl_spread: float = 0.005  # max - min of Cl over the averaging window
    work_dir: Path | None = None  # where case directories go; a temp dir when None
    keep_case: bool = False  # keep the case directory after the run (debugging)

    # --- running OpenFOAM ---------------------------------------------------------------------
    def _run(self, case_dir: Path, command: str, logname: str, timeout: float) -> str:
        script = (
            f"source {shlex.quote(self.bashrc)} >/dev/null 2>&1; "
            f"cd {shlex.quote(str(case_dir))} && {command}"
        )
        argv = [*shlex.split(self.prefix), "bash", "-c", script]
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise SolverError(f"{logname} took longer than {timeout:.0f} s") from exc
        out = proc.stdout + proc.stderr
        (case_dir / f"log.{logname}").write_text(out)
        if proc.returncode != 0 or "FOAM FATAL" in out:
            tail = "\n".join(out.strip().splitlines()[-12:])
            raise SolverError(f"{logname} failed:\n{tail}")
        return out

    def _mpi(self, app: str) -> str:
        if self.procs <= 1:
            return app
        return f"mpirun --allow-run-as-root --oversubscribe -np {self.procs} {app} -parallel"

    # --- one case -----------------------------------------------------------------------------
    def run(
        self,
        foil: NacaAirfoil,
        aoa_deg: float,
        u_inf: float,
        *,
        fields_dir: Path | None = None,
        timeout: float = 4 * 3600,
    ) -> SolverRun:
        base = Path(self.work_dir) if self.work_dir else Path(tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        case_dir = Path(tempfile.mkdtemp(prefix="case-", dir=base))
        started = time.perf_counter()
        timings = {}
        try:
            info = write_case(
                case_dir,
                foil,
                aoa_deg,
                u_inf,
                self.level,
                iterations=self.iterations,
                procs=self.procs,
            )

            def step(name: str, command: str, limit: float = 600) -> str:
                t0 = time.perf_counter()
                out = self._run(case_dir, command, name, limit)
                timings[name] = round(time.perf_counter() - t0, 2)
                return out

            mesh_report = _check_mesh(step("checkMesh", "checkMesh"))
            step("potentialFoam", "potentialFoam -initialiseUBCs")
            if self.procs > 1:
                step("decomposePar", "decomposePar -force")
            out = step("simpleFoam", self._mpi("simpleFoam"), timeout)
            if self.procs > 1:
                step("reconstructPar", "reconstructPar -latestTime")
            step("postProcess", "postProcess -func writeCellCentres -latestTime")

            coeffs = read_force_coeffs(case_dir)
            iterations = int(coeffs["Time"][-1])
            window = slice(-min(self.average_window, len(coeffs["Cl"])), None)
            cl_tail, cd_tail = coeffs["Cl"][window], coeffs["Cd"][window]
            cl, cd = float(cl_tail.mean()), float(cd_tail.mean())
            cl_spread = float(cl_tail.max() - cl_tail.min())
            cd_spread = float(cd_tail.max() - cd_tail.min())
            if not (np.isfinite(cl) and np.isfinite(cd)):
                raise SolverError("simpleFoam diverged (non-finite forces)")
            stopped_early = iterations < self.iterations  # residualControl reached
            converged = stopped_early or cl_spread <= self.max_cl_spread

            fields_path, surface = None, {}
            latest = _latest_time(case_dir)
            if fields_dir is not None:
                fields_path, surface = _save_fields(
                    case_dir / latest, foil, u_inf, fields_dir, self.level.name
                )

            meta = {
                "solver": "simpleFoam (k-omega SST)",
                "openfoam": _version(out),
                "mesh": {**info, **mesh_report},
                "iterations": iterations,
                "converged": converged,
                "cl_spread": cl_spread,
                "cd_spread": cd_spread,
                "residuals": final_residuals(out),
                "cd_pressure": _tail_mean(coeffs, "Cd(p)", window),
                "procs": self.procs,
                "timings_s": timings,
                "wall_time_s": round(time.perf_counter() - started, 1),
                "cpu_minutes": round((time.perf_counter() - started) * self.procs / 60, 1),
                **surface,
            }
            return SolverRun(cl, cd, converged, fields_path, meta)
        finally:
            if not self.keep_case:
                shutil.rmtree(case_dir, ignore_errors=True)


def _tail_mean(coeffs: dict, name: str, window: slice) -> float | None:
    return float(coeffs[name][window].mean()) if name in coeffs else None


def _latest_time(case_dir: Path) -> str:
    times = []
    for p in case_dir.iterdir():
        try:
            times.append((float(p.name), p.name))
        except ValueError:
            continue
    return max(times)[1]


def _version(log_text: str) -> str | None:
    for line in log_text.splitlines()[:40]:
        if "Version:" in line or "Build:" in line:
            return line.split(":", 1)[1].strip()
    return None


def _check_mesh(out: str) -> dict:
    """The few checkMesh numbers worth keeping with a result."""
    report = {}
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("cells:"):
            report["checked_cells"] = int(s.split()[1])
        elif "Max aspect ratio" in s:
            number = re.search(r"Max aspect ratio\s*[:=]\s*([-+0-9.eE]+)", s)
            if number:
                report["max_aspect_ratio"] = float(number.group(1).rstrip(","))
        elif s.startswith("Mesh non-orthogonality Max:"):
            report["max_non_orthogonality"] = float(s.split()[3])
        elif s.startswith("Max skewness"):
            report["max_skewness"] = float(s.split("=")[1].split()[0])
    report["mesh_ok"] = "Mesh OK" in out
    return report


def _save_fields(
    time_dir: Path, foil: NacaAirfoil, u_inf: float, fields_dir: Path, level: str
) -> tuple[str, dict]:
    """Interpolate cell values onto the viewer's grid and store them like the surrogate's."""
    centres, patches_c = read_field(time_dir / "C")
    u, _ = read_field(time_dir / "U")
    p, _ = read_field(time_dir / "p")
    nut, _ = read_field(time_dir / "nut")
    pos = np.asarray(centres)[:, :2]
    values = np.column_stack([u[:, 0], u[:, 1], p, nut])
    outline = Outline(foil, 4001)
    geometry = field_store.prepare_geometry(pos, outline)
    grid = field_store.render(geometry, values)

    # Surface: the wall patch's face centres and pressure, ordered by the outline parameter.
    wall_xy = np.asarray(patches_c["airfoil"])[:, :2]
    # p is zeroGradient on the wall, written without values: the face value is the owner cell's
    wall_p = np.asarray(p)[patch_cells(time_dir.parent / "constant" / "polyMesh", "airfoil")]
    u_param, *_ = outline.foot(wall_xy)
    order = np.argsort(u_param, kind="stable")
    cp = pressure_coefficient(wall_p[order], u_inf)
    name = field_store.save(
        fields_dir,
        grid,
        surface_xy=wall_xy[order],
        surface_cp=cp,
        surface_u=u_param[order],
        meta={"model": f"openfoam-{level}"},
    )
    return name, {"surface_points": int(len(order))}
