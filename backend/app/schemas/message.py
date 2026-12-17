from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class MessageOut(BaseModel):
    id: int
    role: str
    kind: str
    content: str
    case_ids: list[int]
    model: str | None
    meta: dict
    create_time: datetime
    report: dict | None = None  # rows and comparison computed from stored results

    model_config = ConfigDict(from_attributes=True)
