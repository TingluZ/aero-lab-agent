from fastapi import APIRouter, Depends
from app.common.response import Response
from app.schemas.auth import LoginRequest, RegisterRequest
from sqlalchemy.orm import Session
from app.database import get_db
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Verify permissions"])


@router.post("/login")
def login(data: LoginRequest, db: Session = Depends(get_db)):
    result = auth_service.login(db, data)
    # return message
    return Response.success(
        message="Login success",
        data=result,
    )


@router.post("/register")
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    result = auth_service.register(db, data)
    # return message
    return Response.success(
        message="Register success",
    )


# test http://127.0.0.1:8000/docs
