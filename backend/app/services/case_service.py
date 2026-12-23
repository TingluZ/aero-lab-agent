"""Create a case = run the surrogate immediately and record how far to trust it.

This is phase 0 of the request flow in the design doc: no LLM yet. The agent (phase 1) will
call create_case() as a tool, so everything it reports traces back to a stored Result.
"""

from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.config import settings
from app.models.case import Case, Job, Result
from app.models.user import User
from app.schemas.case import CaseCreate
from app.services.study_service import get_owned_study
from app.surrogate import CaseInput, evaluate_trust, get_predictor, parse_naca
from app.surrogate import fields as field_store


def create_case(db: Session, user: User, study_id: int, data: CaseCreate) -> Case:
    """Predict, then run the trust gate on the prediction. The verdict goes on the case
    (case.trust), the gate's raw inputs with the result (result.meta["signals"])."""
    study = get_owned_study(db, user, study_id)
    prediction = get_predictor(settings.PREDICTOR).predict(
        CaseInput(airfoil=data.airfoil, aoa_deg=data.aoa_deg, u_inf=data.u_inf)
    )
    trust = evaluate_trust(parse_naca(data.airfoil), data.aoa_deg, data.u_inf, prediction.signals)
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


def request_verification(db: Session, user: User, case_id: int) -> Job:
    """Queue a solver run for a case. One open job per case at a time."""
    return queue_verification(db, get_owned_case(db, user, case_id))


def queue_verification(db: Session, case: Case) -> Job:
    if any(job.status in ("queued", "running") for job in case.jobs):
        raise BusinessException(message="A solver run for this case is already queued.")
    job = Job(case_id=case.id, kind="openfoam", status="queued")
    case.status = "verifying"
    db.add(job)
    db.commit()
    db.refresh(job)
    return job
