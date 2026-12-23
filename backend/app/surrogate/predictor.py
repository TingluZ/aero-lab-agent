"""The surrogate behind one small interface, so the rest of the app doesn't care which model runs.

- GnnPredictor ("gnn"): the AirfRANS GraphSAGE model from airfrans-fno-gnn, run on a point
  cloud morphed from real AirfRANS meshes (morph.py). Cl and Cd are integrated from the
  predicted surface fields (forces.py); the fields are saved for the viewer (fields.py).
- ThinAirfoilPredictor ("thin-airfoil"): thin-airfoil theory + flat-plate friction. Kept as a
  classical baseline: "how much better than a textbook formula is the GNN?"

Every prediction also returns `signals` for the trust gate (trust.py): the analytic baseline
has none; the GNN reports the spread across its template members and two physics checks.
"""

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import numpy as np

from app.surrogate import fields as field_store
from app.surrogate.envelope import CHORD, NU
from app.surrogate.forces import integrate, pressure_coefficient
from app.surrogate.gnn import (
    GnnModel,
    TemplateCase,
    knn_mean_adjacency,
    load_manifest,
    load_model,
    load_template,
    node_features,
)
from app.surrogate.morph import Outline, PointCloud, morph, template_fits, template_foil
from app.surrogate.naca import NacaAirfoil, parse_naca


@dataclass(frozen=True)
class CaseInput:
    airfoil: str  # e.g. "NACA 2412"
    aoa_deg: float
    u_inf: float  # m/s


@dataclass
class Prediction:
    cl: float
    cd: float
    source: str  # which predictor produced it
    fields_path: str | None = None  # field file name under FIELDS_DIR, when a model has fields
    meta: dict = field(default_factory=dict)
    signals: dict = field(default_factory=dict)  # inputs to the trust gate (trust.py)


class Predictor(Protocol):
    name: str

    def predict(self, case: CaseInput) -> Prediction: ...


class ThinAirfoilPredictor:
    """Textbook estimate, valid only for attached flow at small angles (no stall).

    Lift: Cl = 2*pi*(alpha - alpha_L0), alpha_L0 from the camber line (thin-airfoil theory).
    Drag: two-sided turbulent flat-plate friction, Cf = 0.074 Re^-0.2, times a thickness form
          factor 1 + 2(t/c) + 100(t/c)^4 (Raymer). Ignores pressure drag growth with angle.
    """

    name = "thin-airfoil"

    def predict(self, case: CaseInput) -> Prediction:
        start = time.perf_counter()
        foil = parse_naca(case.airfoil)
        alpha = math.radians(case.aoa_deg)
        cl = 2 * math.pi * (alpha - self.zero_lift_angle(foil))
        reynolds = case.u_inf * CHORD / NU
        cf = 0.074 * reynolds**-0.2
        form_factor = 1 + 2 * foil.t + 100 * foil.t**4
        cd = 2 * cf * form_factor
        return Prediction(
            cl=cl,
            cd=cd,
            source=self.name,
            meta={
                "reynolds": reynolds,
                "zero_lift_angle_deg": math.degrees(self.zero_lift_angle(foil)),
                "latency_ms": (time.perf_counter() - start) * 1e3,
                "caveat": "analytic placeholder: no stall, no pressure drag",
            },
        )

    @staticmethod
    def zero_lift_angle(foil, n: int = 2000) -> float:
        """alpha_L0 = -(1/pi) * integral_0^pi dyc/dx (cos(theta) - 1) dtheta,
        with x = (1 - cos theta) / 2."""
        theta = np.linspace(0, math.pi, n)
        x = (1 - np.cos(theta)) / 2
        integrand = foil.camber_slope(x) * (np.cos(theta) - 1)
        return float(-np.trapezoid(integrand, theta) / math.pi)


class GnnArtifactsMissing(RuntimeError):
    pass


@dataclass
class _Prepared:
    """A morphed cloud and what depends only on it, cached per (template, airfoil)."""

    cloud: PointCloud
    adjacency: object
    upstream: np.ndarray  # indices of points well upstream, for the free-stream check
    grid: field_store.Geometry | None = None


class GnnPredictor:
    """GraphSAGE on a morphed AirfRANS mesh, run on N_MEMBERS templates.

    The member whose template airfoil is most like the request is the answer (its mesh needs
    the smallest morph); the others only feed the trust gate's disagreement check.
    """

    name = "gnn"
    N_MEMBERS = 3
    UPSTREAM_X = -1.5

    _lock = threading.Lock()
    _loaded: dict[Path, tuple] = {}
    _cache: OrderedDict = OrderedDict()
    CACHE_SIZE = 12

    def __init__(self, artifact_dir: Path | None = None, fields_dir: Path | None = None):
        from app.config import settings

        self.root = Path(artifact_dir or settings.GNN_ARTIFACT_DIR)
        self.fields_dir = Path(fields_dir or settings.FIELDS_DIR)

    # --- loading ------------------------------------------------------------------------------
    def _artifacts(self) -> tuple[GnnModel, list[TemplateCase], str]:
        with self._lock:
            if self.root not in self._loaded:
                if not (self.root / "model.pt").exists():
                    raise GnnArtifactsMissing(
                        f"No GNN artifacts in {self.root}. Fetch them with "
                        "`uv run python scripts/fetch_gnn_artifacts.py` (see README)."
                    )
                model = load_model(self.root)
                templates = [load_template(self.root, e) for e in load_manifest(self.root)]
                templates = [t for t in templates if template_fits(t)]
                version = "fixture" if (self.root / "FIXTURE").exists() else model.run_name
                self._loaded[self.root] = (model, templates, version)
            return self._loaded[self.root]

    def _prepared(self, template: TemplateCase, foil: NacaAirfoil, k: int, grid: bool):
        key = (self.root, template.id, foil.params, foil.family)
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
        if hit is None:
            cloud = morph(template, foil)
            hit = _Prepared(
                cloud=cloud,
                adjacency=knn_mean_adjacency(cloud.pos, k),
                upstream=np.flatnonzero(cloud.pos[:, 0] < self.UPSTREAM_X),
            )
            with self._lock:
                self._cache[key] = hit
                while len(self._cache) > self.CACHE_SIZE:
                    self._cache.popitem(last=False)
        if grid and hit.grid is None:
            hit.grid = field_store.prepare_geometry(hit.cloud.pos, Outline(foil, 4001))
        return hit

    def members(self, foil: NacaAirfoil, templates: list[TemplateCase]) -> list[TemplateCase]:
        """The N_MEMBERS templates whose airfoils are closest in shape to the request."""
        target = foil.descriptor()
        scale = np.array([0.02, 0.2, 0.01, 0.04])  # typical spread of each descriptor entry
        dist = [
            float(np.linalg.norm((template_foil(t).descriptor() - target) / scale))
            for t in templates
        ]
        order = np.argsort(dist, kind="stable")
        return [templates[i] for i in order[: self.N_MEMBERS]]

    # --- prediction ---------------------------------------------------------------------------
    def predict(self, case: CaseInput) -> Prediction:
        start = time.perf_counter()
        foil = parse_naca(case.airfoil)
        model, templates, version = self._artifacts()
        aoa = math.radians(case.aoa_deg)

        outputs = []
        for i, template in enumerate(self.members(foil, templates)):
            prep = self._prepared(template, foil, model.k_neighbors, grid=(i == 0))
            c = prep.cloud
            y = model.predict(
                node_features(c.pos, c.sdf, c.normals, aoa, case.u_inf), prep.adjacency, c.surface
            )
            coeffs = integrate(
                c.pos, c.sdf, c.surface_order, y[:, :2], y[:, 2], case.aoa_deg, case.u_inf
            )
            outputs.append((template, prep, y, coeffs))

        template, prep, y, coeffs = outputs[0]
        c = prep.cloud
        order = c.surface_order
        speed = np.linalg.norm(y[:, :2], axis=1) / case.u_inf
        wall_slip = float(speed[c.surface].mean())
        freestream = float(np.abs(speed[prep.upstream] - 1).mean()) if len(prep.upstream) else 0.0

        grid = field_store.render(prep.grid, y[:, [0, 1, 2, 3]])
        fields_path = field_store.save(
            self.fields_dir,
            grid,
            surface_xy=c.pos[order],
            surface_cp=pressure_coefficient(y[order, 2], case.u_inf),
            surface_u=c.surface_u[order],
            meta={"model": version, "template_id": template.id},
        )
        members = [
            {
                "template_id": t.id,
                "template_airfoil": p.cloud.meta["template_airfoil"],
                "cl": float(k.cl),
                "cd": float(k.cd),
            }
            for t, p, _, k in outputs
        ]
        theory = ThinAirfoilPredictor().predict(case)
        return Prediction(
            cl=float(coeffs.cl),
            cd=float(coeffs.cd),
            source=self.name,
            fields_path=fields_path,
            meta={
                "model": version,
                "reynolds": case.u_inf * CHORD / NU,
                "coefficients": coeffs.to_dict(),
                "mesh": c.meta,
                "members": members,
                "latency_ms": (time.perf_counter() - start) * 1e3,
                "caveat": "friction drag is estimated from near-wall points",
            },
            signals={
                "cl_members": [m["cl"] for m in members],
                "wall_slip": wall_slip,
                "freestream_error": freestream,
                "cd": float(coeffs.cd),
                "cl": float(coeffs.cl),
                "cl_theory": float(theory.cl),
            },
        )


_PREDICTORS: dict[str, type] = {
    ThinAirfoilPredictor.name: ThinAirfoilPredictor,
    GnnPredictor.name: GnnPredictor,
}


def get_predictor(name: str) -> Predictor:
    try:
        return _PREDICTORS[name]()
    except KeyError:
        raise ValueError(f"Unknown predictor {name!r}; choose from {sorted(_PREDICTORS)}") from None
