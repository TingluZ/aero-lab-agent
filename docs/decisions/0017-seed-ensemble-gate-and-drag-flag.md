# 17. Seed ensemble as the gate's main signal; drag flagged apart from the verdict

Date: 2026-12-23 · Status: accepted; thresholds and the drag flag superseded by decision 0022

**Context.** The forces-v2 export (decision 0016) has three copies of the model trained from
different seeds (`members/`). On the 200 AirfRANS test airfoils, airfrans-fno-gnn measured that
their Cl spread goes with the error of their mean (Spearman 0.41), and that the mean is the most
accurate answer (Cl MAE 0.086 against 0.096 for the best single seed). The gate's ensemble signal
was still the spread across template meshes, which the new model keeps at 0.01-0.04, so it never
fired. Its physics limits were set on the old model (wall speed 0.12 U), so they never fired
either. Drag is still not usable (Cd MAE about the size of Cd, wrong ranking, negative in about
40% of cases), and a negative Cd failed the physics check, which made good lift answers doubtful.

**Options.**
1. Keep the template ensemble and only retune its threshold.
2. Seed ensemble as the answer and the main signal; keep the template spread as a separate mesh
   check. Drag: (a) keep failing the verdict on bad drag, (b) a separate drag flag, never
   validated for now, that the agent must mention when it quotes Cd or L/D, (c) hide Cd.

**Decision.** Option 2 with drag (b).
- `GnnPredictor`: every seed runs on the closest template's mesh; the answer is the mean of their
  fields (forces are linear in the fields, so Cl is the mean of the seeds' Cl). model.pt also runs
  on the other two meshes for the mesh check. 5 forward passes instead of 3, ~0.4 s.
- `trust.py`: `ensemble` = seed Cl spread, threshold 0.2. On the 200 test airfoils that is about
  the 70th percentile: it flags ~30% of cases, including 16 of the 18 with |Cl error| > 0.2, and
  the cases it keeps have a Cl MAE of 0.055 (worst 0.26). `mesh` = template spread, threshold 0.1.
  Physics limits recalibrated on this model's own 95th percentiles (wall 0.04 U, upstream 0.09).
  Cd <= 0 no longer fails physics.
- `trust.drag = {validated: false, detail}`: outside the verdict and the score. The agent's
  tool results carry the note once per call; the prompt says to mention it whenever Cd or L/D is
  quoted or a choice rests on them; a new eval check (`drag`) enforces it on 7 prompts. The UI
  mutes Cd and L/D with the note on hover.

**Why.** The seed spread is the only signal shown to track the error on held-out data; templates
can't (they share weights). A verdict about lift is informative, while a verdict that also fails
on drag fails nearly everything and tells the user nothing about which lifts to trust. Hiding Cd
would throw away the one number engineers ask for alongside Cl; saying plainly that it is not
validated keeps it visible and honest until drag is fixed or OpenFOAM checks it.

**Checked** on the 20 exported cases (docs/validation/2026-12-23-seed-gate-vs-cfd.md): 13
trusted with a mean |Cl error| of 0.060 (worst 0.136), 7 doubtful with 0.182 (worst 0.443); every
case with an error above 0.15 is doubtful. Spearman(seed spread, error) 0.77.

**Limits.** The threshold comes from AirfRANS's force code on original meshes; the app
integrates with forces.py on morphed meshes (same Cl to ~0.01 on these cases). Three seeds is a
small ensemble, so the spread itself is noisy. Drag flag: always false until a model or the solver
earns it; Phase 3 can set it from an OpenFOAM result.
