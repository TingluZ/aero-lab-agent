"""Predicted fields, saved for the field viewer.

The GNN predicts on ~200k scattered points. A browser draws a regular image far more cheaply
than a scatter, so after each prediction the fields are interpolated (linear, on a Delaunay
triangulation of the points) onto a fixed grid around the airfoil and saved, with the surface
distribution, as one compressed .npz per result. Grid cells inside the airfoil are NaN.

The window is x in [-0.5, 1.5], y in [-0.5, 0.5] chords: the region where the interesting flow
is. The full mesh reaches x in [-2, 4]; the points outside the window are not stored.
"""

import base64
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay

WINDOW = (-0.5, 1.5, -0.5, 0.5)  # x0, x1, y0, y1
GRID = (400, 200)  # nx, ny: 0.005 chord per cell
MARGIN = 0.05  # include points just outside the window so its edges interpolate
QUANTITIES = ("ux", "uy", "p", "nut")


@dataclass
class Geometry:
    """Everything about a point cloud the grid interpolation needs; reusable across inflows."""

    triangulation: Delaunay
    window_idx: np.ndarray  # which cloud points are in the (padded) window
    inside: np.ndarray  # (ny, nx) bool: grid cells inside the airfoil


def grid_axes():
    x0, x1, y0, y1 = WINDOW
    nx, ny = GRID
    return np.linspace(x0, x1, nx), np.linspace(y0, y1, ny)


def prepare_geometry(pos: np.ndarray, outline) -> Geometry:
    x0, x1, y0, y1 = WINDOW
    m = MARGIN
    in_window = (
        (pos[:, 0] > x0 - m) & (pos[:, 0] < x1 + m) & (pos[:, 1] > y0 - m) & (pos[:, 1] < y1 + m)
    )
    idx = np.flatnonzero(in_window)
    gx, gy = np.meshgrid(*grid_axes())
    pts = np.column_stack([gx.ravel(), gy.ravel()])
    inside = outline.is_inside(pts).reshape(gx.shape)
    return Geometry(Delaunay(pos[idx]), idx, inside)


def render(geometry: Geometry, values: np.ndarray) -> np.ndarray:
    """(N, 4) point values -> (4, ny, nx) float32 grid, NaN inside the airfoil."""
    gx, gy = np.meshgrid(*grid_axes())
    interp = LinearNDInterpolator(geometry.triangulation, values[geometry.window_idx])
    out = interp(gx, gy)  # (ny, nx, 4)
    out[geometry.inside] = np.nan
    return np.moveaxis(out, -1, 0).astype(np.float32)


def save(
    directory: Path,
    grid: np.ndarray,
    surface_xy: np.ndarray,
    surface_cp: np.ndarray,
    surface_u: np.ndarray,
    meta: dict,
) -> str:
    """Write one result's fields; returns the file name (relative to `directory`)."""
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.npz"
    np.savez_compressed(
        directory / name,
        grid=grid,
        surface_xy=surface_xy.astype(np.float32),
        surface_cp=surface_cp.astype(np.float32),
        surface_u=surface_u.astype(np.float32),
        window=np.array(WINDOW),
        **{f"meta_{k}": np.asarray(v) for k, v in meta.items()},
    )
    return name


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(a, dtype="<f4").tobytes()).decode()


def to_payload(path: Path, source: str) -> dict:
    """The JSON the field viewer reads (shape agreed with the frontend):
    each quantity is base64 little-endian float32, ny * nx, row-major from y0 upward."""
    with np.load(path) as z:
        grid, window = z["grid"], z["window"]
        xy, cp, u = z["surface_xy"], z["surface_cp"], z["surface_u"]
    ny, nx = grid.shape[1:]
    return {
        "source": source,
        "grid": {
            "x0": float(window[0]),
            "x1": float(window[1]),
            "y0": float(window[2]),
            "y1": float(window[3]),
            "nx": int(nx),
            "ny": int(ny),
        },
        "quantities": {q: _b64(grid[i]) for i, q in enumerate(QUANTITIES)},
        "surface": {
            "x": xy[:, 0].round(6).tolist(),
            "y": xy[:, 1].round(6).tolist(),
            "cp": cp.round(5).tolist(),
            "side": ["upper" if v <= 0.5 else "lower" for v in u],
        },
    }
