"""The GNN and its trust gate at the edges of the input envelope, checked with OpenFOAM.

    cd backend
    OUT=../docs/validation/2026-12-30-edge-cases.json
    uv run python scripts/validate_edge_cases.py run $OUT            # all cases, resumable
    uv run python scripts/validate_edge_cases.py run $OUT --only 1 4  # a few cases by number
    uv run python scripts/validate_edge_cases.py summary $OUT        # markdown

The gate's thresholds (decision 0022) are the 97.5th percentile of each signal on the 200
AirfRANS test airfoils, and the errors it was judged by come from the same 200. Those cases are
spread over the envelope like the training set, so they say little about its corners: the
thinnest and thickest sections, the highest and lowest angles, the slowest and fastest inflow.
This script runs a fixed set of such corner cases through the app's GNN path and gate, then
solves each with the app's own OpenFOAM runner (the worker's code), which matched AirfRANS to
Cl 0.004 and Cd 3% on the settled test cases (docs/validation/2026-12-23-openfoam-vs-airfrans.md).

The question is whether a "trusted" verdict still means what it does on the test set (Cl within
about 0.03, Cd within about 12%) and whether the "doubtful" ones are wrong or only unusual.

Each row is written as soon as its case finishes, so a stopped run resumes. Cases near stall may
not settle within the iteration cap: such a row keeps the last averaged forces with
converged = false, and the summary leaves it out of the error figures. Needs OpenFOAM: run it in
the worker image, or set OPENFOAM_BASHRC / OPENFOAM_PREFIX as for the worker.
"""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/ without -m

from app.cfd.mesh import LEVELS
from app.cfd.openfoam import OpenFoamRunner
from app.config import settings
from app.surrogate.naca import parse_naca
from app.surrogate.predictor import CaseInput, GnnPredictor
from app.surrogate.trust import evaluate

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "airfrans-gnn"

# (airfoil, angle in degrees, inflow speed in m/s, which corner it probes). The envelope is
# -5 to 15 degrees, 31.2 to 93.6 m/s (Re 2e6 to 6e6), 5 to 20% thick, camber up to 7%.
CASES = [
    ("NACA 0005", 8, 93.6, "thinnest section, top speed"),
    ("NACA 0008", 12, 75, "thin section, high angle"),
    ("NACA 2406", 12, 60, "thin cambered section, high angle"),
    ("NACA 0006", 14, 50, "thin section near stall"),
    ("NACA 0020", 15, 50, "thickest section, top angle"),
    ("NACA 2420", 12, 50, "thick cambered section, high angle"),
    ("NACA 4415", 14, 70, "cambered section near stall"),
    ("NACA 7412", 14, 50, "most camber, high angle"),
    ("NACA 2412", 15, 93.6, "top angle, top speed"),
    ("NACA 0012", -5, 31.2, "lowest angle, lowest speed"),
    ("NACA 4406", -5, 50, "thin cambered section, lowest angle"),
    ("NACA 43020", 15, 60, "thick 5-digit section, top angle"),
]

# What "trusted" delivers on the 200 test airfoils (decision 0022): worst Cl error of a trusted
# case, and the 95th percentile of its relative Cd error.
TEST_SET_CL_WORST = 0.034
TEST_SET_CD_P95 = 0.12


def run(out: Path, only: list[int] | None, iterations: int, procs: int, level: str) -> None:
    rows = json.loads(out.read_text()) if out.exists() else []
    done = {r["n"] for r in rows}
    scratch = Path(tempfile.mkdtemp())
    gnn = GnnPredictor(artifact_dir=ROOT, fields_dir=scratch)
    runner = OpenFoamRunner(
        bashrc=settings.OPENFOAM_BASHRC,
        prefix=settings.OPENFOAM_PREFIX,
        procs=procs,
        level=LEVELS[level],
        iterations=iterations,
        work_dir=settings.OPENFOAM_WORK_DIR,
    )
    for n, (code, aoa, u, corner) in enumerate(CASES, start=1):
        if n in done or (only and n not in only):
            continue
        foil = parse_naca(code)
        pred = gnn.predict(CaseInput(foil.code, aoa_deg=aoa, u_inf=u), foil=foil)
        trust = evaluate(foil, aoa, u, pred.signals)
        row = {
            "n": n,
            "airfoil": foil.code,
            "aoa": aoa,
            "u": u,
            "corner": corner,
            "level": level,
            "gnn": {"cl": pred.cl, "cd": pred.cd},
            "gate": {
                "verdict": trust["verdict"],
                "drag_validated": trust["drag"]["validated"],
                "failed": [r["check"] for r in trust["reasons"] if not r["passed"]],
                "checks": {
                    r["check"]: {"value": r["value"], "threshold": r["threshold"]}
                    for r in trust["reasons"]
                    if r["value"] is not None
                },
            },
        }
        start = time.perf_counter()
        try:
            res = runner.run(foil, aoa, u, fields_dir=scratch)
            row["openfoam"] = {
                "cl": res.cl,
                "cd": res.cd,
                "converged": res.converged,
                "iterations": res.meta.get("iterations"),
                "wall_time_s": time.perf_counter() - start,
                "cl_oscillation": res.meta.get("cl_oscillation"),
            }
        except Exception as exc:  # noqa: BLE001 - a failed case is a result too
            row["openfoam"] = {"error": str(exc)[:500], "wall_time_s": time.perf_counter() - start}
        rows.append(row)
        rows.sort(key=lambda r: r["n"])
        out.write_text(json.dumps(rows, indent=1, default=float))
        of = row["openfoam"]
        print(
            f"{n:2d} {foil.code} {aoa:g} deg {u:g} m/s ({trust['verdict']}): GNN Cl {pred.cl:.3f} "
            f"Cd {pred.cd:.4f} | OpenFOAM "
            + (
                f"Cl {of['cl']:.3f} Cd {of['cd']:.4f} "
                f"({'settled' if of['converged'] else 'not settled'}, {of['iterations']} its, "
                f"{of['wall_time_s']:.0f} s)"
                if "cl" in of
                else f"failed: {of['error'][:80]}"
            ),
            flush=True,
        )


def summary(path: Path) -> None:
    rows = json.loads(path.read_text())
    print(
        "| # | airfoil | aoa | U | corner | gate | GNN Cl | OF Cl | Cl err | GNN Cd | OF Cd "
        "| Cd err % | OpenFOAM |"
    )
    print("|---" * 13 + "|")
    for r in rows:
        g, of, gate = r["gnn"], r["openfoam"], r["gate"]
        verdict = gate["verdict"] + (f" ({', '.join(gate['failed'])})" if gate["failed"] else "")
        if "cl" not in of:
            reason = of["error"].splitlines()[0][:60]
            cells = f"| | | {g['cd']:.4f} | | | failed: {reason} |"
            print(
                f"| {r['n']} | {r['airfoil']} | {r['aoa']:g} | {r['u']:g} | {r['corner']} "
                f"| {verdict} | {g['cl']:.3f} " + cells
            )
            continue
        state = (
            f"settled, {of['iterations']} its"
            if of["converged"]
            else f"not settled at {of['iterations']} its"
        )
        print(
            f"| {r['n']} | {r['airfoil']} | {r['aoa']:g} | {r['u']:g} | {r['corner']} "
            f"| {verdict} | {g['cl']:.3f} | {of['cl']:.3f} | {g['cl'] - of['cl']:+.3f} "
            f"| {g['cd']:.4f} | {of['cd']:.4f} | {100 * (g['cd'] - of['cd']) / of['cd']:+.1f} "
            f"| {state} |"
        )

    settled = [r for r in rows if r["openfoam"].get("converged")]
    for verdict in ("trusted", "doubtful"):
        group = [r for r in settled if r["gate"]["verdict"] == verdict]
        if not group:
            continue
        cl = np.array([abs(r["gnn"]["cl"] - r["openfoam"]["cl"]) for r in group])
        cd = np.array(
            [abs(r["gnn"]["cd"] - r["openfoam"]["cd"]) / r["openfoam"]["cd"] for r in group]
        )
        over = sum(
            1 for a, b in zip(cl, cd, strict=True) if a > TEST_SET_CL_WORST or b > TEST_SET_CD_P95
        )
        print(
            f"\n{verdict}, {len(group)} settled: |Cl error| mean {cl.mean():.3f}, max "
            f"{cl.max():.3f}; |Cd error| median {100 * np.median(cd):.1f}%, max "
            f"{100 * cd.max():.1f}%. Outside the test-set bounds (Cl {TEST_SET_CL_WORST}, "
            f"Cd {100 * TEST_SET_CD_P95:.0f}%): {over}."
        )
    unsettled = len(rows) - len(settled)
    if unsettled:
        print(f"\n{unsettled} case(s) gave no settled OpenFOAM reference and are left out above.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run")
    p_run.add_argument("out", type=Path)
    p_run.add_argument("--only", type=int, nargs="*", help="case numbers (1-based)")
    p_run.add_argument("--iterations", type=int, default=6000, help="iteration cap per case")
    p_run.add_argument("--procs", type=int, default=settings.OPENFOAM_PROCS)
    p_run.add_argument("--level", default=settings.OPENFOAM_MESH, choices=sorted(LEVELS))
    p_sum = sub.add_parser("summary")
    p_sum.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.cmd == "run":
        run(args.out, args.only, args.iterations, args.procs, args.level)
    else:
        summary(args.out)


if __name__ == "__main__":
    main()
