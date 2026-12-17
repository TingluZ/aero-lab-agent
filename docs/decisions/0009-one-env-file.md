# 9. One settings file, backend/.env, for Docker and local runs

Date: 2026-12-17 · Status: accepted

**Context.** Compose read `JWT_SECRET_KEY` from a `.env` next to `docker-compose.yml` (the repo
root), while running without Docker reads `backend/.env`. T had the OpenAI key in
`backend/.env` and `docker compose up` failed with "JWT_SECRET_KEY is missing".

**Decision.** The `api` and `worker` services use `env_file: ./backend/.env`. `DATABASE_URL`
under `environment` still overrides it with the PostgreSQL URL inside Compose. No root `.env`.

**Why.** One place for secrets and settings (JWT key, LLM keys, `AGENT_MODEL`). `.dockerignore`
already keeps `.env` out of the image, so the key is passed at run time, not baked in.

**Not done.** Generating a JWT key automatically: the app refusing to start without one is a
deliberate guard (a default key would be guessable).
