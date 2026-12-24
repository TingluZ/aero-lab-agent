from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/


class Settings(BaseSettings):
    # SQLAlchemy URL. Docker Compose sets a PostgreSQL URL; tests use SQLite.
    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'dev.db'}"
    # No default on purpose: the app must not start with a guessable key. openssl rand -hex 32
    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_EXPIRE_HOURS: int = 12
    JWT_ALGORITHM: str = "HS256"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    UPLOAD_DIR: Path = BASE_DIR / "uploads"
    # Which surrogate answers predictions: "gnn" (the AirfRANS GraphSAGE model) or
    # "thin-airfoil" (analytic baseline, needs no model files).
    PREDICTOR: str = "gnn"
    # The GNN's files (model.pt, normaliser.npz, cases/): scripts/fetch_gnn_artifacts.py.
    GNN_ARTIFACT_DIR: Path = BASE_DIR / "artifacts" / "airfrans-gnn"
    # Predicted fields, one .npz per result, read by GET /api/cases/{id}/field.
    FIELDS_DIR: Path = BASE_DIR / "fields"
    # CFD solver behind the jobs table (python -m app.worker): "openfoam" in the worker
    # container (backend/Dockerfile.worker), "none" elsewhere, where jobs fail with a message.
    SOLVER: str = "none"
    OPENFOAM_BASHRC: str = "/usr/lib/openfoam/openfoam2606/etc/bashrc"
    OPENFOAM_PREFIX: str = ""  # command prefix for a sandboxed install, e.g. "chroot /opt/of"
    OPENFOAM_PROCS: int = 4  # MPI ranks per run
    OPENFOAM_MESH: str = "medium"  # app/cfd/mesh.py LEVELS
    OPENFOAM_ITERATIONS: int = 3000  # simpleFoam iteration cap, unless a run sets its own
    # Case directories: runs/ while they run, kept/ for unsettled runs that can be continued.
    OPENFOAM_WORK_DIR: Path = BASE_DIR / "cfd-runs"
    OPENFOAM_KEEP_UNSETTLED: int = 5  # at most this many in kept/, newest first
    # Doubtful predictions are queued for a solver check automatically, at most this many per
    # agent request (the design doc's solver budget). 0 turns automatic checks off.
    AUTO_VERIFY_PER_REQUEST: int = 3
    # The agent's LLM, as "<provider>:<model>". Providers and their key names are listed in
    # app/llm.py; keys (OPENAI_API_KEY, ANTHROPIC_API_KEY, ...) go in backend/.env.
    AGENT_MODEL: str = "openai:gpt-6-luna"
    # Tracing: sent to Logfire only when a write token is set (or after `logfire auth` locally).
    # Without one, tracing is a no-op and nothing leaves the machine.
    LOGFIRE_TOKEN: str | None = None
    LOGFIRE_ENVIRONMENT: str = "local"
    LOGFIRE_SEND: bool = True  # tests set this to false so they never send traces

    # extra="ignore": backend/.env also holds provider keys (OPENAI_API_KEY, ...) that app/llm.py
    # reads itself; Settings must not reject them.
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )


settings = Settings()

MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB

# Images for avatars, documents for reports, and airfoil coordinate files (.dat, .csv)
ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".pdf",
    ".zip",
    ".dat",
    ".csv",
    ".txt",
}
