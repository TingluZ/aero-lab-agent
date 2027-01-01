# 29. One trust verdict for the whole prediction, no drag flag

Date: 2027-01-01 · Status: accepted (replaces the drag flag of decisions 0017 and 0022)

**Context.** Decision 0017 gave drag its own flag next to the trust verdict. With forces-v2 the
lift could be trusted while the drag was not (no wall-shear output, Cd error about as large as
Cd), so a trusted case still needed a "drag is not validated" warning. Decision 0022 kept the
flag for forces-v3 but set it to `validated = drag_validatable and verdict == "trusted"`: for the
deployed model it always said the same thing as the verdict. On the hosted demo a guest compared
NACA 2412 and 4412 at 4 deg, Re 3 million. The 4412 case is doubtful: its Cl on the two template
meshes differs by 0.0122, above the 0.01 limit, at 3, 4 and 5 deg alike. The agent named the
doubt, then added a separate sentence saying the drag was not validated. That read as if the old
drag problem were back, when the verdict already covered it.

**Options.** (a) Keep the flag and reword the note. (b) Keep the flag only for predictors whose Cd
isn't trained (the thin-airfoil baseline, forces-v2). (c) Remove the flag: the verdict covers Cl,
Cd and the flow field, which all come from the same model run.

**Decision.** (c).
- `trust.evaluate` returns no `drag` entry. The predictor sends no `drag_validatable` or
  `drag_note`, the agent's rows carry no `drag_validated`, and the worker no longer writes one after
  a solver run (a case whose source is `openfoam` is solver-verified already).
- Prompt: the verdict covers the whole prediction. A case that isn't trusted gets one caveat with
  its reasons, without singling out drag or lift. When `predict` returns `solver_check_not_queued`
  (guests, or an account at its limit), the agent says no check runs, with that reason.
- Thin-airfoil baseline: the prompt's one-time baseline remark now also says its Cd is a rough
  friction estimate without pressure drag.
- Studio: no muted Cd/L/D cells and no drag line in the trust panel. The doubtful sentence says
  Cl, Cd and the flow field may all be off.
- Evals: the `drag` check (`quotes_drag` cases) fails an answer that adds a drag-only caveat
  ("drag is not validated"). New case `compare-doubtful-drag` repeats the demo question.
- Cases stored earlier keep a `drag` key in `case.trust`. Nothing reads it any more.

**Why.** Two signals that always agree make the agent say the same thing twice, and a separate
drag sentence tells the user there is a drag problem that doesn't exist. (b) would keep the flag
alive only for predictors the app doesn't deploy: the image is built with forces-v3
(`GNN_REVISION`), and forces-v2 stays fetchable only to reproduce its lift-only results in the
scripts. On forces-v2 the app would now show Cd with no warning, so it is not meant to run on it.

**Not changed.** The gate and its thresholds. Whether the mesh limit is too tight for sections like
the 4412 is a separate question for an OpenFOAM check, not settled here.
