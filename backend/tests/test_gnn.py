"""GNN surrogate: weights, geometry, mesh morph, forces, predictor and the field endpoint.

The real model files aren't in CI, so these run on synthetic artifacts (app/surrogate/devfixture)
with random weights. What they check is the plumbing and the maths, not the model's accuracy.
"""

import base64
import math
import pickle
import zipfile
from pathlib import Path

import numpy as np
import pytest

from app.config import settings
from app.surrogate.devfixture import make_dev_artifacts
from app.surrogate.forces import integrate
from app.surrogate.gnn import (
    GnnModel,
    TemplateCase,
    knn_mean_adjacency,
    load_manifest,
    load_template,
    load_torch_checkpoint,
    node_features,
)
from app.surrogate.morph import Outline, morph
from app.surrogate.naca import from_airfrans_name, parse_naca
from app.surrogate.predictor import CaseInput, GnnPredictor
from app.surrogate.trust import check_family
from tests.conftest import register_and_login

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory):
    return make_dev_artifacts(tmp_path_factory.mktemp("gnn"))


@pytest.fixture(scope="module")
def templates(artifacts):
    return [load_template(artifacts, e) for e in load_manifest(artifacts)]


# --- weights ------------------------------------------------------------------------------------
def test_numpy_sage_matches_pytorch_geometric():
    """tests/data was written by PyTorch 2.10 + PyG 2.8.1 from airfrans-fno-gnn's own GNN class:
    the same weights and inputs must give the same outputs here, without torch."""
    ckpt = load_torch_checkpoint(DATA / "tiny_gnn.pt")
    ref = np.load(DATA / "sage_reference.npz")
    identity = dict(x_mean=np.zeros(7), x_std=np.ones(7), y_mean=np.zeros(4), y_std=np.ones(4))
    model = GnnModel.from_state(ckpt["model"], ckpt["train_cfg"], identity)
    out = model.forward(ref["features"], knn_mean_adjacency(ref["pos"], model.k_neighbors))
    np.testing.assert_allclose(out, ref["output"], atol=1e-5)


def test_numpy_shape_context_matches_pytorch():
    """tests/data/tiny_gnn_gc.pt: airfrans-fno-gnn's GNN with the surface-shape encoder
    (global_context=16, non-trivial input stats and LayerNorm affine), outputs written by
    PyTorch 2.8 + PyG 2.6.1 on an ellipse 'airfoil' with normals at their real (~+-20) scale."""
    ckpt = load_torch_checkpoint(DATA / "tiny_gnn_gc.pt")
    ref = np.load(DATA / "sage_gc_reference.npz")
    identity = dict(x_mean=np.zeros(7), x_std=np.ones(7), y_mean=np.zeros(4), y_std=np.ones(4))
    model = GnnModel.from_state(ckpt["model"], ckpt["train_cfg"], identity)
    assert model.encoder is not None
    adj = knn_mean_adjacency(ref["pos"], model.k_neighbors)
    out = model.forward(ref["features"], adj, ref["surface"])
    np.testing.assert_allclose(out, ref["output"], atol=1e-5)
    with pytest.raises(ValueError, match="surface"):
        model.forward(ref["features"], adj)


def test_numpy_forces_v3_matches_pytorch():
    """tests/data/tiny_gnn_v3.pt: airfrans-fno-gnn's GNN with every forces-v3 option (shape
    context, wall-shear output, panel-pressure input, freestream units) and random weights. The
    reference is that repo's own inference.predict, written by tests/data/make_v3_reference.py
    (PyTorch 2.10, PyG 2.8.1): same normaliser, panel Cp, speed scaling and pressure add-back."""
    from app.surrogate.gnn import CF_SCALE, _normaliser
    from app.surrogate.panel import panel_field

    ckpt = load_torch_checkpoint(DATA / "tiny_gnn_v3.pt")
    ref = np.load(DATA / "sage_v3_reference.npz")
    norm = dict(np.load(DATA / "v3_normaliser.npz"))
    model = GnnModel.from_state(ckpt["model"], ckpt["train_cfg"], norm)
    assert model.panel_pressure and model.freestream_units and model.wall_shear
    assert model.run_name.endswith("_ws1_pp_fu")
    aoa, u_inf = float(ref["aoa"]), float(ref["u_inf"])
    cp_inv = panel_field(ref["outline"], ref["pos"]).cp(aoa)
    feats = node_features(ref["pos"], ref["sdf"], ref["normals"], aoa, u_inf)
    adj = knn_mean_adjacency(ref["pos"], model.k_neighbors)
    fields, shear = model.predict_all(feats, adj, ref["surface"], cp_inv)
    scale = np.abs(ref["fields"]).max(axis=0)
    np.testing.assert_allclose(fields / scale, ref["fields"] / scale, atol=1e-5)
    np.testing.assert_allclose(shear / (CF_SCALE * 0.5 * u_inf**2), ref["shear_raw"], atol=1e-5)
    with pytest.raises(ValueError, match="cp_inv"):
        model.predict_all(feats, adj, ref["surface"])
    assert _normaliser  # the loader the app uses for normaliser.npz


def test_checkpoint_reader_refuses_code(tmp_path):
    """A model file is a pickle; one that names anything but tensors must not load."""

    class Evil:
        def __reduce__(self):
            return (print, ("pwned",))

    path = tmp_path / "evil.pt"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("archive/data.pkl", pickle.dumps({"model": Evil()}))
    with pytest.raises(pickle.UnpicklingError, match="not allowed"):
        load_torch_checkpoint(path)


# --- geometry -----------------------------------------------------------------------------------
def test_naca0012_shape():
    foil = parse_naca("NACA 0012")
    assert foil.thickness([0.3])[0] == pytest.approx(0.06, abs=2e-4)  # 12% thick near 30%
    np.testing.assert_allclose(foil.point([0.0, 1.0]), [[1, 0], [1, 0]], atol=1e-12)  # closed TE
    assert foil.point([0.5])[0] == pytest.approx([0, 0], abs=1e-12)  # leading edge


def test_five_digit_camber_position():
    # NACA 23012: design Cl 0.3, max camber at 15% chord (Abbott and von Doenhoff)
    max_camber, position, _, t = parse_naca("NACA 23012").descriptor()
    assert position == pytest.approx(0.15, abs=0.005)
    assert max_camber == pytest.approx(0.0184, abs=5e-4) and t == 0.12


def test_reflex_camber_turns_up_at_the_trailing_edge():
    normal, reflex = parse_naca("NACA 23012"), parse_naca("NACA 23112")
    # the rear of the normal line is straight; the reflex one flattens towards the trailing edge
    assert reflex.camber_slope([0.95])[0] > normal.camber_slope([0.95])[0] + 0.01
    assert reflex.camber([0.85])[0][0] < 0.5 * normal.camber([0.85])[0][0]
    assert reflex.descriptor()[1] == pytest.approx(0.15, abs=0.005)  # maximum still at 15%


def _thin_airfoil_coefficients(foil, n=3):
    theta = np.linspace(0, math.pi, 20001)
    slope = foil.camber_slope((1 - np.cos(theta)) / 2)
    return [2 / math.pi * np.trapezoid(slope * np.cos(k * theta), theta) for k in range(1, n + 1)]


@pytest.mark.parametrize("code", ["NACA 22112", "NACA 23112", "NACA 24112", "NACA 25112"])
def test_reflex_line_has_no_quarter_chord_moment_and_its_design_lift(code):
    # what defines the reflex series: Cm_c/4 = pi/4 (A2 - A1) = 0, at design Cl = pi A1 = 0.3
    a1, a2, _ = _thin_airfoil_coefficients(parse_naca(code))
    assert a2 - a1 == pytest.approx(0, abs=1e-5)
    assert math.pi * a1 == pytest.approx(0.3, rel=1e-3)


def test_normal_five_digit_line_keeps_its_moment_and_design_lift():
    a1, a2, _ = _thin_airfoil_coefficients(parse_naca("NACA 23012"))
    assert math.pi * a1 == pytest.approx(0.3, rel=1e-2)
    assert math.pi / 4 * (a2 - a1) < -0.005  # nose-down moment, which reflex exists to remove


def test_five_digit_camber_line_needs_a_forward_maximum():
    with pytest.raises(ValueError, match="reflex"):
        parse_naca("NACA 28112")
    with pytest.raises(ValueError, match="normal"):
        parse_naca("NACA 29012")  # used to crash with a math domain error


def test_airfrans_reflex_names_are_the_normal_shape():
    # AirfRANS's generator draws Q = 1 with the normal camber line; we record what it simulated
    foil, _, _ = from_airfrans_name("airFoil2D_SST_50.0_5.0_2.0_3.0_1.0_12.0")
    assert foil.params == (2.0, 3.0, 0.0, 12.0) and not foil.reflex
    np.testing.assert_allclose(
        foil.point(np.linspace(0, 1, 101)), parse_naca("NACA 23012").point(np.linspace(0, 1, 101))
    )


def test_trust_gate_marks_reflex_as_unseen():
    assert check_family(parse_naca("NACA 23012"))["passed"]
    reflex = check_family(parse_naca("NACA 23112"))
    assert not reflex["passed"] and "reflex" in reflex["detail"]


# --- morph --------------------------------------------------------------------------------------
def test_morph_onto_the_same_airfoil_changes_nothing(templates):
    t = templates[1]  # NACA 2412
    cloud = morph(t, parse_naca("NACA 2412"))
    assert cloud.meta["dropped_inside"] == 0
    np.testing.assert_allclose(cloud.pos, t.pos, atol=1e-6)


@pytest.mark.parametrize("code", ["NACA 0012", "NACA 6409"])
def test_morph_trailing_edge_normal_is_the_bisector(templates, code):
    """AirfRANS's normal at the sharp trailing edge bisects its two neighbours' (pointing
    along the chord into the airfoil), not the one-sided outline normal. A GNN with a shape
    context max-pools over the surface, so this single point moved its Cl by up to ~0.4."""
    cloud = morph(templates[1], parse_naca(code))
    idx = np.flatnonzero(cloud.surface)
    order = idx[np.argsort(cloud.surface_u[idx], kind="stable")]
    k = int(np.argmin(np.linalg.norm(cloud.pos[order] - [1.0, 0.0], axis=1)))
    te, prev, nxt = (cloud.normals[order[j % len(order)]] for j in (k, k - 1, k + 1))
    bisector = (prev + nxt) / np.linalg.norm(prev + nxt)
    np.testing.assert_allclose(te, bisector, atol=1e-9)
    assert te[0] < -0.9  # along the chord, into the airfoil


@pytest.mark.parametrize("code", ["NACA 0006", "NACA 6420", "NACA 23012", "NACA 44112"])
def test_morph_keeps_the_boundary_layer(templates, code):
    t, foil = templates[0], parse_naca(code)
    cloud = morph(t, foil)
    assert cloud.meta["dropped_inside"] == 0
    # surface points sit on the new outline, and wall-normal layers keep their distance
    outline = Outline(foil)
    _, _, d, _ = outline.foot(cloud.pos[cloud.surface])
    assert d.max() < 1e-6
    near = (t.sdf > 0) & (t.sdf < 1e-3)
    _, _, d_new, _ = outline.foot(cloud.pos[near])
    np.testing.assert_allclose(d_new, t.sdf[near], rtol=0.05)
    assert not outline.is_inside(cloud.pos[~cloud.surface]).any()
    # normals: unit length, on the surface only, pointing into the airfoil like AirfRANS's
    n = cloud.normals[cloud.surface]
    np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1, atol=1e-9)
    assert not cloud.normals[~cloud.surface].any()
    order = cloud.surface_order
    outward = outline.outward_at(cloud.surface_u[order])
    assert (np.einsum("ij,ij->i", cloud.normals[order], outward) < 0).all()


# --- forces -------------------------------------------------------------------------------------
def _ring(code, n=2000):
    foil = parse_naca(code)
    u = np.linspace(0, 1, n, endpoint=False)
    return foil, foil.point(u)


def test_uniform_pressure_gives_no_force():
    _, ring = _ring("NACA 4412")
    sdf, order = np.zeros(len(ring)), np.arange(len(ring))
    c = integrate(ring, sdf, order, np.zeros((len(ring), 2)), np.full(len(ring), 123.0), 5, 50)
    assert abs(c.cl) < 1e-9 and abs(c.cd) < 1e-9


def test_pressure_gradient_force_is_gradient_times_area():
    """Divergence theorem: with p = -G y, the force on the body is G * area, straight up."""
    foil, ring = _ring("NACA 4412")
    g, u_inf = 40.0, 50.0
    sdf, order = np.zeros(len(ring)), np.arange(len(ring))
    c = integrate(ring, sdf, order, np.zeros((len(ring), 2)), -g * ring[:, 1], 0.0, u_inf)
    assert c.cl_pressure == pytest.approx(g * foil.area / (0.5 * u_inf**2), rel=1e-3)
    assert abs(c.cd_pressure) < 1e-6


def test_friction_drag_from_a_linear_near_wall_profile(templates):
    """u = U * d / delta near the wall, along +x: friction drag = 2 * nu * U / delta / q * ~1."""
    t = templates[0]  # NACA 0012
    cloud = morph(t, parse_naca("NACA 0012"))
    u_inf, delta = 50.0, 1e-3
    vel = np.zeros((len(cloud.pos), 2))
    vel[:, 0] = u_inf * np.minimum(cloud.sdf / delta, 1.0)
    c = integrate(cloud.pos, cloud.sdf, cloud.surface_order, vel, np.zeros(len(vel)), 0.0, u_inf)
    expected = 2 * 1.56e-5 * u_inf / delta / (0.5 * u_inf**2)  # both sides, ~unit length
    assert c.cd_friction == pytest.approx(expected, rel=0.1)
    assert abs(c.cl_friction) < 0.05 * c.cd_friction


def test_friction_from_a_wall_shear_output_is_shear_times_length():
    """A model's wall shear, uniform tau along +x on every surface point: friction drag is tau
    times the wetted length over q, whatever the velocity next to the wall says."""
    foil, ring = _ring("NACA 0012")
    tau, u_inf = 0.4, 50.0
    sdf, order = np.zeros(len(ring)), np.arange(len(ring))
    shear = np.tile([tau, 0.0], (len(ring), 1))
    c = integrate(
        ring, sdf, order, np.zeros_like(ring), np.zeros(len(ring)), 0.0, u_inf, shear=shear
    )
    perimeter = np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1).sum()
    assert c.cd_friction == pytest.approx(tau * perimeter / (0.5 * u_inf**2), rel=1e-9)
    assert abs(c.cl_friction) < 1e-12


def test_airfrans_point_normals_give_the_same_uniform_pressure_balance():
    """AirfRANS's rule (segment normal = mean of its end points' inward normals): a uniform
    pressure still gives no force, and Cl stays within a fraction of a percent of the geometric
    rule for a smooth pressure field."""
    foil, ring = _ring("NACA 4412")
    sdf, order = np.zeros(len(ring)), np.arange(len(ring))
    t = np.roll(ring, -1, axis=0) - np.roll(ring, 1, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    inward = np.stack([-t[:, 1], t[:, 0]], axis=1)  # counter-clockwise ring: left is inside
    zero = np.zeros((len(ring), 2))
    c = integrate(ring, sdf, order, zero, np.full(len(ring), 50.0), 5, 50, normals=inward)
    assert abs(c.cl) < 1e-3 and abs(c.cd) < 1e-4
    p = -40 * ring[:, 1]
    geo = integrate(ring, sdf, order, zero, p, 0.0, 50)
    pts = integrate(ring, sdf, order, zero, p, 0.0, 50, normals=inward)
    assert pts.cl_pressure == pytest.approx(geo.cl_pressure, rel=5e-3)


# --- predictor and API --------------------------------------------------------------------------
@pytest.fixture
def gnn(artifacts, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "PREDICTOR", "gnn")
    monkeypatch.setattr(settings, "GNN_ARTIFACT_DIR", artifacts)
    monkeypatch.setattr(settings, "FIELDS_DIR", tmp_path / "fields")
    return GnnPredictor()


def test_gnn_prediction_has_members_signals_and_fields(gnn):
    pred = gnn.predict(CaseInput("NACA 2412", aoa_deg=4, u_inf=50))
    assert math.isfinite(pred.cl) and math.isfinite(pred.cd)
    assert pred.meta["model"] == "fixture + 3 seeds"
    assert [m["template_airfoil"] for m in pred.meta["members"]][0] == "NACA 2412"  # closest
    assert (
        len(pred.signals["cl_seeds"]) == 3
        and len(pred.signals["cl_meshes"]) == GnnPredictor.N_MEMBERS
    )
    assert pred.cl == pytest.approx(np.mean(pred.signals["cl_seeds"]))  # forces are linear
    assert pred.signals["drag_note"]
    assert {"wall_slip", "freestream_error", "cd_seeds", "cp_inv_min"} <= set(pred.signals)
    assert pred.signals["cp_inv_min"] < -0.3  # the fixture is a forces-v3 (panel) model
    assert pred.cd == pytest.approx(np.mean(pred.signals["cd_seeds"]))
    assert (settings.FIELDS_DIR / pred.fields_path).exists()


def test_warm_prepares_meshes_once_and_saves_nothing(gnn, client, db, monkeypatch):
    """POST /api/warm morphs the starter airfoils ahead of time: the first call does the work and
    records its compute as a cost row, a repeat finds them cached, and no field file is written."""
    from app.models.usage import UsageEvent

    monkeypatch.setattr(settings, "WARM_AIRFOILS", ["NACA 3311", "NACA 5313"])
    auth = register_and_login(client)
    first = client.post("/api/warm", headers=auth).json()["data"]
    assert first == {"state": "ready", "prepared": 2 * GnnPredictor.N_MEMBERS}
    again = client.post("/api/warm", headers=auth).json()["data"]
    assert again == {"state": "ready", "prepared": 0}
    rows = db.query(UsageEvent).filter_by(kind="warm").all()
    assert len(rows) == 1 and rows[0].cost_usd > 0 and rows[0].meta["prepared"] == 4
    assert not (settings.FIELDS_DIR).exists() or not any(settings.FIELDS_DIR.iterdir())
    # a prediction on a warmed airfoil reuses the prepared meshes
    assert gnn.warm(["NACA 3311"]) == 0
    assert math.isfinite(gnn.predict(CaseInput("NACA 3311", aoa_deg=2, u_inf=40)).cl)


def test_missing_artifacts_give_a_clear_error(tmp_path):
    with pytest.raises(RuntimeError, match="fetch_gnn_artifacts"):
        GnnPredictor(artifact_dir=tmp_path).predict(CaseInput("NACA 2412", 4, 50))


def test_field_endpoint(gnn, client):
    auth = register_and_login(client)
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    case = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "NACA 23012", "aoa_deg": 4, "u_inf": 50},
        headers=auth,
    ).json()["data"]
    assert case["results"][0]["source"] == "gnn"
    assert case["trust"]["verdict"] in ("trusted", "doubtful")
    checks = [r["check"] for r in case["trust"]["reasons"]]
    assert checks == [
        "envelope",
        "geometry_family",
        "novelty",
        "ensemble",
        "mesh",
        "physics",
        "baseline",
    ]

    res = client.get(f"/api/cases/{case['id']}/field?source=gnn", headers=auth).json()
    assert res["code"] == 200
    data = res["data"]
    nx, ny = data["grid"]["nx"], data["grid"]["ny"]
    p = np.frombuffer(base64.b64decode(data["quantities"]["p"]), dtype="<f4").reshape(ny, nx)
    assert set(data["quantities"]) == {"ux", "uy", "p", "nut"}
    # NaN inside the airfoil (mid-chord, y = 0), numbers outside it
    x = np.linspace(data["grid"]["x0"], data["grid"]["x1"], nx)
    y = np.linspace(data["grid"]["y0"], data["grid"]["y1"], ny)
    assert np.isnan(p[np.argmin(abs(y - 0.02)), np.argmin(abs(x - 0.3))])
    assert np.isfinite(p[np.argmin(abs(y - 0.3)), np.argmin(abs(x - 0.5))])
    s = data["surface"]
    assert len(s["x"]) == len(s["cp"]) == len(s["side"]) and {"upper", "lower"} == set(s["side"])

    missing = client.get(f"/api/cases/{case['id']}/field?source=cfd", headers=auth).json()
    assert missing["code"] == 404


def test_field_for_a_baseline_case_is_404(client, auth):
    study = client.post("/api/studies", json={"name": "s"}, headers=auth).json()["data"]
    case = client.post(
        f"/api/studies/{study['id']}/cases",
        json={"airfoil": "NACA 2412", "aoa_deg": 4, "u_inf": 50},
        headers=auth,
    ).json()["data"]
    res = client.get(f"/api/cases/{case['id']}/field", headers=auth).json()
    assert res["code"] == 404


# --- trust gate ---------------------------------------------------------------------------------
GOOD = {
    "cl_seeds": [0.5, 0.5, 0.5],
    "cl_meshes": [0.5, 0.5, 0.5],
    "wall_slip": 0.02,
    "freestream_error": 0.05,
    "cd": 0.01,
    "cl": 0.5,
    "cl_theory": 0.52,
}


def _verdict(signals, code="NACA 2412", aoa=4.0, u=50.0):
    from app.surrogate.trust import evaluate

    out = evaluate(parse_naca(code), aoa, u, signals)
    return out["verdict"], {r["check"]: r["passed"] for r in out["reasons"]}


def test_all_signals_good_is_trusted():
    verdict, checks = _verdict(GOOD)
    assert verdict == "trusted" and all(checks.values())


@pytest.mark.parametrize(
    "change, failing",
    [
        ({"cl_seeds": [0.5, 0.75, 0.5]}, "ensemble"),
        ({"cl_meshes": [0.5, 0.65, 0.5]}, "mesh"),
        ({"wall_slip": 0.1}, "physics"),
        ({"cl": 0.2}, "baseline"),
    ],
)
def test_one_bad_signal_makes_it_doubtful(change, failing):
    verdict, checks = _verdict({**GOOD, **change})
    assert verdict == "doubtful" and not checks[failing]


def test_cases_stored_before_the_seed_ensemble_still_get_the_mesh_check():
    old = {k: v for k, v in GOOD.items() if k not in ("cl_seeds", "cl_meshes")}
    _, checks = _verdict({**old, "cl_members": [0.5, 0.65, 0.5]})
    assert checks["mesh"] is False and "ensemble" not in checks


def test_drag_of_an_old_model_is_never_validated_and_does_not_change_the_verdict():
    from app.surrogate.trust import evaluate

    signals = {**GOOD, "cd": -0.01, "drag_note": "GNN drag note"}  # even an impossible Cd
    out = evaluate(parse_naca("NACA 2412"), 4.0, 50.0, signals)
    assert out["verdict"] == "trusted"
    assert out["drag"] == {"validated": False, "detail": "GNN drag note"}
    baseline = evaluate(parse_naca("NACA 2412"), 4.0, 50.0, None)
    assert baseline["drag"]["validated"] is False and "flat-plate" in baseline["drag"]["detail"]


def test_drag_of_a_drag_trained_model_is_validated_only_when_trusted():
    from app.surrogate.trust import DRAG_VALIDATED_NOTE, evaluate

    v3 = {**GOOD, "drag_validatable": True, "drag_note": "doubtful drag note"}
    trusted = evaluate(parse_naca("NACA 2412"), 4.0, 50.0, v3)
    assert trusted["verdict"] == "trusted"
    assert trusted["drag"] == {"validated": True, "detail": DRAG_VALIDATED_NOTE}
    assert not any(ch.isdigit() for ch in DRAG_VALIDATED_NOTE)  # the agent may quote it
    doubtful = evaluate(parse_naca("NACA 2412"), 4.0, 50.0, {**v3, "wall_slip": 0.1})
    assert doubtful["verdict"] == "doubtful"
    assert doubtful["drag"] == {"validated": False, "detail": "doubtful drag note"}
    out = evaluate(parse_naca("NACA 0025"), 4.0, 50.0, v3)  # outside the training shapes
    assert out["verdict"] == "out_of_envelope" and out["drag"]["validated"] is False


def test_baseline_check_is_skipped_near_stall():
    _, checks = _verdict({**GOOD, "cl": 0.2}, aoa=13.0)
    assert "baseline" not in checks


def test_hard_limits_beat_soft_signals():
    verdict, _ = _verdict(GOOD, code="NACA 0025")
    assert verdict == "out_of_envelope"
    verdict, _ = _verdict(GOOD, aoa=20.0)
    assert verdict == "out_of_envelope"


def test_templates_whose_outline_does_not_fit_are_skipped(templates):
    from app.surrogate.morph import template_fits

    assert template_fits(templates[0])
    shifted = TemplateCase(**{**templates[0].__dict__, "pos": templates[0].pos + [0.0, 1e-4]})
    assert not template_fits(shifted)
