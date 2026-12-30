from datetime import UTC, datetime, timedelta

import jwt

from app.config import settings


def create_access_token(user_id: int, hours: float | None = None) -> str:
    """Create JWT token. Guest tokens last as long as the guest account (`hours`)."""
    expire = datetime.now(UTC) + timedelta(hours=hours or settings.JWT_EXPIRE_HOURS)

    payload = {"user_id": user_id, "exp": expire}  # exp

    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token) -> dict:
    """Decode JWT token"""
    return jwt.decode(
        token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
    )  # algorithm s list
