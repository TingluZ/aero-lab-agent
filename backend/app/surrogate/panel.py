"""Potential-flow pressure around an airfoil (Hess-Smith panel method), an input of forces-v3.

Why the GNN needs it. Pressure drag is a small difference of large numbers: the front and the
back of the airfoil push almost equally hard, so a surface pressure 2% off can flip its sign.
Most of that pressure is inviscid. forces-v3 is given the potential-flow Cp at every mesh point
as an extra input and learns only the correction (boundary layer, wake, separation); its
pressure output is that correction, and the serving code adds 0.5 U^2 Cp_inv back
(airfrans-fno-gnn `src/afrans/panel.py`, `inference.predict`). The model saw exactly this
solution in training, so this module follows that one formula for formula; tests/test_panel.py
checks it on a NACA 0012 and a 2412 and against values written by the training code.

The method (Hess & Smith 1967). The outline is cut into n straight panels. Panel j carries a
source sheet of strength sigma_j; every panel carries the same vortex strength gamma. n
equations say no flow goes through the wall at each panel's midpoint; one more, the Kutta
condition, says the flow leaves the sharp trailing edge smoothly (the tangential velocities on
the two trailing-edge panels cancel). Surface Cp = 1 - (V_t / U)^2, elsewhere 1 - |V|^2 / U^2.

The outline must run clockwise from the trailing edge (TE -> lower -> LE -> upper), so that the
outside of every panel is on its left. The opposite order puts "outside" inside the airfoil.

What is different from the training code: superposition. The problem is linear in the
freestream vector (cos a, sin a): the boundary conditions' right-hand sides are, so the
strengths are, so the velocity everywhere is. Solving once for a unit flow along x and once along
y gives every angle as V(a) = cos(a) V_x + sin(a) V_y. The expensive part, the induced velocity
of ~1000 panels at ~180,000 mesh points (~10 s), then runs once per mesh, not once per request;
a new angle on a cached mesh costs one multiply-add per point.

Induced velocity of one panel in its own frame (x' along it from start A to end B, y' along the
outward normal), unit strength; r_A, r_B are the distances to the ends, beta the angle the panel
subtends at the point (pi just outside its middle):

    source:  u' = ln(r_A / r_B) / 2 pi        v' = beta / 2 pi
    vortex:  u' = -beta / 2 pi                v' = ln(r_A / r_B) / 2 pi
"""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

TWO_PI = 2 * np.pi


def signed_area(xy: np.ndarray) -> float:
    """Shoelace formula: > 0 for a counter-clockwise outline."""
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def clockwise_from_te(xy: np.ndarray) -> np.ndarray:
    """Indices that put a closed outline (in either direction) clockwise, starting at the
    trailing edge (the point with the largest x), as the panel method needs."""
    n = len(xy)
    start = int(np.argmax(xy[:, 0]))
    order = (start + np.arange(n)) % n
    if signed_area(xy[order]) > 0:  # counter-clockwise: walk the other way
        order = np.r_[order[0], order[1:][::-1]]
    return order


def _subtended(rel_a: np.ndarray, rel_b: np.ndarray) -> np.ndarray:
    """Signed angle from (P - A) to (P - B): positive on the outward side."""
    cross = rel_a[..., 0] * rel_b[..., 1] - rel_a[..., 1] * rel_b[..., 0]
    dot = rel_a[..., 0] * rel_b[..., 0] + rel_a[..., 1] * rel_b[..., 1]
    return np.arctan2(cross, dot)


class Panels:
    """A closed clockwise outline cut into straight panels: panel j runs from node j to j + 1."""

    def __init__(self, xy: np.ndarray):
        xy = np.asarray(xy, float)
        if signed_area(xy) > 0:
            raise ValueError("outline must be clockwise (TE -> lower -> LE -> upper)")
        self.nodes = xy
        self.a = xy
        self.b = np.roll(xy, -1, axis=0)
        d = self.b - self.a
        self.length = np.hypot(d[:, 0], d[:, 1])
        self.t = d / self.length[:, None]  # unit tangent
        self.n = np.stack([-self.t[:, 1], self.t[:, 0]], axis=1)  # outward for clockwise
        self.mid = 0.5 * (self.a + self.b)

    def __len__(self) -> int:
        return len(self.length)

    def geometry(self, p: np.ndarray, self_panel: np.ndarray | None = None):
        """(log(r_A / r_B), beta) of every panel at points p: each (m, n_panels).

        self_panel: for collocation points, the panel each one is the midpoint of; their own-panel
        terms take the limit from outside (beta = pi, log = 0)."""
        rel_a = p[:, None, :] - self.a[None]
        rel_b = p[:, None, :] - self.b[None]
        beta = _subtended(rel_a, rel_b)
        log = 0.5 * np.log((rel_a**2).sum(-1) / (rel_b**2).sum(-1))
        if self_panel is not None:
            rows = np.arange(len(p))
            beta[rows, self_panel] = np.pi
            log[rows, self_panel] = 0.0
        return log, beta


@dataclass
class UnitFlows:
    """The solved flow for unit freestreams along x and along y; any angle is a combination.

    sigma, gamma: strengths, column 0 for the x flow, column 1 for the y flow.
    """

    panels: Panels
    sigma: np.ndarray  # (n_panels, 2)
    gamma: np.ndarray  # (2,)

    def _velocity(self, log, beta) -> tuple[np.ndarray, np.ndarray]:
        """Panel geometry at m points -> velocity there for the x and the y unit flows, (m, 2)
        each. Per panel, in its own frame, u' = (sigma ln - gamma beta) / 2pi and
        v' = (sigma beta + gamma ln) / 2pi; rotated to the global frame and summed over panels
        that is two (m, n) @ (n, 6) products for both flows together."""
        pan, sx, sy = self.panels, self.sigma[:, :1], self.sigma[:, 1:]
        a = log @ np.hstack([sx * pan.t, sy * pan.t, pan.n]) / TWO_PI  # (m, 6)
        b = beta @ np.hstack([sx * pan.n, sy * pan.n, pan.t]) / TWO_PI
        gx, gy = self.gamma
        vx = np.array([1.0, 0.0]) + a[:, 0:2] + b[:, 0:2] + gx * (a[:, 4:6] - b[:, 4:6])
        vy = np.array([0.0, 1.0]) + a[:, 2:4] + b[:, 2:4] + gy * (a[:, 4:6] - b[:, 4:6])
        return vx, vy

    def velocity(self, p: np.ndarray, chunk: int = 2048) -> tuple[np.ndarray, np.ndarray]:
        """Points off the wall (m, 2) -> (V_x, V_y), each (m, 2): the velocity / U there for a
        unit freestream along x and along y. The expensive call (the log and arctan of every
        point-panel pair); chunks run on a few threads (NumPy releases the GIL), and the result
        is cached per mesh."""
        p = np.asarray(p, float)
        vx, vy = np.empty_like(p), np.empty_like(p)

        def work(i):
            vx[i : i + chunk], vy[i : i + chunk] = self._velocity(
                *self.panels.geometry(p[i : i + chunk])
            )

        with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
            list(pool.map(work, range(0, len(p), chunk)))
        return vx, vy

    def surface_tangential(self) -> tuple[np.ndarray, np.ndarray]:
        """Tangential velocity / U at the panel midpoints, x and y unit flows: (n,) each."""
        pan = self.panels
        log, beta = pan.geometry(pan.mid, self_panel=np.arange(len(pan)))
        vx, vy = self._velocity(log, beta)
        return (vx * pan.t).sum(-1), (vy * pan.t).sum(-1)


def solve(xy: np.ndarray) -> UnitFlows:
    """Clockwise outline (n, 2), trailing edge first -> the two unit-freestream solutions."""
    panels = Panels(xy)
    n = len(panels)
    log, beta = panels.geometry(panels.mid, self_panel=np.arange(n))
    # velocity at midpoint i from unit sources / the unit vortex on panel j, global frame
    src = (log[..., None] * panels.t[None] + beta[..., None] * panels.n[None]) / TWO_PI
    vtx = (-beta[..., None] * panels.t[None] + log[..., None] * panels.n[None]) / TWO_PI

    a = np.zeros((n + 1, n + 1))
    a[:n, :n] = (src * panels.n[:, None]).sum(-1)  # no flow through the wall
    a[:n, n] = (vtx * panels.n[:, None]).sum(-1).sum(1)
    at_s = (src * panels.t[:, None]).sum(-1)  # Kutta: trailing-edge tangential velocities cancel
    at_v = (vtx * panels.t[:, None]).sum(-1).sum(1)
    a[n, :n] = at_s[0] + at_s[-1]
    a[n, n] = at_v[0] + at_v[-1]

    rhs = np.zeros((n + 1, 2))
    for k, v_inf in enumerate((np.array([1.0, 0.0]), np.array([0.0, 1.0]))):
        rhs[:n, k] = -panels.n @ v_inf
        rhs[n, k] = -(panels.t[0] + panels.t[-1]) @ v_inf
    x = np.linalg.solve(a, rhs)
    return UnitFlows(panels, x[:n], x[n])


@dataclass
class PanelField:
    """Potential flow around one mesh, ready for any angle: what GnnPredictor caches per mesh.

    node_idx: mesh points that are outline nodes, and which node each one is; they take the mean
    Cp of the node's two panels (the induced-velocity formulas are singular on a panel end).
    Every other point has its own unit-flow velocities.
    """

    flows: UnitFlows
    vt_x: np.ndarray  # (n_panels,) surface tangential velocity, unit x flow
    vt_y: np.ndarray
    on_node: np.ndarray  # (N,) bool
    node_of: np.ndarray  # (N,) outline node index for on_node points
    v_x: np.ndarray  # (N_off, 2) velocity at the other points, unit x flow
    v_y: np.ndarray

    def surface_cp(self, aoa_rad: float) -> np.ndarray:
        """Cp at the panel midpoints."""
        vt = np.cos(aoa_rad) * self.vt_x + np.sin(aoa_rad) * self.vt_y
        return 1.0 - vt**2

    def cp(self, aoa_rad: float) -> np.ndarray:
        """(N,) potential-flow Cp at every mesh point at this angle of attack."""
        cp_mid = self.surface_cp(aoa_rad)
        node_cp = 0.5 * (cp_mid + np.roll(cp_mid, 1))  # node j joins panels j - 1 and j
        out = np.empty(len(self.on_node))
        out[self.on_node] = node_cp[self.node_of[self.on_node]]
        v = np.cos(aoa_rad) * self.v_x + np.sin(aoa_rad) * self.v_y
        out[~self.on_node] = 1.0 - (v**2).sum(-1)
        return out

    def forces(self, aoa_rad: float) -> tuple[float, float]:
        """(Cl, Cd) of the potential flow, unit chord; Cd ~ 0 (d'Alembert)."""
        pan = self.flows.panels
        f = -(self.surface_cp(aoa_rad)[:, None] * pan.n * pan.length[:, None]).sum(0)
        lift = np.array([-np.sin(aoa_rad), np.cos(aoa_rad)])
        drag = np.array([np.cos(aoa_rad), np.sin(aoa_rad)])
        return float(f @ lift), float(f @ drag)


def panel_field(outline: np.ndarray, pos: np.ndarray, near: float = 1e-9) -> PanelField:
    """Clockwise outline from the TE (n, 2) + every mesh point (N, 2) -> a PanelField.

    Points within `near` of an outline node are that node (on AirfRANS meshes and morphed ones the
    surface points are exactly the outline's nodes)."""
    flows = solve(outline)
    vt_x, vt_y = flows.surface_tangential()
    dist, node_of = cKDTree(flows.panels.nodes).query(pos)
    on_node = dist < near
    v_x, v_y = flows.velocity(pos[~on_node])
    return PanelField(flows, vt_x, vt_y, on_node, node_of, v_x, v_y)
