# OpenFOAM solver check vs AirfRANS CFD, and the trust gate's curve (2026-12-23)

The 20 exported AirfRANS test cases (`backend/artifacts/airfrans-gnn`), each solved again with
the app's own OpenFOAM runner at the medium level (68-69k cells, first cell 2e-6 c, 4 cores),
and predicted by the GNN with its trust verdict. Reference: AirfRANS' own CFD, integrated with
`forces.py`. Raw rows: `2026-12-23-openfoam-vs-airfrans.json`.

    cd backend
    uv run python scripts/validate_openfoam.py --out ../docs/validation/2026-12-23-openfoam-vs-airfrans.json
    uv run --with matplotlib python scripts/gate_curve.py ../docs/validation/2026-12-23-openfoam-vs-airfrans.json \
        --plot ../docs/validation/2026-12-23-gate-curve.png

## The solver check

- **17 of 20 runs settle.** On those, mean |Cl error| **0.004** (max 0.013) and mean |Cd error|
  **3.0%** (max 9.9%) against AirfRANS. For comparison, the GNN's mean |Cl error| on the same
  cases is 0.095 and its Cd is off by 167% on average. Wall time 2 to 5 minutes (median 170 s).
- **3 runs don't settle and the worker refuses them** (no result stored, the job fails with the
  reason):
  - case 109, NACA 4608 at 7.4 degrees: the mean was right (Cl 1.314 vs 1.299) but still moving
    at the 3,000-iteration cap. A false refusal.
  - case 137, NACA 16006 at 12.1 degrees: our run stalls (Cl 0.74, Cd 0.078) where AirfRANS
    stays attached (1.32). A thin section near stall is mesh-sensitive; our leading edge is
    coarser than AirfRANS'.
  - case 149, NACA 5209 at 14.0 degrees: diverged with the default relaxation. With U 0.7 and
    k/omega 0.5 it stays stable but Cl is still climbing at 3,000 iterations (1.49 vs 1.79).
    Since this run the runner also reports a blow-up (|Cl| > 4 or Cd <= 0) as a failure.
- So the check is a good reference below about 11 degrees; near stall it can refuse or (if it
  settled on a stalled solution) disagree with AirfRANS. Case 127 (NACA 2018, 14.7 degrees)
  did settle, within 1%.

| case | airfoil | aoa | U | Cl CFD | Cl OF | Cl err % | Cd CFD | Cd OF | Cd err % | its | time s | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | NACA 0708 | 6.34 | 85.8 | 0.750 | 0.743 | -0.8 | 0.0094 | 0.0097 | +3.3 | 1500 | 162 |
| 19 | NACA 27013 | 9.57 | 86.3 | 1.222 | 1.215 | -0.6 | 0.0133 | 0.0138 | +3.6 | 2000 | 170 |
| 35 | NACA 4516 | 2.97 | 42.9 | 0.763 | 0.764 | +0.0 | 0.0121 | 0.0120 | -0.3 | 1500 | 171 |
| 37 | NACA 4307 | -1.09 | 78.2 | 0.321 | 0.320 | -0.5 | 0.0078 | 0.0074 | -4.6 | 1000 | 191 |
| 61 | NACA 1014 | 10.77 | 59.8 | 1.120 | 1.111 | -0.8 | 0.0145 | 0.0152 | +5.0 | 2000 | 208 |
| 64 | NACA 23017 | 0.93 | 64.1 | 0.219 | 0.218 | -0.1 | 0.0100 | 0.0095 | -4.7 | 2500 | 290 |
| 67 | NACA 6415 | -0.13 | 32.9 | 0.528 | 0.522 | -1.2 | 0.0116 | 0.0104 | -9.9 | 1500 | 199 |
| 96 | NACA 13110 | 1.87 | 42.3 | 0.254 | 0.253 | -0.7 | 0.0090 | 0.0089 | -0.6 | 1000 | 121 |
| 99 | NACA 4008 | -1.93 | 80.6 | -0.213 | -0.212 | +0.5 | 0.0076 | 0.0075 | -1.8 | 1000 | 135 |
| 104 | NACA 0516 | 3.83 | 45.2 | 0.426 | 0.423 | -0.8 | 0.0106 | 0.0104 | -2.1 | 1500 | 146 |
| 109 | NACA 4608 | 7.35 | 49.0 | 1.299 | 1.314 | +1.1 | 0.0134 | 0.0144 | +8.0 | 3000 | 276 | not settled: refused by the worker |
| 120 | NACA 1617 | 8.19 | 63.8 | 0.921 | 0.918 | -0.4 | 0.0127 | 0.0130 | +2.0 | 2000 | 139 |
| 123 | NACA 03116 | -4.94 | 39.5 | -0.478 | -0.475 | +0.8 | 0.0113 | 0.0112 | -0.7 | 1500 | 117 |
| 124 | NACA 5211 | -3.90 | 81.1 | 0.046 | 0.051 | +10.8 | 0.0088 | 0.0088 | -0.1 | 2000 | 169 |
| 127 | NACA 2018 | 14.69 | 78.5 | 1.394 | 1.380 | -1.0 | 0.0219 | 0.0231 | +5.4 | 3000 | 237 |
| 137 | NACA 16006 | 12.11 | 52.5 | 1.325 | 0.737 | -44.4 | 0.0238 | 0.0783 | +228.8 | 3000 | 440 | not settled: refused by the worker |
| 143 | NACA 17010 | 5.78 | 35.5 | 0.765 | 0.761 | -0.6 | 0.0111 | 0.0112 | +1.5 | 1500 | 128 |
| 149 | NACA 5209 | 14.04 | 35.4 | 1.788 | -176.301 | -9961.7 | 0.0286 | -62.9540 | -219981.4 | 3000 | 278 | not settled: refused by the worker |
| 180 | NACA 6608 | -2.72 | 54.8 | 0.470 | 0.471 | +0.2 | 0.0091 | 0.0089 | -2.7 | 2000 | 253 |
| 190 | NACA 14116 | 8.67 | 39.0 | 0.939 | 0.936 | -0.4 | 0.0142 | 0.0145 | +1.8 | 2000 | 199 |

17/20 settled (the worker refuses the rest). On those, OpenFOAM vs AirfRANS: mean |Cl error| 0.004 (max 0.013, bias -0.003); mean |Cd error| 3.0% (max 9.9%, bias -0.3%). GNN mean |Cl error| on the same cases 0.095. Median wall time 170 s.

## The gate curve

![gate curve](2026-12-23-gate-curve.png)

A GNN answer is "bad" when its Cl is more than 0.1 off AirfRANS (the worker's `BAD_CL_ERROR`):
8 of the 20. Each panel lowers one signal's threshold from "escalate nothing" to "escalate
everything"; the dot is today's threshold. The combined gate (worst value / threshold over the
soft checks) is what makes the verdict.

- Today's gate sends **35%** of cases to the solver (7 of 20) and catches **5 of 8** bad
  answers, including all 4 with an error above 0.15. The 13 trusted answers have a mean |Cl
  error| of 0.060 (worst 0.136); the 7 others 0.182 (worst 0.443).
- The seed ensemble does almost all the work; the baseline check adds one catch. Novelty and
  mesh are no better than random on these cases, and physics catches one.
- Scored against our own OpenFOAM runs instead of AirfRANS (17 settled cases), the bad/good
  labels are the same: 6 bad, today's gate catches 4.

**Thresholds: kept as they are.** Lowering the seed-spread threshold from 0.2 to 0.16 would
catch 7 of 8 bad answers but send 55% of cases to the solver (11 of 20); 0.18 or 0.17 sends 45%
and catches 6. With 8 bad cases this curve is too coarse to move a threshold that was set on
200 test airfoils (decision 0017). Every solver run now stores a `surrogate_score` (error, bad,
whether the gate was right), so the next calibration can use those.

| case | airfoil | aoa | |Cl error| | bad | gate | ensemble | physics | baseline | novelty | mesh |
|---|---|---|---|---|---|---|---|---|---|---|
| 67 | NACA 6415 | -0.1 | 0.443 | yes | 4.11 | 4.11 | 0.90 | 2.50 | 0.99 | 0.68 |
| 149 | NACA 5209 | 14.0 | 0.266 | yes | 1.40 | 1.40 | 1.15 | 0.00 | 0.43 | 0.46 |
| 123 | NACA 03116 | -4.9 | 0.188 | yes | 1.48 | 1.35 | 0.91 | 1.48 | 0.73 | 0.47 |
| 143 | NACA 17010 | 5.8 | 0.157 | yes | 2.43 | 2.43 | 0.79 | 1.11 | 0.40 | 0.07 |
| 180 | NACA 6608 | -2.7 | 0.136 | yes | 0.99 | 0.99 | 0.49 | 0.39 | 0.88 | 0.79 |
| 124 | NACA 5211 | -3.9 | 0.117 | yes | 0.82 | 0.68 | 0.82 | 0.82 | 0.75 | 0.39 |
| 96 | NACA 13110 | 1.9 | 0.116 | yes | 1.51 | 1.51 | 0.49 | 0.76 | 0.62 | 0.09 |
| 137 | NACA 16006 | 12.1 | 0.103 | yes | 0.85 | 0.85 | 0.79 | 0.00 | 0.48 | 0.24 |
| 35 | NACA 4516 | 3.0 | 0.091 |  | 1.79 | 1.79 | 0.65 | 0.01 | 0.79 | 0.42 |
| 127 | NACA 2018 | 14.7 | 0.078 |  | 0.81 | 0.48 | 0.81 | 0.00 | 0.25 | 0.05 |
| 190 | NACA 14116 | 8.7 | 0.076 |  | 0.98 | 0.97 | 0.54 | 0.98 | 0.53 | 0.06 |
| 109 | NACA 4608 | 7.4 | 0.069 |  | 0.91 | 0.70 | 0.91 | 0.17 | 0.77 | 0.77 |
| 2 | NACA 0708 | 6.3 | 0.058 |  | 0.96 | 0.35 | 0.44 | 0.34 | 0.96 | 0.09 |
| 61 | NACA 1014 | 10.8 | 0.043 |  | 0.57 | 0.36 | 0.57 | 0.00 | 0.49 | 0.11 |
| 19 | NACA 27013 | 9.6 | 0.042 |  | 0.84 | 0.84 | 0.61 | 0.56 | 0.38 | 0.09 |
| 99 | NACA 4008 | -1.9 | 0.038 |  | 0.52 | 0.27 | 0.52 | 0.25 | 0.36 | 0.26 |
| 120 | NACA 1617 | 8.2 | 0.012 |  | 1.02 | 0.43 | 0.50 | 0.58 | 1.02 | 0.07 |
| 104 | NACA 0516 | 3.8 | 0.010 |  | 0.76 | 0.76 | 0.47 | 0.10 | 0.70 | 0.03 |
| 64 | NACA 23017 | 0.9 | 0.009 |  | 0.78 | 0.58 | 0.78 | 0.04 | 0.59 | 0.05 |
| 37 | NACA 4307 | -1.1 | 0.000 |  | 0.80 | 0.31 | 0.35 | 0.05 | 0.80 | 0.29 |

