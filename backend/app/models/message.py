"""One chat turn in a study: what the user asked, or what the agent answered.

`history` keeps the Pydantic AI messages of that turn (tool calls and tool results included), so
the next turn can replay the conversation to the model, and so every answer can be audited: which
tools ran, with which arguments, and what they returned.
"""

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Message(Base):
    __tablename__ = "messages"

    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # user | assistant
    # user messages: text; replies: answer | question | error
    kind: Mapped[str] = mapped_column(String(20), default="text")
    content: Mapped[str] = mapped_column(Text)
    case_ids: Mapped[list] = mapped_column(JSON, default=list)  # cases this answer is about
    model: Mapped[str | None] = mapped_column(String(100))  # AGENT_MODEL that wrote it
    history: Mapped[list] = mapped_column(JSON, default=list)  # Pydantic AI messages, this turn
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # usage, grounding check, latency

    study: Mapped["Study"] = relationship(back_populates="messages")  # noqa: F821
