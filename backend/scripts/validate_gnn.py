"""Compare the app's GNN answers and trust verdicts with CFD on the exported AirfRANS test cases.

    cd backend
    uv run python scripts/validate_gnn.py            # artifacts/airfrans-gnn -> markdown table

Each exported case carries the CFD solution ("truth"), so the same force integration
(forces.py) gives a CFD Cl and Cd to compare against. The GNN runs exactly as the app runs it:
GnnPredictor on the case's airfoil (a mesh morphed from the closest fitting template, the seed
ensemble's mean when the export has one), then the trust gate. A good gate marks the cases with
large errors "doubtful" and leaves the accurate ones "trusted". Thin-airfoil theory (Cl) and the
flat-plate estimate (Cd) are the baselines. Prints a markdown table and summary numbers.
"""

import argparse
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/ without -m

from app.surrogate.forces import NU, integrate
from app.surrogate.gnn import load_manifest, load_template
from app.surrogate.morph import Outline
from app.surrogate.naca import from_airfrans_name
from app.surrogate.predictor import CaseInput, GnnPredictor, ThinAirfoilPredictor
from app.surrogate.trust import evaluate

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "airfrans-gnn"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    gnn = GnnPredictor(artifact_dir=args.root, fields_dir=Path(tempfile.mkdtemp()))
    print(f"model {gnn._artifacts()[3]}\n")
    print(
        "| case | airfoil | aoa | U | Cl CFD | Cl GNN | Cl theory | seed spread | mesh spread "
        "| Cd CFD | Cd GNN | Cd theory | wall u/U | verdict | failed checks |"
    )
    print("|---" * 15 + "|")
    rows = []
    for entry in load_manifest(args.root):
        t = load_template(args.root, entry)
        foil, u, aoa = from_airfrans_name(t.name)
        idx = np.flatnonzero(t.surface)
        order = idx[np.argsort(Outline(foil).foot(t.pos[idx])[0])]
        # AirfRANS's own rule for the pressure force (point normals), as forces-v3 was trained on
        cfd = integrate(
            t.pos, t.sdf, order, t.truth[:, :2], t.truth[:, 2], aoa, u, normals=t.normals
        )

        # the app's path, on the exact (non-integer) AirfRANS airfoil
        pred = gnn.predict(CaseInput(foil.code, aoa_deg=aoa, u_inf=u), foil=foil)
        s = pred.signals
        trust = evaluate(foil, aoa, u, s)
        failed = [r["check"] for r in trust["reasons"] if not r["passed"]]
        seeds = s.get("cl_seeds") or [pred.cl]
        meshes = s["cl_meshes"]

        cl_theory = 2 * math.pi * (math.radians(aoa) - ThinAirfoilPredictor.zero_lift_angle(foil))
        cd_theory = 2 * 0.074 * (u / NU) ** -0.2 * (1 + 2 * foil.t + 100 * foil.t**4)
        rows.append(
            dict(
                cl_cfd=cfd.cl,
                cl=pred.cl,
                cl_theory=cl_theory,
                cd_cfd=cfd.cd,
                cd=pred.cd,
                cd_theory=cd_theory,
                seed_spread=max(seeds) - min(seeds),
                verdict=trust["verdict"],
            )
        )
        print(
            f"| {entry['id']} | {foil.code} | {aoa:.2f} | {u:.1f} | {cfd.cl:.3f} | {pred.cl:.3f} "
            f"| {cl_theory:.3f} | {max(seeds) - min(seeds):.3f} | {max(meshes) - min(meshes):.3f} "
            f"| {cfd.cd:.4f} | {pred.cd:.4f} | {cd_theory:.4f} | {s['wall_slip']:.3f} "
            f"| {trust['verdict']} | {', '.join(failed)} |",
            flush=True,
        )

    def col(key):
        return np.array([r[key] for r in rows])

    err = np.abs(col("cl") - col("cl_cfd"))
    trusted = col("verdict") == "trusted"
    print(
        f"\nmean |Cl error|: GNN {err.mean():.3f}, thin-airfoil "
        f"{np.abs(col('cl_theory') - col('cl_cfd')).mean():.3f}"
    )
    if trusted.any() and (~trusted).any():
        print(
            f"gate: {trusted.sum()} trusted (mean |Cl error| {err[trusted].mean():.3f}, max "
            f"{err[trusted].max():.3f}), {(~trusted).sum()} not trusted (mean "
            f"{err[~trusted].mean():.3f}, max {err[~trusted].max():.3f})"
        )
    if len(set(col("seed_spread"))) > 1:
        rho = spearmanr(col("seed_spread"), err).statistic
        print(f"Spearman(seed Cl spread, |Cl error|): {rho:.2f}")
    print(
        f"mean |Cd error|: GNN {np.abs(col('cd') - col('cd_cfd')).mean():.4f}, "
        f"flat-plate {np.abs(col('cd_theory') - col('cd_cfd')).mean():.4f} "
        f"(CFD mean {col('cd_cfd').mean():.4f}); GNN Cd <= 0 in {(col('cd') <= 0).sum()} cases"
    )


if __name__ == "__main__":
    main()
