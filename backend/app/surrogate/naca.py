"""NACA 4-digit airfoils: parse a code and evaluate the camber line.

NACA MPXX: M = max camber (% chord), P = its position (tenths of chord), XX = thickness (% chord).
Only 4-digit codes are supported for now (AirfRANS also has 5-digit; add when the mesher does).
"""

import re
from dataclasses import dataclass

import numpy as np

_CODE = re.compile(r"^\s*(?:naca)?\s*(\d{4})\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Naca4:
    m: float  # max camber, fraction of chord
    p: float  # position of max camber, fraction of chord
    t: float  # max thickness, fraction of chord

    @property
    def code(self) -> str:
        return f"NACA {round(self.m * 100)}{round(self.p * 10)}{round(self.t * 100):02d}"

    def camber_slope(self, x: np.ndarray) -> np.ndarray:
        """dy_c/dx of the mean camber line at chord positions x in [0, 1]."""
        x = np.asarray(x, dtype=float)
        if self.m == 0 or self.p == 0:
            return np.zeros_like(x)
        m, p = self.m, self.p
        front = 2 * m / p**2 * (p - x)
        back = 2 * m / (1 - p) ** 2 * (p - x)
        return np.where(x < p, front, back)


def parse_naca4(code: str) -> Naca4:
    match = _CODE.match(code)
    if not match:
        raise ValueError(f"Not a NACA 4-digit code: {code!r}")
    digits = match.group(1)
    m, p, t = int(digits[0]) / 100, int(digits[1]) / 10, int(digits[2:]) / 100
    if t == 0:
        raise ValueError(f"Zero thickness is not an airfoil: {code!r}")
    if (m == 0) != (p == 0):
        raise ValueError(f"Camber and its position must both be zero or both non-zero: {code!r}")
    return Naca4(m, p, t)
