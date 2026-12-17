# 0011 · Guard Logfire's FastAPI patch at startup

**Context.** With FastAPI 0.168 and Logfire 6.2, `uvicorn app.main:app` crashed at startup:
`AttributeError: 'NoneType' object has no attribute 'scope'`. FastAPI now solves app-level
dependencies at startup with `request=None`; Logfire's patched `solve_dependencies` reads
`request.scope` without checking. Tests passed because `TestClient(app)` skips the lifespan
unless it is used as a context manager.

**Options.**
- Pin FastAPI below 0.168: avoids the bug but holds back a dependency for a tracing library.
- Switch to `logfire.instrument_starlette`: no patch, but loses FastAPI-level spans
  (validation, endpoint arguments).
- Wrap the patched function so `request is None` goes straight to FastAPI's original.

**Decision.** The wrapper, `_guard_lifespan_dependencies()` in `app/observability.py`. With no
request there is nothing to trace, so nothing is lost. `test_app_starts_with_lifespan` boots the
app with its lifespan and fails without the guard.

**Why.** Smallest change that keeps the current spans. It touches a private patch
(`solve_dependencies.__wrapped__`), so it does nothing if Logfire stops using that shape. Delete
it once Logfire handles `request=None` (latest at time of writing: 6.2.0).
