"""The CFD solver behind the jobs table: OpenFOAM's simpleFoam on a generated C-grid.

One `run()` takes an airfoil, angle and speed through the whole chain:

    write case and mesh (case.py, mesh.py) -> checkMesh -> potentialFoam (initial field)
    -> [decomposePar] -> simpleFoam [-parallel] -> [reconstructPar]
    -> forces from forceCoeffs, fields for the viewer, convergence record

Every OpenFOAM command runs as `bash -c "source <bashrc>; <command>"` in the case directory,
optionally behind `prefix` (for example `chroot /some/root` in a test sandbox). In the worker
container (backend/Dockerfile.worker) the bashrc is the OpenCFD image's.

simpleFoam runs in segments (`first_segment`, then `segment` more at a time, up to
`iterations`), continuing from the last write. After each segment the means of Cl and Cd over
the last `average_window` iterations are compared with the window before; the run stops when
they agree within `max_cl_drift` / `max_cd_drift`. The answer is the last window's mean. A run
that reaches the cap without settling still returns its numbers but is marked not converged,
and the caller decides what to do with it: the worker refuses to store it as a verification.
"""

import logging
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import logfire
import numpy as np

from app.cfd.case import write_case
from app.cfd.foam_io import final_residuals, patch_cells, read_field, read_force_coeffs
from app.cfd.mesh import LEVELS, MeshLevel
from app.cfd.monitor import Monitor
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
    iterations: int = 3000  # cap
    first_segment: int = 1000  # iterations before the first convergence test
    segment: int = 500  # iterations added while the forces still drift
    average_window: int = 300  # answer = mean over the last window (2+ periods of a wobble)
    max_cl_drift: float = 0.005  # |mean Cl of last window - mean of the one before|
    max_cd_drift: float = 0.02  # same for Cd, relative
    work_dir: Path | None = None  # where case directories go; a temp dir when None
    keep_case: bool = False  # keep the case directory after the run (debugging)
    poll_seconds: float = 3.0  # how often a running solver's progress is read and reported

    def _settled(self, coeffs: dict) -> tuple[bool, dict]:
        """Compare the mean of the last window with the window before it. Also reports the
        oscillation (max - min of Cl in the last window), which a settled mean may still have."""
        w = self.average_window
        cl, cd = coeffs["Cl"], coeffs["Cd"]
        if len(cl) < 2 * w:
            return False, {
                "cl_drift": float("inf"),
                "cd_drift": float("inf"),
                "cl_oscillation": None,
            }
        cl_drift = abs(cl[-w:].mean() - cl[-2 * w : -w].mean())
        cd_mean = cd[-w:].mean()
        cd_drift = abs(cd_mean - cd[-2 * w : -w].mean()) / max(abs(cd_mean), 1e-9)
        stats = {
            "cl_drift": float(cl_drift),
            "cd_drift": float(cd_drift),
            "cl_oscillation": float(cl[-w:].max() - cl[-w:].min()),
        }
        return bool(cl_drift <= self.max_cl_drift and cd_drift <= self.max_cd_drift), stats

    # --- running OpenFOAM ---------------------------------------------------------------------
    def _run(
        self,
        case_dir: Path,
        command: str,
        logname: str,
        timeout: float,
        watch: Callable[[], None] | None = None,
    ) -> str:
        """Run one OpenFOAM command, its output going to log.<name> as it is written, so a
        Monitor can follow it. `watch` is called every `poll_seconds` while it runs."""
        script = (
            f"source {shlex.quote(self.bashrc)} >/dev/null 2>&1; "
            f"cd {shlex.quote(str(case_dir))} && {command}"
        )
        argv = [*shlex.split(self.prefix), "bash", "-c", script]
        log_path = case_dir / f"log.{logname}"
        deadline = time.monotonic() + timeout
        with log_path.open("w") as log_file:
            proc = subprocess.Popen(argv, stdout=log_file, stderr=subprocess.STDOUT, text=True)
            while True:
                try:
                    proc.wait(timeout=min(self.poll_seconds, max(deadline - time.monotonic(), 0)))
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        proc.kill()
                        proc.wait()
                        raise SolverError(f"{logname} took longer than {timeout:.0f} s") from None
                    if watch is not None:
                        watch()
        out = log_path.read_text(errors="replace")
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
        progress: Callable[[dict], None] | None = None,
    ) -> SolverRun:
        """`progress`, if given, is called with a Monitor snapshot at each stage and every
        `poll_seconds` while simpleFoam runs (residual and Cl/Cd histories, iteration, stage)."""
        base = Path(self.work_dir) if self.work_dir else Path(tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        case_dir = Path(tempfile.mkdtemp(prefix="case-", dir=base))
        started = time.perf_counter()
        timings = {}
        monitor = Monitor(case_dir, cap=self.iterations)

        def report(stage: str | None = None) -> None:
            if stage:
                monitor.stage = stage
            monitor.poll()
            if progress is not None:
                progress(monitor.snapshot())

        try:
            report("meshing")
            info = write_case(
                case_dir,
                foil,
                aoa_deg,
                u_inf,
                self.level,
                iterations=min(self.first_segment, self.iterations),
                procs=self.procs,
            )

            def step(name: str, command: str, limit: float = 600) -> str:
                t0 = time.perf_counter()
                if name != "simpleFoam":
                    report(name)
                with logfire.span("openfoam {step}", step=name, command=command):
                    watch = report if name == "simpleFoam" else None
                    out = self._run(case_dir, command, name, limit, watch=watch)
                timings[name] = round(time.perf_counter() - t0, 2)
                return out

            mesh_report = _check_mesh(step("checkMesh", "checkMesh"))
            step("potentialFoam", "potentialFoam -initialiseUBCs")
            if self.procs > 1:
                step("decomposePar", "decomposePar -force")
            # Run in segments: stop once the windowed means of Cl and Cd stop drifting, or at
            # the cap. Some cases never go fully steady (Cl wobbles with a period of ~150
            # iterations around a mean that matches AirfRANS); their mean still settles.
            end, out = min(self.first_segment, self.iterations), ""
            while True:
                _set_end_time(case_dir, end)
                monitor.follow(case_dir / "log.simpleFoam", end)
                report()
                out = step("simpleFoam", self._mpi("simpleFoam"), timeout)
                report()  # the segment's last iterations
                coeffs = read_force_coeffs(case_dir)
                iterations = int(coeffs["Time"][-1])
                settled, stats = self._settled(coeffs)
                # what the stopping rule saw, for the progress view
                monitor.extra = {
                    "cl_drift": _finite(stats["cl_drift"]),
                    "cd_drift": _finite(stats["cd_drift"]),
                    "max_cl_drift": self.max_cl_drift,
                    "max_cd_drift": self.max_cd_drift,
                    "average_window": self.average_window,
                }
                # stopping short of endTime means residualControl was met: the flow is steady
                if settled or iterations < end or end >= self.iterations:
                    break
                end = min(end + self.segment, self.iterations)
            if self.procs > 1:
                step("reconstructPar", "reconstructPar -latestTime")
            step("postProcess", "postProcess -func writeCellCentres -latestTime")

            window = slice(-min(self.average_window, len(coeffs["Cl"])), None)
            cl, cd = float(coeffs["Cl"][window].mean()), float(coeffs["Cd"][window].mean())
            # an airfoil can't make |Cl| > 4 or negative drag: the solution has blown up
            if not (np.isfinite(cl) and np.isfinite(cd)) or abs(cl) > 4 or cd <= 0:
                raise SolverError(f"simpleFoam diverged (Cl {cl:.3g}, Cd {cd:.3g})")
            converged = settled or (iterations < end and stats["cl_drift"] <= self.max_cl_drift)

            report("saving fields")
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
                **stats,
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


def _set_end_time(case_dir: Path, end: int) -> None:
    path = case_dir / "system" / "controlDict"
    """Set endTime, and write fields only then (a continued run starts from that write)."""
    text = re.sub(r"\nendTime\s+\d+;", f"\nendTime {end};", path.read_text(), count=1)
    text = re.sub(r"\nwriteInterval\s+\d+;", f"\nwriteInterval {end};", text, count=1)
    path.write_text(text)


def _finite(v: float) -> float | None:
    return float(v) if np.isfinite(v) else None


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
