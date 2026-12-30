"""One row per metered action (a chat turn, a new prediction, a solver run, a guest sign-in).

Daily limits are counted from this table (app/services/usage_service.py), and cost tracking adds
an estimated cost per row. `ip_hash` is a keyed hash of the client address that changes every
UTC day; the address itself is never stored.
"""

from sqlalchemy import JSON, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class UsageEvent(Base):
    __tablename__ = "usage_events"

    # SET NULL keeps the counts (and costs) when a guest account is purged
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    role: Mapped[str] = mapped_column(
        String(20)
    )  # the user's role at the time: guest | user | admin
    kind: Mapped[str] = mapped_column(
        String(20), index=True
    )  # chat | prediction | openfoam | guest
    ip_hash: Mapped[str | None] = mapped_column(String(32), index=True)
    cost_usd: Mapped[float | None] = mapped_column(Float)  # estimated; filled by cost tracking
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
