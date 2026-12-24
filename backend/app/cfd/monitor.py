"""Follow a simpleFoam run while it goes: residuals from its log, Cl/Cd from forceCoeffs.

The runner (openfoam.py) writes the solver's output to log.simpleFoam as it runs and calls
`Monitor.poll()` every few seconds. The monitor reads only what was added to the log since the
last poll, keeps one row per iteration, and hands `snapshot()` to whoever is listening (the
worker stores it on the job, the UI draws it as a convergence chart).

Why both signals: residuals say whether the equations are being solved (they should fall by
3-5 orders of magnitude and flatten), Cl/Cd say whether the answer has stopped moving, which is
what the runner's stopping rule actually tests. A run can have flat residuals and a wobbling
Cl (vortex shedding near stall) or falling residuals and a Cl that settled long ago.
"""

import re
import time
from pathlib import Path

import numpy as np

from app.cfd.foam_io import read_force_coeffs

_TIME = re.compile(r"^Time = ([-+0-9.eE]+)\s*$")
_RESIDUAL = re.compile(r"Solving for (\w+), Initial residual = ([-+0-9.eE]+)")
# the equations worth plotting; Uz is solved on 2D meshes only when empty patches are missing
EQUATIONS = ("Ux", "Uy", "p", "k", "omega")


def decimate(n: int, max_points: int) -> np.ndarray:
    """Indices of at most max_points rows, evenly spread, always keeping the last one."""
    if n <= max_points:
        return np.arange(n)
    idx = np.linspace(0, n - 1, max_points).round().astype(int)
    return np.unique(idx)


class Monitor:
    def __init__(self, case_dir: Path, *, cap: int, max_points: int = 400):
        self.case_dir = case_dir
        self.cap = cap
        self.max_points = max_points
        self.started = time.monotonic()
        self.earlier_s = 0.0  # time spent before this process picked the run up (a continued run)
        self.stage = "meshing"
        self.end = None  # current segment's endTime
        self.iterations: list[int] = []
        self.residuals: dict[str, list[float]] = {}
        self._log: Path | None = None
        self._offset = 0
        self._partial = ""
        self._iteration: int | None = None
        self._row: dict[str, float] = {}
        self._forces: dict[str, np.ndarray] | None = None
        self.extra: dict = {}  # anything else listeners should see (the runner's drift test)

    # --- following the solver --------------------------------------------------------------
    def follow(self, log: Path, end: int) -> None:
        """Start reading a new segment's log. Each segment rewrites log.simpleFoam, so the last
        segment's copy is removed first: read again, it would replay finished iterations, and
        the new file would then be read from the old file's length."""
        log.unlink(missing_ok=True)
        self.stage, self.end = "simpleFoam", end
        self._log, self._offset, self._partial = log, 0, ""

    def poll(self) -> None:
        if self._log is not None and self._log.exists():
            with self._log.open("r", errors="replace") as fh:
                if fh.seek(0, 2) < self._offset:  # rewritten under us: start over
                    self._offset, self._partial = 0, ""
                fh.seek(self._offset)
                chunk = fh.read()
                self._offset = fh.tell()
            self.feed(chunk)
        try:
            self._forces = read_force_coeffs(self.case_dir)
        except (FileNotFoundError, ValueError, IndexError):
            pass  # not written yet, or a line caught half-written: keep the last good read

    def feed(self, text: str) -> None:
        """Parse more solver output. Lines can arrive split across polls."""
        lines = (self._partial + text).split("\n")
        self._partial = lines.pop()  # the last piece has no newline yet
        for line in lines:
            m = _TIME.match(line.strip())
            if m:
                self._close_row()
                self._iteration = int(float(m.group(1)))
                continue
            m = _RESIDUAL.search(line)
            if m and self._iteration is not None:
                # p is solved once per non-orthogonal corrector: keep the first, as OpenFOAM's
                # own residual function object does
                self._row.setdefault(m.group(1), float(m.group(2)))

    def _close_row(self) -> None:
        if self._iteration is None or not self._row:
            return
        # a continued segment restarts from its last write; drop rows it will repeat
        while self.iterations and self.iterations[-1] >= self._iteration:
            self.iterations.pop()
            for series in self.residuals.values():
                series.pop()
        n = len(self.iterations)
        self.iterations.append(self._iteration)
        for name in set(self.residuals) | set(self._row):
            series = self.residuals.setdefault(name, [None] * n)
            series.append(self._row.get(name))
        self._row = {}

    # --- carrying a run over to a later one ---------------------------------------------------
    def dump(self) -> dict:
        """The residual history, to store with a run that may be continued. Cl and Cd need no
        copy: forceCoeffs keeps them in the case directory."""
        self._close_row_if_done()
        return {
            "iterations": self.iterations,
            "residuals": self.residuals,
            "elapsed_s": self.elapsed_s,
        }

    def restore(self, saved: dict) -> None:
        self.iterations = list(saved["iterations"])
        self.residuals = {k: list(v) for k, v in saved["residuals"].items()}
        self.earlier_s = saved["elapsed_s"]

    @property
    def elapsed_s(self) -> float:
        return self.earlier_s + time.monotonic() - self.started

    # --- what listeners get ------------------------------------------------------------------
    @property
    def iteration(self) -> int:
        last = self.iterations[-1] if self.iterations else 0
        if self._forces is not None and len(self._forces["Time"]):
            last = max(last, int(self._forces["Time"][-1]))
        return last

    def snapshot(self) -> dict:
        """A JSON-ready summary plus the history, thinned to max_points per series."""
        self._close_row_if_done()
        keep = decimate(len(self.iterations), self.max_points)
        residuals = {"it": [self.iterations[i] for i in keep]}
        for name in EQUATIONS:
            if name in self.residuals:
                residuals[name] = [_round(self.residuals[name][i]) for i in keep]
        forces = {"it": [], "cl": [], "cd": []}
        if self._forces is not None:
            f = self._forces
            idx = decimate(len(f["Time"]), self.max_points)
            forces = {
                "it": [int(t) for t in f["Time"][idx]],
                "cl": [round(float(v), 5) for v in f["Cl"][idx]],
                "cd": [round(float(v), 6) for v in f["Cd"][idx]],
            }
        return {
            "stage": self.stage,
            "iteration": self.iteration,
            "end": self.end,
            "cap": self.cap,
            "elapsed_s": round(self.elapsed_s, 1),
            "residuals": residuals,
            "forces": forces,
            **self.extra,
        }

    def _close_row_if_done(self) -> None:
        # the last iteration's row is complete once its residuals for every equation arrived
        if self._row and all(name in self._row for name in self.residuals or EQUATIONS):
            self._close_row()
            self._iteration = None


def _round(v: float | None) -> float | None:
    return None if v is None else float(f"{v:.4g}")
