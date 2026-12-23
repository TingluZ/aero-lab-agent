"""The AirfRANS GraphSAGE surrogate, run with NumPy and SciPy: no PyTorch at serving time.

The trained model (airfrans-fno-gnn, `models/gnn.py`) is 4 PyG `SAGEConv` layers on an
8-nearest-neighbour graph, ~5k parameters. One SAGEConv layer with PyG's defaults
(aggr="mean", root_weight=True, no normalisation) computes, for every node i,

    h_i' = W_l * mean_{j in N(i)} h_j + b_l + W_r * h_i

with ReLU between layers. That is two matrix products and one sparse "average my neighbours"
product, which NumPy and scipy.sparse do just as well as PyTorch for a model this small.
Dropping torch keeps the API image small (~1 GB less) and makes the model easy to read.
tests/test_gnn.py checks the result against PyG on the same weights when torch is installed.

Inputs, per node, in this order (airfrans-fno-gnn `graph_dataset.node_features`):
    x, y, u_inf*cos(aoa), u_inf*sin(aoa), wall distance, normal_x, normal_y
standardised with the training normaliser. Outputs: vx, vy (m/s), kinematic pressure (m^2/s^2)
and turbulent viscosity nu_t (m^2/s), after undoing the target standardisation.

Artifacts (exported by airfrans-fno-gnn `scripts/export_serving.py`, Hugging Face model repo
tingluzhang/airfrans-gnn): model.pt, normaliser.npz, cases.json, cases/<id>.npz.
"""

import json
import pickle
import zipfile
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.spatial import cKDTree

FEATURE_NAMES = ["x", "y", "u_xin", "u_yin", "distance", "nx", "ny"]
TARGET_NAMES = ["vx", "vy", "p", "nut"]


# --- reading model.pt without torch ------------------------------------------------------------
_DTYPES = {
    "FloatStorage": np.float32,
    "DoubleStorage": np.float64,
    "HalfStorage": np.float16,
    "LongStorage": np.int64,
    "IntStorage": np.int32,
    "BoolStorage": np.bool_,
}


def _rebuild_tensor(storage, offset, size, stride, *_):
    if not size:
        return storage[offset].copy()
    itemsize = storage.dtype.itemsize
    view = np.lib.stride_tricks.as_strided(
        storage[offset:], shape=tuple(size), strides=tuple(s * itemsize for s in stride)
    )
    return np.array(view)


class _StorageType:
    def __init__(self, name):
        self.dtype = _DTYPES[name]


class _TorchUnpickler(pickle.Unpickler):
    """Only the handful of globals a state_dict checkpoint needs; anything else is refused,
    so a tampered model file can't run code (torch.load(weights_only=True) does the same)."""

    def __init__(self, file, archive: zipfile.ZipFile, prefix: str):
        super().__init__(file)
        self.archive, self.prefix = archive, prefix

    def find_class(self, module, name):
        if module == "collections" and name == "OrderedDict":
            return OrderedDict
        if module == "torch._utils" and name in ("_rebuild_tensor_v2", "_rebuild_tensor"):
            return _rebuild_tensor
        if module == "torch" and name in _DTYPES:
            return _StorageType(name)
        raise pickle.UnpicklingError(f"model.pt refers to {module}.{name}, which is not allowed")

    def persistent_load(self, pid):
        _, storage_type, key, _location, _numel = pid
        raw = self.archive.read(f"{self.prefix}/data/{key}")
        return np.frombuffer(raw, dtype=storage_type.dtype)


def load_torch_checkpoint(path: Path) -> dict:
    """Read a torch.save()'d dict of tensors and plain values; tensors become NumPy arrays."""
    with zipfile.ZipFile(path) as archive:
        pkl = next(n for n in archive.namelist() if n.endswith("/data.pkl"))
        prefix = pkl.rsplit("/", 1)[0]
        with archive.open(pkl) as f:
            return _TorchUnpickler(f, archive, prefix).load()


# --- the model --------------------------------------------------------------------------------
@dataclass
class SageLayer:
    w_l: np.ndarray  # (out, in), applied to the neighbour mean
    b_l: np.ndarray  # (out,)
    w_r: np.ndarray  # (out, in), applied to the node itself


@dataclass
class SurfaceEncoder:
    """The optional airfoil-shape context (airfrans-fno-gnn `models/gnn.py`, SurfaceEncoder).

    Its inputs are the surface points' standardised (x, y, nx, ny), standardised again with
    surface-only statistics (in_mean, in_std, stored in the checkpoint: the training normaliser
    leaves the surface normals at about +-20). A Linear-ReLU-Linear MLP maps each surface point to
    `dim` numbers; mean- and max-pooling over the surface give one 2*dim vector, which a
    LayerNorm brings to unit scale. Every node then gets that same vector next to its own
    features, so every node "sees" the whole airfoil, which 4 k-NN hops alone can't give it.
    """

    COLS = [0, 1, 5, 6]  # x, y, nx, ny in the 7 features
    in_mean: np.ndarray  # (4,)
    in_std: np.ndarray  # (4,)
    w1: np.ndarray  # (dim, 4)
    b1: np.ndarray  # (dim,)
    w2: np.ndarray  # (dim, dim)
    b2: np.ndarray  # (dim,)
    ln_w: np.ndarray  # (2*dim,)
    ln_b: np.ndarray  # (2*dim,)
    eps: float = 1e-5  # torch.nn.LayerNorm's default

    @classmethod
    def from_state(cls, state: dict) -> "SurfaceEncoder":
        def f32(key):
            return np.asarray(state[f"encoder.{key}"], np.float32)

        return cls(
            in_mean=f32("in_mean"),
            in_std=f32("in_std"),
            w1=f32("mlp.0.weight"),
            b1=f32("mlp.0.bias"),
            w2=f32("mlp.2.weight"),
            b2=f32("mlp.2.bias"),
            ln_w=f32("norm.weight"),
            ln_b=f32("norm.bias"),
        )

    def __call__(self, x: np.ndarray, surface: np.ndarray) -> np.ndarray:
        """Standardised features (N, 7) + surface mask (N,) -> context vector (2*dim,)."""
        s = (x[surface][:, self.COLS] - self.in_mean) / self.in_std
        h = np.maximum(s @ self.w1.T + self.b1, 0) @ self.w2.T + self.b2
        v = np.concatenate([h.mean(axis=0), h.max(axis=0)])
        v = (v - v.mean()) / np.sqrt(v.var() + self.eps)  # LayerNorm: biased variance, as torch
        return (v * self.ln_w + self.ln_b).astype(np.float32)


@dataclass
class GnnModel:
    layers: list[SageLayer]
    k_neighbors: int
    x_mean: np.ndarray
    x_std: np.ndarray
    y_mean: np.ndarray
    y_std: np.ndarray
    run_name: str = "gnn"
    encoder: SurfaceEncoder | None = None

    @classmethod
    def from_state(cls, state: dict, train_cfg: dict, normaliser: dict) -> "GnnModel":
        n = int(train_cfg.get("n_layers", 4))
        layers = [
            SageLayer(
                w_l=np.asarray(state[f"convs.{i}.lin_l.weight"], np.float32),
                b_l=np.asarray(state[f"convs.{i}.lin_l.bias"], np.float32),
                w_r=np.asarray(state[f"convs.{i}.lin_r.weight"], np.float32),
            )
            for i in range(n)
        ]
        if train_cfg.get("graph", "knn") != "knn":
            raise ValueError("Only k-NN graph models can run on a generated point cloud")
        return cls(
            layers=layers,
            k_neighbors=int(train_cfg.get("k_neighbors", 8)),
            x_mean=np.asarray(normaliser["x_mean"], np.float64),
            x_std=np.asarray(normaliser["x_std"], np.float64),
            y_mean=np.asarray(normaliser["y_mean"], np.float64),
            y_std=np.asarray(normaliser["y_std"], np.float64),
            run_name=_run_name(train_cfg),
            encoder=SurfaceEncoder.from_state(state) if train_cfg.get("global_context") else None,
        )

    def forward(
        self, x: np.ndarray, mean_adj: sparse.csr_matrix, surface: np.ndarray | None = None
    ) -> np.ndarray:
        """Standardised features (N, 7) -> standardised targets (N, 4).

        surface: (N,) bool, which points lie on the airfoil; needed only with the shape context.
        """
        h = x.astype(np.float32)
        if self.encoder is not None:
            if surface is None:
                raise ValueError("this model has a shape context: pass the surface mask")
            context = self.encoder(h, np.asarray(surface, bool))
            h = np.concatenate([h, np.broadcast_to(context, (len(h), len(context)))], axis=1)
        for i, layer in enumerate(self.layers):
            h = (mean_adj @ h) @ layer.w_l.T + layer.b_l + h @ layer.w_r.T
            if i < len(self.layers) - 1:
                h = np.maximum(h, 0)
        return h

    def predict(
        self, features: np.ndarray, mean_adj: sparse.csr_matrix, surface: np.ndarray | None = None
    ) -> np.ndarray:
        """Raw features (N, 7) -> (N, 4) [vx, vy, p, nut] in physical units."""
        x = (features - self.x_mean) / self.x_std
        return self.forward(x, mean_adj, surface).astype(np.float64) * self.y_std + self.y_mean


def _run_name(cfg: dict) -> str:
    return (
        f"gnn_h{cfg.get('hidden_channels')}_l{cfg.get('n_layers')}_k{cfg.get('k_neighbors')}"
        + (f"_gc{cfg['global_context']}" if cfg.get("global_context") else "")
        + f"_s{cfg.get('seed')}"
        + (f"_sw{cfg['surface_weight']:g}" if cfg.get("surface_weight") else "")
    )


def knn_mean_adjacency(pos: np.ndarray, k: int) -> sparse.csr_matrix:
    """Row-normalised adjacency of the symmetrised k-NN graph, so A @ h = neighbour mean.

    Same graph as airfrans-fno-gnn `knn_edges`: each point's k nearest others, plus the reverse
    of every edge (k-NN isn't symmetric), duplicates removed. Depends only on the points, so
    it is built once per generated airfoil and reused for every angle and speed.
    """
    n = len(pos)
    _, idx = cKDTree(pos).query(pos, k=k + 1)
    src = np.repeat(np.arange(n), k)
    dst = idx[:, 1:].ravel()
    rows = np.concatenate([dst, src])  # message j -> i lands in row i; both directions
    cols = np.concatenate([src, dst])
    adj = sparse.csr_matrix((np.ones(len(rows), np.float32), (rows, cols)), shape=(n, n))
    adj.sum_duplicates()
    adj.data[:] = 1.0  # an edge found from both ends counts once, as in PyG's to_undirected
    degree = np.asarray(adj.sum(axis=1)).ravel()
    return sparse.diags((1.0 / np.maximum(degree, 1)).astype(np.float32)) @ adj


def node_features(pos, sdf, normals, aoa_rad: float, u_inf: float) -> np.ndarray:
    inlet = np.array([np.cos(aoa_rad), np.sin(aoa_rad)]) * u_inf
    n = len(pos)
    return np.concatenate(
        [pos, np.tile(inlet, (n, 1)), np.asarray(sdf).reshape(n, 1), normals], axis=1
    )


# --- artifacts --------------------------------------------------------------------------------
@dataclass
class TemplateCase:
    """One exported AirfRANS test simulation: its mesh points become a template for morphing."""

    id: int
    name: str
    pos: np.ndarray
    sdf: np.ndarray
    normals: np.ndarray
    surface: np.ndarray
    truth: np.ndarray | None


def _normaliser(root: Path) -> dict:
    with np.load(Path(root) / "normaliser.npz") as z:
        return {k: z[k] for k in ("x_mean", "x_std", "y_mean", "y_std")}


def load_model(root: Path, file: str = "model.pt") -> GnnModel:
    root = Path(root)
    ckpt = load_torch_checkpoint(root / file)
    return GnnModel.from_state(ckpt["model"], ckpt["train_cfg"], _normaliser(root))


def load_members(root: Path) -> list[GnnModel]:
    """The seed ensemble exported next to model.pt (`members.json` -> `members/<i>.pt`): the same
    architecture and data, trained from different random initialisations. [] when the export
    has none (the original model on the Hub's main branch)."""
    root = Path(root)
    listing = root / "members.json"
    if not listing.exists():
        return []
    members = [load_model(root, entry["file"]) for entry in json.loads(listing.read_text())]
    if len({m.k_neighbors for m in members}) > 1:
        raise ValueError("seed members must share one k-NN graph")
    return members


def load_manifest(root: Path) -> list[dict]:
    return json.loads((Path(root) / "cases.json").read_text())


def load_template(root: Path, entry: dict) -> TemplateCase:
    with np.load(Path(root) / entry["file"]) as z:
        return TemplateCase(
            id=int(entry["id"]),
            name=entry["name"],
            pos=z["pos"].astype(np.float64),
            sdf=z["sdf"].astype(np.float64).reshape(-1),
            normals=z["normals"].astype(np.float64),
            surface=z["surface"].astype(bool).reshape(-1),
            truth=z["truth"].astype(np.float64) if "truth" in z else None,
        )
