"""Compare the GNN's Cl and Cd with CFD on the exported AirfRANS test cases.

    cd backend
    uv run python scripts/validate_gnn.py            # artifacts/airfrans-gnn -> markdown table

Each exported case carries the CFD solution ("truth"), so the same force integration
(forces.py) gives a CFD Cl and Cd to compare against. The GNN runs three ways:
on the case's own mesh, on that mesh morphed onto its own airfoil (should match: checks the
morph), and thin-airfoil theory as the baseline. Prints a markdown table and mean errors.
"""

import argparse
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/ without -m

from app.surrogate.forces import NU, integrate
from app.surrogate.gnn import (
    knn_mean_adjacency,
    load_manifest,
    load_model,
    load_template,
    node_features,
)
from app.surrogate.morph import Outline, morph, template_fits
from app.surrogate.naca import from_airfrans_name
from app.surrogate.predictor import ThinAirfoilPredictor

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "airfrans-gnn"


def run(model, pos, sdf, normals, surface, order, aoa, u):
    y = model.predict(
        node_features(pos, sdf, normals, math.radians(aoa), u),
        knn_mean_adjacency(pos, model.k_neighbors),
        surface,
    )
    return y, integrate(pos, sdf, order, y[:, :2], y[:, 2], aoa, u)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    model = load_model(args.root)
    print(f"model {model.run_name}\n")
    print(
        "| case | airfoil | aoa | U | Cl CFD | Cl GNN | Cl morph | Cl theory | Cd CFD | Cd GNN "
        "| Cd theory | wall u/U | upstream err |"
    )
    print("|---" * 13 + "|")
    rows = []
    for entry in load_manifest(args.root):
        t = load_template(args.root, entry)
        foil, u, aoa = from_airfrans_name(t.name)
        outline = Outline(foil)
        idx = np.flatnonzero(t.surface)
        order = idx[np.argsort(outline.foot(t.pos[idx])[0])]
        cfd = integrate(t.pos, t.sdf, order, t.truth[:, :2], t.truth[:, 2], aoa, u)
        y, gnn = run(model, t.pos, t.sdf, t.normals, t.surface, order, aoa, u)
        morphed = float("nan")
        if template_fits(t):
            c = morph(t, foil)
            morphed = run(model, c.pos, c.sdf, c.normals, c.surface, c.surface_order, aoa, u)[1].cl
        # thin-airfoil baseline, on the exact (non-integer) AirfRANS parameters
        cl_theory = 2 * math.pi * (math.radians(aoa) - ThinAirfoilPredictor.zero_lift_angle(foil))
        cd_theory = 2 * 0.074 * (u / NU) ** -0.2 * (1 + 2 * foil.t + 100 * foil.t**4)
        wall = float(np.linalg.norm(y[t.surface, :2], axis=1).mean() / u)
        up = t.pos[:, 0] < -1.5
        upstream = float(np.abs(np.linalg.norm(y[up, :2], axis=1) / u - 1).mean())
        rows.append((cfd.cl, gnn.cl, cl_theory, cfd.cd, gnn.cd, cd_theory))
        print(
            f"| {entry['id']} | {foil.code} | {aoa:.2f} | {u:.1f} | {cfd.cl:.3f} | {gnn.cl:.3f} "
            f"| {morphed:.3f} | {cl_theory:.3f} | {cfd.cd:.4f} | {gnn.cd:.4f} | {cd_theory:.4f} "
            f"| {wall:.3f} | {upstream:.3f} |",
            flush=True,
        )
    r = np.array(rows)
    print(
        f"\nmean |Cl error|: GNN {np.abs(r[:, 1] - r[:, 0]).mean():.3f}, "
        f"thin-airfoil {np.abs(r[:, 2] - r[:, 0]).mean():.3f}"
    )
    print(
        f"mean |Cd error|: GNN {np.abs(r[:, 4] - r[:, 3]).mean():.4f}, "
        f"flat-plate {np.abs(r[:, 5] - r[:, 3]).mean():.4f} (CFD mean {r[:, 3].mean():.4f})"
    )


if __name__ == "__main__":
    main()
