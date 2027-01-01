"""Create a case = run the surrogate immediately and record how far to trust it.

This is phase 0 of the request flow in the design doc: no LLM yet. The agent (phase 1) will
call create_case() as a tool, so everything it reports traces back to a stored Result.
"""

import threading
import time

import logfire
from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.config import settings
from app.models.case import Case, Job, Result
from app.models.user import User
from app.schemas.case import MAX_ITERATIONS, CaseCreate, VerifyIn
from app.services import solver_launcher, usage_service
from app.services.job_service import finish_job
from app.services.study_service import get_owned_study
from app.surrogate import CaseInput, evaluate_trust, get_predictor, parse_naca
from app.surrogate import fields as field_store

_warming = threading.Lock()


def warm_surrogate(db: Session, user: User) -> dict:
    """Prepare settings.WARM_AIRFOILS on this instance (POST /api/warm). The Studio calls it on
    open, so a fresh Cloud Run instance loads the model and morphs the starter prompts' airfoils
    while a new user reads the welcome, not during their first question. It's work inside a
    request on purpose: Cloud Run gives an instance CPU only while a request is open.

    Not a chat message and not a prediction, so it counts against no daily limit; its compute
    time is recorded as a cost row when it did any work. One warm-up runs at a time per
    instance; a second caller is told it's already under way."""
    usage_service.check_budget(db, user)
    if not _warming.acquire(blocking=False):
        return {"state": "warming", "prepared": 0}
    try:
        started = time.perf_counter()
        prepared = get_predictor(settings.PREDICTOR).warm(settings.WARM_AIRFOILS)
        seconds = time.perf_counter() - started
    finally:
        _warming.release()
    if prepared:
        usage_service.record(
            db,
            user,
            "warm",
            cost_usd=usage_service.compute_cost(seconds),
            prepared=prepared,
            seconds=round(seconds, 2),
        )
    return {"state": "ready", "prepared": prepared}


def create_case(
    db: Session, user: User, study_id: int, data: CaseCreate, *, charge_compute: bool = True
) -> Case:
    """Predict, then run the trust gate on the prediction. The verdict goes on the case
    (case.trust), the gate's raw inputs with the result (result.meta["signals"]).
    charge_compute=False when the agent predicts: its chat turn is charged for the whole time."""
    study = get_owned_study(db, user, study_id)
    usage_service.check_prediction(db, user)
    # One span per surrogate call, from the agent's tool or the Run surrogate button: how long
    # the model took and what the gate said, so gate verdicts can be compared with later
    # OpenFOAM checks (the worker's span carries gate_right) in Logfire.
    with logfire.span(
        "surrogate {airfoil} α={aoa_deg}° {u_inf} m/s",
        airfoil=data.airfoil,
        aoa_deg=data.aoa_deg,
        u_inf=data.u_inf,
        predictor=settings.PREDICTOR,
        study_id=study.id,
    ) as span:
        started = time.perf_counter()
        prediction = get_predictor(settings.PREDICTOR).predict(
            CaseInput(airfoil=data.airfoil, aoa_deg=data.aoa_deg, u_inf=data.u_inf)
        )
        predict_s = time.perf_counter() - started
        trust = evaluate_trust(
            parse_naca(data.airfoil), data.aoa_deg, data.u_inf, prediction.signals
        )
        span.set_attributes(
            {
                "source": prediction.source,
                "cl": prediction.cl,
                "cd": prediction.cd,
                "predict_s": round(predict_s, 3),
                "verdict": trust.get("verdict"),
                "trust_score": trust.get("score"),
                "failed_checks": [
                    r["check"]
                    for r in trust.get("reasons", [])
                    if isinstance(r, dict) and not r.get("passed")
                ],
            }
        )
        case = Case(
            study_id=study.id,
            airfoil=data.airfoil,
            aoa_deg=data.aoa_deg,
            u_inf=data.u_inf,
            status="predicted",
            trust=trust,
        )
        case.results.append(
            Result(
                source=prediction.source,
                cl=prediction.cl,
                cd=prediction.cd,
                fields_path=prediction.fields_path,
                meta={**prediction.meta, "signals": prediction.signals},
            )
        )
        db.add(case)
        db.commit()
        db.refresh(case)
        span.set_attribute("case_id", case.id)
    usage_service.record(
        db,
        user,
        "prediction",
        cost_usd=usage_service.compute_cost(predict_s) if charge_compute else 0.0,
        case_id=case.id,
        predict_s=round(predict_s, 3),
    )
    return case


def get_owned_case(db: Session, user: User, case_id: int) -> Case:
    case = db.get(Case, case_id)
    if not case or case.study.owner_id != user.id:
        raise BusinessException(message="Case not found.", code=404)
    return case


def get_field(db: Session, user: User, case_id: int, source: str) -> dict:
    case = get_owned_case(db, user, case_id)
    result = next((r for r in reversed(case.results) if r.source == source), None)
    path = settings.FIELDS_DIR / result.fields_path if result and result.fields_path else None
    if path is None or not path.exists():
        raise BusinessException(message=f"No {source} fields for this case.", code=404)
    return field_store.to_payload(path, source)


def get_convergence(db: Session, user: User, case_id: int) -> dict:
    """The newest solver job of a case with its full progress (residual and Cl/Cd history).
    Case lists carry only the job summary; the chart asks for this."""
    case = get_owned_case(db, user, case_id)
    job = case.jobs[-1] if case.jobs else None
    if job is None:
        raise BusinessException(message="No solver run for this case.", code=404)
    return {
        "job_id": job.id,
        "status": job.status,
        "error": job.error,
        "progress": job.progress or {},
    }


def request_verification(db: Session, user: User, case_id: int, options: VerifyIn) -> Job:
    """Queue a solver run for a case. One open job per case at a time."""
    return queue_verification(db, get_owned_case(db, user, case_id), options, user=user)


def queue_verification(
    db: Session, case: Case, options: VerifyIn | None = None, *, user: User
) -> Job:
    """Queue a solver run for `user`'s case, within the OpenFOAM limits (usage_service)."""
    if any(job.status in ("queued", "running") for job in case.jobs):
        raise BusinessException(message="A solver run for this case is already queued.")
    usage_service.check_openfoam(db, user)
    options = options or VerifyIn()
    job = Job(
        case_id=case.id, kind="openfoam", status="queued", max_iterations=options.max_iterations
    )
    if options.continue_by is not None:
        last = case.jobs[-1] if case.jobs else None
        if last is None or not last.can_continue:
            raise BusinessException(message="This case has no unsettled solver run to continue.")
        done = (last.progress or {}).get("iteration", 0)
        if done + options.continue_by > MAX_ITERATIONS:
            raise BusinessException(message=f"A run can have at most {MAX_ITERATIONS} iterations.")
        job.max_iterations = done + options.continue_by
        # the new job takes the state over; its curves go on from the old ones
        job.saved_state, last.saved_state = last.saved_state, None
        job.progress = {**last.progress, "stage": "queued", "cap": job.max_iterations}
    case.status = "verifying"
    db.add(job)
    db.commit()
    db.refresh(job)
    try:
        solver_launcher.launch()  # the cloud worker job; nothing to do where a worker polls
    except solver_launcher.LaunchError as exc:
        # fail the run where the user sees it rather than leave it queued for nobody; a
        # continued run's state stays on the failed job, so Continue can be tried again
        finish_job(db, job, error=str(exc))
        return job
    # an estimate until the solver job reports how long it ran
    usage_service.record(
        db,
        user,
        "openfoam",
        cost_usd=settings.COST_OPENFOAM_RUN_USD,
        case_id=case.id,
        job_id=job.id,
    )
    return job
