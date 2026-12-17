# 2. PostgreSQL, with SQLite for tests

Date: 2026-12-17 · Status: accepted (chosen by T)

**Options.** MySQL (what the tutorial used); PostgreSQL.

**Decision.** PostgreSQL in Docker Compose and in deployment. Tests use SQLite so they need no
server. SQLAlchemy hides the difference; `DATABASE_URL` picks the database.

**Why.** More common in ML and data roles. JSON columns suit case parameters and trust scores.
`SELECT ... FOR UPDATE SKIP LOCKED` lets several solver workers share one jobs table safely.

**Checked.** Migrations, the API and the worker were run against PostgreSQL 16 once by hand;
CI runs on SQLite only for now.
