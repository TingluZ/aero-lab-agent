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
    load_members,
    load_model,
    load_template,
    node_features,
)
from app.surrogate.morph import Outline, PointCloud, morph, template_fits, template_foil
from app.surrogate.naca import NacaAirfoil, parse_naca
from app.surrogate.panel import PanelField, clockwise_from_te, panel_field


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

    def warm(self, airfoils: list[str]) -> int: ...


class ThinAirfoilPredictor:
    """Textbook estimate, valid only for attached flow at small angles (no stall).

    Lift: Cl = 2*pi*(alpha - alpha_L0), alpha_L0 from the camber line (thin-airfoil theory).
    Drag: two-sided turbulent flat-plate friction, Cf = 0.074 Re^-0.2, times a thickness form
          factor 1 + 2(t/c) + 100(t/c)^4 (Raymer). Ignores pressure drag growth with angle.
    """

    name = "thin-airfoil"

    def warm(self, airfoils: list[str]) -> int:
        """Nothing to prepare: each estimate is a formula."""
        return 0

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


# Drag notes. No digits on purpose: the agent may quote them, and its answers may only hold
# numbers from tools.
# A model without the wall-shear output (forces-v2 and older, decision 0017): never validated.
GNN_DRAG_NOTE = (
    "Drag from the GNN is not validated: on the AirfRANS test airfoils its Cd error is about as "
    "large as Cd itself, it can come out negative, and it ranks airfoils in the wrong order. "
    "Lift is usable; treat Cd and L/D as unverified until a solver run checks them."
)
# forces-v3 (decision 0022): its drag is validated when the gate trusts the case (trust.py,
# DRAG_VALIDATED_NOTE); otherwise the case is one the gate doubts, and this note says why not.
GNN_V3_DRAG_NOTE = (
    "Drag is not validated for this case: the trust gate doubts it, and the GNN's drag is only "
    "validated where its lift is trusted. Treat Cd and L/D as unverified until a solver run "
    "checks them."
)


class GnnArtifactsMissing(RuntimeError):
    pass


@dataclass
class _Prepared:
    """A morphed cloud and what depends only on it, cached per (template, airfoil)."""

    cloud: PointCloud
    adjacency: object
    upstream: np.ndarray  # indices of points well upstream, for the free-stream check
    grid: field_store.Geometry | None = None
    panel: PanelField | None = None  # potential flow on this mesh, for panel-pressure models


def mesh_panel_field(cloud: PointCloud) -> PanelField:
    """The panel method on a morphed mesh's own surface points, as training ran it on AirfRANS's
    outline: the same points, put clockwise from the trailing edge. ~7 s for ~180k points on 4
    cores, once per mesh; each angle after that is a weighted sum of two cached unit flows."""
    ring = cloud.surface_order
    outline = cloud.pos[ring][clockwise_from_te(cloud.pos[ring])]
    return panel_field(outline, cloud.pos)


class GnnPredictor:
    """GraphSAGE on a morphed AirfRANS mesh: a seed ensemble on one mesh, one model on N_MEMBERS.

    The mesh morphed from the template airfoil most like the request (the smallest morph) carries
    the answer. When the export has a seed ensemble (`members/`), every seed runs on that mesh and
    the answer is the mean of their fields; how much the seeds disagree on Cl is the trust gate's
    main warning signal. model.pt also runs on the mesh from the next template, to check that the
    answer doesn't depend on the mesh.

    N_MEMBERS = 2 meshes. Each mesh needs its own panel solution (~7 s on 4 cores, the largest
    cost of a new airfoil), and on the 200 AirfRANS test airfoils a third mesh added nothing the
    second didn't show (decision 0022): ~19 s for a new airfoil with 2 meshes, ~29 s with 3.
    """

    name = "gnn"
    N_MEMBERS = 2
    UPSTREAM_X = -1.5

    _lock = threading.Lock()
    _slot_sem: threading.BoundedSemaphore | None = None
    _loaded: dict[Path, tuple] = {}
    _cache: OrderedDict = OrderedDict()
    CACHE_SIZE = 12

    def __init__(self, artifact_dir: Path | None = None, fields_dir: Path | None = None):
        from app.config import settings

        self.root = Path(artifact_dir or settings.GNN_ARTIFACT_DIR)
        self.fields_dir = Path(fields_dir or settings.FIELDS_DIR)

    # --- loading ------------------------------------------------------------------------------
    def _artifacts(self) -> tuple[GnnModel, list[GnnModel], list[TemplateCase], str]:
        with self._lock:
            if self.root not in self._loaded:
                if not (self.root / "model.pt").exists():
                    raise GnnArtifactsMissing(
                        f"No GNN artifacts in {self.root}. Fetch them with "
                        "`uv run python scripts/fetch_gnn_artifacts.py` (see README)."
                    )
                model = load_model(self.root)
                seeds = load_members(self.root)
                templates = [load_template(self.root, e) for e in load_manifest(self.root)]
                templates = [t for t in templates if template_fits(t)]
                version = "fixture" if (self.root / "FIXTURE").exists() else model.run_name
                if seeds:
                    version = f"{version} + {len(seeds)} seeds"
                self._loaded[self.root] = (model, seeds, templates, version)
            return self._loaded[self.root]

    def _prepared(self, template: TemplateCase, foil: NacaAirfoil, k: int, grid: bool, panel: bool):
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
        if panel and hit.panel is None:
            hit.panel = mesh_panel_field(hit.cloud)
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

    def warm(self, airfoils: list[str]) -> int:
        """Load the model and prepare each airfoil's meshes ahead of a request, so its first
        prediction costs about 1.5 s instead of 20-30 s. Saves no field and no result. Returns
        how many meshes were prepared now; 0 when they were all cached already."""
        model, _, templates, _ = self._artifacts()
        fresh = 0
        for name in airfoils:
            foil = parse_naca(name)
            with self._slots():
                for i, template in enumerate(self.members(foil, templates)):
                    with self._lock:
                        cached = (self.root, template.id, foil.params, foil.family) in self._cache
                    self._prepared(
                        template, foil, model.k_neighbors, grid=(i == 0), panel=model.panel_pressure
                    )
                    fresh += not cached
        return fresh

    # --- prediction ---------------------------------------------------------------------------
    def predict(self, case: CaseInput, foil: NacaAirfoil | None = None) -> Prediction:
        """foil: only for validation on AirfRANS cases, whose NACA parameters aren't integers
        (scripts/validate_gnn.py); the app always parses case.airfoil.

        At most PREDICT_AT_ONCE predictions run at a time; the rest wait. A new airfoil peaks at
        about 1.2 GB, so a 4 GB instance serving several requests at once could otherwise run
        out of memory, while a wait costs little: a cached airfoil takes about 1.5 s."""
        with self._slots():
            return self._predict(case, foil)

    @classmethod
    def _slots(cls) -> threading.BoundedSemaphore:
        with cls._lock:
            if cls._slot_sem is None:
                from app.config import settings

                cls._slot_sem = threading.BoundedSemaphore(max(settings.PREDICT_AT_ONCE, 1))
            return cls._slot_sem

    def _predict(self, case: CaseInput, foil: NacaAirfoil | None) -> Prediction:
        start = time.perf_counter()
        foil = foil or parse_naca(case.airfoil)
        model, seeds, templates, version = self._artifacts()
        aoa = math.radians(case.aoa_deg)

        def run(m: GnnModel, prep: _Prepared) -> tuple[np.ndarray, np.ndarray | None]:
            c = prep.cloud
            cp_inv = prep.panel.cp(aoa) if m.panel_pressure else None
            return m.predict_all(
                node_features(c.pos, c.sdf, c.normals, aoa, case.u_inf),
                prep.adjacency,
                c.surface,
                cp_inv,
            )

        def coefficients(prep: _Prepared, y: np.ndarray, shear: np.ndarray | None):
            c = prep.cloud
            return integrate(
                c.pos,
                c.sdf,
                c.surface_order,
                y[:, :2],
                y[:, 2],
                case.aoa_deg,
                case.u_inf,
                shear=shear,
                normals=c.normals,
            )

        outputs = []  # model.pt on each template's mesh: the mesh check
        for i, template in enumerate(self.members(foil, templates)):
            prep = self._prepared(
                template, foil, model.k_neighbors, grid=(i == 0), panel=model.panel_pressure
            )
            y, shear = run(model, prep)
            outputs.append((template, prep, y, coefficients(prep, y, shear)))

        seed_cl, seed_cd, single_cl = [], [], float(outputs[0][3].cl)
        if seeds:
            # the answer: mean of the seeds' fields (and wall shear) on the first mesh. Forces are
            # linear in them, so its Cl and Cd are also the means of the seeds' Cl and Cd.
            prep = outputs[0][1]
            runs = [run(m, prep) for m in seeds]
            seed_coeffs = [coefficients(prep, y, sh) for y, sh in runs]
            seed_cl = [float(k.cl) for k in seed_coeffs]
            seed_cd = [float(k.cd) for k in seed_coeffs]
            y = np.mean([r[0] for r in runs], axis=0)
            shear = None if runs[0][1] is None else np.mean([r[1] for r in runs], axis=0)
            outputs[0] = (outputs[0][0], prep, y, coefficients(prep, y, shear))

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
        if seeds:  # members[0] now holds the ensemble's answer; keep model.pt's for the mesh check
            members[0]["cl_single_model"] = single_cl
        cl_theory = (
            2 * math.pi * (math.radians(case.aoa_deg) - ThinAirfoilPredictor.zero_lift_angle(foil))
        )
        # the potential-flow suction peak: how hard the leading edge is loaded. forces-v3's
        # surface pressure is worst where this is strongest (thin sections at 12-15 deg)
        cp_inv_min = float(prep.panel.surface_cp(aoa).min()) if prep.panel is not None else None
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
                "seed_cl": seed_cl,
                "seed_cd": seed_cd,
                "latency_ms": (time.perf_counter() - start) * 1e3,
                "caveat": "see the trust gate's drag flag for whether Cd is validated",
            },
            signals={
                "cl_seeds": seed_cl,
                "cd_seeds": seed_cd,
                "cp_inv_min": cp_inv_min,
                "cl_meshes": [m.get("cl_single_model", m["cl"]) for m in members],
                "wall_slip": wall_slip,
                "freestream_error": freestream,
                "cd": float(coeffs.cd),
                "cl": float(coeffs.cl),
                "cl_theory": float(cl_theory),
                # a wall-shear model's drag can be validated by the gate (forces-v3)
                "drag_validatable": model.wall_shear and bool(seeds),
                "drag_note": GNN_V3_DRAG_NOTE if model.wall_shear else GNN_DRAG_NOTE,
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
