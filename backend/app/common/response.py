from typing import Any

from pydantic import BaseModel


class Response(BaseModel):
    """encapsulated return format"""

    code: int
    message: str
    data: Any = None

    @classmethod
    def success(cls, message: str = "Request succeed", data: Any = None):
        return cls(code=200, message=message, data=data)

    @classmethod
    def error(cls, code: int = 500, message: str = "Request failed"):
        return cls(code=code, message=message)


class PageResponse(BaseModel):
    list: Any = []
    total: int = 0
