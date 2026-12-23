# The app's GNN answers and trust verdicts vs CFD: seed-ensemble gate (2026-12-23)

`backend/scripts/validate_gnn.py` on the 20 exported AirfRANS test cases, now run through the
app's own path: `GnnPredictor` on the case's exact airfoil (mesh morphed from the closest fitting
template; mean of the 3 seeds in the Hub's `forces-v2` export), then the trust gate (decision
0017). Earlier runs: [forces-v2](2026-12-23-forces-v2-vs-cfd.md),
[first model](2026-12-18-gnn-vs-cfd.md).

## What it shows

- **The gate now separates good and bad lift answers.** 13 cases trusted, mean |Cl error| 0.060
  (worst 0.136), against 7 doubtful at 0.182 (worst 0.443). Every case with an error above 0.15 is
  doubtful. The seed spread tracks the error (Spearman 0.77 here, 0.41 on the 200 test airfoils).
- **The trusted answers are as good as thin-airfoil theory on average** (0.060 vs 0.063 on all
  20), and better where the theory fails: near stall (NACA 2018 at 14.7 deg: CFD 1.394, GNN
  1.472, theory 1.611) where the theory has no stall.
- **The ensemble mean is not better than seed 44 alone on these 20** (0.103 vs 0.094 for seed 44 on the
  original meshes; on 200 test airfoils it is, 0.086 vs 0.096). Twenty cases are too few to choose on; the
  larger test set decides.
- **Drag is still not usable**: Cd <= 0 in 10 of 20, mean |Cd error| 0.0199 against 0.0038 for
  the flat-plate estimate. It no longer affects the verdict; every case carries the drag flag.
- Before this change, the same run marked 12 cases doubtful, 5 of them only because Cd was
  negative, with lift errors of 0.010 to 0.137.

## Table

| case | airfoil | aoa | U | Cl CFD | Cl GNN | Cl theory | seed spread | mesh spread | Cd CFD | Cd GNN | Cd theory | wall u/U | verdict | failed checks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | NACA 0708 | 6.34 | 85.8 | 0.750 | 0.807 | 0.756 | 0.069 | 0.009 | 0.0094 | 0.0042 | 0.0078 | 0.018 | trusted |  |
| 19 | NACA 27013 | 9.57 | 86.3 | 1.222 | 1.179 | 1.263 | 0.168 | 0.009 | 0.0133 | -0.0000 | 0.0085 | 0.018 | trusted |  |
| 35 | NACA 4516 | 2.97 | 42.9 | 0.763 | 0.854 | 0.855 | 0.357 | 0.042 | 0.0121 | 0.0068 | 0.0105 | 0.026 | doubtful | ensemble |
| 37 | NACA 4307 | -1.09 | 78.2 | 0.321 | 0.321 | 0.329 | 0.061 | 0.029 | 0.0078 | 0.0038 | 0.0077 | 0.012 | trusted |  |
| 61 | NACA 1014 | 10.77 | 59.8 | 1.120 | 1.077 | 1.181 | 0.072 | 0.011 | 0.0145 | -0.0059 | 0.0093 | 0.019 | trusted |  |
| 64 | NACA 23017 | 0.93 | 64.1 | 0.219 | 0.227 | 0.222 | 0.116 | 0.005 | 0.0100 | 0.0102 | 0.0101 | 0.008 | trusted |  |
| 67 | NACA 6415 | -0.13 | 32.9 | 0.528 | 0.971 | 0.596 | 0.822 | 0.068 | 0.0116 | -0.0188 | 0.0109 | 0.036 | doubtful | ensemble, baseline |
| 96 | NACA 13110 | 1.87 | 42.3 | 0.254 | 0.138 | 0.252 | 0.303 | 0.009 | 0.0090 | -0.0043 | 0.0093 | 0.020 | doubtful | ensemble |
| 99 | NACA 4008 | -1.93 | 80.6 | -0.213 | -0.175 | -0.212 | 0.054 | 0.026 | 0.0076 | 0.0020 | 0.0078 | 0.014 | trusted |  |
| 104 | NACA 0516 | 3.83 | 45.2 | 0.426 | 0.436 | 0.451 | 0.153 | 0.003 | 0.0106 | -0.0012 | 0.0104 | 0.018 | trusted |  |
| 109 | NACA 4608 | 7.35 | 49.0 | 1.299 | 1.368 | 1.394 | 0.140 | 0.077 | 0.0134 | 0.0000 | 0.0086 | 0.019 | trusted |  |
| 120 | NACA 1617 | 8.19 | 63.8 | 0.921 | 0.910 | 0.997 | 0.086 | 0.007 | 0.0127 | -0.0033 | 0.0099 | 0.014 | doubtful | novelty |
| 123 | NACA 03116 | -4.94 | 39.5 | -0.478 | -0.291 | -0.512 | 0.270 | 0.047 | 0.0113 | -0.0543 | 0.0109 | 0.036 | doubtful | ensemble, baseline |
| 124 | NACA 5211 | -3.90 | 81.1 | 0.046 | -0.071 | 0.052 | 0.135 | 0.039 | 0.0088 | 0.0114 | 0.0083 | 0.019 | trusted |  |
| 127 | NACA 2018 | 14.69 | 78.5 | 1.394 | 1.472 | 1.611 | 0.096 | 0.005 | 0.0219 | 0.0274 | 0.0098 | 0.023 | trusted |  |
| 137 | NACA 16006 | 12.11 | 52.5 | 1.325 | 1.428 | 1.436 | 0.169 | 0.024 | 0.0238 | 0.0663 | 0.0082 | 0.032 | trusted |  |
| 143 | NACA 17010 | 5.78 | 35.5 | 0.765 | 0.609 | 0.775 | 0.485 | 0.007 | 0.0111 | -0.0314 | 0.0097 | 0.021 | doubtful | ensemble, baseline |
| 149 | NACA 5209 | 14.04 | 35.4 | 1.788 | 2.054 | 2.044 | 0.280 | 0.046 | 0.0286 | 0.0037 | 0.0095 | 0.026 | doubtful | ensemble, physics |
| 180 | NACA 6608 | -2.72 | 54.8 | 0.470 | 0.607 | 0.548 | 0.198 | 0.079 | 0.0091 | -0.0293 | 0.0084 | 0.019 | trusted |  |
| 190 | NACA 14116 | 8.67 | 39.0 | 0.939 | 0.863 | 1.010 | 0.194 | 0.006 | 0.0142 | -0.0226 | 0.0108 | 0.019 | trusted |  |

mean |Cl error|: GNN 0.103, thin-airfoil 0.063
gate: 13 trusted (mean |Cl error| 0.060, max 0.136), 7 not trusted (mean 0.182, max 0.443)
Spearman(seed Cl spread, |Cl error|): 0.77
mean |Cd error|: GNN 0.0199, flat-plate 0.0038 (CFD mean 0.0130); GNN Cd <= 0 in 10 cases
