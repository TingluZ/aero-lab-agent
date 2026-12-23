# GNN vs CFD on the exported AirfRANS test cases: forces-v2 model (2026-12-23)

`backend/scripts/validate_gnn.py` on the same 20 test simulations as
[2026-12-18-gnn-vs-cfd.md](2026-12-18-gnn-vs-cfd.md), now with the Hugging Face artifacts' `forces-v2`
branch (tingluzhang/airfrans-gnn): a GraphSAGE retrained in airfrans-fno-gnn for lift and drag, with
an extra surface loss and a pooled airfoil-shape context (`gnn_h32_l4_k8_gc16_s44_sw1`, the best of
3 seeds). Same columns and method as before.

## What it shows

- **Lift is now close to usable:** mean |Cl error| 0.094, from 0.246 with the previous model
  (thin-airfoil theory: 0.063). The cambered cases that failed most are fixed, e.g. NACA 6608:
  CFD 0.470, previous model -0.06, now 0.508. On the 200 AirfRANS test simulations,
  airfrans-fno-gnn measures Cl MAE 0.096 for this seed and 0.086 for the 3-seed ensemble.
- **The morph needed one fix for this model:** at the sharp trailing edge, AirfRANS's normal is
  the bisector of its two neighbours, while morph.py used the outline's one-sided normal there.
  The old model only used normals locally, so it didn't notice; the shape context max-pools over
  the surface, and that one point doubled the Cl error on morphed meshes (0.225 vs 0.106 on the
  original meshes). With the fix (decision 0016) both are 0.106 on the 17 fitting templates.
- **Drag is still not usable:** mean |Cd error| 0.0154 (previous 0.0708; flat-plate 0.0038), and 7
  of 20 cases still have negative Cd. The wall speed dropped from 0.12 to 0.03 U, but the viscous
  drag's sign is not reliable (airfrans-fno-gnn: it changes between seeds).
- **Template disagreement** in Cl is now 0.01 to 0.04 (was ~0.001): the context makes the model
  depend on the mesh's surface sampling a little. Still below the gate's 0.1 threshold.

## Table

model gnn_h32_l4_k8_gc16_s44_sw1

| case | airfoil | aoa | U | Cl CFD | Cl GNN | Cl morph | Cl theory | Cd CFD | Cd GNN | Cd theory | wall u/U | upstream err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | NACA 0708 | 6.34 | 85.8 | 0.750 | 0.775 | 0.775 | 0.756 | 0.0094 | 0.0076 | 0.0078 | 0.028 | 0.043 |
| 19 | NACA 27013 | 9.57 | 86.3 | 1.222 | 1.129 | 1.129 | 1.263 | 0.0133 | 0.0059 | 0.0085 | 0.028 | 0.054 |
| 35 | NACA 4516 | 2.97 | 42.9 | 0.763 | 0.668 | 0.668 | 0.855 | 0.0121 | 0.0145 | 0.0105 | 0.041 | 0.083 |
| 37 | NACA 4307 | -1.09 | 78.2 | 0.321 | 0.296 | 0.296 | 0.329 | 0.0078 | -0.0035 | 0.0077 | 0.022 | 0.043 |
| 61 | NACA 1014 | 10.77 | 59.8 | 1.120 | 1.101 | nan | 1.181 | 0.0145 | 0.0007 | 0.0093 | 0.028 | 0.088 |
| 64 | NACA 23017 | 0.93 | 64.1 | 0.219 | 0.272 | 0.272 | 0.222 | 0.0100 | 0.0146 | 0.0101 | 0.017 | 0.075 |
| 67 | NACA 6415 | -0.13 | 32.9 | 0.528 | 0.592 | 0.592 | 0.596 | 0.0116 | 0.0244 | 0.0109 | 0.057 | 0.237 |
| 96 | NACA 13110 | 1.87 | 42.3 | 0.254 | 0.020 | 0.020 | 0.252 | 0.0090 | -0.0057 | 0.0093 | 0.025 | 0.153 |
| 99 | NACA 4008 | -1.93 | 80.6 | -0.213 | -0.183 | nan | -0.212 | 0.0076 | 0.0037 | 0.0078 | 0.020 | 0.047 |
| 104 | NACA 0516 | 3.83 | 45.2 | 0.426 | 0.402 | 0.402 | 0.451 | 0.0106 | 0.0062 | 0.0104 | 0.018 | 0.061 |
| 109 | NACA 4608 | 7.35 | 49.0 | 1.299 | 1.398 | 1.398 | 1.394 | 0.0134 | -0.0140 | 0.0086 | 0.039 | 0.183 |
| 120 | NACA 1617 | 8.19 | 63.8 | 0.921 | 0.964 | 0.964 | 0.997 | 0.0127 | 0.0147 | 0.0099 | 0.023 | 0.051 |
| 123 | NACA 03116 | -4.94 | 39.5 | -0.478 | -0.456 | -0.456 | -0.512 | 0.0113 | -0.0101 | 0.0109 | 0.051 | 0.084 |
| 124 | NACA 5211 | -3.90 | 81.1 | 0.046 | -0.148 | -0.148 | 0.052 | 0.0088 | 0.0142 | 0.0083 | 0.033 | 0.117 |
| 127 | NACA 2018 | 14.69 | 78.5 | 1.394 | 1.411 | nan | 1.611 | 0.0219 | 0.0179 | 0.0098 | 0.048 | 0.104 |
| 137 | NACA 16006 | 12.11 | 52.5 | 1.325 | 1.338 | 1.338 | 1.436 | 0.0238 | 0.0267 | 0.0082 | 0.054 | 0.138 |
| 143 | NACA 17010 | 5.78 | 35.5 | 0.765 | 0.437 | 0.437 | 0.775 | 0.0111 | -0.0376 | 0.0097 | 0.034 | 0.234 |
| 149 | NACA 5209 | 14.04 | 35.4 | 1.788 | 2.142 | 2.142 | 2.044 | 0.0286 | 0.0637 | 0.0095 | 0.057 | 0.226 |
| 180 | NACA 6608 | -2.72 | 54.8 | 0.470 | 0.508 | 0.508 | 0.548 | 0.0091 | -0.0348 | 0.0084 | 0.039 | 0.088 |
| 190 | NACA 14116 | 8.67 | 39.0 | 0.939 | 0.838 | 0.838 | 1.010 | 0.0142 | -0.0268 | 0.0108 | 0.031 | 0.121 |

mean |Cl error|: GNN 0.094, thin-airfoil 0.063
mean |Cd error|: GNN 0.0154, flat-plate 0.0038 (CFD mean 0.0130)
