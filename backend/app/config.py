from pathlib import Path

from pydantic import Field, field_validator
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
    # GNN predictions running at once in one process; more wait their turn. Each new airfoil
    # peaks at about 1.2 GB, so 2 keeps a 4 GB Cloud Run instance clear of its memory limit.
    PREDICT_AT_ONCE: int = 2
    # Airfoils POST /api/warm prepares when the Studio opens, so the starter prompts shown to a
    # new user answer in seconds on a fresh instance. Keep in step with AgentPanel.vue's prompts.
    WARM_AIRFOILS: list[str] = ["NACA 2412", "NACA 4412", "NACA 0012"]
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
    # Where unsettled runs are archived (one .tar.gz each) when the work directory doesn't
    # outlive the worker, as in a Cloud Run job: a folder on the mounted bucket. Unset = kept/
    # on the work directory is the only copy (docker compose's cfd-runs volume).
    OPENFOAM_ARCHIVE_DIR: Path | None = None
    # Drain mode (Cloud Run job): the worker exits once the queue is empty instead of polling.
    WORKER_DRAIN: bool = False
    # A job still "running" whose row hasn't changed for this long was cut off (its worker
    # stopped). A live run writes its progress every few seconds, and no step takes longer.
    WORKER_STALE_MINUTES: int = 15
    # The Cloud Run job that runs the worker, as projects/<p>/locations/<region>/jobs/<name>.
    # When set, queueing a run starts one execution of it (app/services/solver_launcher.py).
    # Unset = a worker is already polling (docker compose).
    OPENFOAM_JOB: str | None = None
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

    # --- public demo (decision 0023) -----------------------------------------------------------
    # Self-service sign-up. Off by default: accounts are created by an admin (Users page or
    # scripts/create_user.py). Visitors without an account use "Try as guest".
    SIGNUP_OPEN: bool = False
    GUEST_ENABLED: bool = True
    GUEST_RETENTION_DAYS: int = 7  # guest accounts and their studies are deleted after this
    # Cloudflare Turnstile bot check on "Try as guest". Unset secret = no check (local, tests).
    TURNSTILE_SITE_KEY: str | None = None
    TURNSTILE_SECRET_KEY: str | None = None
    # Daily limits, counted per UTC day from the usage_events table. Admins are exempt.
    GUEST_CHAT_PER_DAY: int = 10  # per guest account
    GUEST_CHAT_PER_IP_PER_DAY: int = 20  # per network address, across guest accounts
    GUEST_CHAT_POOL_PER_DAY: int = 300  # all guests together: the real budget guard
    GUEST_PREDICTIONS_PER_DAY: int = 40  # new surrogate cases per guest (chat or API)
    GUEST_SIGNUPS_PER_IP_PER_DAY: int = 5
    GUEST_STUDIES_MAX: int = 20  # studies a guest can keep at once, so no one fills the database
    MEMBER_CHAT_PER_DAY: int = 100
    # False where no solver worker runs (the first cloud deployment): nobody can queue a run,
    # so no job waits forever in "queued".
    OPENFOAM_ENABLED: bool = True
    OPENFOAM_PER_USER_PER_DAY: int = 3
    OPENFOAM_PER_MONTH: int = 60  # all accounts together, admins included
    # Shown when a limit is reached, e.g. "email jane@example.com".
    LIMIT_CONTACT: str = "contact the site owner"
    # How many proxies in front of the app append to X-Forwarded-For. 0 = use the socket's peer
    # address (local, Docker); 1 behind one proxy that appends the client address (Cloud Run).
    FORWARDED_HOPS: int = 0
    LOGIN_FAILURES_PER_15_MIN: int = 5  # per address and account name

    # --- cost tracking (decision 0025) ---------------------------------------------------------
    # Estimates at list price, before free tiers, so they overstate a small bill on purpose.
    MONTHLY_BUDGET_USD: float = 8.0  # past this, guests and accounts are paused until the 1st
    COST_LLM_INPUT_PER_M: float = 0.10  # AGENT_MODEL's price per million input tokens
    COST_LLM_OUTPUT_PER_M: float = 0.50  # and per million output tokens
    # One API instance-second: Cloud Run request billing, 2 vCPU x $0.000024 + 4 GiB x $0.0000025
    COST_COMPUTE_PER_S: float = 0.000058
    # One OpenFOAM run before its real duration is known (4 vCPU, 8 GiB, ~10 minutes as a job)
    COST_OPENFOAM_RUN_USD: float = 0.05
    # Worker-seconds, set where the worker is billed (the Cloud Run job): the run's estimate is
    # then replaced by its duration x this rate. 4 vCPU x $0.000018 + 8 GiB x $0.000002.
    # Unset (a local worker costs nothing extra) keeps the estimate.
    COST_OPENFOAM_PER_S: float | None = None

    @field_validator("DATABASE_URL")
    @classmethod
    def _psycopg_driver(cls, url: str) -> str:
        """Accept the plain postgresql:// (or postgres://) string that Supabase and other hosts
        show, and use the psycopg 3 driver the app installs."""
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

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
