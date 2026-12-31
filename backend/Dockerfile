FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
# The GNN's files (~90 MB) from the public Hugging Face repo, so a hosted image is complete.
# Docker Compose passes FETCH_GNN=0 and mounts backend/artifacts from the host instead.
ARG FETCH_GNN=1
ARG GNN_REVISION=forces-v3
RUN if [ "$FETCH_GNN" = "1" ]; then \
      python scripts/fetch_gnn_artifacts.py --revision "$GNN_REVISION"; \
    fi
EXPOSE 8000
# Apply migrations, then serve on $PORT (Cloud Run sets it; 8000 otherwise). The worker
# service overrides this command.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
