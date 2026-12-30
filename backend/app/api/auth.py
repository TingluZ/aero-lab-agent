from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.common.response import Response
from app.config import settings
from app.database import get_db
from app.schemas.auth import AuthConfig, GuestRequest, LoginRequest, LoginResponse, RegisterRequest
from app.schemas.user import UserResponse
from app.services import auth_service, guest_service, usage_service
from app.utils.jwt import create_access_token
from app.utils.ratelimit import FailureLimiter

router = APIRouter(prefix="/auth", tags=["Verify permissions"])

login_failures = FailureLimiter(settings.LOGIN_FAILURES_PER_15_MIN, window_s=15 * 60)


@router.get("/config")
def config():
    return Response.success(
        data=AuthConfig(
            signup_open=settings.SIGNUP_OPEN,
            guest_enabled=settings.GUEST_ENABLED,
            turnstile_site_key=settings.TURNSTILE_SITE_KEY,
            guest_retention_days=settings.GUEST_RETENTION_DAYS,
            guest_chat_per_day=settings.GUEST_CHAT_PER_DAY,
            contact=settings.LIMIT_CONTACT,
        )
    )


@router.post("/login")
def login(data: LoginRequest, request: Request, db: Session = Depends(get_db)):
    key = f"{usage_service.request_ip_hash(request)}|{data.username.lower()}"
    if login_failures.blocked(key):
        raise BusinessException(
            message="Too many failed sign-in attempts. Try again in 15 minutes.", code=429
        )
    try:
        result = auth_service.login(db, data)
    except BusinessException:
        login_failures.fail(key)
        raise
    login_failures.reset(key)
    return Response.success(message="Login success", data=result)


@router.post("/register")
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    if not settings.SIGNUP_OPEN:
        raise BusinessException(
            message=f"Sign-up is closed. To get an account, {settings.LIMIT_CONTACT}.", code=403
        )
    auth_service.register(db, data)
    return Response.success(message="Register success")


@router.post("/guest")
def guest(data: GuestRequest, request: Request, db: Session = Depends(get_db)):
    """Start a guest session: an anonymous account with the surrogate only and daily limits."""
    if not settings.GUEST_ENABLED:
        raise BusinessException(message="Guest access is turned off.", code=403)
    ip = usage_service.client_ip(request)
    guest_service.verify_turnstile(data.turnstile_token, ip)
    user = guest_service.create_guest(db, usage_service.hash_ip(ip))
    token = create_access_token(user.id, hours=settings.GUEST_RETENTION_DAYS * 24)
    return Response.success(
        message="Guest session started",
        data=LoginResponse(token=token, user=UserResponse.model_validate(user)),
    )
