from app.config import Settings


def test_env_file_may_hold_provider_keys(tmp_path, monkeypatch):
    """backend/.env carries LLM keys that Settings doesn't declare; loading must not fail."""
    env = tmp_path / ".env"
    env.write_text("JWT_SECRET_KEY=" + "x" * 32 + "\nOPENAI_API_KEY=sk-test\n")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    settings = Settings(_env_file=env)
    assert settings.JWT_SECRET_KEY == "x" * 32
