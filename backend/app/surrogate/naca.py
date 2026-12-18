"""NACA 4- and 5-digit airfoils: parse a code, evaluate the camber line, build the surface.

The formulas follow the generator AirfRANS used to build its dataset (airfrans.naca_generator,
Bonnet et al. 2022), so a "NACA 2412" here is the same shape the GNN was trained on:
- closed trailing edge (thickness coefficient -0.1036 instead of -0.1015),
- camber line applied by rotating the thickness perpendicular to it (x_u = x - y_t sin(theta)).

4-digit MPXX: M = max camber (% chord), P = its position (tenths of chord), XX = thickness.
5-digit LPQXX: L = design lift coefficient x 20/3, P = camber position (x 1/20 chord),
Q = 0 normal or 1 reflex camber, XX = thickness. NACA 23012: Cl_design 0.3, camber at 15% chord.

AirfRANS samples M, P, L and XX continuously, so `NacaAirfoil.params` are floats. A user types
integer digits; the training set (`airfrans_train.json`) holds the continuous values.

Surface parameter u in [0, 1]: 0 at the trailing edge, along the upper surface to the leading
edge at u = 0.5, back along the lower surface to the trailing edge at u = 1. That traversal is
counter-clockwise, and u is cosine-spaced in x, so equal steps in u cluster at the leading edge
where curvature is highest.
"""

import math
import re
from dataclasses import dataclass
from functools import cached_property

import numpy as np

_CODE = re.compile(r"^\s*(?:naca)?\s*-?\s*(\d{4,5})\s*$", re.IGNORECASE)
_TE_CLOSED = -0.1036


@dataclass(frozen=True)
class NacaAirfoil:
    family: str  # "4" or "5"
    params: tuple[float, ...]  # 4-digit: (M, P, XX); 5-digit: (L, P, Q, XX), AirfRANS units

    @property
    def code(self) -> str:
        digits = "".join(str(round(v)) for v in self.params[:-1])
        return f"NACA {digits}{round(self.params[-1]):02d}"

    @property
    def t(self) -> float:
        """Max thickness, fraction of chord."""
        return self.params[-1] / 100

    @property
    def reflex(self) -> bool:
        return self.family == "5" and self.params[2] == 1

    # --- camber line --------------------------------------------------------------------------
    def camber(self, x) -> tuple[np.ndarray, np.ndarray]:
        """(y_c, dy_c/dx) of the mean camber line at chord positions x in [0, 1]."""
        x = np.asarray(x, dtype=float)
        if self.family == "4":
            return _camber4(self.params[0] / 100, self.params[1] / 10, x)
        return _camber5(*self.params[:3], x)

    def camber_slope(self, x) -> np.ndarray:
        return self.camber(x)[1]

    def thickness(self, x) -> np.ndarray:
        """Half-thickness y_t at chord positions x."""
        x = np.asarray(x, dtype=float)
        return (
            5
            * self.t
            * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3 + _TE_CLOSED * x**4)
        )

    # --- surface ------------------------------------------------------------------------------
    def point(self, u) -> np.ndarray:
        """Surface points at parameters u (see module docstring), shape (len(u), 2)."""
        u = np.asarray(u, dtype=float)
        upper = u <= 0.5
        beta = np.where(upper, math.pi * (1 - 2 * u), math.pi * (2 * u - 1))
        x = (1 - np.cos(beta)) / 2
        yc, dyc = self.camber(x)
        yt = self.thickness(x)
        theta = np.arctan(dyc)
        sign = np.where(upper, 1.0, -1.0)
        return np.stack([x - sign * yt * np.sin(theta), yc + sign * yt * np.cos(theta)], axis=-1)

    def polyline(self, n: int = 20001) -> tuple[np.ndarray, np.ndarray]:
        """(u, points): a dense closed outline, first and last point both at the trailing edge."""
        u = np.linspace(0.0, 1.0, n)
        return u, self.point(u)

    @cached_property
    def area(self) -> float:
        _, pts = self.polyline(4001)
        x, y = pts[:, 0], pts[:, 1]
        return 0.5 * float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]))

    # --- shape descriptor for the novelty check ------------------------------------------------
    def descriptor(self) -> np.ndarray:
        """[max camber, its x position, camber at 85% chord, thickness], fractions of chord.

        Comparable across both families: a 5-digit and a 4-digit airfoil with the same numbers
        here look alike to the GNN. Camber at 85% picks up the 5-digit reflex trailing edge.
        """
        x = np.linspace(0, 1, 401)
        yc, _ = self.camber(x)
        i = int(np.argmax(np.abs(yc)))
        max_camber = float(yc[i])
        position = float(x[i]) if abs(max_camber) > 1e-9 else 0.0
        return np.array([max_camber, position, float(self.camber([0.85])[0][0]), self.t])


def _camber4(m: float, p: float, x: np.ndarray):
    yc, dyc = np.zeros_like(x), np.zeros_like(x)
    if m == 0 or p == 0:
        return yc, dyc
    front = x < p
    yc[front] = m / p**2 * (2 * p * x[front] - x[front] ** 2)
    dyc[front] = 2 * m / p**2 * (p - x[front])
    back = ~front
    yc[back] = m / (1 - p) ** 2 * ((1 - 2 * p) + 2 * p * x[back] - x[back] ** 2)
    dyc[back] = 2 * m / (1 - p) ** 2 * (p - x[back])
    return yc, dyc


def _camber5(lift: float, pos: float, q: float, x: np.ndarray):
    """AirfRANS's generalised 5-digit camber line: r is solved from the camber position."""
    cl, xf = 3 / 20 * lift, pos / 20
    r = 0.5  # Newton on r (1 - sqrt(r/3)) = xf
    for _ in range(100):
        step = (r * (1 - math.sqrt(r / 3)) - xf) / (1 - 1.5 * math.sqrt(r / 3))
        r_new = max(r - step, 0.0)
        if abs(r_new - r) < 1e-15:
            break
        r = r_new
    big_q = (3 * r - 7 * r**2 + 8 * r**3 - 4 * r**4) / math.sqrt(r * (1 - r)) - 1.5 * (
        1 - 2 * r
    ) * (math.pi / 2 - math.asin(1 - 2 * r))
    k1 = cl / big_q
    yc, dyc = np.zeros_like(x), np.zeros_like(x)
    front, back = x <= r, x > r
    if q == 0:
        xf_ = x[front]
        yc[front] = k1 * (xf_**3 - 3 * r * xf_**2 + r**2 * (3 - r) * xf_)
        dyc[front] = k1 * (3 * xf_**2 - 6 * r * xf_ + r**2 * (3 - r))
        yc[back] = k1 * r**3 * (1 - x[back])
        dyc[back] = -k1 * r**3
    else:
        k = (3 * (r - xf) ** 2 - r**3) / (1 - r) ** 3
        xa, xb = x[front], x[back]
        yc[front] = k1 * ((xa - r) ** 3 - k * (1 - r) ** 3 * xa - r**3 * xa + r**3)
        dyc[front] = k1 * (3 * (xa - r) ** 2 - k * (1 - r) ** 3 - r**3)
        yc[back] = k1 * (k * (xb - r) ** 3 - k * (1 - r) ** 3 * xb - r**3 * xb + r**3)
        dyc[back] = k1 * (3 * k * (xb - r) ** 2 - k * (1 - r) ** 3 - r**3)
    return yc, dyc


def parse_naca(code: str) -> NacaAirfoil:
    """'NACA 2412', 'naca23012', '0012' -> NacaAirfoil. Raises ValueError for anything else."""
    match = _CODE.match(code or "")
    if not match:
        raise ValueError(f"Not a NACA 4- or 5-digit code: {code!r}")
    digits = match.group(1)
    thickness = int(digits[-2:])
    if thickness == 0:
        raise ValueError(f"Zero thickness is not an airfoil: {code!r}")
    if len(digits) == 4:
        m, p = int(digits[0]), int(digits[1])
        if (m == 0) != (p == 0):
            raise ValueError(
                f"Camber and its position must both be zero or both non-zero: {code!r}"
            )
        return NacaAirfoil("4", (float(m), float(p), float(thickness)))
    lift, pos, q = int(digits[0]), int(digits[1]), int(digits[2])
    if q not in (0, 1):
        raise ValueError(f"The third digit of a 5-digit code must be 0 or 1 (reflex): {code!r}")
    if pos == 0:
        raise ValueError(f"The camber position digit of a 5-digit code can't be 0: {code!r}")
    return NacaAirfoil("5", (float(lift), float(pos), float(q), float(thickness)))


def from_airfrans_name(name: str) -> tuple[NacaAirfoil, float, float]:
    """'airFoil2D_SST_<u>_<aoa>_<params...>' -> (airfoil, u_inf m/s, aoa degrees)."""
    parts = name.split("_")
    u_inf, aoa = float(parts[2]), float(parts[3])
    params = tuple(float(v) for v in parts[4:])
    if len(params) == 3:
        return NacaAirfoil("4", params), u_inf, aoa
    if len(params) == 4:
        return NacaAirfoil("5", params), u_inf, aoa
    raise ValueError(f"Not an AirfRANS simulation name: {name!r}")
