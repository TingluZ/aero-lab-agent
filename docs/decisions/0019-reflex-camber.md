# 19. NACA 5-digit reflex airfoils: real shape here, marked unseen by the trust gate

Date: 2026-12-23 · Status: accepted

**Context.** NACA 23012 and 23112 gave identical results. `_camber5` copied AirfRANS's generator
(`airfrans.naca_generator.camber_line`, v0.1.5.1), which reuses the normal camber line's r for
the reflex branch. With that r, r - x_f = r sqrt(r/3), so k2/k1 = (3(r - x_f)^2 - r^3)/(1 - r)^3
is exactly 0 and the reflex formula reduces term by term to the normal one. The bug is in the
generator, so it is in the dataset: 202 of the 386 five-digit training simulations (and 23 of 36
validation ones) are named Q = 1 but are normal 5-digit airfoils. The GNN has never seen a true
reflex trailing edge.

In the NACA reflex series r is set by zero pitching moment about the quarter chord, and k1 by the
design lift (Abbott and von Doenhoff: 231 -> r 0.217, 251 -> r 0.441).

**Options.**
1. Keep AirfRANS's shape for Q = 1: matches the training data, but "NACA 23112" would not be a
   23112, and the OpenFOAM check would verify the wrong airfoil.
2. Draw the real reflex shape everywhere and let the novelty check catch it. Measured: it
   doesn't. 23112 at 5 deg sits at distance 0.67 against a threshold of 1.16 (23012: 0.59); the
   descriptor's camber at 85% moves by only 0.002 chord.
3. Draw the real reflex shape, record AirfRANS's Q = 1 simulations as the Q = 0 shape they are,
   and make the geometry-family check fail for Q = 1.

**Decision.** Option 3.
- `naca._camber5`: reflex r is the root of A1 = A2 (thin-airfoil Cm_c/4 = pi/4 (A2 - A1) = 0),
  k1 from Cl_design = pi A1. Reproduces the published r to the digits given.
- `naca.from_airfrans_name` returns Q = 0 for AirfRANS names with Q = 1. Used by the novelty
  index, template morphing and the validation scripts, which all need the shape that was
  simulated.
- `trust.check_family`: Q = 1 fails -> verdict "out_of_envelope", so the agent queues an
  OpenFOAM check for it like any untrusted case.
- `parse_naca` refuses 5-digit codes whose camber line has no solution (reflex position digit 8
  or 9, normal digit 9; the last used to crash with a math domain error).

**Why.** The user asks for a real airfoil and the solver must check that airfoil. The surrogate
is honest about it by refusing to vouch for a shape it never saw, which is the trust gate's job.

**Consequences.** Cases stored before this change with a Q = 1 code hold results for the normal
shape; re-run them. Reflex shifts the zero-lift angle from -1.09 to -0.78 deg for 23112 (about
0.03 less Cl in thin-airfoil theory) and removes the nose-down moment.
