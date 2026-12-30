"""The panel method (app/surrogate/panel.py) that gives forces-v3 its potential-flow input."""

import math
from pathlib import Path

import numpy as np
import pytest

from app.surrogate.naca import parse_naca
from app.surrogate.panel import clockwise_from_te, panel_field, signed_area, solve

DATA = Path(__file__).parent / "data"


def _outline(code, n=240):
    """Counter-clockwise ring from the app's NACA geometry, put clockwise from the TE."""
    foil = parse_naca(code)
    ring = foil.point(np.linspace(0, 1, n, endpoint=False))
    return ring[clockwise_from_te(ring)]


def test_clockwise_from_te_starts_at_the_trailing_edge_and_turns_clockwise():
    ring = parse_naca("NACA 2412").point(np.linspace(0, 1, 100, endpoint=False))
    assert signed_area(ring) > 0  # the app's outlines run counter-clockwise
    out = ring[clockwise_from_te(ring)]
    assert signed_area(out) < 0 and out[0, 0] == ring[:, 0].max()


def test_symmetric_airfoil_has_no_lift_at_zero_angle_and_no_drag():
    field = panel_field(_outline("NACA 0012"), np.array([[2.0, 0.3]]))
    cl, cd = field.forces(0.0)
    assert abs(cl) < 1e-6 and abs(cd) < 1e-3  # discretisation: ~1e-4 with 240 panels


def test_lift_slope_is_a_bit_above_two_pi_for_a_thick_section():
    """Potential flow around a 12% section: slightly more than thin-airfoil theory's 2 pi."""
    field = panel_field(_outline("NACA 0012"), np.array([[2.0, 0.3]]))
    a = math.radians(4.0)
    cl, cd = field.forces(a)
    assert 2 * math.pi * a < cl < 1.12 * 2 * math.pi * a
    assert abs(cd) < 1e-3  # d'Alembert


def test_any_angle_is_the_sum_of_two_unit_flows():
    """Superposition: Cp from the cached unit flows equals a fresh solve at that angle."""
    xy = _outline("NACA 4415")
    pts = np.array([[-0.3, 0.1], [0.5, 0.2], [1.4, -0.05], [0.3, -0.12]])
    field = panel_field(xy, pts)
    flows = solve(xy)
    for deg in (-5.0, 3.0, 14.0):
        a = math.radians(deg)
        v = math.cos(a) * flows.velocity(pts)[0] + math.sin(a) * flows.velocity(pts)[1]
        np.testing.assert_allclose(field.cp(a), 1 - (v**2).sum(-1), atol=1e-12)


def test_matches_the_training_code():
    """tests/data/sage_v3_reference.npz holds airfrans-fno-gnn's panel.solve(...).cp() on a
    NACA 4415-like outline at 7 deg (surface nodes and points off the wall)."""
    ref = np.load(DATA / "sage_v3_reference.npz")
    field = panel_field(ref["outline"], ref["pos"])
    a = float(ref["aoa"])
    np.testing.assert_allclose(field.cp(a), ref["cp_inv"], atol=1e-10)
    np.testing.assert_allclose(field.forces(a), ref["panel_forces"], atol=1e-10)
    assert field.on_node.sum() == len(ref["outline"])


def test_counter_clockwise_outline_is_refused():
    xy = _outline("NACA 0012")
    with pytest.raises(ValueError, match="clockwise"):
        solve(xy[::-1])
