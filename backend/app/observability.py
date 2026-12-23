"""Tracing with Logfire (OpenTelemetry), set up in one place.

What gets traced:
- every agent run: the prompt, each model request, each tool call with its arguments and
  result, retries from the grounding check, token usage (instrument_pydantic_ai)
- every API request (instrument_fastapi)
- every surrogate call (case_service.create_case): prediction, gate verdict, failed checks
- every OpenFOAM check in the worker (worker.run_once): outcome, forces, whether the gate was
  right, with a child span per OpenFOAM step (app/cfd/openfoam.py)

SQL is not traced yet: opentelemetry-instrumentation-sqlalchemy supports SQLAlchemy < 2.1
and this project uses 2.1. See docs/decisions/0008-logfire-tracing.md.

Traces are sent only if LOGFIRE_TOKEN is set in backend/.env, or you've run `logfire auth` and
`logfire projects use` on this machine. Otherwise this is a no-op: tests and CI send nothing.
"""

from functools import wraps

import fastapi.routing
import logfire

from app.config import settings

_configured = False
_lifespan_guarded = False


def _guard_lifespan_dependencies() -> None:
    """Keep Logfire's FastAPI patch away from startup dependency solving.

    FastAPI >= 0.168 solves app-level dependencies at startup with request=None. Logfire 6.2's
    patched solve_dependencies reads request.scope unconditionally, so the API crashed on boot
    under uvicorn (TestClient skips the lifespan, which hid it). With no request there is
    nothing to trace, so call FastAPI's original. Drop this once Logfire handles request=None.
    """
    global _lifespan_guarded
    if _lifespan_guarded:
        return
    patched = fastapi.routing.solve_dependencies
    original = getattr(patched, "__wrapped__", None)
    if original is None:  # Logfire didn't patch it (or changed how): nothing to guard
        return

    @wraps(original)
    async def guarded(*, request, **kwargs):
        if request is None:
            return await original(request=None, **kwargs)
        return await patched(request=request, **kwargs)

    fastapi.routing.solve_dependencies = guarded
    _lifespan_guarded = True


def setup_tracing(service_name: str, *, app=None) -> None:
    global _configured
    if not _configured:
        logfire.configure(
            send_to_logfire="if-token-present" if settings.LOGFIRE_SEND else False,
            token=settings.LOGFIRE_TOKEN,
            service_name=service_name,
            environment=settings.LOGFIRE_ENVIRONMENT,
            console=False,
        )
        logfire.instrument_pydantic_ai()
        _configured = True
    if app is not None:
        logfire.instrument_fastapi(app)
        _guard_lifespan_dependencies()
