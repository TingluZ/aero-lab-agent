from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.common.response import Response
from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.case import CaseCreate, CaseOut, JobOut, VerifyIn
from app.schemas.message import ChatIn, MessageOut
from app.schemas.study import StudyCreate, StudyOut, StudyUpdate
from app.services import case_service, chat_service, study_service, usage_service

router = APIRouter(tags=["Studies and cases"])


@router.get("/studies")
def list_studies(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    studies = study_service.list_studies(db, user)
    return Response.success(data=[StudyOut.model_validate(s) for s in studies])


@router.post("/studies")
def create_study(
    data: StudyCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    study = study_service.create_study(db, user, data)
    return Response.success(data=StudyOut.model_validate(study))


@router.put("/studies/{study_id}")
def update_study(
    study_id: int,
    data: StudyUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    study = study_service.update_study(db, user, study_id, data)
    return Response.success(data=StudyOut.model_validate(study))


@router.delete("/studies/{study_id}")
def delete_study(
    study_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    study_service.delete_study(db, user, study_id)
    return Response.success()


@router.get("/studies/{study_id}/cases")
def list_cases(
    study_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    study = study_service.get_owned_study(db, user, study_id)
    return Response.success(data=[_case_out(c) for c in study.cases])


@router.post("/studies/{study_id}/cases")
def create_case(
    study_id: int,
    data: CaseCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Predict a case with the surrogate and store the result."""
    case = case_service.create_case(db, user, study_id, data)
    return Response.success(data=_case_out(case))


@router.post("/warm")
def warm(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Get the surrogate ready for the starter prompts on this instance (no result is stored).
    The Studio sends it without waiting for the answer."""
    return Response.success(data=case_service.warm_surrogate(db, user))


@router.get("/cases/{case_id}")
def get_case(case_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return Response.success(data=_case_out(case_service.get_owned_case(db, user, case_id)))


@router.get("/cases/{case_id}/field")
def get_case_field(
    case_id: int,
    source: str = "gnn",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Predicted fields on a regular grid around the airfoil, plus the surface Cp.

    Each quantity (ux, uy, p, nut) is base64 little-endian float32, ny * nx values row-major
    from the bottom row (y0) up, NaN inside the airfoil. 404 when that source has no fields
    (the analytic baseline has none; CFD fields arrive in Phase 3)."""
    return Response.success(data=case_service.get_field(db, user, case_id, source))


@router.get("/cases/{case_id}/convergence")
def get_case_convergence(
    case_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """The newest OpenFOAM run of a case: status, error, and its progress with residual and
    Cl/Cd histories (at most a few hundred points each). Updated every few seconds while the
    run goes; kept afterwards, including for failed runs."""
    return Response.success(data=case_service.get_convergence(db, user, case_id))


@router.post("/cases/{case_id}/verify")
def verify_case(
    case_id: int,
    data: VerifyIn | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Queue a CFD solver run for this case: a new one, optionally with its own iteration cap,
    or `continue_by` more iterations of the last run if that stopped before it settled."""
    job = case_service.request_verification(db, user, case_id, data or VerifyIn())
    return Response.success(data=JobOut.model_validate(job))


@router.get("/studies/{study_id}/messages")
def list_messages(
    study_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    messages = chat_service.list_messages(db, user, study_id)
    return Response.success(data=[_message_out(m) for m in messages])


@router.post("/studies/{study_id}/chat")
def chat(
    study_id: int,
    data: ChatIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ask the agent. Returns its reply, with a table built from the stored results it used.
    A plain `def` route: FastAPI runs it in a worker thread, so the blocking LLM call doesn't
    stall other requests."""
    ip_hash = usage_service.request_ip_hash(request)
    reply = chat_service.chat(db, user, study_id, data.message, ip_hash=ip_hash)
    return Response.success(data=_message_out(reply))


def _message_out(message) -> MessageOut:
    out = MessageOut.model_validate(message)
    out.report = chat_service.report_for(message)
    return out


def _case_out(case) -> CaseOut:
    out = CaseOut.model_validate(case)
    for result in out.results:
        result.l_over_d = result.cl / result.cd if result.cd else None
    return out
