from fastapi.testclient import TestClient

from app.main import app


def test_tracing_without_token_is_harmless():
    """No LOGFIRE_TOKEN in tests: instrumentation is installed but sends nothing."""
    res = TestClient(app).get("/health")
    assert res.status_code == 200
