# 22. forces-v3: panel-pressure GNN, validated drag, gate recalibrated

Date: 2026-12-30 · Status: accepted

**Context.** airfrans-fno-gnn trained forces-v3 (Hub branch `forces-v3`, its PR 22): the same
GraphSAGE with three new pieces. (1) A Hess-Smith panel method's potential-flow Cp is an extra
input and the pressure output is the correction to it, so the large, cancelling inviscid part of
the pressure drag comes from physics. (2) Targets are scaled to a 60 m/s reference speed
("freestream units"), so slow cases weigh as much as fast ones in the loss. (3) Two more output
channels give the wall shear, and friction drag integrates that instead of a velocity gradient
at ~2e-6 chord. Lift and drag loss terms were added late in training. On the 200 AirfRANS test
airfoils: Cl MAE 0.0075, Cd MAE 0.00075 (Spearman 0.985), no negative Cd. The app ran forces-v2,
whose drag was never validated (decision 0017), and its gate thresholds were set for that
model's much larger errors: a seed spread of 0.2 never happens with forces-v3 (max 0.055).

**Options.**
1. Serve forces-v3 through the training repo's PyTorch inference code.
2. Port the three pieces to the app's NumPy GNN (decision 0013), with the panel method copied.
Drag flag: (a) keep it never validated; (b) validated when the gate trusts the case; (c)
validated always for forces-v3.
Gate: (i) keep thresholds; (ii) recalibrate each soft check on forces-v3's own spread on the
test set, run through the app's real path (morphed meshes).

**Decision.** Option 2, drag (b), gate (ii).
- `app/surrogate/panel.py`: the training code's panel method, formula for formula, plus
  superposition: the flow is linear in (cos a, sin a), so one solve for a unit x flow and one
  for a unit y flow give every angle. The expensive part (every point-panel pair on ~180k points,
  ~7 s on 4 cores) runs once per mesh and is cached; a new angle on that mesh costs a
  multiply-add per point.
- `gnn.py`: `predict_all` undoes standardisation, then the speed scaling, then adds
  0.5 U^2 Cp_inv back, and returns the shear (CF_SCALE * 0.5 U^2 * output) for models that have
  it. `forces.integrate` takes that shear for friction, and AirfRANS's point-normal rule for the
  pressure force (what the model's drag loss and its published errors use; ~1% of Cd apart from
  the segment-normal rule).
- `GnnPredictor`: the mesh check drops from 3 meshes to 2 (each needs its own panel solve; the
  third added nothing on the test set). Signals gain `cd_seeds`, `cp_inv_min` and
  `drag_validatable`.
- `trust.py`: thresholds from the 200-case run (below). Drag: `validated = drag_validatable and
  verdict == "trusted"`, with a note that says how good it is, without digits.
- Evals: the `drag` check only asks for the caveat when some stored case's drag is unvalidated.
- Default fetch revision `forces-v3`. forces-v2 artifacts still run (no shear: never validated).

**Why.** Porting keeps the API image free of PyTorch and the model readable, and it is checked
three ways: NumPy against PyTorch on the real weights (1e-6), against PyTorch on a tiny model
with every option in CI, and the app's integration against the training repo's per-case Cl and
Cd on the 20 exported cases (identical to 1e-7). Validating drag only where the lift verdict is
trusted ties the flag to the one mechanism that decides whether to believe an answer; marking
it always (c) would validate drag for exactly the cases the gate already doubts.

**Calibration** (docs/validation/2026-12-30-forces-v3-test-set.md). The 200 test airfoils run
through the app's own path (180 on morphed meshes): Cl MAE 0.0085, Cd median error 4.4%, Cd MAE
0.00074, no negative Cd. Each soft threshold is set at that signal's 97.5th percentile: seed
spread 0.2 -> 0.045, mesh spread 0.1 -> 0.01, wall speed 0.04 -> 0.026 U, upstream error
0.09 -> 0.052; novelty and the thin-airfoil baseline (0.15) are unchanged. Result: 29 of 200
doubtful (14%); trusted cases have Cl MAE 0.0068 (worst 0.034) and Cd within 3.7% of CFD at the
median (11.8% at the 95th percentile, 18% worst); the worst Cl error in the set (0.141) is
doubtful. forces-v2's thresholds would have flagged 17 (only novelty and baseline fire) and
caught 3 of the 12 Cd errors above 15% instead of 7; the 95th percentile would flag 42 for one
more.

**Limits.** The test set is in distribution, so it has almost no bad answers to catch: the
thresholds say "unusual for this model", not "wrong". Requests the test set doesn't cover (the
edges of the parameter box) are where they matter, and OpenFOAM results on such cases are the
next calibration. Pressure drag reads high by ~0.0007 on average (5% of Cd); no correction is
applied, the note says so. Surface Cp is least accurate at 10-16 deg on thin sections (the
leading-edge suction peak); forces there are not worse, so it is not a gate check. A new airfoil
takes ~19 s on 4 cores (two panel solves of ~7 s); another angle on it takes ~1.5 s.
