# 3. Alembic migrations instead of create_all

Date: 2026-12-17 · Status: accepted

**Context.** The tutorial called `Base.metadata.create_all()` at startup. That creates missing
tables but never changes an existing one, so adding a column means dropping the database.

**Decision.** Alembic. Each schema change is a versioned file in `backend/migrations/versions/`;
the API container runs `alembic upgrade head` before starting. A test runs `alembic check` so a
model change without a migration fails CI.
