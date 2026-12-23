# 18. OpenFOAM solver check: own C-grid, SIMPLEC, medium mesh, worker in Docker

Date: 2026-12-23 · Status: accepted

**Context.** Phase 3 sends the cases the trust gate doesn't trust to a RANS solver. The solver's
answer replaces the surrogate's, scores it (the first real test of the gate's verdicts), and gives
the first drag the app can call validated. The surrogate was trained on AirfRANS (OpenFOAM
simpleFoam, k-omega SST, a 200-chord C-grid with 250-300k cells and a first cell at 2e-6 c), so the
check should reproduce that setup closely enough that its answer is a fair reference. AirfRANS'
own case files are not reachable from here; its paper gives the setup but not the schemes.

**Options.**
- Where it runs: (a) Docker on T's Mac, (b) a cloud VM or batch service. T chose (a) for now; the
  worker is one container on the existing jobs table, so moving it later is a deployment change.
- Mesh: (a) blockMesh with a multi-block C-topology like AirfRANS, (b) generate the structured
  C-grid in NumPy and write polyMesh directly, (c) snappyHexMesh or gmsh.
- Size: coarse (~13k cells, seconds), medium (~68k), fine (~150k+). T chose medium, measured
  against AirfRANS.
- Solver settings: plain SIMPLE with relaxation, or SIMPLEC as AirfRANS.

**Decision.**
- Mesh (b), `app/cfd/mesh.py`. A NACA airfoil's C-grid is one structured block, so the points can
  be built directly: surface points by arc length (fine at the nose and trailing edge), a wake
  line from the trailing edge, grid lines marched along smoothed normals and blended into a
  200-chord far field. blockMesh was tried first: the nose block degenerates for thick or cambered
  sections and the cell-volume jump between blocks (up to 1000:1) made the solver diverge.
  Generating the grid ourselves also lets the near-wall spacing be identical on neighbouring grid
  lines, which turned out to matter: in the wake, where cells have aspect ratios over 1000, lines
  with slightly different heights give trapezoid cells whose centres are ~90 degrees
  non-orthogonal, and simpleFoam diverges. With a common wall-normal distribution near the wall
  and stretching only far out, checkMesh reports max non-orthogonality ~39 degrees.
- Medium level: 297 surface faces, 89 wake, 144 wall-normal, first cell 2e-6 c (y+ ~1), 68,400
  cells. Minutes per case on 4 cores (numbers in the validation write-up).
- `app/cfd/case.py` follows the AirfRANS boundary and initial conditions (freestream BCs, k =
  1e-3 U^2/Re, omega = 5 U/c, low-Re wall treatment). SIMPLEC (`consistent yes`, U 0.9, k/omega
  0.7, p unrelaxed): plain SIMPLE oscillated on the medium mesh. potentialFoam initialises the
  flow; without it the medium mesh was less stable in the first iterations.
- simpleFoam runs in segments (1,000 iterations, then 500 more at a time, up to 3,000) and
  stops when the mean Cl and Cd of the last 300 iterations agree with the 300 before (Cl within
  0.005, Cd within 2%); the answer is that last mean. A first version stopped on OpenFOAM's
  runTimeControl `average` condition and ended one run (NACA 23017, 0.9 degrees) at iteration
  251 with Cl 0.03 against 0.22: early on the lift can sit still while the flow develops. Run
  to 3,000 iterations, that case never goes fully steady: Cl wobbles by +-0.03 with a period of
  ~150 iterations around a mean of 0.220 (AirfRANS 0.219). Comparing window means handles both:
  the wobble averages out, a slow creep does not pass. A run that reaches the cap without
  settling is refused (no result stored).
- Worker: `Dockerfile.worker` builds on OpenCFD's `opencfd/openfoam-run:2606` image (amd64 and
  arm64, so it runs natively on Apple silicon) and adds the backend's Python environment. The
  worker stores the solver's result with `source = "openfoam"`, scores the surrogate's earlier
  answer (`meta.surrogate_score`: Cl and Cd error, bad if |Cl error| > 0.1, whether the gate was
  right) and sets `trust.drag.validated = true` for that case.
- Agent: `predict` queues the solver check itself for cases the gate doesn't trust, at most
  `AUTO_VERIFY_PER_REQUEST` (3) per request, and the prompt says those numbers are the
  surrogate's until the check finishes.

**Why.** The check is only useful if its own error is known and small next to the surrogate's.
Measured on the 20 exported AirfRANS test cases (`scripts/validate_openfoam.py`,
`docs/validation/2026-12-23-openfoam-vs-airfrans.md`): 17 of 20 runs settle, with a mean |Cl
error| of 0.004 and a mean |Cd error| of 3% against AirfRANS, 2 to 5 minutes each. The GNN's
mean |Cl error| on the same cases is 0.095. The 3 that don't settle are refused: one with the
right mean still moving at the cap, and two near stall (12 and 14 degrees), where the check is
not a reliable reference on this mesh. The gate curve (`scripts/gate_curve.py`) left the
thresholds unchanged: today's gate sends 35% of these cases to the solver and catches every
lift error above 0.15; 8 bad cases are too few to move a threshold set on 200 airfoils.

**Trade-offs.** Our mesh is 4x coarser than AirfRANS' and its schemes are our guess, so the check
carries its own error, measured above. Own mesh code is ~400 lines to maintain instead of a
blockMeshDict template, but it is tested (convexity, closed cells, wall spacing) and it is what
made the solver stable. A run takes minutes, so the agent answers first with the surrogate and the
check finishes in the background.
