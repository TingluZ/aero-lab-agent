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
from app.surrogate import CaseInput, check_envelope, get_predictor


def create_case(db: Session, user: User, study_id: int, data: CaseCreate) -> Case:
    study = get_owned_study(db, user, study_id)
    envelope = check_envelope(data.aoa_deg, data.u_inf)
    prediction = get_predictor(settings.PREDICTOR).predict(
        CaseInput(airfoil=data.airfoil, aoa_deg=data.aoa_deg, u_inf=data.u_inf)
    )
    case = Case(
        study_id=study.id,
        airfoil=data.airfoil,
        aoa_deg=data.aoa_deg,
        u_inf=data.u_inf,
        status="predicted",
        trust=envelope.to_dict(),
    )
    case.results.append(
        Result(
            source=prediction.source,
            cl=prediction.cl,
            cd=prediction.cd,
            fields_path=prediction.fields_path,
            meta=prediction.meta,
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


def request_verification(db: Session, user: User, case_id: int) -> Job:
    """Queue a solver run for a case. One open job per case at a time."""
    case = get_owned_case(db, user, case_id)
    if any(job.status in ("queued", "running") for job in case.jobs):
        raise BusinessException(message="A solver run for this case is already queued.")
    job = Job(case_id=case.id, kind="openfoam", status="queued")
    case.status = "verifying"
    db.add(job)
    db.commit()
    db.refresh(job)
    return job
