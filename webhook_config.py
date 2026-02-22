"""Configuration for the webhook auto-review server."""

import os


def get_required_env(key: str) -> str:
    """Get a required environment variable or raise with a clear message."""
    value = os.environ.get(key)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {key}")
    return value.strip()


ANTHROPIC_API_KEY = get_required_env("ANTHROPIC_API_KEY")
GITHUB_WEBHOOK_SECRET = get_required_env("GITHUB_WEBHOOK_SECRET")

# Optional overrides
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-20250514").strip()
CLAUDE_MAX_TOKENS = int(os.environ.get("CLAUDE_MAX_TOKENS", "4096"))
