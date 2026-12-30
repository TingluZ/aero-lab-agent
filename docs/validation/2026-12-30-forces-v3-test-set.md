# forces-v3 in the app: 200 AirfRANS test airfoils (30 December 2026)

Model: Hub `tingluzhang/airfrans-gnn`, branch `forces-v3` (3 seeds,
`gnn_h64_l4_k8_gc16_lr0.001_s4X_sw1_ws1_pp_fu_cd0.1_cl0.1`). Decision 0022.

## 1. Is the port exact?

| check | result |
|---|---|
| NumPy `predict_all` vs airfrans-fno-gnn's PyTorch `inference.predict_case`, real weights, all 4 checkpoints, exported case 2 (180k points) | fields within 1.7e-6 of the largest value, shear within 7e-7 (float32 round-off) |
| `panel.py` vs the training repo's `panel.py`, same case, 21k points + every surface node | Cp equal to 4e-14; Cl and Cd of the panel solution equal |
| App integration (`forces.integrate` with the shear output and AirfRANS's point normals) on the exported meshes vs the training repo's per-case ensemble results | Cl, Cd, Cd_p, Cd_v equal to 1e-7 on the 4 cases compared; before switching to AirfRANS's point-normal rule, Cd_p was ~0.0001 higher (segment normals) |
| CI: `tests/test_gnn.py::test_numpy_forces_v3_matches_pytorch` (tiny model with every option) and `tests/test_panel.py` | pass |

## 2. The app's path on the whole test split

`scripts/validate_gnn_test_set.py`: each airfoil runs as the app runs it, on a mesh morphed from
the nearest of the 20 exported templates (20 airfoils land on their own mesh, 180 on a morphed
one), against AirfRANS's own CFD force coefficients. Rows (signals included):
[2026-12-30-forces-v3-test-set.jsonl](2026-12-30-forces-v3-test-set.jsonl). The run used 3
template meshes; the rows keep the first 2, as the app now runs.

For comparison, airfrans-fno-gnn's own test (original meshes, AirfRANS force code): Cl MAE
0.0075, Cd MAE 0.00075. Here, morphing costs a little lift accuracy: Cl MAE 0.0060 on the 20 own
meshes, 0.0088 on the 180 morphed ones (Cd median error 3.8% vs 4.4%).

### Errors

| | Cl MAE | Cl max | Cd MAE | Cd bias | Cd error, median / 95th / max | Cd <= 0 |
|---|---:|---:|---:|---:|---:|---:|
| all | 0.0085 | 0.141 | 0.00074 | +0.00063 | 4.4% / 15.2% / 19.4% | 0 |
| -6 to 0 deg (55) | 0.0129 | 0.141 | 0.00059 | +0.00048 | 5.5% / 15.5% / 16.9% | |
| 0 to 5 deg (46) | 0.0058 | 0.023 | 0.00047 | +0.00038 | 2.8% / 11.8% / 16.1% | |
| 5 to 10 deg (61) | 0.0061 | 0.037 | 0.00078 | +0.00065 | 4.4% / 17.1% / 19.4% | |
| 10 to 13 deg (20) | 0.0049 | 0.014 | 0.00119 | +0.00110 | 4.7% / 13.5% / 15.3% | |
| 13 to 16 deg (18) | 0.0145 | 0.070 | 0.00124 | +0.00107 | 4.5% / 11.6% / 12.2% | |

### Signals: spread over the test set, and rank correlation with the errors

| signal | median | 95th | max | Spearman with Cl error | with Cd error (relative) |
|---|---:|---:|---:|---:|---:|
| seed Cl spread | 0.01354 | 0.03921 | 0.05205 | +0.32 | +0.33 |
| seed Cd spread / Cd | 0.1769 | 0.3247 | 0.4276 | +0.12 | -0.06 |
| mesh Cl spread | 0.001924 | 0.008474 | 0.02025 | +0.28 | +0.37 |
| wall speed / U | 0.01089 | 0.01896 | 0.05434 | +0.32 | +0.30 |
| upstream speed error | 0.03726 | 0.05047 | 0.0609 | +0.14 | +0.20 |
| novelty | 0.6663 | 1.227 | 1.988 | +0.20 | +0.31 |
| Cl gap to thin-airfoil theory | 0.03474 | 0.2131 | 0.3997 | +0.25 | +0.41 |
| panel suction peak (-Cp min) | 2.16 | 12.81 | 27.62 | +0.01 | +0.16 |

### Gate, with the thresholds in trust.py (97.5th percentile of each signal)

| verdict | cases | Cl MAE | Cl max | Cd error, median / max | drag validated |
|---|---:|---:|---:|---:|---:|
| trusted | 171 | 0.0068 | 0.034 | 3.7% / 18.0% | 171 |
| doubtful | 29 | 0.0186 | 0.141 | 9.2% / 19.4% | 0 |

failed checks: {'ensemble': 4, 'physics': 9, 'novelty': 14, 'baseline': 5, 'mesh': 4}

The trusted cases: Cd within 3.7% of CFD at the median, 11.8% at the 95th percentile, 18.0%
worst; Cl within 0.034. The largest Cl error in the set (0.141, a 17.7% thick section at -3.3
deg) is doubtful. Drag reads high by +0.00063 on average (5% of Cd), mostly pressure drag, more
at 10 to 16 deg; no correction is applied.

### Threshold choice

| thresholds | doubtful | trusted Cl MAE (max) | trusted Cd error, median / 95th | Cl error > 0.05 caught | Cd error > 15% caught |
|---|---:|---:|---:|---:|---:|
| forces-v2's (seed 0.2, mesh 0.1, wall 0.04, upstream 0.09) | 17 (8%) | 0.0072 (0.045) | 4.0% / 13.3% | 2 / 2 | 3 / 12 |
| **97.5th percentile (chosen)**: seed 0.045, mesh 0.01, wall 0.026, upstream 0.052 | 29 (14%) | 0.0068 (0.034) | 3.7% / 11.8% | 2 / 2 | 7 / 12 |
| 95th percentile | 42 (21%) | 0.0064 (0.034) | 3.4% / 11.8% | 2 / 2 | 8 / 12 |

With forces-v2's thresholds only novelty and the thin-airfoil baseline ever fire. The 95th
percentile sends half as many cases again to the solver for one more large drag error caught.
The test split is in distribution: it has almost no bad answers, so these thresholds mean
"unusual for this model". OpenFOAM runs on requests at the edge of the parameter box are the next
calibration.

### Signals not used

- Seed Cd spread: the seeds disagree on Cd by ~18% of Cd at the median, yet their mean is within
  4%; the spread doesn't track the error (Spearman -0.06).
- Panel suction peak (how hard the leading edge is loaded): forces-v3's surface Cp is worst at
  12 to 15 deg on thin sections, but the forces there are not (Spearman with Cl error 0.01, Cd
  0.16), so it isn't a gate check. Stored as `cp_inv_min` in each prediction's signals.

## 3. Time

On 4 cores: a new airfoil ~19 s with 2 meshes (~29 s with 3), of which the panel method is ~7 s
per mesh; another angle on the same airfoil ~1.5 s (cached mesh, adjacency and unit flows).
