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
) -> Coefficients:
    ring = pos[surface_order]  # counter-clockwise, trailing edge first
    p_s = pressure[surface_order]
    nxt = np.roll(np.arange(len(ring)), -1)
    seg = ring[nxt] - ring
    length = np.linalg.norm(seg, axis=1)
    outward = np.stack([seg[:, 1], -seg[:, 0]], axis=1)  # |outward| = segment length
    p_mid = 0.5 * (p_s + p_s[nxt])
    f_pressure = -(p_mid[:, None] * outward).sum(axis=0)

    tau = wall_shear(pos, sdf, surface_order, velocity, nu)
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
