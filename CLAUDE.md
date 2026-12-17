# aero-lab-agent

An engineering agent for airfoil aerodynamics: an LLM parses the request, a neural surrogate
answers, a trust gate decides whether to believe it, and OpenFOAM verifies the doubtful cases.
Design doc and roadmap: see `docs/decisions/` and `docs/dev-log.md` for what exists today.

## Commands

```bash
cd backend && uv sync                      # install
cd backend && uv run pytest -q             # tests (SQLite, no server needed)
cd backend && uv run ruff check . && uv run ruff format --check .
cd backend && uv run alembic revision --autogenerate -m "..."   # after changing a model
cd backend && uv run python -m evals.run -m openai:gpt-6-luna    # real-model evals (needs keys)
cd frontend && npm ci && npm run build
docker compose up --build                  # PostgreSQL + API + worker (needs .env with JWT_SECRET_KEY)
```

## Conventions

- Every number shown to a user comes from a tool or model output stored in `results`, never
  from LLM text. Keep it that way when adding agent features.
- A model change needs an Alembic migration; `tests/test_migrations.py` fails otherwise.
- A new technical choice gets a short record in `docs/decisions/NNNN-title.md`
  (context, options, decision, why).
- Each working session that changes code adds an entry to the top of `docs/dev-log.md`.
- The surrogate is reached only through `app/surrogate/predictor.py` (`Predictor`); the LLM only
  through the `AGENT_MODEL` setting. Don't import a model or provider SDK anywhere else.

## Working with T

T owns this project and is using it to learn the codebase in depth.

- When T asks about code, explain the why (design trade-offs, the physics, the alternatives),
  point to `file:line`, and keep answers tied to this repo.
- Before writing a non-trivial change, say in two or three lines what you'll change and why.

## Session notes to Obsidian

At the end of a session (or when T says "write the note"), write one Markdown note to T's
Obsidian vault. The vault path is set in `CLAUDE.local.md` (not committed), as
`OBSIDIAN_NOTES_DIR=/absolute/path/to/vault/folder`. If it isn't set, ask for it once and
offer to create `CLAUDE.local.md`.

File name: `YYYY-MM-DD aero-lab-agent - <topic>.md`. Never overwrite an existing note; append
`(2)` instead. Template:

```markdown
---
date: YYYY-MM-DD
project: aero-lab-agent
tags: [aero-lab-agent, <topic tags>]
---
# <Topic>

## What I asked
- ...

## What I learned
- <concept, in my own words> (`path/to/file.py:line`)

## Decisions and why
- ...

## Open questions
- [ ] ...

## Links
- PR / commit / decision record
```

Write "What I learned" as short explanations T can reread later, not a transcript. Link related
notes with `[[...]]` when an earlier note on the same topic exists in that folder.
