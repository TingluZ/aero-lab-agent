# 15. Trust gate: hard limits, then soft signals

Date: 2026-12-18 · Status: accepted; thresholds provisional until Phase 3 calibration. Ensemble, physics and drag
changed by decision 0017

**Context.** The design doc's core idea: answer with the surrogate when it can be trusted, and
escalate to the solver when it can't. Each case needs a verdict and the reasons for it.

**Decision.** `app/surrogate/trust.py` returns `{verdict, score, in_envelope, reasons[]}`,
stored on `cases.trust`; the raw signals go in `results.meta.signals`.

| Check | Kind | Fails when |
| --- | --- | --- |
| envelope | hard | angle outside -5..15 deg or speed outside 31.2..93.6 m/s |
| geometry_family | hard | NACA parameters outside the AirfRANS ranges (e.g. 25% thick) |
| novelty | soft | distance to the nearest of 720 training simulations (standardised shape descriptor, angle, speed) is above the 95th percentile of the 80 validation simulations |
| ensemble | soft | Cl range across the 3 morphed-template members > 0.1 |
| physics | soft | mean surface speed > 0.17 U, upstream speed off by > 20%, or Cd <= 0 |
| baseline | soft | below 10 deg, Cl differs from thin-airfoil theory by > 0.15 |

Verdict: `out_of_envelope` if a hard check fails, else `doubtful` if a soft one fails, else
`trusted`. Score = 1 - (worst soft value / threshold) / 2, so 0.5 is the boundary.

**Why these signals.** All are cheap (milliseconds, or reuse the member runs). Novelty is
calibrated on data the model never trained on. Template disagreement measures sensitivity to the
mesh, which matters for a k-NN model fed morphed meshes. A seed ensemble would add weight
uncertainty; it needs two more trained seeds (airfrans-fno-gnn backlog item 5).

**First run on the real model (docs/validation/2026-12-18-gnn-vs-cfd.md).** The GNN's
integrated Cl is off by 0.25 on average (thin-airfoil theory: 0.06) and its Cd is often
negative. That changed the gate: physics limits were set to the 95th percentile of the model's
own values on the 20 test cases (it never reaches no-slip), Cd <= 0 fails physics, and the
baseline check was added because it is the one signal that catches the model's Cl bias. The
template-disagreement signal turned out ~0.001 in Cl: nearly useless, kept only as a record.

**Not yet.** The ensemble and physics thresholds are guesses. Phase 3 calibrates them by
comparing against OpenFOAM: plot each signal against real Cl error and pick the cut-offs
(the design doc's "bad cases caught versus cases escalated" curve).
