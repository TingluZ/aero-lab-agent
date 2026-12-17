# 6. LLM provider is a setting; OpenAI default, Claude compared in evals

Date: 2026-12-17 · Status: accepted (chosen by T), implemented in phase 1

**Decision.** The agent uses Pydantic AI and reads its model from one setting,
`AGENT_MODEL=<provider>:<model>` (for example `openai:...` or `anthropic:...`). A small `llm`
module maps that string to a configured model, so adding or switching a provider is one entry
there and no change to agent code. Evals run on both providers and report them side by side.

**Why Pydantic AI.** Same framework as eng-agent-evals, so that evaluation code carries over.
Typed tools and structured output validate the case schema. Provider-agnostic by design.
LangGraph is more common in job ads but heavier than a four-tool agent needs.
