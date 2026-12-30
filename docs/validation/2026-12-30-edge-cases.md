# The trust gate at the edges of the envelope, checked with OpenFOAM (2026-12-30)

The forces-v3 gate thresholds (decision 0022) are the 97.5th percentile of each signal on the 200
AirfRANS test airfoils, and "trusted means Cl within about 0.03 and Cd within about 12%" was
measured on the same 200. Those airfoils are spread like the training set, so few sit in the
corners of the envelope. This check runs 12 corner cases through the app's GNN path and gate,
then solves each with the app's own OpenFOAM runner, the same code the worker runs.

    cd backend
    uv run python scripts/validate_edge_cases.py run ../docs/validation/2026-12-30-edge-cases.json
    uv run python scripts/validate_edge_cases.py run ../docs/validation/2026-12-30-edge-cases-fine.json --level fine --only 1 3
    uv run python scripts/validate_edge_cases.py summary ../docs/validation/2026-12-30-edge-cases.json

In the worker image (Docker Compose, from the repo root; the image must be rebuilt to include the
script):

    docker compose build worker
    docker compose run --rm --no-deps -v "$PWD/docs/validation:/out" worker \
        python scripts/validate_edge_cases.py run /out/edge-cases-local.json

Run on 4 cores (OpenFOAM v2606, the worker image's), iteration cap 6,000. Medium mesh ~70k
cells, 2 to 8 minutes per case; fine mesh ~250k cells, 23 to 30 minutes per case.

There is no AirfRANS solution for these cases, so OpenFOAM is the reference. On the AirfRANS
test cases it matched to Cl 0.004 and Cd 3% where it settled, but it also stalled early on a thin
section near stall (case 137 in `2026-12-23-openfoam-vs-airfrans.md`), so a thin section on the
medium mesh needs a second look on the fine one.

## Results

| # | airfoil | aoa | U m/s | corner | gate | GNN Cl | OF Cl | Cl err | GNN Cd | OF Cd | Cd err % | OpenFOAM |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | NACA 0005 | 8 | 93.6 | thinnest section, top speed | trusted | 0.864 | 0.834 | +0.030 | 0.0113 | 0.0166 | -31.6 | medium, settled |
| 1 | NACA 0005 | 8 | 93.6 | same, fine mesh | trusted | 0.864 | **0.854** | **+0.010** | 0.0113 | **0.0120** | **-6.0** | fine, settled |
| 2 | NACA 0008 | 12 | 75 | thin section, high angle | trusted | 1.250 | 1.235 | +0.015 | 0.0181 | 0.0193 | -6.1 | medium, settled |
| 3 | NACA 2406 | 12 | 60 | thin cambered section, high angle | trusted | 1.436 | 1.361 | +0.075 | 0.0262 | 0.0278 | -5.8 | medium, settled |
| 3 | NACA 2406 | 12 | 60 | same, fine mesh | trusted | 1.436 | 1.393 | +0.043 | 0.0262 | 0.0228 | +14.9 | fine, not settled at 6,000 |
| 4 | NACA 0006 | 14 | 50 | thin section near stall | doubtful (physics) | 1.383 | 0.882 | +0.501 | 0.0387 | 0.1924 | -79.9 | medium, not settled (Cl swings 3.3) |
| 5 | NACA 0020 | 15 | 50 | thickest section, top angle | trusted | 1.351 | | | 0.0246 | | | diverged (floating point exception) |
| 6 | NACA 2420 | 12 | 50 | thick cambered section, high angle | trusted | 1.298 | 1.260 | +0.038 | 0.0237 | 0.0227 | +4.5 | medium, settled |
| 7 | NACA 4415 | 14 | 70 | cambered section near stall | trusted | 1.678 | | | 0.0279 | | | diverged (floating point exception) |
| 8 | NACA 7412 | 14 | 50 | most camber, high angle | doubtful (physics) | 1.895 | 1.852 | +0.043 | 0.0356 | 0.0358 | -0.6 | medium, not settled |
| 9 | NACA 2412 | 15 | 93.6 | top angle, top speed | trusted | 1.660 | 1.644 | +0.016 | 0.0247 | 0.0250 | -1.1 | medium, settled |
| 10 | NACA 0012 | -5 | 31.2 | lowest angle, lowest speed | trusted | -0.557 | -0.531 | -0.026 | 0.0105 | 0.0108 | -2.7 | medium, settled |
| 11 | NACA 4406 | -5 | 50 | thin cambered section, lowest angle | trusted | -0.106 | -0.104 | -0.002 | 0.0138 | 0.0097 | +42.3 | medium, settled |
| 12 | NACA 43020 | 15 | 60 | thick 5-digit section, top angle | doubtful (novelty) | 1.544 | 1.432 | +0.112 | 0.0357 | 0.0385 | -7.3 | medium, settled |

Raw rows: `2026-12-30-edge-cases.json` (medium) and `2026-12-30-edge-cases-fine.json`.

## What it shows

**Trusted cases with a credible reference hold up.** Cases 1 (fine mesh), 2, 6, 9 and 10: Cl
error at most 0.038 (test set: worst 0.034), Cd within 6%. That includes the thinnest section at
top speed, the top angle at top speed, and the lowest angle at the lowest speed.

**The medium mesh is not a reference for thin sections.** On case 1 the medium mesh gave Cd 47%
above the fine mesh; the fine mesh agrees with the GNN to 6%. The same leading-edge resolution
problem as AirfRANS case 137. This matters for the worker too: it solves doubtful thin sections
on the medium mesh.

**Two trusted cases remain open.** Case 3 (NACA 2406 at 12 degrees) did not settle on the fine
mesh (Cl still rising, 1.393 against the GNN's 1.436). Case 11 (NACA 4406 at -5 degrees) has
the right Cl but a Cd 42% above the medium-mesh solution, which is a thin section run only on the
medium mesh, and a small drag (a 0.004 difference). Neither is a clear miss by the gate, neither
is cleared.

**The doubtful verdicts were deserved.** Case 4 is the one clearly wrong GNN answer (Cl 1.38
where the solver finds a stalled flow near 0.9), and the physics check caught it. Case 12 is off
by 0.11 and novelty caught it. Case 8 is close to the solver, so that one was caution.

**At 14 to 15 degrees on thick or cambered sections OpenFOAM gives no answer.** Cases 5 and 7
diverged in the first 200 iterations with the worker's relaxation (U 0.9, k and omega 0.7). With
U 0.7 and k/omega 0.5, case 5 stayed stable longer but Cl was still climbing at 6,000 iterations
and it diverged at 10,500. The gate trusted both, so nothing here says the GNN is wrong there,
but if the gate had sent them to the worker, the worker could not have checked them. A steady
RANS solver near stall may simply have no steady answer to find.

**The GNN reads Cl slightly high near stall.** Every case at 12 degrees or more has a positive
Cl error (+0.015 to +0.11). The 22 test airfoils at 12 degrees or more read +0.007 high on
average, so the bias grows toward the corners.

## Not changed

No threshold changes: on the cases with a credible reference the trusted verdict held, and 12
cases are too few to recalibrate on. Possible follow-ups: solve thin sections (under about 8%
thick) on the fine mesh in the worker, and a gentler start for the solver near stall.
