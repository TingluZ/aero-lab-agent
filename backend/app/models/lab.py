from app.database import Base
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import Integer, String


class Lab(Base):
    __tablename__ = "labs"
    __table_args__ = {"comment": "Lab Information"}

    name: Mapped[str] = mapped_column(String(50), comment="Name", nullable=False)
    description: Mapped[str] = mapped_column(String(500), comment="Description")
    img: Mapped[str] = mapped_column(String(100), comment="Cover")
    location: Mapped[str] = mapped_column(String(100), comment="Location")
    capacity: Mapped[int] = mapped_column(Integer, comment="Capacity", default=0)
    open_time: Mapped[str] = mapped_column(String(20), comment="Open time")
    close_time: Mapped[str] = mapped_column(String(20), comment="Close time")
    status: Mapped[str] = mapped_column(
        Integer, comment="Status, 0-Closed, 1-Open", default=1
    )
