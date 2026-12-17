"""The Alembic migrations must build exactly the tables the models describe."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def test_migrations_match_models(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'm.db'}"}
    run = lambda *args: subprocess.run(  # noqa: E731
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
    )
    up = run("upgrade", "head")
    assert up.returncode == 0, up.stderr
    check = run("check")  # fails if models changed without a new migration
    assert check.returncode == 0, check.stdout + check.stderr
