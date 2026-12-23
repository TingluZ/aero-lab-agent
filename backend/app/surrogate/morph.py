"""A point cloud for a new airfoil, made by morphing a real AirfRANS mesh onto it.

Why morph instead of mesh from scratch: the GNN never sees cells, only points and their
8 nearest neighbours. Its receptive field is "4 hops of k-NN", so what it learned depends on
how densely points are packed at each distance from the wall (very fine in the boundary layer,
coarse far away). A new mesher would have to reproduce that density pattern exactly; a morph
of a real AirfRANS mesh inherits it for free.

How a point moves. For every point p of the template mesh:
1. find its foot on the template airfoil: the nearest surface point, at parameter u (naca.py);
2. write p in that foot's local frame: a tangential and a normal offset (t, n). Near the wall
   t is ~0 and n is the wall distance; behind the trailing edge t is not 0 (the wake fan);
3. rebuild the point on the new airfoil: new_foot(u) + t * new_tangent(u) + n * new_normal(u).

Near the wall this is exact: a point 1e-5 chord off the template's surface ends up 1e-5 chord
off the new surface, so the boundary-layer resolution is kept. Far from the airfoil the move is
faded out with w(d) = exp(-(d / FADE)^2), so the outer mesh and the domain box stay put and
points can't fold over each other where feet are ambiguous (the medial axis). Afterwards the
wall distance is recomputed exactly against the new outline (in the boundary layer the
template's own value is kept, see NEAR_WALL), the surface normals are set from the new
shape, and any point that ended up inside the airfoil is dropped (counted in `meta`).
"""

from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree

from app.surrogate.gnn import TemplateCase
from app.surrogate.naca import NacaAirfoil, from_airfrans_name

FADE = 0.5  # chord lengths; e^-1 of the displacement left at half a chord from the wall
DENSE = 20001  # outline samples used to locate feet and measure wall distance
NEAR_WALL = 0.02  # chord lengths: inside this, the template's wall distance is kept


@dataclass
class PointCloud:
    pos: np.ndarray  # (N, 2)
    sdf: np.ndarray  # (N,) wall distance, 0 on the surface, positive in the fluid
    normals: np.ndarray  # (N, 2) unit normals on surface points (AirfRANS convention), else 0
    surface: np.ndarray  # (N,) bool
    surface_u: np.ndarray  # (N,) surface parameter of each point's foot
    meta: dict = field(default_factory=dict)

    @property
    def surface_order(self) -> np.ndarray:
        """Indices of surface points ordered around the airfoil (counter-clockwise from TE)."""
        idx = np.flatnonzero(self.surface)
        return idx[np.argsort(self.surface_u[idx], kind="stable")]


class Outline:
    """A dense airfoil outline with tangents and outward normals, for foot-point queries."""

    def __init__(self, foil: NacaAirfoil, n: int = DENSE):
        self.foil = foil
        self.u, self.pts = foil.polyline(n)
        d = np.gradient(self.pts, self.u, axis=0)
        self.tangent = d / np.linalg.norm(d, axis=1, keepdims=True)
        # counter-clockwise traversal: outward (into the fluid) is the tangent turned clockwise
        self.outward = np.stack([self.tangent[:, 1], -self.tangent[:, 0]], axis=1)
        self.angle = np.unwrap(np.arctan2(self.tangent[:, 1], self.tangent[:, 0]))
        self.tree = cKDTree(self.pts)

    def foot(self, p: np.ndarray):
        """Nearest point on the outline polyline (not just the nearest vertex).

        Returns (u, foot point, unsigned distance, vertex index)."""
        _, i = self.tree.query(p, workers=-1)
        n = len(self.pts)
        best_d = np.full(len(p), np.inf)
        best_foot = np.zeros_like(p)
        best_u = np.zeros(len(p))
        for a_off in (-1, 0):  # the segments on either side of the nearest vertex
            a = np.clip(i + a_off, 0, n - 2)
            b = a + 1
            seg = self.pts[b] - self.pts[a]
            s = np.einsum("ij,ij->i", p - self.pts[a], seg) / np.einsum("ij,ij->i", seg, seg)
            s = np.clip(s, 0.0, 1.0)
            f = self.pts[a] + s[:, None] * seg
            d = np.linalg.norm(p - f, axis=1)
            better = d < best_d
            best_d[better], best_foot[better] = d[better], f[better]
            best_u[better] = (self.u[a] + s * (self.u[b] - self.u[a]))[better]
        return best_u, best_foot, best_d, i

    def frame_at(self, u: np.ndarray):
        """(point, tangent angle) at parameters u, interpolated on the dense outline."""
        pts = np.stack(
            [np.interp(u, self.u, self.pts[:, 0]), np.interp(u, self.u, self.pts[:, 1])], axis=1
        )
        return pts, np.interp(u, self.u, self.angle)

    def outward_at(self, u: np.ndarray) -> np.ndarray:
        _, ang = self.frame_at(u)
        return np.stack([np.sin(ang), -np.cos(ang)], axis=1)

    def is_inside(self, p: np.ndarray, foot=None) -> np.ndarray:
        """True for points inside the airfoil (behind the outward normal at their foot).
        `foot` can pass in the result of self.foot(p) when the caller already has it."""
        u, f, d, _ = foot if foot is not None else self.foot(p)
        side = np.einsum("ij,ij->i", p - f, self.outward_at(u))
        # the trailing edge is a corner shared by u = 0 and u = 1: a point there is inside
        # only if it is behind both the upper and the lower surface
        corner = (u <= self.u[1]) | (u >= self.u[-2])
        if corner.any():
            off = p[corner] - f[corner]
            both = np.maximum(off @ self.outward[0], off @ self.outward[-1])
            side[corner] = both
        return (side < 0) & (d > 1e-12)


def template_foil(template: TemplateCase) -> NacaAirfoil:
    return from_airfrans_name(template.name)[0]


def template_fits(template: TemplateCase, tolerance: float = 1e-6) -> bool:
    """Does the outline rebuilt from the template's name match its mesh surface?

    Simulation names round the NACA parameters to 3 decimals. For most airfoils that moves the
    outline by ~1e-7 chord, but where the camber position is near 0 (NACA 1014, 4008, 2018 in
    the exported set) it moves it by ~1e-4: more than the first boundary-layer cells, so a morph
    would push those points into the airfoil. Such templates are skipped."""
    outline = Outline(template_foil(template))
    _, _, d, _ = outline.foot(template.pos[template.surface])
    return bool(d.max() < tolerance)


def morph(template: TemplateCase, target: NacaAirfoil) -> PointCloud:
    src = Outline(template_foil(template))
    dst = Outline(target)

    u, foot, dist, _ = src.foot(template.pos)
    _, src_angle = src.frame_at(u)
    dst_pts, dst_angle = dst.frame_at(u)
    rotation = dst_angle - src_angle
    # at the trailing edge, points above and below the wake line share one foot (u = 0 or 1):
    # turn both by the mean so the wake fan stays continuous across the line
    at_te = (u <= src.u[1]) | (u >= src.u[-2])
    te_rotation = 0.5 * ((dst.angle[0] - src.angle[0]) + (dst.angle[-1] - src.angle[-1]))
    rotation = np.where(at_te, te_rotation, rotation)

    offset = template.pos - foot
    c, s = np.cos(rotation), np.sin(rotation)
    moved = dst_pts + np.stack(
        [c * offset[:, 0] - s * offset[:, 1], s * offset[:, 0] + c * offset[:, 1]], axis=1
    )
    w = np.exp(-((dist / FADE) ** 2))[:, None]
    pos = w * moved + (1 - w) * template.pos
    pos[template.surface] = dst_pts[template.surface]  # surface nodes land exactly on it

    # exact wall distance and foot parameter on the new outline
    new_foot = dst.foot(pos)
    inside = dst.is_inside(pos, new_foot) & ~template.surface
    new_u, _, new_d, _ = (a.copy() for a in new_foot)
    surface = template.surface.copy()
    new_d[surface] = 0.0
    # In the boundary layer keep the template's own wall distance: the morph preserved the
    # normal offset, and AirfRANS measured it against its discretised surface, which differs
    # from the exact outline by ~1e-7 chord: a 1% difference for a first cell at 1e-5.
    near = dist < NEAR_WALL
    new_d[near & ~surface] = template.sdf[near & ~surface]
    new_u[surface] = u[surface]
    keep = ~inside

    normals = np.zeros_like(pos)
    normals[surface] = template_normal_sign(template, src, u) * dst.outward_at(u[surface])
    set_trailing_edge_normal(pos, normals, surface, u, dst)

    surface_err = float(np.max(dist[template.surface])) if template.surface.any() else 0.0
    return PointCloud(
        pos=pos[keep],
        sdf=new_d[keep],
        normals=normals[keep],
        surface=surface[keep],
        surface_u=new_u[keep],
        meta={
            "template_id": template.id,
            "template_airfoil": template_foil(template).code,
            "n_points": int(keep.sum()),
            "dropped_inside": int(inside.sum()),
            "template_surface_fit": surface_err,  # how well the analytic outline fits the mesh
            "max_surface_shift": float(np.max(np.linalg.norm(src.pts - dst.pts, axis=1))),
        },
    )


def set_trailing_edge_normal(pos, normals, surface, u, outline: Outline) -> None:
    """AirfRANS's normal at the sharp trailing edge is the bisector of its two neighbours'
    (checked on all 17 exported templates, to 1e-3); the outline's own normal there is
    one-sided, e.g. (-0.13, -0.99) where AirfRANS has (-1.00, 0.02). It is one point, but a
    GNN with a shape context max-pools over the surface, so that one point moved the context
    vector by ~20% and doubled the Cl error on morphed meshes. In place."""
    idx = np.flatnonzero(surface)
    if len(idx) < 3:
        return
    order = idx[np.argsort(u[idx], kind="stable")]
    k = int(np.argmin(np.linalg.norm(pos[order] - outline.pts[0], axis=1)))
    bisector = normals[order[k - 1]] + normals[order[(k + 1) % len(order)]]
    normals[order[k]] = bisector / np.linalg.norm(bisector)


def template_normal_sign(template: TemplateCase, outline: Outline, u: np.ndarray) -> float:
    """+1 if the template's surface normals point into the fluid, -1 if into the airfoil.

    AirfRANS documents its normals as pointing into the airfoil; read it off the data rather
    than trust that, since a flipped sign would silently feed the GNN the wrong input."""
    s = template.surface
    if not s.any() or not np.any(template.normals[s]):
        return -1.0
    dots = np.einsum("ij,ij->i", template.normals[s], outline.outward_at(u[s]))
    return 1.0 if np.median(dots) > 0 else -1.0
