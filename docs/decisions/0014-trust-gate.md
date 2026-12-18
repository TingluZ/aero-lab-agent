# 14. Trust gate: hard limits, then three soft signals

Date: 2026-12-18 · Status: accepted; thresholds provisional until Phase 3 calibration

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
| physics | soft | mean surface speed > 0.1 U, or upstream speed off by > 5% |

Verdict: `out_of_envelope` if a hard check fails, else `doubtful` if a soft one fails, else
`trusted`. Score = 1 - (worst soft value / threshold) / 2, so 0.5 is the boundary.

**Why these signals.** All are cheap (milliseconds, or reuse the member runs). Novelty is
calibrated on data the model never trained on. Template disagreement measures sensitivity to the
mesh, which matters for a k-NN model fed morphed meshes. A seed ensemble would add weight
uncertainty; it needs two more trained seeds (airfrans-fno-gnn backlog item 5).

**Not yet.** The ensemble and physics thresholds are guesses. Phase 3 calibrates them by
comparing against OpenFOAM: plot each signal against real Cl error and pick the cut-offs
(the design doc's "bad cases caught versus cases escalated" curve).
