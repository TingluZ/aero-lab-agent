# 8. Agent evals: 30 prompts, pass/fail checks, Wilson intervals, scripted model in CI

Date: 2026-12-17 · Status: accepted

**Context.** "The agent works" has to be a number, and it has to compare OpenAI with Claude
fairly. Same approach as TingluZ/eng-agent-evals: deterministic checks, traceability,
confidence intervals, a CI gate.

**Decision.**
- `backend/evals/cases.yaml`: 30 prompts in six groups: parse (8), sweep (5), compare (4),
  missing input (5), out of range (4), unsupported or not a prediction (4). Each lists what
  must happen: answer or ask back, the inputs of the stored prediction, how many cases exist
  afterwards (0 = it must not predict), which tools must run.
- `evals/harness.py` runs each prompt on a fresh in-memory database with the real tools and
  grounding check. Checks: `kind`, `parse`, `stored`, `tools`, `grounded`. A prompt passes when
  all its checks pass.
- Pass rates come with a 95% Wilson interval. With 30 prompts, 27/30 is "74% to 97%", so two
  models only differ when the intervals say so.
- `uv run python -m evals.run -m openai:gpt-6-luna -m anthropic:claude-sonnet-5-5` runs real
  models locally and writes `evals/results/<time>.json` (git-ignored).
- CI never calls an LLM. `tests/test_evals.py` runs every case with a scripted "oracle" model
  (`app/agent/scripted.py`) built from the expectations, and a lazy one that always asks back.
  That proves the cases are reachable and the scoring is right: oracle 30/30, lazy 0 on the
  cases that need work.

**Why not LLM-as-judge.** Every check here is exact (inputs, case counts, numbers), so a judge
would add cost and noise. It may come back for the quality of explanations.

**Next.** Logfire tracing of eval runs; the CFD comparison (solver runs avoided at a fixed error)
once `GnnPredictor` and OpenFOAM exist.
