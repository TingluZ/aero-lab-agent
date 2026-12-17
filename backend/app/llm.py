"""The only place that knows about LLM providers.

The agent asks for `get_model()` and gets a Pydantic AI model; it never imports a provider SDK.
Which model is decided by one setting, AGENT_MODEL="<provider>:<model>", for example
"openai:gpt-6-luna" or "anthropic:claude-sonnet-5-5".

Adding a provider is one entry in PROVIDER_KEYS: its Pydantic AI provider name and the name of
the environment variable that holds its key. Pydantic AI already knows how to talk to each
provider (`infer_provider_class`), so nothing else changes. Install the provider's extra if it
isn't installed yet, e.g. `uv add "pydantic-ai-slim[google]"`.
"""

import os
from functools import cache

from dotenv import dotenv_values
from pydantic_ai.models import Model, infer_model
from pydantic_ai.providers import infer_provider_class

from app.config import BASE_DIR, settings

# provider prefix in AGENT_MODEL -> environment variable with its API key
PROVIDER_KEYS: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}


class LLMConfigError(RuntimeError):
    """AGENT_MODEL names an unknown provider, or its key isn't set. The message says which."""


def _secret(name: str) -> str | None:
    """backend/.env first, then the environment.

    The file wins so this project always uses its own key, even when the shell exports a
    same-named key for another project (e.g. OPENAI_API_KEY in ~/.zshrc); that keeps usage
    per project visible on the provider's dashboard. In Docker the file is loaded into the
    environment by Compose, so both lookups agree. Settings doesn't declare the keys, so adding
    a provider never touches config.py.
    """
    return dotenv_values(BASE_DIR / ".env").get(name) or os.environ.get(name) or None


def split_model_spec(spec: str) -> tuple[str, str]:
    provider, sep, model_name = spec.partition(":")
    if not sep or not provider or not model_name:
        raise LLMConfigError(f"AGENT_MODEL must look like '<provider>:<model>', got {spec!r}")
    return provider, model_name


@cache
def get_model(spec: str | None = None) -> Model:
    """Resolve "<provider>:<model>" (default: settings.AGENT_MODEL) to a configured model."""
    spec = spec or settings.AGENT_MODEL
    provider, _ = split_model_spec(spec)
    if provider not in PROVIDER_KEYS:
        raise LLMConfigError(
            f"Unknown LLM provider {provider!r} in AGENT_MODEL; known: {sorted(PROVIDER_KEYS)}. "
            "Add it to PROVIDER_KEYS in app/llm.py."
        )
    key_name = PROVIDER_KEYS[provider]
    api_key = _secret(key_name)
    if not api_key:
        raise LLMConfigError(f"AGENT_MODEL is {spec!r} but {key_name} is not set in backend/.env")
    return infer_model(
        spec, provider_factory=lambda name: infer_provider_class(name)(api_key=api_key)
    )
