from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.common.response import Response
from app.database import get_db
from app.dependencies.auth import get_current_admin, get_current_user, get_member
from app.models.user import User
from app.schemas.user import (
    PasswordUpdateRequest,
    UserAdminUpdate,
    UserCreateRequest,
    UserSelfUpdate,
)
from app.services import usage_service, user_service

router = APIRouter(prefix="/user", tags=["User info"])


@router.get("/me")
def get_user_info(current_user: User = Depends(get_current_user)):
    """Obtain the info of the currently logged-in user"""
    return Response.success(data=user_service.get_user_info(current_user))


@router.get("/usage")
def get_usage(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Today's usage against the daily limits, and whether this account may run OpenFOAM."""
    return Response.success(data=usage_service.summary(db, current_user))


@router.put("/me")
def update_user_info(
    data: UserSelfUpdate,
    current_user: User = Depends(get_member),
    db: Session = Depends(get_db),
):
    """Update current user info"""
    res = user_service.update_user_info(db, current_user, data)
    return Response.success(data=res)


@router.put("/password")
def update_password(
    data: PasswordUpdateRequest,
    current_user: User = Depends(get_member),
    db: Session = Depends(get_db),
):
    user_service.update_password(db, current_user, data)
    return Response.success()


@router.get("/list")
def get_user_list(
    page: int = 1,
    page_size: int = 10,
    keywords: str | None = None,
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    res = user_service.get_user_page_list(db, page, page_size, keywords)
    return Response.success(data=res)


@router.post("")
def create_user(
    data: UserCreateRequest,
    current_user: User = Depends(get_current_admin),  # only admin can create user
    db: Session = Depends(get_db),
):
    res = user_service.create_user(db, data)
    return Response.success(data=res)


@router.put("/{user_id}")
def update_user(
    user_id: int,
    data: UserAdminUpdate,
    current_user: User = Depends(get_current_admin),  # only admin can update user
    db: Session = Depends(get_db),
):
    res = user_service.update_user(db, user_id, data)
    return Response.success(data=res)


@router.delete("/{user_id}")
def delete_user(
    user_id: int,
    current_user: User = Depends(get_current_admin),  # only admin can delete user
    db: Session = Depends(get_db),
):
    user_service.delete_user(db, user_id, current_user)
    return Response.success()
