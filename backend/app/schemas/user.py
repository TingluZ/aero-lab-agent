from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserResponse(BaseModel):
    id: int
    username: str
    name: str
    role: str
    email: str | None = None
    phone: str | None = None
    avatar: str | None = None
    status: int
    # last metered action (usage_events), filled only by the admin user list
    last_seen: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8)  # no default password
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    avatar: str | None = None
    role: str = Field(default="user", pattern="^(user|admin)$")
    status: int = 1


class UserSelfUpdate(BaseModel):
    """What a user may change about themselves (not role or status)."""

    name: str | None = None
    email: str | None = None
    phone: str | None = None
    avatar: str | None = None


class UserAdminUpdate(UserSelfUpdate):
    role: str | None = Field(default=None, pattern="^(user|admin)$")
    status: int | None = None


class PasswordUpdateRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8)
