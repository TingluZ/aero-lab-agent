from pydantic import BaseModel, Field

from app.schemas.user import UserResponse


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    user: UserResponse


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8)
    name: str | None = None


class GuestRequest(BaseModel):
    turnstile_token: str | None = None  # Cloudflare Turnstile response, when the check is on


class AuthConfig(BaseModel):
    """What the sign-in page needs to know before anyone signs in."""

    signup_open: bool
    guest_enabled: bool
    turnstile_site_key: str | None
    guest_retention_days: int
    guest_chat_per_day: int
    contact: str
