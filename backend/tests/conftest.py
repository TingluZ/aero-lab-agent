import os
import tempfile
from pathlib import Path

# Settings are read at import time, so set them before importing the app.
_tmp = Path(tempfile.mkdtemp(prefix="aero-lab-test-"))
os.environ["JWT_SECRET_KEY"] = "test-secret-not-for-production-use-32b"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["UPLOAD_DIR"] = str(_tmp / "uploads")
os.environ["LOGFIRE_SEND"] = "false"  # never send test traces, even with backend/.logfire/
os.environ["SIGNUP_OPEN"] = "true"  # most tests register their own accounts
# Most tests use the analytic baseline; GNN tests build synthetic artifacts (tests/test_gnn.py).
os.environ["PREDICTOR"] = "thin-airfoil"
os.environ["FIELDS_DIR"] = str(_tmp / "fields")
os.environ["GNN_ARTIFACT_DIR"] = str(_tmp / "gnn-artifacts")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    return TestClient(app)


def register_and_login(client, username="ada", password="correct-horse-1"):
    client.post("/api/auth/register", json={"username": username, "password": password})
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    token = res.json()["data"]["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth(client):
    return register_and_login(client)
