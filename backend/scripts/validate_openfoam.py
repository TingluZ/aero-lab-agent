"""Check the OpenFOAM solver check against AirfRANS CFD, and record the GNN and gate per case.

    cd backend
    uv run python scripts/validate_openfoam.py --out ../docs/validation/openfoam-vs-airfrans.json
    uv run python scripts/validate_openfoam.py --ids 2 5 --level fine    # a few cases, finer mesh

The exported AirfRANS test cases carry their CFD solution, integrated with forces.py as in
validate_gnn.py. Each case is then solved again with the app's own OpenFOAM runner (the same
code the worker runs) and predicted by the GNN with its trust verdict. The output JSON holds one
row per case; it is written after every case, so a stopped run resumes where it left off. The
same rows feed scripts/gate_curve.py. Needs OpenFOAM: run it in the worker image, or set
OPENFOAM_BASHRC / OPENFOAM_PREFIX as for the worker.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/ without -m

from app.cfd.mesh import LEVELS
from app.cfd.openfoam import OpenFoamRunner
from app.config import settings
from app.surrogate.forces import integrate
from app.surrogate.gnn import load_manifest, load_template
from app.surrogate.morph import Outline
from app.surrogate.naca import from_airfrans_name
from app.surrogate.predictor import CaseInput, GnnPredictor
from app.surrogate.trust import evaluate

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "airfrans-gnn"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--level", default="medium", choices=sorted(LEVELS))
    parser.add_argument("--procs", type=int, default=settings.OPENFOAM_PROCS)
    parser.add_argument("--iterations", type=int, default=settings.OPENFOAM_ITERATIONS)
    parser.add_argument("--ids", type=int, nargs="*", help="only these case ids")
    args = parser.parse_args()

    rows = json.loads(args.out.read_text()) if args.out.exists() else []
    done = {(r["id"], r["level"]) for r in rows}
    scratch = Path(tempfile.mkdtemp())
    gnn = GnnPredictor(artifact_dir=args.root, fields_dir=scratch)
    runner = OpenFoamRunner(
        bashrc=settings.OPENFOAM_BASHRC,
        prefix=settings.OPENFOAM_PREFIX,
        procs=args.procs,
        level=LEVELS[args.level],
        iterations=args.iterations,
        work_dir=settings.OPENFOAM_WORK_DIR,
    )
    for entry in load_manifest(args.root):
        if (args.ids and entry["id"] not in args.ids) or (entry["id"], args.level) in done:
            continue
        t = load_template(args.root, entry)
        foil, u, aoa = from_airfrans_name(t.name)
        idx = np.flatnonzero(t.surface)
        order = idx[np.argsort(Outline(foil).foot(t.pos[idx])[0])]
        cfd = integrate(t.pos, t.sdf, order, t.truth[:, :2], t.truth[:, 2], aoa, u)

        pred = gnn.predict(CaseInput(foil.code, aoa_deg=aoa, u_inf=u), foil=foil)
        trust = evaluate(foil, aoa, u, pred.signals)
        row = {
            "id": entry["id"],
            "name": t.name,
            "airfoil": foil.code,
            "aoa": aoa,
            "u": u,
            "level": args.level,
            "cfd": {"cl": cfd.cl, "cd": cfd.cd},
            "gnn": {"cl": pred.cl, "cd": pred.cd},
            "gate": {
                "verdict": trust["verdict"],
                "checks": {r["check"]: r for r in trust["reasons"]},
            },
        }
        try:
            run = runner.run(foil, aoa, u, fields_dir=scratch)
            row["openfoam"] = {
                "cl": run.cl,
                "cd": run.cd,
                "converged": run.converged,
                "iterations": run.meta["iterations"],
                "wall_time_s": run.meta["wall_time_s"],
                "cpu_minutes": run.meta["cpu_minutes"],
                "cd_pressure": run.meta.get("cd_pressure"),
            }
        except Exception as exc:  # noqa: BLE001 - a failed case is a result too
            row["openfoam"] = {"error": str(exc)[:500]}
        rows.append(row)
        args.out.write_text(json.dumps(rows, indent=1, default=float))
        of = row["openfoam"]
        print(
            f"case {entry['id']:>3} {foil.code} {aoa:5.2f} deg {u:5.1f} m/s: CFD Cl {cfd.cl:.3f} "
            f"Cd {cfd.cd:.4f} | OpenFOAM "
            + (
                f"Cl {of['cl']:.3f} Cd {of['cd']:.4f} ({of['iterations']} its, "
                f"{of['wall_time_s']:.0f} s)"
                if "cl" in of
                else f"failed: {of['error'][:80]}"
            )
            + f" | GNN Cl {pred.cl:.3f} {trust['verdict']}",
            flush=True,
        )
    report(rows)


def report(rows: list[dict]) -> None:
    """Markdown table and summary of the solver's error against AirfRANS."""
    print(
        "\n| case | airfoil | aoa | U | Cl CFD | Cl OF | Cl err % | Cd CFD | Cd OF | Cd err % "
        "| its | time s | note |"
    )
    print("|---" * 13 + "|")
    ok = [r for r in rows if r["openfoam"].get("converged")]
    for r in rows:
        of, c = r["openfoam"], r["cfd"]
        if "cl" not in of:
            print(
                f"| {r['id']} | {r['airfoil']} | {r['aoa']:.2f} | {r['u']:.1f} | {c['cl']:.3f} "
                f"| | | {c['cd']:.4f} | | | | | failed: {of['error'][:60]} |"
            )
            continue
        print(
            f"| {r['id']} | {r['airfoil']} | {r['aoa']:.2f} | {r['u']:.1f} | {c['cl']:.3f} "
            f"| {of['cl']:.3f} | {100 * (of['cl'] - c['cl']) / abs(c['cl']):+.1f} "
            f"| {c['cd']:.4f} | {of['cd']:.4f} | {100 * (of['cd'] - c['cd']) / c['cd']:+.1f} "
            f"| {of['iterations']} | {of['wall_time_s']:.0f} |"
            + (" |" if of["converged"] else " not settled: refused by the worker |")
        )
    if ok:
        cl_err = np.array([r["openfoam"]["cl"] - r["cfd"]["cl"] for r in ok])
        cd_rel = np.array([(r["openfoam"]["cd"] - r["cfd"]["cd"]) / r["cfd"]["cd"] for r in ok])
        gnn_err = np.array([abs(r["gnn"]["cl"] - r["cfd"]["cl"]) for r in ok])
        print(
            f"\n{len(ok)}/{len(rows)} settled (the worker refuses the rest). On those, "
            f"OpenFOAM vs AirfRANS: mean |Cl error| "
            f"{np.abs(cl_err).mean():.3f} (max {np.abs(cl_err).max():.3f}, bias "
            f"{cl_err.mean():+.3f}); mean |Cd error| {100 * np.abs(cd_rel).mean():.1f}% "
            f"(max {100 * np.abs(cd_rel).max():.1f}%, bias {100 * cd_rel.mean():+.1f}%). "
            f"GNN mean |Cl error| on the same cases {gnn_err.mean():.3f}. Median wall time "
            f"{np.median([r['openfoam']['wall_time_s'] for r in ok]):.0f} s."
        )


if __name__ == "__main__":
    main()
