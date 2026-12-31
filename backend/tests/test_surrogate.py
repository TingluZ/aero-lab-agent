import math

import pytest

from app.surrogate.envelope import U_MAX, U_MIN, check_envelope
from app.surrogate.naca import parse_naca
from app.surrogate.predictor import CaseInput, ThinAirfoilPredictor, get_predictor


@pytest.mark.parametrize(
    "code, family, params, name",
    [
        ("NACA 2412", "4", (2, 4, 12), "NACA 2412"),
        ("naca0012", "4", (0, 0, 12), "NACA 0012"),
        ("4412", "4", (4, 4, 12), "NACA 4412"),
        ("NACA 23012", "5", (2, 3, 0, 12), "NACA 23012"),
        ("naca-23112", "5", (2, 3, 1, 12), "NACA 23112"),
    ],
)
def test_parse_naca(code, family, params, name):
    foil = parse_naca(code)
    assert foil.family == family and foil.params == params and foil.code == name


@pytest.mark.parametrize(
    "code", ["NACA 2400", "NACA 2012", "NACA 23212", "NACA 20012", "S1223", "", "NACA 123456"]
)
def test_parse_naca_rejects(code):
    with pytest.raises(ValueError):
        parse_naca(code)


def test_symmetric_airfoil_lift_slope_is_two_pi():
    pred = ThinAirfoilPredictor().predict(CaseInput("NACA 0012", aoa_deg=5, u_inf=50))
    assert pred.cl == pytest.approx(2 * math.pi * math.radians(5))


def test_naca2412_zero_lift_angle_matches_textbook():
    # Thin-airfoil theory gives about -2.08 deg for NACA 2412
    # (Anderson, Fundamentals of Aerodynamics)
    alpha0 = math.degrees(ThinAirfoilPredictor.zero_lift_angle(parse_naca("NACA 2412")))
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


def test_gnn_predictions_beyond_the_limit_wait_their_turn(monkeypatch):
    import threading
    import time

    from app.config import settings
    from app.surrogate.predictor import GnnPredictor

    monkeypatch.setattr(settings, "PREDICT_AT_ONCE", 2)
    monkeypatch.setattr(GnnPredictor, "_slot_sem", None)
    running, peak, guard = 0, 0, threading.Lock()

    def slow(self, case, foil):
        nonlocal running, peak
        with guard:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with guard:
            running -= 1

    monkeypatch.setattr(GnnPredictor, "_predict", slow)
    case = CaseInput(airfoil="NACA 2412", aoa_deg=4, u_inf=50)
    threads = [
        threading.Thread(target=GnnPredictor(artifact_dir="x").predict, args=(case,))
        for _ in range(6)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == 2
