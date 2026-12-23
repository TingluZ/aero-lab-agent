"""A structured C-grid around a NACA airfoil, written straight to OpenFOAM's polyMesh format.

AirfRANS meshed its airfoils as a hexahedral C-grid reaching 200 chords from the airfoil, with
a first cell 2 micro-chords off the wall (y+ about 1 at worst) and 250k-300k cells (Bonnet et
al. 2022, appendix I). This module builds the same kind of grid. `MeshLevel` sets the
resolution; "medium" (T's choice for live checks) keeps the domain and the wall spacing, so
the physics is the same (wall-resolved k-omega SST, no wall functions), and coarsens the rest
to ~70k cells. What that costs in accuracy is measured against AirfRANS's CFD in
docs/validation, not assumed.

Why not blockMesh, which AirfRANS used: blockMesh fills each block by interpolating between
its edges. A first version with five blocks mapped a short piece of the nose onto a long piece
of the far field, which left neighbouring cells a thousand times different in volume where
blocks met, and simpleFoam diverged on it. Here every grid node is placed explicitly:

- i runs along the C: lower wake (outlet to trailing edge), lower surface, nose, upper
  surface, upper wake. j runs from the wall (or the wake cut) to the far field.
- Grid lines leave the wall along its normal and bend gradually towards their far-field
  point, so cells meet the wall square where the first cell is 2e-6 chords thick.
- The far field is a half circle of radius R centred on the trailing edge, closed by the lines
  y = +-R out to the outlet at x = 1 + R. Each surface node maps to the half circle by its
  arc-length fraction; each wake node to the far field straight above or below it.
- The two wake halves share their j = 0 nodes, and the faces there are internal (the wake cut).
"""

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.surrogate.naca import NacaAirfoil

SPAN = 1.0  # z thickness, one cell; forces use the reference area chord * SPAN
TE_BLEND = 0.1  # chords of surface over which normals turn towards the wake's direction
BLEND_START = 0.02  # chords from the wall where grid lines start turning to the far field
SMOOTH = 1.0  # normal-smoothing window, as a multiple of the distance from the wall
MAX_SMOOTH = 1.0  # ... but never wider than this many chords


@dataclass(frozen=True)
class MeshLevel:
    name: str
    wall_spacing: float  # first cell height off the wall, chords
    growth: float  # ratio between neighbouring cells along a line
    le_spacing: float  # surface cell length at the leading edge, chords
    mid_spacing: float  # largest surface cell length
    te_spacing: float  # at the trailing edge (and the first wake cell)
    radius: float = 200.0  # domain size, chords (AirfRANS: 200)


LEVELS = {
    # Fast and rough: tests and smoke runs, not numbers anyone reads.
    "coarse": MeshLevel("coarse", 2e-6, 1.25, 0.004, 0.03, 0.004),
    # The live check (T's choice, 2026-12-23): ~70k cells, minutes on a laptop.
    "medium": MeshLevel("medium", 2e-6, 1.12, 0.001, 0.008, 0.001),
    # Close to AirfRANS's 250k-300k cells, for measuring what "medium" gives up.
    "fine": MeshLevel("fine", 2e-6, 1.06, 0.0005, 0.004, 0.0005),
}


# --- 1D distributions ----------------------------------------------------------------------
def two_sided(length: float, start: float, end: float, mid: float, growth: float) -> np.ndarray:
    """Node positions 0..length: cells grow by `growth` from `start` and from `end` up to `mid`,
    with cells of `mid` in between, then all scaled to fit `length` exactly."""
    left, right = [start], [end]
    while left[-1] * growth < mid:
        left.append(left[-1] * growth)
    while right[-1] * growth < mid:
        right.append(right[-1] * growth)
    rest = length - sum(left) - sum(right)
    sizes = np.array(left + [mid] * max(0, round(rest / mid)) + right[::-1])
    return np.concatenate([[0.0], np.cumsum(sizes)]) * (length / sizes.sum())


def growth_cells(length: float, first: float, growth: float) -> int:
    """How many cells, starting at `first` and growing by `growth`, cover `length`."""
    return max(1, round(math.log(1 + length * (growth - 1) / first) / math.log(growth)))


def geometric(length: float, first: float, n: int) -> np.ndarray:
    """n geometric cells starting at `first` and adding up to `length`: nodes 0..length."""
    if first * n >= length:
        return np.linspace(0.0, length, n + 1)
    lo, hi = 1.0 + 1e-12, 2.0
    while first * (hi**n - 1) / (hi - 1) < length:
        hi *= 1.5
    for _ in range(200):  # bisection on the growth factor
        q = (lo + hi) / 2
        if first * (q**n - 1) / (q - 1) < length:
            lo = q
        else:
            hi = q
    sizes = first * q ** np.arange(n)
    return np.concatenate([[0.0], np.cumsum(sizes)]) * (length / sizes.sum())


# --- the grid ------------------------------------------------------------------------------
@dataclass
class CGrid:
    xy: np.ndarray  # (ni, nj, 2) node positions
    n_wake: int  # cells along each wake half; airfoil cells are i in [n_wake, ni - 1 - n_wake)
    info: dict


def surface_nodes(foil: NacaAirfoil, level: MeshLevel) -> np.ndarray:
    """Surface nodes from the lower trailing edge round the nose to the upper trailing edge
    (decreasing u in naca.py's convention, the order the C-grid's i runs), by arc length."""
    u = np.linspace(0.0, 1.0, 40001)
    pts = foil.point(u)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    i_le, last = len(u) // 2, len(u) - 1  # u = 0.5 is the leading edge

    def side(a: int, b: int, start: float, end: float) -> np.ndarray:
        d = two_sided(s[a] - s[b], start, end, level.mid_spacing, level.growth)
        target = s[a] - d  # walking towards smaller u
        return np.column_stack([np.interp(target, s, pts[:, 0]), np.interp(target, s, pts[:, 1])])

    lower = side(last, i_le, level.te_spacing, level.le_spacing)  # TE -> LE
    upper = side(i_le, 0, level.le_spacing, level.te_spacing)  # LE -> TE
    return np.concatenate([lower, upper[1:]])


def build_grid(foil: NacaAirfoil, level: MeshLevel) -> CGrid:
    r = level.radius
    surf = surface_nodes(foil, level)
    te = surf[0].copy()
    n_surf_cells = len(surf) - 1

    # Wake line, first cell te_spacing at the trailing edge.
    n_wake = growth_cells(r, level.te_spacing, level.growth)
    wake_x = te[0] + geometric(r, level.te_spacing, n_wake)  # TE -> outlet
    wake_lo = np.column_stack([wake_x[::-1], np.full(n_wake + 1, te[1])])  # outlet -> TE
    wake_up = wake_lo[::-1]

    inner = np.concatenate([wake_lo[:-1], surf, wake_up[1:]])  # (ni, 2)
    ni = len(inner)
    i0, i1 = n_wake, n_wake + n_surf_cells  # the surface is nodes i0..i1, both at the TE

    # Outward normals: i runs clockwise round the airfoil (upper surface towards +x), so the
    # outward normal is the tangent turned counter-clockwise.
    tangent = np.gradient(inner, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
    normal[:i0] = (0.0, -1.0)  # lower wake: straight down
    normal[i1 + 1 :] = (0.0, 1.0)  # upper wake: straight up
    for i, nb, wake_dir in ((i0, i0 + 1, (0.0, -1.0)), (i1, i1 - 1, (0.0, 1.0))):
        t = inner[nb] - inner[i]  # trailing edge: bisect the surface normal and the wake's
        t /= np.linalg.norm(t)
        n_side = np.array([-t[1], t[0]]) if i == i0 else np.array([t[1], -t[0]])
        b = n_side + np.array(wake_dir)
        normal[i] = b / np.linalg.norm(b)
    # Near the trailing edge, turn the surface normals gradually towards the wake's vertical
    # lines: the surface normals there lean downstream, and left alone the lines from the last
    # surface nodes cross the first wake lines a few chords out.
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(surf, axis=0), axis=1))])
    from_te = np.minimum(arc, arc[-1] - arc)  # arc length to the nearer trailing edge
    w = np.clip(from_te / TE_BLEND, 0.0, 1.0)
    w = w * w * (3 - 2 * w)  # smoothstep
    vertical = np.where((arc < arc[-1] / 2)[:, None], [0.0, -1.0], [0.0, 1.0])
    blended = w[:, None] * normal[i0 : i1 + 1] + (1 - w[:, None]) * vertical
    normal[i0 : i1 + 1] = blended / np.linalg.norm(blended, axis=1, keepdims=True)

    # Far-field partner of every inner node.
    # The far field gets cells of roughly even size: the half circle is shared out half by
    # the surface nodes' arc-length fraction and half by their index, so the tiny cells at the
    # leading and trailing edges don't become thin slivers 200 chords out; along y = +-R the
    # wake's far ends start at the circle's spacing and grow to the outlet.
    outer = np.empty_like(inner)
    frac = 0.5 * arc / arc[-1] + 0.5 * np.linspace(0.0, 1.0, len(arc))
    phi = -math.pi / 2 - math.pi * frac  # down, through upstream, to up
    outer[i0 : i1 + 1] = np.column_stack([te[0] + r * np.cos(phi), te[1] + r * np.sin(phi)])
    far_x = te[0] + geometric(r, math.pi * r / n_surf_cells, n_wake)  # TE -> outlet
    outer[:i0] = np.column_stack([far_x[::-1][:-1], np.full(i0, te[1] - r)])
    outer[i1 + 1 :] = np.column_stack([far_x[1:], np.full(ni - i1 - 1, te[1] + r)])

    # Lines: geometric from wall_spacing, the same number of cells on every line. They are
    # marched out from the wall. At distance d a line follows the wall normals smoothed along
    # the surface over a window of SMOOTH * d (so neighbouring lines can't converge faster than
    # they separate, which is what keeps lines off each other where the surface is concave or
    # meets the wake), turning (evenly in log distance from BLEND_START chords) towards its
    # far-field point. A last correction, growing as (d/L)^2, lands every line on that point.
    n_radial = growth_cells(r, level.wall_spacing, level.growth)
    length = np.linalg.norm(outer - inner, axis=1)
    # Every line gets the same spacing near the wall (and the wake cut), stretched only far out
    # to end on its own far-field point. Where cells are 1e4-1e7 times longer than thick (along
    # the wake), neighbouring lines must have identical heights: a 0.1% difference makes the
    # cell a trapezoid whose centroid sits off its neighbour's, the faces between them look
    # ~90 deg non-orthogonal to OpenFOAM, and SIMPLE diverged there.
    d_ref = geometric(r, level.wall_spacing, n_radial)
    stretch = (d_ref / r) ** 2
    d = d_ref[None, :] * (1 + (length[:, None] / r - 1) * stretch[None, :])  # (ni, nj)
    s_arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(inner, axis=0), axis=1))])
    gap = s_arc[:, None] - s_arc[None, :]
    xy = np.empty((ni, n_radial + 1, 2))
    xy[:, 0] = inner
    pos = inner.copy()
    for j in range(1, n_radial + 1):
        sigma = np.clip(SMOOTH * d[:, j - 1], 1e-12, MAX_SMOOTH)[:, None]
        kernel = np.exp(-0.5 * (gap / sigma) ** 2)
        smooth = kernel @ normal
        smooth /= np.linalg.norm(smooth, axis=1, keepdims=True)
        to_outer = outer - pos
        to_outer /= np.maximum(np.linalg.norm(to_outer, axis=1, keepdims=True), 1e-300)
        w = np.clip(
            np.log(np.maximum(d[:, j], BLEND_START) / BLEND_START) / np.log(length / BLEND_START),
            0.0,
            1.0,
        )[:, None]
        direction = (1 - w) * smooth + w * to_outer
        direction /= np.linalg.norm(direction, axis=1, keepdims=True)
        pos = pos + (d[:, j] - d[:, j - 1])[:, None] * direction
        xy[:, j] = pos
    t = (d / length[:, None])[:, :, None]
    xy += t * t * (outer - xy[:, -1])[:, None, :]
    xy[:, 0] = inner  # exact, so the wake halves meet node for node

    info = {
        "level": level.name,
        "cells": (ni - 1) * n_radial,
        "surface_cells": n_surf_cells,
        "wake_cells": n_wake,
        "radial_cells": n_radial,
        "wall_spacing": level.wall_spacing,
        "radius": r,
    }
    return CGrid(xy, n_wake, info)


# --- polyMesh ------------------------------------------------------------------------------
def write_polymesh(grid: CGrid, directory: Path) -> None:
    """Write constant/polyMesh (points, faces, owner, neighbour, boundary) for a C-grid.

    Patches: `airfoil` (wall), `freestream` (the whole outer boundary, as in AirfRANS) and
    `frontAndBack` (empty: the case is 2D). Internal faces are in upper-triangular order
    (sorted by owner, then neighbour), which OpenFOAM requires; every face's normal points
    from its owner to its neighbour, or out of the domain."""
    xy = grid.xy
    ni, nj = xy.shape[:2]
    i0, i1 = grid.n_wake, ni - 1 - grid.n_wake

    # Node numbers in the z = 0 plane; the upper wake's j = 0 nodes are the lower wake's.
    node = np.full((ni, nj), -1, dtype=np.int64)
    count = 0
    for i in range(ni):
        for j in range(nj):
            if j == 0 and i > i1:
                node[i, j] = node[ni - 1 - i, 0]
            else:
                node[i, j] = count
                count += 1
    n_pts = count
    pts2 = np.empty((n_pts, 2))
    pts2[node.ravel()] = xy.reshape(-1, 2)

    ncj = nj - 1

    def cell(i, j):
        return i * ncj + j

    n_cells = (ni - 1) * ncj
    centre = (0.25 * (xy[:-1, :-1] + xy[1:, :-1] + xy[:-1, 1:] + xy[1:, 1:])).reshape(-1, 2)

    def side_face(a, b, towards):
        """Face through the z-edges at nodes a and b, normal pointing towards `towards`."""
        e = pts2[b] - pts2[a]
        if np.dot((e[1], -e[0]), towards - 0.5 * (pts2[a] + pts2[b])) < 0:
            a, b = b, a
        return (int(a), int(b), int(b) + n_pts, int(a) + n_pts)

    def outward(a, b, c):
        mid = 0.5 * (pts2[a] + pts2[b])
        return side_face(a, b, 2 * mid - centre[c])

    internal, airfoil, freestream = [], [], []
    for i in range(ni - 1):
        for j in range(ncj):
            c = cell(i, j)
            if i + 1 < ni - 1:
                nb = cell(i + 1, j)
                internal.append((c, nb, side_face(node[i + 1, j], node[i + 1, j + 1], centre[nb])))
            if j + 1 < ncj:
                nb = cell(i, j + 1)
                internal.append((c, nb, side_face(node[i, j + 1], node[i + 1, j + 1], centre[nb])))
            else:
                freestream.append((c, outward(node[i, j + 1], node[i + 1, j + 1], c)))
            if j == 0 and i < i0:  # wake cut: the lower half owns the face
                nb = cell(ni - 2 - i, 0)
                internal.append((c, nb, side_face(node[i, 0], node[i + 1, 0], centre[nb])))
            elif j == 0 and i < i1:
                airfoil.append((c, outward(node[i, 0], node[i + 1, 0], c)))
    for i_face, i_cell in ((0, 0), (ni - 1, ni - 2)):  # outlet ends of the C
        for j in range(ncj):
            c = cell(i_cell, j)
            freestream.append((c, outward(node[i_face, j], node[i_face, j + 1], c)))
    internal.sort(key=lambda t: (t[0], t[1]))

    front_back = []
    for i in range(ni - 1):
        for j in range(ncj):
            q = [node[i, j], node[i + 1, j], node[i + 1, j + 1], node[i, j + 1]]
            p = pts2[q]
            area = np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])
            if area < 0:
                q = q[::-1]  # counter-clockwise seen from +z
            front_back.append((cell(i, j), tuple(int(v) for v in q[::-1])))  # z = 0: normal -z
            front_back.append((cell(i, j), tuple(int(v) + n_pts for v in q)))  # z = SPAN: +z

    faces = [f for _, _, f in internal]
    owner = [o for o, _, _ in internal]
    neighbour = [n for _, n, _ in internal]
    patches = []
    for name, kind, items in (
        ("airfoil", "wall", airfoil),
        ("freestream", "patch", freestream),
        ("frontAndBack", "empty", front_back),
    ):
        patches.append((name, kind, len(items), len(faces)))
        faces += [f for _, f in items]
        owner += [o for o, _ in items]

    mesh_dir = directory / "constant" / "polyMesh"
    mesh_dir.mkdir(parents=True, exist_ok=True)
    note = (
        f'note "nPoints:{2 * n_pts} nCells:{n_cells} nFaces:{len(faces)} '
        f'nInternalFaces:{len(internal)}";'
    )
    z0, z1 = np.zeros((n_pts, 1)), np.full((n_pts, 1), SPAN)
    points = np.vstack([np.hstack([pts2, z0]), np.hstack([pts2, z1])])
    _write_list(
        mesh_dir / "points",
        "vectorField",
        "points",
        note,
        (f"({x:.12g} {y:.12g} {z:.12g})" for x, y, z in points),
        len(points),
    )
    _write_list(
        mesh_dir / "faces",
        "faceList",
        "faces",
        note,
        (f"4({a} {b} {c} {d})" for a, b, c, d in faces),
        len(faces),
    )
    _write_list(mesh_dir / "owner", "labelList", "owner", note, map(str, owner), len(owner))
    _write_list(
        mesh_dir / "neighbour", "labelList", "neighbour", note, map(str, neighbour), len(neighbour)
    )
    body = [f"{len(patches)}", "("]
    for name, kind, n, start in patches:
        group = "\n        inGroups 1(wall);" if kind == "wall" else ""
        body.append(
            f"    {name}\n    {{\n        type {kind};{group}\n"
            f"        nFaces {n};\n        startFace {start};\n    }}"
        )
    body.append(")")
    (mesh_dir / "boundary").write_text(
        HEADER.format(cls="polyBoundaryMesh", obj="boundary", note="") + "\n".join(body) + "\n"
    )


def _write_list(path: Path, cls: str, obj: str, note: str, items, n: int) -> None:
    with path.open("w") as f:
        f.write(HEADER.format(cls=cls, obj=obj, note=note))
        f.write(f"{n}\n(\n")
        for item in items:
            f.write(item)
            f.write("\n")
        f.write(")\n")


HEADER = """FoamFile
{{
    version 2.0;
    format ascii;
    class {cls};
    {note}
    object {obj};
}}
"""
