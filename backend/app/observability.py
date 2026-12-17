"""Tracing with Logfire (OpenTelemetry), set up in one place.

What gets traced:
- every agent run: the prompt, each model request, each tool call with its arguments and
  result, retries from the grounding check, token usage (instrument_pydantic_ai)
- every API request (instrument_fastapi)

SQL is not traced yet: opentelemetry-instrumentation-sqlalchemy supports SQLAlchemy < 2.1
and this project uses 2.1. See docs/decisions/0008-logfire-tracing.md.

Traces are sent only if LOGFIRE_TOKEN is set in backend/.env, or you've run `logfire auth` and
`logfire projects use` on this machine. Otherwise this is a no-op: tests and CI send nothing.
"""

import logfire

from app.config import settings

_configured = False


def setup_tracing(service_name: str, *, app=None) -> None:
    global _configured
    if not _configured:
        logfire.configure(
            send_to_logfire="if-token-present",
            token=settings.LOGFIRE_TOKEN,
            service_name=service_name,
            environment=settings.LOGFIRE_ENVIRONMENT,
            console=False,
        )
        logfire.instrument_pydantic_ai()
        _configured = True
    if app is not None:
        logfire.instrument_fastapi(app)
