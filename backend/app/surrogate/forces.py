"""Lift and drag coefficients from the fields on and next to the airfoil surface.

Force on the body per unit span, with kinematic pressure p and kinematic viscosity nu
(AirfRANS fields are divided by density, so coefficients need no density):

    F = -closed_integral(p * n ds) + closed_integral(tau_w ds)

n is the outward normal (into the fluid). tau_w = nu * du_t/dn is the wall shear, pointing
along the wall in the direction the fluid drags it. Lift is the component of F perpendicular to
the inflow, drag the component along it, both divided by 0.5 * U^2 * chord.

The pressure term uses the predicted pressure on the surface points, integrated segment by
segment around the closed outline (trapezoid rule). The shear term needs a velocity gradient at
the wall, which a point-cloud model doesn't give directly: it is fitted from the few points
nearest to each surface point, assuming u_t = (du_t/dn) * d in the viscous sublayer (AirfRANS
meshes put the first points at y+ ~ 1). That makes the friction part an estimate; both parts are
returned separately so the report can say how much of Cd is friction.

Models with a wall-shear output (forces-v3 on) predict tau_w itself; pass it as `shear` and the
friction part integrates that instead. The gradient fit divides a near-zero wall velocity by a
~2e-6 chord distance, so small velocity errors become large, sign-unstable friction; on the
AirfRANS test set the shear output's friction drag is ~70x closer to CFD (Cd_v MAE 0.00017 vs
0.012, airfrans-fno-gnn docs/drag-field-model.md).
"""

import math
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

NU = 1.56e-5  # kinematic viscosity of air, m^2/s (AirfRANS)


@dataclass
class Coefficients:
    cl: float
    cd: float
    cl_pressure: float
    cd_pressure: float
    cl_friction: float
    cd_friction: float

    def to_dict(self) -> dict:
        return {k: float(v) for k, v in self.__dict__.items()}


def integrate(
    pos: np.ndarray,
    sdf: np.ndarray,
    surface_order: np.ndarray,
    velocity: np.ndarray,
    pressure: np.ndarray,
    aoa_deg: float,
    u_inf: float,
    chord: float = 1.0,
    nu: float = NU,
    shear: np.ndarray | None = None,
    normals: np.ndarray | None = None,
) -> Coefficients:
    """shear: (N, 2) kinematic wall shear per point (only surface points are read), from a model
    with a wall-shear output; None fits it from the velocity next to the wall.

    normals: (N, 2) AirfRANS point normals (pointing into the airfoil). Given, each segment's
    pressure force uses the mean of its two end points' normals times its length, which is how
    AirfRANS's `force_coefficient` does it and so what forces-v3's drag loss and its published
    test errors are measured with. None uses the segment's own geometric normal. The two differ
    by ~0.0001 in Cd_p (about 1% of Cd): the AirfRANS rule is what the model was trained to.
    """
    ring = pos[surface_order]  # counter-clockwise, trailing edge first
    p_s = pressure[surface_order]
    nxt = np.roll(np.arange(len(ring)), -1)
    seg = ring[nxt] - ring
    length = np.linalg.norm(seg, axis=1)
    if normals is None:
        outward = np.stack([seg[:, 1], -seg[:, 0]], axis=1)  # |outward| = segment length
    else:
        n_pt = np.asarray(normals, np.float64)[surface_order]
        outward = -0.5 * (n_pt + n_pt[nxt]) * length[:, None]
    p_mid = 0.5 * (p_s + p_s[nxt])
    f_pressure = -(p_mid[:, None] * outward).sum(axis=0)

    if shear is None:
        tau = wall_shear(pos, sdf, surface_order, velocity, nu)
    else:
        tau = np.asarray(shear, np.float64)[surface_order]
    tau_mid = 0.5 * (tau + tau[nxt])
    f_friction = (tau_mid * length[:, None]).sum(axis=0)

    a = math.radians(aoa_deg)
    drag_dir = np.array([math.cos(a), math.sin(a)])
    lift_dir = np.array([-math.sin(a), math.cos(a)])
    q = 0.5 * u_inf**2 * chord
    clp, cdp = f_pressure @ lift_dir / q, f_pressure @ drag_dir / q
    clf, cdf = f_friction @ lift_dir / q, f_friction @ drag_dir / q
    return Coefficients(clp + clf, cdp + cdf, clp, cdp, clf, cdf)


def wall_shear(pos, sdf, surface_order, velocity, nu=NU, k=6) -> np.ndarray:
    """Kinematic wall shear vector at each ordered surface point, shape (n_surface, 2)."""
    fluid = np.flatnonzero(sdf > 0)
    ring = pos[surface_order]
    if len(fluid) < k:  # no near-wall points to fit: pressure only
        return np.zeros_like(ring)
    tangent = np.roll(ring, -1, axis=0) - np.roll(ring, 1, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-30)
    _, nb = cKDTree(pos[fluid]).query(ring, k=k)
    nb = fluid[nb]  # (n_surface, k)
    d = sdf[nb]
    # only the innermost points: those within 3x the closest one's wall distance
    use = d <= 3 * d.min(axis=1, keepdims=True)
    u_t = np.einsum("skc,sc->sk", velocity[nb], tangent)  # tangential velocity
    slope = (np.where(use, u_t * d, 0).sum(axis=1)) / np.maximum(
        np.where(use, d * d, 0).sum(axis=1), 1e-300
    )
    return nu * slope[:, None] * tangent


def pressure_coefficient(pressure: np.ndarray, u_inf: float) -> np.ndarray:
    """Cp = p / (0.5 U^2), with AirfRANS's reference pressure 0 at the outlet."""
    return pressure / (0.5 * u_inf**2)
