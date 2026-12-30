"""Reference outputs for tests/test_gnn.py's forces-v3 test, written with PyTorch + PyG from
airfrans-fno-gnn's own code (build_gnn, panel.solve, inference.predict). Run with an
environment that has torch, torch_geometric and airfrans-fno-gnn/src on the path:

    PYTHONPATH=../airfrans-fno-gnn/src python make_v3_reference.py OUT_DIR
"""

import sys
from pathlib import Path

import numpy as np
import torch
from afrans.config import TrainConfig
from afrans.graph_dataset import knn_edges, node_features
from afrans.inference import predict
from afrans.models.gnn import build_gnn
from afrans.normalise import Normaliser
from afrans.panel import naca4, solve
from matplotlib.path import Path as MplPath

out = Path(sys.argv[1])
torch.manual_seed(0)
cfg = TrainConfig(
    model="gnn",
    hidden_channels=8,
    n_layers=3,
    k_neighbors=4,
    global_context=4,
    wall_shear_weight=1.0,
    panel_pressure=True,
    freestream_units=True,
    seed=0,
)
model = build_gnn(cfg).eval()
model.encoder.set_input_stats([0.1, 0.0, 0.5, -0.2], [0.8, 0.3, 20.0, 15.0])
with torch.no_grad():  # non-trivial LayerNorm affine
    model.encoder.norm.weight.uniform_(0.5, 1.5)
    model.encoder.norm.bias.uniform_(-0.3, 0.3)
torch.save({"model": model.state_dict(), "train_cfg": cfg.to_dict()}, out / "tiny_gnn_v3.pt")

norm = Normaliser()
norm.fit_from_stats(
    np.array([0.5, 0.0, 60.0, 5.0, 0.3, 0.0, 0.0]),
    np.array([0.7, 0.3, 18.0, 6.0, 0.5, 0.04, 0.06]),
    np.array([42.0, 9.8, -450.0, 8e-4]),
    np.array([30.0, 31.0, 2900.0, 3e-3]),
)

outline = naca4(0.04, 0.4, 0.15, n=120)  # clockwise from the TE
rng = np.random.default_rng(1)
n_far = 400
far = np.column_stack([rng.uniform(-0.5, 1.5, n_far * 3), rng.uniform(-0.5, 0.5, n_far * 3)])

far = far[~MplPath(outline).contains_points(far)][:n_far]
pos = np.vstack([outline, far])
surface = np.r_[np.ones(len(outline), bool), np.zeros(len(far), bool)]
# outward normals on the surface from neighbouring nodes; AirfRANS stores them pointing inward
t = np.roll(outline, -1, 0) - np.roll(outline, 1, 0)
t /= np.linalg.norm(t, axis=1, keepdims=True)
inward = np.column_stack([t[:, 1], -t[:, 0]])  # clockwise: left normal is outward
normals = np.zeros_like(pos)
normals[surface] = inward
sdf = np.r_[np.zeros(len(outline)), np.full(len(far), 0.1)]
aoa, u_inf = np.radians(7.0), 43.0
cp_inv = solve(outline, aoa).cp(pos)
features = node_features(pos, sdf, normals, aoa, u_inf)
edges = knn_edges(pos, cfg.k_neighbors)
fields = predict(model, norm, features, edges, surface, cp_inv, freestream=True)
x = np.concatenate(
    [norm.transform_feature(features).astype(np.float32), cp_inv.reshape(-1, 1).astype(np.float32)],
    1,
)
with torch.no_grad():
    _, shear = model(
        torch.from_numpy(x), edges, surface=torch.from_numpy(surface), return_shear=True
    )
norm.save(out / "v3_normaliser.npz")
np.savez(
    out / "sage_v3_reference.npz",
    outline=outline,
    pos=pos,
    surface=surface,
    normals=normals,
    sdf=sdf,
    aoa=aoa,
    u_inf=u_inf,
    cp_inv=cp_inv,
    fields=fields,
    shear_raw=shear.numpy(),
    panel_forces=np.array(solve(outline, aoa).forces()),
)
print("written", len(pos), "points")
