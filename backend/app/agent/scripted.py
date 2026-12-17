"""A fake LLM for tests and the CI eval smoke run: it plays back a fixed list of steps.

Each step is a tool call, or a final reply whose text may depend on what tools returned
(`text` can be a function of the last tool result). This exercises the real tools, database
and grounding check, with no network and no API key.
"""

from collections.abc import Callable, Iterable
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

Step = Callable[[list[ModelMessage], AgentInfo], ModelResponse]


def tool(tool_name: str, /, **args: Any) -> Step:
    return lambda messages, info: ModelResponse(parts=[ToolCallPart(tool_name, args)])


def reply(
    kind: str, text: str | Callable[[Any], str], case_ids: Iterable[int] | None = None
) -> Step:
    def step(messages, info):
        body = text(last_tool_result(messages)) if callable(text) else text
        args = {"kind": kind, "text": body, "case_ids": list(case_ids or [])}
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    return step


def last_tool_result(messages: list[ModelMessage]) -> Any:
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            for part in message.parts:
                if isinstance(part, ToolReturnPart) and part.tool_name != "final_result":
                    return part.content
    return None


def scripted_model(steps: list[Step]) -> FunctionModel:
    queue = list(steps)

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not queue:
            raise AssertionError("scripted model ran out of steps")
        return queue.pop(0)(messages, info)

    return FunctionModel(respond, model_name="scripted")
