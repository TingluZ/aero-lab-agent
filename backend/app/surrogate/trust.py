"""The trust gate: should we believe this surrogate prediction, or check it with the solver?

Each check returns {check, passed, value, threshold, detail}. The verdict:
- "out_of_envelope": the inputs are outside what the model was trained on (angle, speed, or an
  airfoil family/parameter range AirfRANS never sampled). Hard limits: no score.
- "doubtful": inside the envelope, but a soft signal says the prediction may be off. In Phase 3
  these cases are the ones sent to OpenFOAM.
- "trusted": every check passed.

The soft signals, cheapest first (see decision 0015 for how they did on real data):
- novelty: how far the request sits from the nearest training simulation, in a standardised
  space of [max camber, camber position, camber at 85% chord, thickness, angle, speed].
  Inside the envelope there are still holes (say, a thick, highly cambered airfoil at 14 deg),
  and a model is least reliable where it saw no data. Threshold: the 95th percentile of the same
  distance for the 80 validation simulations, i.e. "farther than 95% of the cases we validated".
- ensemble: the same request run by 3 copies of the model trained from different random seeds.
  Where the training data pins the answer down they agree; where it doesn't, each seed fills the
  gap its own way, so a large Cl spread marks an answer the data doesn't support. With forces-v3
  the spread is small (median 0.014, max 0.052 on the 200 AirfRANS test airfoils) and only
  loosely tied to the error (Spearman 0.32), so it flags the unusual, not the wrong.
- mesh: model.pt on the meshes morphed from 2 different AirfRANS templates. A model that has
  learned the flow should not care which mesh it is given; mostly a guard against a bad morph.
- physics: things any correct answer satisfies: no slip at the wall (|u| ~ 0 on the surface)
  and undisturbed inflow far upstream (|u| ~ U). Large violations mean the prediction is not a
  plausible flow, whatever the coefficients say.
- baseline: below 10 deg, thin-airfoil theory is a fair reference for Cl (median error 0.024 on
  the AirfRANS test cases, 95th percentile 0.14). A surrogate further than 0.15 from it is
  suspect. forces-v3 is far closer to CFD than the theory is, so this now mostly catches the
  theory's own misses near stall and on thick sections; kept as a cheap guard against a gross
  failure on a shape the test set doesn't cover.

Thresholds (forces-v3, decision 0022): each soft check's 97.5th percentile over the 200 test
airfoils run through this app's path (morphed meshes). Together they mark 29 of 200 doubtful:
trusted ones have Cl MAE 0.007 (worst 0.034), doubtful ones 0.019 (worst 0.141, caught).

Drag gets its own flag, outside the verdict: {"validated": bool, "detail": why}. It is validated
only for a model trained for drag (forces-v3: signals["drag_validatable"]) in a trusted case; on
the test airfoils those cases' Cd is within 3.7% of CFD at the median and 12% at the 95th
percentile, never negative. The textbook baseline and older GNNs are never validated.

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

# AirfRANS's sampling ranges per family (Bonnet et al. 2022, and the training names). Q is
# sampled as 0 or 1, but its generator draws both with the normal camber line, so the shapes the
# model saw all have Q = 0 (naca.from_airfrans_name, decision 0019).
FAMILY_RANGES = {
    "4": {"M": (0.0, 7.0), "P": (0.0, 7.0), "XX": (5.0, 20.0)},
    "5": {"L": (0.0, 4.0), "P": (3.0, 8.0), "Q": (0.0, 0.0), "XX": (5.0, 20.0)},
}
REFLEX_DETAIL = (
    "reflex camber (Q = 1): AirfRANS's generator drew its Q = 1 airfoils with the normal camber "
    "line, so the model has never seen a true reflex trailing edge"
)
# Soft-check thresholds: the 97.5th percentile of each signal for forces-v3 on the 200 AirfRANS
# test airfoils, run through the app's own path (docs/validation/2026-12-30-forces-v3-test-set.md,
# decision 0022). Each flags "more unusual than 39 in 40 cases we checked", not "wrong": that set
# holds almost no bad answers to catch.
SEED_CL_SPREAD = 0.045  # max - min Cl across the 3 seeds (median 0.014, max 0.052)
MESH_CL_SPREAD = 0.01  # |Cl| difference of model.pt on 2 template meshes (median 0.002)
WALL_SLIP = 0.026  # mean |u| / U on the surface (median 0.011)
FREESTREAM = 0.052  # mean | |u| / U - 1 | upstream of x = -1.5 chords (median 0.037)
# Drag: validated only for a drag-trained model in a trusted case (decision 0022). No digits in
# these notes: the agent may quote them, and its answers may only hold numbers from tools.
DRAG_VALIDATED_NOTE = (
    "Drag validated: the GNN was trained for drag, and on the AirfRANS test airfoils its Cd for "
    "cases the gate trusts is usually within a few percent of CFD (the worst several times "
    "that), never negative, and ranks airfoils in the right order. It reads slightly high on "
    "average, from the pressure drag."
)
BASELINE_DRAG_NOTE = (
    "Drag from the textbook baseline is a flat-plate friction estimate with a thickness factor: "
    "no pressure drag and no stall, so treat Cd and L/D as rough."
)
NOVELTY_PERCENTILE = 95
# Baseline agreement: in attached flow thin-airfoil theory is within 0.12 of CFD Cl on the 20
# exported test simulations (mean 0.06), so a surrogate further than this from it is suspect.
BASELINE_CL_GAP = 0.15
BASELINE_MAX_AOA = 10.0  # degrees; nearer stall the theory itself is no reference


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
        if key == "Q" and v == 1:
            problems.append(REFLEX_DETAIL)
        elif not lo <= v <= hi:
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


def check_ensemble(cl_seeds: list[float]) -> dict:
    spread = max(cl_seeds) - min(cl_seeds)
    return _check(
        "ensemble",
        spread <= SEED_CL_SPREAD,
        spread,
        SEED_CL_SPREAD,
        f"Cl range across {len(cl_seeds)} copies of the model trained from different seeds; "
        "a wide range means the training data doesn't pin this answer down",
    )


def check_mesh(cl_meshes: list[float]) -> dict:
    spread = max(cl_meshes) - min(cl_meshes)
    return _check(
        "mesh",
        spread <= MESH_CL_SPREAD,
        spread,
        MESH_CL_SPREAD,
        f"Cl range across {len(cl_meshes)} meshes morphed from different AirfRANS templates; "
        "a wide range means the answer depends on the mesh, so the morph may have gone wrong",
    )


def check_physics(wall_slip: float, freestream_error: float) -> dict:
    """Flow checks only. A negative Cd used to fail here too; since decision 0017 drag has its own
    flag (never validated yet), so an unreliable drag no longer marks a good lift as doubtful."""
    worst = max(wall_slip / WALL_SLIP, freestream_error / FREESTREAM)
    detail = (
        f"wall velocity {wall_slip:.3f} U (limit {WALL_SLIP:g}), upstream speed off by "
        f"{freestream_error:.3f} U (limit {FREESTREAM:g}); value = worst of the two / its limit"
    )
    return _check("physics", worst <= 1.0, worst, 1.0, detail)


def check_baseline(cl: float, cl_theory: float) -> dict:
    gap = abs(cl - cl_theory)
    return _check(
        "baseline",
        gap <= BASELINE_CL_GAP,
        gap,
        BASELINE_CL_GAP,
        f"Cl differs from thin-airfoil theory ({cl_theory:.3f}) by {gap:.3f}; in attached flow "
        f"the theory is within {BASELINE_CL_GAP:g} of CFD on the AirfRANS test cases",
    )


def evaluate(foil: NacaAirfoil, aoa_deg: float, u_inf: float, signals: dict | None) -> dict:
    """Run every check that applies. `signals` come from the predictor: {"cl_seeds": [...],
    "cl_meshes": [...], "wall_slip", "freestream_error", "cd", "cl", "cl_theory", "drag_note"};
    the analytic baseline has none. Cases stored before the seed ensemble have "cl_members"
    (template meshes), read as cl_meshes."""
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
    if len(signals.get("cl_seeds", [])) >= 2:
        soft.append(check_ensemble(signals["cl_seeds"]))
    cl_meshes = signals.get("cl_meshes", signals.get("cl_members", []))
    if len(cl_meshes) >= 2:
        soft.append(check_mesh(cl_meshes))
    if "wall_slip" in signals:
        soft.append(check_physics(signals["wall_slip"], signals["freestream_error"]))
    if "cl" in signals and "cl_theory" in signals and abs(aoa_deg) <= BASELINE_MAX_AOA:
        soft.append(check_baseline(signals["cl"], signals["cl_theory"]))
    checks += soft

    if not hard_ok:
        verdict, score = "out_of_envelope", None
    else:
        worst = max(c["value"] / c["threshold"] for c in soft)
        score = float(np.clip(1 - worst / 2, 0, 1))
        verdict = "trusted" if all(c["passed"] for c in soft) else "doubtful"
    # drag is reported apart from the verdict. A model trained for drag (forces-v3) has it
    # validated where the gate trusts the case: on the AirfRANS test airfoils the trusted cases'
    # Cd is within a few percent of CFD (decision 0022). Older models and the baseline: never.
    drag_ok = bool(signals.get("drag_validatable")) and verdict == "trusted"
    return {
        "verdict": verdict,
        "score": score,
        "in_envelope": envelope.in_envelope,  # kept for rows stored before the trust gate
        "reasons": checks,
        "drag": {
            "validated": drag_ok,
            "detail": DRAG_VALIDATED_NOTE
            if drag_ok
            else signals.get("drag_note", BASELINE_DRAG_NOTE),
        },
    }
