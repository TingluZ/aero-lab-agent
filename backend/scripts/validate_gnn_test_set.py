"""The app's GNN path on all 200 AirfRANS test airfoils, against the dataset's own CFD forces.

    cd backend
    ROWS=../docs/validation/2026-12-30-forces-v3-test-set.jsonl
    uv run python scripts/validate_gnn_test_set.py run $ROWS       # ~30 s per airfoil
    uv run python scripts/validate_gnn_test_set.py summary $ROWS   # markdown

validate_gnn.py checks the 20 exported cases, whose CFD fields are in the export. This one
checks the whole test split, using only the CFD force coefficients
(scripts/airfrans_test_forces.json: AirfRANS's `force_coefficient(reference=True)`, computed in
airfrans-fno-gnn). Each airfoil runs exactly as in the app: GnnPredictor morphs the nearest of the
20 templates onto it (so 20 of the 200 are scored on their own mesh, 180 on a morphed one), runs
the seed ensemble, and integrates the forces with forces.py.

`run` appends one JSON line per airfoil (resumable: done names are skipped; ~30 s each on 4
cores, mostly the panel method on 3 meshes). `summary` re-runs the trust gate on the stored
signals, so a threshold change in trust.py is scored without running the model again, and
prints markdown: errors by angle, how each signal tracks the error, and what the gate keeps.
"""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/ without -m

from app.surrogate.naca import from_airfrans_name
from app.surrogate.predictor import CaseInput, GnnPredictor
from app.surrogate.trust import evaluate

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "airfrans-gnn"
CFD = Path(__file__).with_name("airfrans_test_forces.json")


def run(out: Path, root: Path) -> None:
    cfd = json.loads(CFD.read_text())["sims"]
    done = {json.loads(line)["name"] for line in out.open()} if out.exists() else set()
    gnn = GnnPredictor(artifact_dir=root, fields_dir=Path(tempfile.mkdtemp()))
    for name, truth in cfd.items():
        if name in done:
            continue
        foil, u, aoa = from_airfrans_name(name)
        start = time.perf_counter()
        pred = gnn.predict(CaseInput(foil.code, aoa_deg=aoa, u_inf=u), foil=foil)
        signals = {k: v for k, v in pred.signals.items() if k != "drag_note"}
        row = {
            "name": name,
            "aoa": aoa,
            "u": u,
            "thickness": foil.t,
            "cl": pred.cl,
            "cd": pred.cd,
            "coefficients": pred.meta["coefficients"],
            "template_id": pred.meta["members"][0]["template_id"],
            "signals": signals,
            "truth": truth,
            "seconds": time.perf_counter() - start,
        }
        with out.open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(
            f"{len(done) + 1:3d} {name}  Cl {pred.cl:.3f} (CFD {truth['cl']:.3f})  "
            f"Cd {pred.cd:.5f} (CFD {truth['cd']:.5f})  {row['seconds']:.0f} s",
            flush=True,
        )
        done.add(name)


def summary(path: Path) -> None:
    rows = [json.loads(line) for line in path.open()]
    for r in rows:
        foil, u, aoa = from_airfrans_name(r["name"])
        r["trust"] = evaluate(foil, aoa, u, r["signals"])

    def col(f):
        return np.array([f(r) for r in rows], float)

    cl_err = col(lambda r: abs(r["cl"] - r["truth"]["cl"]))
    cd_err = col(lambda r: r["cd"] - r["truth"]["cd"])
    cd_rel = np.abs(cd_err) / col(lambda r: r["truth"]["cd"])
    aoa = col(lambda r: r["aoa"])
    verdict = np.array([r["trust"]["verdict"] for r in rows])
    validated = col(lambda r: r["trust"]["drag"]["validated"]).astype(bool)

    print(f"## {len(rows)} AirfRANS test airfoils, app path\n")
    print("| | Cl MAE | Cl max | Cd MAE | Cd bias | Cd error, median / 95th / max | Cd <= 0 |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    print(
        f"| all | {cl_err.mean():.4f} | {cl_err.max():.3f} | {np.abs(cd_err).mean():.5f} | "
        f"{cd_err.mean():+.5f} | {np.percentile(cd_rel, 50):.1%} / {np.percentile(cd_rel, 95):.1%}"
        f" / {cd_rel.max():.1%} | {(col(lambda r: r['cd']) <= 0).sum()} |"
    )
    for lo, hi in [(-6, 0), (0, 5), (5, 10), (10, 13), (13, 16)]:
        m = (aoa >= lo) & (aoa < hi)
        print(
            f"| {lo} to {hi} deg ({m.sum()}) | {cl_err[m].mean():.4f} | {cl_err[m].max():.3f} | "
            f"{np.abs(cd_err[m]).mean():.5f} | {cd_err[m].mean():+.5f} | "
            f"{np.percentile(cd_rel[m], 50):.1%} / {np.percentile(cd_rel[m], 95):.1%} / "
            f"{cd_rel[m].max():.1%} | |"
        )

    print("\n### Signals: spread over the test set, and rank correlation with the errors\n")
    print("| signal | median | 95th | max | Spearman with Cl error | with Cd error (relative) |")
    print("|---|---:|---:|---:|---:|---:|")
    signals = {
        "seed Cl spread": col(lambda r: np.ptp(r["signals"]["cl_seeds"])),
        "seed Cd spread / Cd": col(lambda r: np.ptp(r["signals"]["cd_seeds"]) / r["cd"]),
        "mesh Cl spread": col(lambda r: np.ptp(r["signals"]["cl_meshes"])),
        "wall speed / U": col(lambda r: r["signals"]["wall_slip"]),
        "upstream speed error": col(lambda r: r["signals"]["freestream_error"]),
        "novelty": col(
            lambda r: next(c["value"] for c in r["trust"]["reasons"] if c["check"] == "novelty")
        ),
        "Cl gap to thin-airfoil theory": col(lambda r: abs(r["cl"] - r["signals"]["cl_theory"])),
        "panel suction peak (-Cp min)": col(lambda r: -r["signals"]["cp_inv_min"]),
    }
    for name, s in signals.items():
        print(
            f"| {name} | {np.median(s):.4g} | {np.percentile(s, 95):.4g} | {s.max():.4g} | "
            f"{spearmanr(s, cl_err).statistic:+.2f} | {spearmanr(s, cd_rel).statistic:+.2f} |"
        )

    print("\n### Gate (trust.py as it is now)\n")
    print("| verdict | cases | Cl MAE | Cl max | Cd error, median / max | drag validated |")
    print("|---|---:|---:|---:|---:|---:|")
    for v in ("trusted", "doubtful", "out_of_envelope"):
        m = verdict == v
        if m.any():
            print(
                f"| {v} | {m.sum()} | {cl_err[m].mean():.4f} | {cl_err[m].max():.3f} | "
                f"{np.median(cd_rel[m]):.1%} / {cd_rel[m].max():.1%} | {validated[m].sum()} |"
            )
    failed: dict[str, int] = {}
    for r in rows:
        for c in r["trust"]["reasons"]:
            if not c["passed"]:
                failed[c["check"]] = failed.get(c["check"], 0) + 1
    print(f"\nfailed checks: {failed or 'none'}")
    print(f"median time per new airfoil: {np.median(col(lambda r: r['seconds'])):.0f} s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["run", "summary"])
    parser.add_argument("rows", type=Path, help="JSON lines, one per airfoil")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    run(args.rows, args.root) if args.mode == "run" else summary(args.rows)


if __name__ == "__main__":
    main()
