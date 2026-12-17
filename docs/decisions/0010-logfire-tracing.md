# 0010 · Tracing with Logfire

**Context.** An agent turn is several model calls, tool calls and grounding retries. When an
answer is slow, wrong or expensive, we need to see which step caused it. The evals give totals
(latency, tokens); traces show the steps inside one turn.

**Options.**
- Logfire (Pydantic's OpenTelemetry service): one call instruments Pydantic AI, with a
  free tier and a UI built for LLM traces.
- Plain OpenTelemetry to a self-hosted Jaeger/Tempo: free and vendor-neutral, but one more
  container and no LLM-aware views.
- LangSmith / Langfuse: LLM-focused, but a second SDK on top of Pydantic AI.

**Decision.** Logfire, set up once in `app/observability.py` and called by the API, the worker
and the eval runner. It sends data only when a token is present (`LOGFIRE_TOKEN` in
`backend/.env`, or `logfire auth` + `logfire projects use`), so tests and CI send nothing.
Instrumented: Pydantic AI (agent runs, model requests, tool calls, tokens) and FastAPI.

**Not yet.** SQL spans: `opentelemetry-instrumentation-sqlalchemy` only supports
SQLAlchemy < 2.1 and we use 2.1, so it refuses to run. Add `instrument_sqlalchemy` once it
supports 2.1, rather than forcing it with `skip_dep_check`.

**Why.** It is the same OpenTelemetry underneath, so moving to another backend later means
changing the exporter, not the code. T already uses Logfire in eng-agent-evals.
