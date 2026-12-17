"""The surrogate behind one small interface, so the rest of the app doesn't care which model runs.

Today: ThinAirfoilPredictor, an analytic placeholder (thin-airfoil theory + flat-plate friction).
It is NOT the product's surrogate. It exists so the API, database, agent and evals can be built
and tested before the GNN serving code (airfrans-fno-gnn PR #5) is merged. It also stays useful
afterwards as a classical baseline: "how much better than a textbook formula is the GNN?"

Later: GnnPredictor wraps afrans.inference.predict_case and integrates the surface fields to get
Cl and Cd. Adding it means one new class and one line in get_predictor().
"""

import math
import time
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from app.surrogate.envelope import CHORD, NU
from app.surrogate.naca import parse_naca4


@dataclass(frozen=True)
class CaseInput:
    airfoil: str  # e.g. "NACA 2412"
    aoa_deg: float
    u_inf: float  # m/s


@dataclass
class Prediction:
    cl: float
    cd: float
    source: str  # which predictor produced it
    fields_path: str | None = None  # where field arrays are stored, when a model produces them
    meta: dict = field(default_factory=dict)


class Predictor(Protocol):
    name: str

    def predict(self, case: CaseInput) -> Prediction: ...


class ThinAirfoilPredictor:
    """Textbook estimate, valid only for attached flow at small angles (no stall).

    Lift: Cl = 2*pi*(alpha - alpha_L0), alpha_L0 from the camber line (thin-airfoil theory).
    Drag: two-sided turbulent flat-plate friction, Cf = 0.074 Re^-0.2, times a thickness form
          factor 1 + 2(t/c) + 100(t/c)^4 (Raymer). Ignores pressure drag growth with angle.
    """

    name = "thin-airfoil"

    def predict(self, case: CaseInput) -> Prediction:
        start = time.perf_counter()
        foil = parse_naca4(case.airfoil)
        alpha = math.radians(case.aoa_deg)
        cl = 2 * math.pi * (alpha - self.zero_lift_angle(foil))
        reynolds = case.u_inf * CHORD / NU
        cf = 0.074 * reynolds**-0.2
        form_factor = 1 + 2 * foil.t + 100 * foil.t**4
        cd = 2 * cf * form_factor
        return Prediction(
            cl=cl,
            cd=cd,
            source=self.name,
            meta={
                "reynolds": reynolds,
                "zero_lift_angle_deg": math.degrees(self.zero_lift_angle(foil)),
                "latency_ms": (time.perf_counter() - start) * 1e3,
                "caveat": "analytic placeholder: no stall, no pressure drag",
            },
        )

    @staticmethod
    def zero_lift_angle(foil, n: int = 2000) -> float:
        """alpha_L0 = -(1/pi) * integral_0^pi dyc/dx (cos(theta) - 1) dtheta,
        with x = (1 - cos theta) / 2."""
        theta = np.linspace(0, math.pi, n)
        x = (1 - np.cos(theta)) / 2
        integrand = foil.camber_slope(x) * (np.cos(theta) - 1)
        return float(-np.trapezoid(integrand, theta) / math.pi)


_PREDICTORS: dict[str, type] = {ThinAirfoilPredictor.name: ThinAirfoilPredictor}


def get_predictor(name: str) -> Predictor:
    try:
        return _PREDICTORS[name]()
    except KeyError:
        raise ValueError(f"Unknown predictor {name!r}; choose from {sorted(_PREDICTORS)}") from None
