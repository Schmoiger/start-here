"""Decision configuration loader with deterministic fallback LUT.

Loads `tiers.decision` from `context/models.yaml` and falls back to the
module-top `DEFAULT_DECISION_LUT` constant if the YAML file is missing or
omits optional subkeys.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

DEFAULT_DECISION_LUT: dict[str, Any] = {
    "default-provider": "openrouter",
    "max-total-tokens": 1000,
    "retry-max-attempts": 3,
    "providers": {
        "openrouter": {
            "family": "jev",
            "runtime-alias": "~typesafe/jev-latest",
            "model-slug": "typesafe/jev-router",
            "base-url": "https://openrouter.ai/api/v1",
            "preflight-endpoint": "https://openrouter.ai/api/v1/auth/key",
            "api-key-env": "OPENROUTER_API_KEY",
            "resolution": "OpenRouter-hosted TypeSafe Jev structured decision model",
        },
        "typesafe": {
            "family": "jev",
            "runtime-alias": "~typesafe/jev-latest",
            "model-slug": "jev-latest",
            "base-url": "https://api.typesafe.ai/v1",
            "api-key-env": "TYPESAFE_API_KEY",
            "resolution": "Direct TypeSafe System-One API",
        },
        "local": {
            "family": "open-weights",
            "runtime-alias": "local/so1",
            "model-slug": "so1",
            "base-url": "http://127.0.0.1:11434/v1",
            "api-key-env": "",
            "resolution": "Local OpenAI-compatible decision endpoint (e.g. Laya / so1)",
        },
        "noop": {
            "family": "none",
            "runtime-alias": "noop",
            "model-slug": "noop",
            "base-url": "",
            "api-key-env": "",
            "resolution": "Zero-cost passthrough to Sys2 IDE agent",
        },
    },
    "gates": {
        "tasks-review": {
            "threshold": 0.90,
            "allow-zero-reviewer": True,
        },
        "test-plan-review": {
            "threshold": 0.85,
            "allow-zero-reviewer": False,
            "narrow-only": True,
        },
        "sprint-review": {
            "threshold": 0.85,
            "allow-zero-reviewer": False,
            "narrow-only": True,
        },
        "final-holistic-review": {
            "threshold": 0.90,
            "allow-zero-reviewer": False,
            "narrow-only": True,
        },
    },
    "protected-paths": [
        "**/migrations/**",
        "**/*schema*.sql",
        "**/auth/**",
        "**/security/**",
        "**/openapi.yaml",
        "context/rules/secrets.md",
        "context/scripts/validators/**",
    ],
}

_DEFAULT_MODELS_PATH = Path(__file__).resolve().parents[2] / "models.yaml"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge `override` onto a copy of `base`."""
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def load_decision_config(models_path: Path | None = None) -> dict[str, Any]:
    """Load `tiers.decision` from `models_path`, merging onto `DEFAULT_DECISION_LUT`.

    Falls back to a copy of `DEFAULT_DECISION_LUT` when `models_path` is absent
    or omits `tiers.decision`.
    """
    base = copy.deepcopy(DEFAULT_DECISION_LUT)
    target_path = models_path if models_path is not None else _DEFAULT_MODELS_PATH
    if not target_path.is_file():
        return base

    loaded = yaml.safe_load(target_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return base

    tiers = loaded.get("tiers")
    decision = tiers.get("decision") if isinstance(tiers, dict) else None
    if not isinstance(decision, dict):
        return base

    return _deep_merge(base, decision)


def get_provider_config(provider: str, models_path: Path | None = None) -> dict[str, Any]:
    """Return configuration metadata for `provider`, raising KeyError if unknown."""
    cfg = load_decision_config(models_path=models_path)
    providers = cfg.get("providers", {})
    entry = providers.get(provider) if isinstance(providers, dict) else None
    if not isinstance(entry, dict):
        raise KeyError(f"Unknown decision provider: {provider!r}")
    return copy.deepcopy(entry)


def get_gate_config(gate: str, models_path: Path | None = None) -> dict[str, Any]:
    """Return threshold and policy metadata for `gate`, raising KeyError if unknown."""
    cfg = load_decision_config(models_path=models_path)
    gates = cfg.get("gates", {})
    entry = gates.get(gate) if isinstance(gates, dict) else None
    if not isinstance(entry, dict):
        raise KeyError(f"Unknown decision gate: {gate!r}")
    return copy.deepcopy(entry)
