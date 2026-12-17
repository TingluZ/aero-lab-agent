from fastapi.testclient import TestClient

from app.main import app


def test_tracing_without_token_is_harmless():
    """No LOGFIRE_TOKEN in tests: instrumentation is installed but sends nothing."""
    res = TestClient(app).get("/health")
    assert res.status_code == 200


def test_app_starts_with_lifespan():
    """uvicorn runs the lifespan; Logfire's FastAPI patch once crashed there (request=None)."""
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_tests_never_send_traces():
    import logfire

    assert logfire.DEFAULT_LOGFIRE_INSTANCE.config.send_to_logfire is False
