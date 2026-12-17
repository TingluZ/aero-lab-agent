import os

# Pydantic AI checks PyPI for updates and prints a banner on first run. A server shouldn't call
# out or print on its own, so both are off unless set explicitly.
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
