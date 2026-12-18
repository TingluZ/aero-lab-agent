"""The trust gate: should we believe this surrogate prediction, or check it with the solver?

Each check returns {check, passed, value, threshold, detail}. The verdict:
- "out_of_envelope": the inputs are outside what the model was trained on (angle, speed, or an
  airfoil family/parameter range AirfRANS never sampled). Hard limits: no score.
- "doubtful": inside the envelope, but a soft signal says the prediction may be off. In Phase 3
  these cases are the ones sent to OpenFOAM.
- "trusted": every check passed.

The soft signals, cheapest first:
- novelty: how far the request sits from the nearest training simulation, in a standardised
  space of [max camber, camber position, camber at 85% chord, thickness, angle, speed].
  Inside the envelope there are still holes (say, a thick, highly cambered airfoil at 14 deg),
  and a model is least reliable where it saw no data. Threshold: the 95th percentile of the same
  distance for the 80 validation simulations, i.e. "farther than 95% of the cases we validated".
- ensemble: the same request run on the mesh morphed from 3 different AirfRANS templates. A
  model that has really learned the flow should not care which mesh it is given; a large
  spread in Cl means the answer depends on discretisation, not physics. (A seed ensemble would
  also capture weight uncertainty; it needs 2 more trained seeds.) The threshold is provisional
  until Phase 3 can calibrate it against solver runs.
- physics: two things any correct field satisfies: no slip at the wall (|u| ~ 0 on the
  surface) and undisturbed inflow far upstream (|u| ~ U). Large violations mean the prediction
  is not a plausible flow, whatever the coefficients say.

score: 1 - (worst soft value / its threshold) / 2, clipped to [0, 1]. 0.5 is the boundary:
above it every soft check passed. It ranks cases; it is not a probability.
"""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from app.surrogate.envelope import check_envelope
from app.surrogate.naca import NacaAirfoil, from_airfrans_name

TRAIN_FILE = Path(__file__).parent / "data" / "airfrans_train.json"

# AirfRANS's sampling ranges per family (Bonnet et al. 2022, and the training names)
FAMILY_RANGES = {
    "4": {"M": (0.0, 7.0), "P": (0.0, 7.0), "XX": (5.0, 20.0)},
    "5": {"L": (0.0, 4.0), "P": (3.0, 8.0), "Q": (0.0, 1.0), "XX": (5.0, 20.0)},
}
ENSEMBLE_CL_SPREAD = 0.1  # provisional: max - min Cl across the template members
WALL_SLIP = 0.1  # mean |u| / U on the surface
FREESTREAM = 0.05  # mean | |u| / U - 1 | upstream of x = -1.5 chords
NOVELTY_PERCENTILE = 95


def _check(name, passed, value=None, threshold=None, detail=""):
    return {
        "check": name,
        "passed": bool(passed),
        "value": None if value is None else float(value),
        "threshold": threshold,
        "detail": detail,
    }


def check_family(foil: NacaAirfoil) -> dict:
    names = list(FAMILY_RANGES[foil.family])
    problems = []
    for key, v in zip(names, foil.params, strict=True):
        lo, hi = FAMILY_RANGES[foil.family][key]
        if not lo <= v <= hi:
            problems.append(f"{key} = {v:g} is outside {lo:g} to {hi:g}")
    label = f"NACA {foil.family}-digit"
    return _check(
        "geometry_family",
        not problems,
        detail=(
            f"{label}: " + "; ".join(problems) + " (the training data never had such a shape)"
            if problems
            else f"{label} parameters are inside the AirfRANS ranges"
        ),
    )


@dataclass
class NoveltyIndex:
    tree: cKDTree
    mean: np.ndarray
    std: np.ndarray
    threshold: float
    n_train: int

    def features(self, foil: NacaAirfoil, aoa_deg: float, u_inf: float) -> np.ndarray:
        return (np.concatenate([foil.descriptor(), [aoa_deg, u_inf]]) - self.mean) / self.std

    def distance(self, foil: NacaAirfoil, aoa_deg: float, u_inf: float) -> float:
        d, _ = self.tree.query(self.features(foil, aoa_deg, u_inf))
        return float(d)


@lru_cache(maxsize=1)
def novelty_index() -> NoveltyIndex:
    data = json.loads(TRAIN_FILE.read_text())

    def rows(names):
        out = []
        for name in names:
            foil, u_inf, aoa = from_airfrans_name(name)
            out.append(np.concatenate([foil.descriptor(), [aoa, u_inf]]))
        return np.array(out)

    train, val = rows(data["train"]), rows(data["val"])
    mean, std = train.mean(axis=0), train.std(axis=0)
    tree = cKDTree((train - mean) / std)
    val_d, _ = tree.query((val - mean) / std)
    threshold = float(np.percentile(val_d, NOVELTY_PERCENTILE))
    return NoveltyIndex(tree, mean, std, threshold, len(train))


def check_novelty(foil: NacaAirfoil, aoa_deg: float, u_inf: float) -> dict:
    index = novelty_index()
    d = index.distance(foil, aoa_deg, u_inf)
    return _check(
        "novelty",
        d <= index.threshold,
        d,
        round(index.threshold, 4),
        f"distance to the nearest of {index.n_train} training simulations (standardised shape, "
        f"angle and speed); threshold = {NOVELTY_PERCENTILE}th percentile of validation cases",
    )


def check_ensemble(cl_members: list[float]) -> dict:
    spread = max(cl_members) - min(cl_members)
    return _check(
        "ensemble",
        spread <= ENSEMBLE_CL_SPREAD,
        spread,
        ENSEMBLE_CL_SPREAD,
        f"Cl range across {len(cl_members)} meshes morphed from different AirfRANS templates "
        "(threshold provisional until calibrated against CFD)",
    )


def check_physics(wall_slip: float, freestream_error: float) -> dict:
    worst = max(wall_slip / WALL_SLIP, freestream_error / FREESTREAM)
    return _check(
        "physics",
        worst <= 1.0,
        worst,
        1.0,
        f"wall velocity {wall_slip:.3f} U (limit {WALL_SLIP:g}), upstream speed off by "
        f"{freestream_error:.3f} U (limit {FREESTREAM:g}); value = worst of the two / its limit",
    )


def evaluate(foil: NacaAirfoil, aoa_deg: float, u_inf: float, signals: dict | None) -> dict:
    """Run every check that applies. `signals` come from the predictor: {"cl_members": [...],
    "wall_slip": float, "freestream_error": float}; the analytic baseline has none."""
    signals = signals or {}
    envelope = check_envelope(aoa_deg, u_inf)
    checks = [
        _check(
            "envelope",
            envelope.in_envelope,
            detail="; ".join(envelope.reasons) or "angle and speed inside the training range",
        ),
        check_family(foil),
    ]
    hard_ok = all(c["passed"] for c in checks)

    soft = [check_novelty(foil, aoa_deg, u_inf)]
    if len(signals.get("cl_members", [])) >= 2:
        soft.append(check_ensemble(signals["cl_members"]))
    if "wall_slip" in signals:
        soft.append(check_physics(signals["wall_slip"], signals["freestream_error"]))
    checks += soft

    if not hard_ok:
        verdict, score = "out_of_envelope", None
    else:
        worst = max(c["value"] / c["threshold"] for c in soft)
        score = float(np.clip(1 - worst / 2, 0, 1))
        verdict = "trusted" if all(c["passed"] for c in soft) else "doubtful"
    return {
        "verdict": verdict,
        "score": score,
        "in_envelope": envelope.in_envelope,  # kept for rows stored before the trust gate
        "reasons": checks,
    }
