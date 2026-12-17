from app.database import Base
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import String


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"comment": "user information"}

    username: Mapped[str] = mapped_column(
        String(50), comment="user name", nullable=False
    )
    password: Mapped[str] = mapped_column(
        String(255), comment="password", nullable=False
    )
    name: Mapped[str] = mapped_column(String(50), comment="name", nullable=False)
    role: Mapped[str] = mapped_column(
        String(50), comment="role: student, admin", nullable=False
    )
    email: Mapped[str | None] = mapped_column(String(50), comment="email")
    phone: Mapped[str | None] = mapped_column(String(50), comment="phone number")
    avatar: Mapped[str | None] = mapped_column(String(50), comment="avatar")
    status: Mapped[int] = mapped_column(
        default=1, comment="status: 0-deactivate, 1-normal"
    )
