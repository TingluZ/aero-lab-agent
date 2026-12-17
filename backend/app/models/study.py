"""A study groups the cases one question needs, e.g. "NACA 2412 vs 4412 from 2 to 10 degrees"."""

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Study(Base):
    __tablename__ = "studies"

    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    cases: Mapped[list["Case"]] = relationship(  # noqa: F821
        back_populates="study", cascade="all, delete-orphan", order_by="Case.id"
    )
    messages: Mapped[list["Message"]] = relationship(  # noqa: F821
        back_populates="study", cascade="all, delete-orphan", order_by="Message.id"
    )
