"""Studies belong to one user. Every lookup is scoped by owner, so one user can never read or
change another user's study, even by guessing an id."""

from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.config import settings
from app.models.study import Study
from app.models.user import User
from app.schemas.study import StudyCreate, StudyUpdate


def get_owned_study(db: Session, user: User, study_id: int) -> Study:
    study = db.query(Study).filter(Study.id == study_id, Study.owner_id == user.id).first()
    if not study:
        raise BusinessException(message="Study not found.", code=404)
    return study


def list_studies(db: Session, user: User) -> list[Study]:
    return db.query(Study).filter(Study.owner_id == user.id).order_by(Study.id.desc()).all()


def create_study(db: Session, user: User, data: StudyCreate) -> Study:
    if user.role == "guest":
        held = db.query(Study).filter(Study.owner_id == user.id).count()
        if held >= settings.GUEST_STUDIES_MAX:
            raise BusinessException(
                message=f"Guests can keep {settings.GUEST_STUDIES_MAX} studies. "
                "Delete one to start another.",
                code=429,
            )
    study = Study(owner_id=user.id, **data.model_dump())
    db.add(study)
    db.commit()
    db.refresh(study)
    return study


def update_study(db: Session, user: User, study_id: int, data: StudyUpdate) -> Study:
    study = get_owned_study(db, user, study_id)
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(study, field, value)
    db.commit()
    db.refresh(study)
    return study


def delete_study(db: Session, user: User, study_id: int) -> None:
    db.delete(get_owned_study(db, user, study_id))
    db.commit()
