# 14. Point clouds for new airfoils: morph a real AirfRANS mesh

Date: 2026-12-18 · Status: accepted (to be checked on the real templates)

**Context.** The GNN only accepts a point cloud with wall distance and surface normals, and it
learned on AirfRANS meshes: ~180k points, packed very tightly in the boundary layer (first
points ~1e-5 chord off the wall) and sparser outwards. Its inputs are k-NN neighbourhoods, so
a cloud with a different density pattern changes what each node "sees", even for the same
airfoil.

**Options.**
1. Mesh from scratch (gmsh, or the AirfRANS OpenFOAM meshing scripts). Needed anyway for the
   solver in Phase 3, but matching the AirfRANS point density closely enough for the GNN is
   its own project.
2. Morph: take a real AirfRANS mesh (one of the 20 exported test cases), write each point as
   (surface parameter of its foot, offset in the local wall frame), and rebuild it on the new
   airfoil. Fade the move out with distance (half a chord) so the outer mesh and domain stay.

**Decision.** Option 2 (`app/surrogate/morph.py`). Shapes come from the same formulas AirfRANS
used (`airfrans.naca_generator`, reproduced to 1e-15 in `naca.py`). Each request is run on the
3 templates whose airfoils are closest in shape; the closest one gives the answer, the spread
across the 3 feeds the trust gate (decision 0015).

**Why.** The morphed cloud keeps the template's density pattern and boundary-layer spacing
exactly, which is what the model is sensitive to. It is deterministic code, no LLM involved.

**Limits.** Large shape changes (6% camber from a symmetric template) stretch cells more; the
template choice keeps morphs small. The mesh does not adapt to the flow (no wake refinement for
a high angle). Phase 3's solver mesh can replace the templates once it exists.
