import math

import pytest

from app.surrogate.envelope import U_MAX, U_MIN, check_envelope
from app.surrogate.naca import parse_naca4
from app.surrogate.predictor import CaseInput, ThinAirfoilPredictor, get_predictor


@pytest.mark.parametrize(
    "code, expected",
    [("NACA 2412", (0.02, 0.4, 0.12)), ("naca0012", (0.0, 0.0, 0.12)), ("4412", (0.04, 0.4, 0.12))],
)
def test_parse_naca4(code, expected):
    foil = parse_naca4(code)
    assert (foil.m, foil.p, foil.t) == pytest.approx(expected)


@pytest.mark.parametrize("code", ["NACA 23012", "NACA 2400", "NACA 2012", "S1223", ""])
def test_parse_naca4_rejects(code):
    with pytest.raises(ValueError):
        parse_naca4(code)


def test_symmetric_airfoil_lift_slope_is_two_pi():
    pred = ThinAirfoilPredictor().predict(CaseInput("NACA 0012", aoa_deg=5, u_inf=50))
    assert pred.cl == pytest.approx(2 * math.pi * math.radians(5))


def test_naca2412_zero_lift_angle_matches_textbook():
    # Thin-airfoil theory gives about -2.08 deg for NACA 2412
    # (Anderson, Fundamentals of Aerodynamics)
    alpha0 = math.degrees(ThinAirfoilPredictor.zero_lift_angle(parse_naca4("NACA 2412")))
    assert alpha0 == pytest.approx(-2.08, abs=0.02)


def test_drag_is_small_positive_and_falls_with_reynolds():
    slow = ThinAirfoilPredictor().predict(CaseInput("NACA 2412", 4, U_MIN)).cd
    fast = ThinAirfoilPredictor().predict(CaseInput("NACA 2412", 4, U_MAX)).cd
    assert 0.005 < fast < slow < 0.02


def test_envelope():
    assert check_envelope(4, 50).in_envelope
    out = check_envelope(20, 10)
    assert not out.in_envelope and len(out.reasons) == 2


def test_unknown_predictor():
    with pytest.raises(ValueError, match="Unknown predictor"):
        get_predictor("magic")
