"""One chat turn: store the user's message, run the agent with the study's history, store the reply.

The reply's table (`report`) is rebuilt from stored results each time it is read, so what the
user sees is always what the database holds.
"""

import time

from pydantic_ai.exceptions import AgentRunError, ModelAPIError
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.usage import UsageLimits
from sqlalchemy.orm import Session

from app.agent import AgentDeps, build_agent
from app.agent.report import case_row, compare
from app.common.exceptions import BusinessException
from app.llm import LLMConfigError, get_model
from app.models.message import Message
from app.models.user import User
from app.services import usage_service
from app.services.study_service import get_owned_study

HISTORY_TURNS = 10  # earlier turns replayed to the model; older ones stay stored but unsent
LIMITS = UsageLimits(request_limit=12)  # model calls per turn: stops a looping agent

_agent = build_agent()


def chat(
    db: Session, user: User, study_id: int, text: str, model=None, ip_hash: str | None = None
) -> Message:
    study = get_owned_study(db, user, study_id)
    usage_service.check_chat(db, user, ip_hash)
    try:
        model = model or get_model()
    except LLMConfigError as exc:
        raise BusinessException(message=str(exc), code=503) from exc

    history = []
    for past in study.messages[-2 * HISTORY_TURNS :]:
        if past.role == "assistant" and past.history:
            history.extend(ModelMessagesTypeAdapter.validate_python(past.history))

    db.add(Message(study_id=study.id, role="user", content=text))
    db.commit()
    event = usage_service.record(db, user, "chat", ip_hash, study_id=study.id)

    deps = AgentDeps(db=db, user=user, study=study)
    for past in study.messages:
        if past.role == "user":
            deps.allow_text(past.content)  # numbers the user typed may be repeated back

    start = time.perf_counter()
    try:
        run = _agent.run_sync(
            text, deps=deps, model=model, message_history=history, usage_limits=LIMITS
        )
    except AgentRunError as exc:
        # Most often the answer failed the grounding check on every retry: show the stored
        # results instead of an unchecked answer. Or the provider failed (rate limit, outage).
        if isinstance(exc, ModelAPIError):
            content = f"The language model request failed ({type(exc).__name__}). Try again."
        elif deps.case_ids:
            content = (
                "I couldn't write an answer whose numbers all trace back to stored results, so "
                "here are the results themselves."
            )
        else:
            content = "Sorry, I couldn't complete that request. Could you rephrase it?"
        reply = Message(
            study_id=study.id,
            role="assistant",
            kind="error",
            content=content,
            case_ids=deps.case_ids,
            model=_model_name(model),
            meta={"error": str(exc), "latency_s": time.perf_counter() - start},
        )
    else:
        usage = run.usage
        reply = Message(
            study_id=study.id,
            role="assistant",
            kind=run.output.kind,
            content=run.output.text,
            case_ids=run.output.case_ids,
            model=_model_name(model),
            history=ModelMessagesTypeAdapter.dump_python(run.new_messages(), mode="json"),
            meta={
                "latency_s": time.perf_counter() - start,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "tool_calls": usage.tool_calls,
                "steps": tool_steps(run.new_messages()),
                "grounding": "passed",
            },
        )
    db.add(reply)
    # the turn's estimated cost: the model's tokens plus the API's time on it (which includes any
    # predictions the agent ran, so those aren't charged again)
    latency = reply.meta.get("latency_s", 0.0)
    event.cost_usd = usage_service.llm_cost(
        reply.meta.get("input_tokens"), reply.meta.get("output_tokens")
    ) + usage_service.compute_cost(latency)
    event.meta = {
        **event.meta,
        "input_tokens": reply.meta.get("input_tokens"),
        "output_tokens": reply.meta.get("output_tokens"),
        "latency_s": round(latency, 2),
    }
    db.commit()
    db.refresh(reply)
    return reply


def list_messages(db: Session, user: User, study_id: int) -> list[Message]:
    return list(get_owned_study(db, user, study_id).messages)


def report_for(message: Message) -> dict | None:
    """The table and comparison for the cases a reply is about, computed from stored results."""
    if not message.case_ids:
        return None
    by_id = {c.id: c for c in message.study.cases}
    rows = [case_row(by_id[i]) for i in message.case_ids if i in by_id]
    return {"rows": rows, **compare(rows)} if rows else None


def tool_steps(messages: list[ModelMessage]) -> list[dict]:
    """The tool calls of one turn, in order, for the UI's step list: which tool, with which
    arguments, and whether it succeeded. The structured-output tool (`final_result`) is the
    reply itself, not a step, so it is left out."""
    steps: dict[str, dict] = {}
    for message in messages:
        for part in message.parts:
            if isinstance(message, ModelResponse) and isinstance(part, ToolCallPart):
                if part.tool_name.startswith("final_result"):
                    continue
                steps[part.tool_call_id] = {
                    "tool": part.tool_name,
                    "args": part.args_as_dict(),
                    "ok": None,  # None = no answer recorded (run stopped before it)
                }
            elif isinstance(message, ModelRequest) and getattr(part, "tool_call_id", None) in steps:
                if isinstance(part, ToolReturnPart):
                    steps[part.tool_call_id]["ok"] = True
                elif isinstance(part, RetryPromptPart):
                    steps[part.tool_call_id]["ok"] = False
                    steps[part.tool_call_id]["error"] = part.model_response()[:300]
    return list(steps.values())


def _model_name(model) -> str:
    if isinstance(model, str):
        return model
    name = getattr(model, "model_name", None) or type(model).__name__
    system = getattr(model, "system", None)
    return f"{system}:{name}" if system and system != "unknown" else name
