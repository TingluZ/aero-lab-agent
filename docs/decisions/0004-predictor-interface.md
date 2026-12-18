# 4. The surrogate sits behind a Predictor interface; a thin-airfoil placeholder for now

Date: 2026-12-17 · Status: accepted

**Context.** The GNN's serving code (airfrans-fno-gnn PR #5) isn't merged yet. Everything else
(API, database, agent, evals) shouldn't wait for it.

**Decision.** `app/surrogate/predictor.py` defines `Predictor.predict(CaseInput) -> Prediction`.
`PREDICTOR` in settings chooses the implementation. Today the only one is `thin-airfoil`:
thin-airfoil theory for lift and flat-plate friction with a thickness form factor for drag.

**Why a formula and not random numbers.** It is physically meaningful (NACA 2412 zero-lift angle
-2.08 deg, as in Anderson), so screens and tests behave sensibly. It is labelled as a placeholder
everywhere it shows. Later it stays as a baseline: "how much better than the textbook is the GNN?"

**Limits.** No stall, no pressure drag; NACA 4-digit only.

**Update 2026-12-18.** `GnnPredictor` now exists (decisions 0012 to 0014) and is the default;
the thin-airfoil predictor stays as the baseline and for tests.
