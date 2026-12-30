"""Synthetic GNN artifacts for tests and for running the app without the real model.

Same layout as the real export (airfrans-fno-gnn `afrans.serving`): model.pt, normaliser.npz,
cases.json, cases/<id>.npz. The weights are random (tests/data/tiny_gnn_v3.pt, written by PyTorch),
and the "meshes" are built here to look like AirfRANS ones: surface points, ~40 wall-normal
layers growing geometrically from 1e-5 chord, and a scattered outer field in the AirfRANS box
x in [-2, 4], y in [-1.5, 1.5]. Predictions from it are meaningless numbers with the right
shapes; the app labels them with the model name "fixture".

    uv run python -m app.surrogate.devfixture artifacts/dev-gnn
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np

from app.surrogate.morph import Outline
from app.surrogate.naca import NacaAirfoil

# forces-v3's options (shape context, panel pressure, freestream units, wall shear), random
# weights: tests/data/make_v3_reference.py
TINY_WEIGHTS = Path(__file__).resolve().parents[2] / "tests" / "data" / "tiny_gnn_v3.pt"

# (id, AirfRANS-style name): u_inf, aoa, then the NACA parameters
FIXTURE_CASES = [
    (0, "airFoil2D_SST_50.0_2.0_0.0_0.0_12.0"),
    (1, "airFoil2D_SST_60.0_6.0_2.0_4.0_12.0"),
    (2, "airFoil2D_SST_45.0_4.0_2.0_3.0_0.0_15.0"),
]


def synthetic_mesh(foil: NacaAirfoil, n_surface=300, n_layers=40, n_outer=12000, seed=0):
    rng = np.random.default_rng(seed)
    outline = Outline(foil, 4001)
    u = np.linspace(0, 1, n_surface, endpoint=False)  # already cosine-clustered in x
    surf, _ = outline.frame_at(u)
    out = outline.outward_at(u)
    heights = 1e-5 * 1.3 ** np.arange(n_layers)  # 1e-5 ... ~0.27 chord
    layers = (surf[None] + heights[:, None, None] * out[None]).reshape(-1, 2)
    outer = np.column_stack([rng.uniform(-2, 4, n_outer * 3), rng.uniform(-1.5, 1.5, n_outer * 3)])
    _, _, d, _ = outline.foot(outer)
    keep = (d > 0.3) & (rng.uniform(size=len(d)) < 0.3 / d)  # denser near the airfoil
    outer = outer[keep][:n_outer]
    pos = np.concatenate([surf, layers, outer])
    surface = np.zeros(len(pos), bool)
    surface[: len(surf)] = True
    _, _, sdf, _ = outline.foot(pos)
    sdf[surface] = 0.0
    normals = np.zeros_like(pos)
    normals[surface] = -out  # AirfRANS: surface normals point into the airfoil
    return pos, sdf, normals, surface


def make_dev_artifacts(root) -> Path:
    from app.surrogate.naca import from_airfrans_name

    root = Path(root)
    (root / "cases").mkdir(parents=True, exist_ok=True)
    shutil.copy(TINY_WEIGHTS, root / "model.pt")
    # a "seed ensemble" of the same random weights: exercises the plumbing, spread 0
    (root / "members").mkdir(exist_ok=True)
    for i in range(3):
        shutil.copy(TINY_WEIGHTS, root / "members" / f"{i}.pt")
    (root / "members.json").write_text(
        json.dumps([{"file": f"members/{i}.pt", "seed": 42 + i} for i in range(3)], indent=2)
    )
    np.savez(
        root / "normaliser.npz",
        x_mean=np.array([0.5, 0.0, 60.0, 5.0, 0.5, 0.0, 0.0]),
        x_std=np.array([1.0, 0.5, 20.0, 20.0, 1.0, 0.3, 0.3]),
        y_mean=np.array([50.0, 0.0, -500.0, 1e-4]),
        y_std=np.array([20.0, 10.0, 500.0, 1e-3]),
    )
    manifest = []
    for case_id, name in FIXTURE_CASES:
        foil, u_inf, aoa = from_airfrans_name(name)
        pos, sdf, normals, surface = synthetic_mesh(foil, seed=case_id)
        truth = np.zeros((len(pos), 4))
        np.savez_compressed(
            root / "cases" / f"{case_id}.npz",
            pos=pos.astype(np.float32),
            sdf=sdf.astype(np.float32),
            normals=normals.astype(np.float32),
            surface=surface,
            truth=truth.astype(np.float32),
        )
        manifest.append(
            {
                "id": case_id,
                "name": name,
                "aoa_deg": aoa,
                "u_inf": u_inf,
                "n_points": len(pos),
                "file": f"cases/{case_id}.npz",
            }
        )
    (root / "cases.json").write_text(json.dumps(manifest, indent=2))
    (root / "FIXTURE").write_text("random weights and synthetic meshes, not the trained model\n")
    return root


if __name__ == "__main__":
    print(make_dev_artifacts(sys.argv[1] if len(sys.argv) > 1 else "artifacts/dev-gnn"))
