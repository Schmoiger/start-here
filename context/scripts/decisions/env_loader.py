"""Local `.env` fallback loader and secret redaction utilities."""

from __future__ import annotations

import os
from collections.abc import Iterable, MutableMapping
from pathlib import Path

_DEFAULT_ENV_PATH = Path(__file__).resolve().parents[3] / ".env"


def _strip_outer_quotes(value: str) -> str:
    """Remove a matching pair of surrounding single or double quotes."""
    if len(value) >= 2 and (
        (value[0] == '"' and value[-1] == '"')
        or (value[0] == "'" and value[-1] == "'")
    ):
        return value[1:-1]
    return value


def load_dotenv(
    env_path: Path | str | None = None,
    environ: MutableMapping[str, str] | None = None,
) -> dict[str, str]:
    """Populate unset environment variables from a `.env` file.

    Existing keys in `environ` are never overwritten. Returns a dictionary
    containing only the keys newly loaded into `environ`.
    """
    target_path = Path(env_path) if env_path is not None else _DEFAULT_ENV_PATH
    target_env = os.environ if environ is None else environ
    if not target_path.is_file():
        return {}

    loaded: dict[str, str] = {}
    for raw_line in target_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()

        key, _, raw_val = line.partition("=")
        key = key.strip()
        if key and key not in target_env:
            value = _strip_outer_quotes(raw_val.strip())
            target_env[key] = value
            loaded[key] = value

    return loaded


def redact_secrets(text: str, secrets: Iterable[str] | None = None) -> str:
    """Replace all non-empty secret strings in `text` with `[REDACTED]`."""
    sanitized = text
    for secret in sorted({s for s in (secrets or ()) if s}, key=len, reverse=True):
        sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized
