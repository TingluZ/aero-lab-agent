# 6. LLM provider is a setting; OpenAI default, Claude compared in evals

Date: 2026-12-17 · Status: accepted (chosen by T), implemented in phase 1 (`backend/app/llm.py`)

**Decision.** The agent uses Pydantic AI and reads its model from one setting,
`AGENT_MODEL=<provider>:<model>` (for example `openai:...` or `anthropic:...`). A small `llm`
module maps that string to a configured model, so adding or switching a provider is one entry
there and no change to agent code. Evals run on both providers and report them side by side.

**Why Pydantic AI.** Same framework as eng-agent-evals, so that evaluation code carries over.
Typed tools and structured output validate the case schema. Provider-agnostic by design.
LangGraph is more common in job ads but heavier than a four-tool agent needs.

**How it's built (phase 1).** Pydantic AI already knows how to reach each provider
(`infer_provider_class`), so `app/llm.py` only adds what the app needs: `PROVIDER_KEYS` maps a
provider prefix to the environment variable holding its key, and the key is read from
`backend/.env` (or the environment, which is how Docker passes it). Adding Google, say, is one
line, `"google-gla": "GOOGLE_API_KEY"`, plus installing the extra. A missing key or unknown
provider gives a message naming exactly what to set, instead of a provider stack trace.

**Default model: `openai:gpt-6-luna`** (chosen by T, 2026-12-17), the cheapest tier at
$0.10 / $0.50 per million input / output tokens. A full eval run costs well under a cent. The
evals decide whether it is good enough at multi-step tool calls; if not, the next step up is
`gpt-6.1-terra` ($1 / $5). Claude is compared with `anthropic:claude-sonnet-5-5`.
