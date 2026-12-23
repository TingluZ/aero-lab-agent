# 16. Use the forces-v2 GNN, with its shape context in NumPy

Date: 2026-12-23 · Status: accepted

**Context.** The first GNN's forces were not usable (mean |Cl error| 0.25 on the 20 exported cases,
docs/validation/2026-12-18-gnn-vs-cfd.md). airfrans-fno-gnn retrained it for lift and drag: an extra
MSE term on the surface points and a PointNet-style shape context (an MLP on the surface points'
x, y, nx, ny, mean- and max-pooled, layer-normalised, appended to every node). It was published to
the Hugging Face repo's `forces-v2` branch; `main` keeps the old model, which the Cloud Run what-if
API serves.

**Options.**
1. Stay on `main` until drag is fixed too.
2. Use `forces-v2`: re-implement the encoder in NumPy (decision 0013's approach), pass the surface
   mask, and fetch from that branch by default.
3. Call the Cloud Run API instead. It only knows its 20 airfoils (decision 0013, option 2).

**Decision.** Option 2. `SurfaceEncoder` in `app/surrogate/gnn.py`, loaded only when the checkpoint
has `global_context > 0`, so the old model still loads. `fetch_gnn_artifacts.py` defaults to
`--revision forces-v2` (`--revision main` gets the old one). morph.py sets the trailing-edge
normal to its neighbours' bisector, as AirfRANS does.

**Why.** Lift error 0.25 to 0.09 is the change the trust gate and the agent's answers most need,
and the encoder is 30 more lines of NumPy, checked against PyTorch on a fixture
(`tests/data/tiny_gnn_gc.pt`, 1e-5). Drag is no worse than before (it was already unusable).

**Limits.**
- Drag still isn't reliable (7 of 20 negative Cd); L/D stays blank when Cd isn't positive.
- The export also has a 3-seed ensemble (`members/`), whose Cl spread flags bad answers on the
  AirfRANS test set (Spearman 0.41 with the error). The agent doesn't use it yet: the trust gate's
  ensemble signal still comes from template members. Adding seed members is the next step for the
  gate, and its thresholds were calibrated on the old model, so recalibrate them then.
- The shape context is sensitive to how the surface is sampled (template spread now 0.01-0.04),
  which morph.py must keep AirfRANS-like.
