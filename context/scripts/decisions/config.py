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
    "default-model": "~typesafe/jev-latest",
    "max-total-tokens": 16000,
    "max-output-tokens": 250,
    "retry-max-attempts": 3,
    "shadow-short-circuit": True,
    "providers": {
        "openrouter": {
            "family": "jev",
            "runtime-alias": "~typesafe/jev-latest",
            "model-slug": "~typesafe/jev-latest",
            "default-model": "~typesafe/jev-latest",
            "models": {
                "jev": "~typesafe/jev-latest",
                "gemini": "~google/gemini-decision-latest",
                "haiku": "anthropic/claude-haiku-5.5",
            },
            "base-url": "https://openrouter.ai/api/v1",
            "decisions-endpoint": "https://openrouter.ai/api/alpha/decisions",
            "preflight-endpoint": "https://openrouter.ai/api/v1/auth/key",
            "api-key-env": "OPENROUTER_API_KEY",
            "resolution": (
                "OpenRouter native Decisions API (POST /api/alpha/decisions) for "
                "jev/gemini; explicit openrouter:haiku only for chat completions"
            ),
        },
        "agy": {
            "family": "gemini",
            "runtime-alias": "gemini-4-hydrogen-low",
            "model-slug": "gemini-4-hydrogen-low",
            "default-model": "gemini-4-hydrogen-low",
            "models": {
                "gemini": "gemini-4-hydrogen-low",
            },
            "base-url": "",
            "api-key-env": "GEMINI_API_KEY",
            "resolution": (
                "Local Antigravity CLI (agy --print) or in-session flash_lite "
                "delegate; graceful non-blocking advisory-warn skip in headless CI "
                "without agy (no bespoke GEMINI_API_KEY REST client in lean Step 3)"
            ),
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
            "max-input-tokens": 16000,
            "max-output-tokens": 250,
        },
        "test-plan-review": {
            "threshold": 0.92,
            "allow-zero-reviewer": False,
            "narrow-only": False,
            "shadow-short-circuit": True,
            "max-input-tokens": 16000,
            "max-output-tokens": 250,
        },
        "sprint-review": {
            "threshold": 0.92,
            "allow-zero-reviewer": False,
            "narrow-only": False,
            "shadow-short-circuit": True,
            "max-input-tokens": 16000,
            "max-output-tokens": 250,
        },
        "final-holistic-review": {
            "threshold": 0.90,
            "allow-zero-reviewer": False,
            "narrow-only": True,
            "max-input-tokens": 16000,
            "max-output-tokens": 250,
        },
        "compliance": {
            "threshold": 0.90,
            "allow-zero-reviewer": False,
            "max-input-tokens": 12000,
            "max-output-tokens": 250,
        },
        "safety": {
            "threshold": 0.90,
            "allow-zero-reviewer": False,
            "max-input-tokens": 12000,
            "max-output-tokens": 250,
        },
        "fitness": {
            "threshold": 0.85,
            "allow-zero-reviewer": True,
            "max-input-tokens": 2000,
            "max-output-tokens": 250,
        },
        "prune": {
            "threshold": 0.90,
            "allow-zero-reviewer": True,
            "max-input-tokens": 8000,
            "max-output-tokens": 250,
        },
        "derive-drift": {
            "threshold": 0.85,
            "allow-zero-reviewer": True,
            "max-input-tokens": 16000,
            "max-output-tokens": 250,
        },
        "triage": {
            "threshold": 0.85,
            "allow-zero-reviewer": True,
            "max-input-tokens": 8000,
            "max-output-tokens": 250,
        },
        "intent-check": {
            "threshold": 0.85,
            "allow-zero-reviewer": False,
            "max-input-tokens": 16000,
            "max-output-tokens": 250,
        },
        "test-intent": {
            "threshold": 0.85,
            "allow-zero-reviewer": False,
            "max-input-tokens": 12000,
            "max-output-tokens": 250,
        },
        "route-tier": {
            "threshold": 0.85,
            "allow-zero-reviewer": True,
            "max-input-tokens": 2000,
            "max-output-tokens": 250,
        },
        "surface-classify": {
            "threshold": 0.85,
            "allow-zero-reviewer": True,
            "max-input-tokens": 2000,
            "max-output-tokens": 250,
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

_DEFAULT_MODEL_ALIASES: dict[str, str] = {
    "openrouter": "jev",
    "agy": "gemini",
}

_DEFAULT_MODELS_PATH = Path(__file__).resolve().parents[2] / "models.yaml"


def split_engine_spec(engine: str) -> tuple[str, str | None]:
    """Split a decision engine spec (`<runtime>` or `<runtime>:<model>`) into components.

    Examples:
        - `"openrouter:jev"` -> `("openrouter", "jev")`
        - `"openrouter"` -> `("openrouter", "jev")`
        - `"openrouter:gemini"` -> `("openrouter", "gemini")`
        - `"openrouter:haiku"` -> `("openrouter", "haiku")`
        - `"agy"` / `"agy:gemini"` -> `("agy", "gemini")`
        - `"typesafe"` -> `("typesafe", None)`
        - `"local"` -> `("local", None)`
        - `"off"` / `"noop"` -> `("off", None)`
    """
    cleaned = engine.strip().strip('"').strip("'").strip().lower()
    if not cleaned or cleaned in {"off", "noop"}:
        return ("off", None)

    if ":" in cleaned:
        runtime, _, raw_alias = cleaned.partition(":")
        runtime = runtime.strip()
        if not runtime or runtime in {"off", "noop"}:
            return ("off", None)
        model_alias = raw_alias.strip() or _DEFAULT_MODEL_ALIASES.get(runtime)
        return (runtime, model_alias)

    return (cleaned, _DEFAULT_MODEL_ALIASES.get(cleaned))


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
    """Return configuration metadata for `provider`, raising KeyError if unknown.

    Accepts bare runtime names (e.g. `"openrouter"`, `"agy"`, `"typesafe"`) as
    well as qualified `<runtime>:<model>` specs (e.g. `"openrouter:gemini"`,
    `"openrouter:haiku"`). When a model alias is resolved, `model-slug` is
    overridden from `providers.<runtime>.models.<alias>` with fallback to
    `default-model` / `model-slug`.
    """
    runtime, model_alias = split_engine_spec(provider)
    cfg = load_decision_config(models_path=models_path)
    providers = cfg.get("providers", {})
    if not isinstance(providers, dict):
        raise KeyError(f"Unknown decision provider: {provider!r}")

    lookup_key = runtime
    if lookup_key == "off" and "off" not in providers and "noop" in providers:
        lookup_key = "noop"

    entry = providers.get(lookup_key)
    if not isinstance(entry, dict):
        raise KeyError(f"Unknown decision provider: {provider!r}")

    resolved = copy.deepcopy(entry)
    if model_alias is not None:
        models = resolved.get("models")
        if isinstance(models, dict) and model_alias in models:
            resolved["model-slug"] = models[model_alias]
            resolved["selected-model-alias"] = model_alias
        else:
            fallback_slug = resolved.get("default-model") or resolved.get("model-slug")
            if fallback_slug is not None:
                resolved["model-slug"] = fallback_slug
    return resolved


def get_gate_config(gate: str, models_path: Path | None = None) -> dict[str, Any]:
    """Return threshold and policy metadata for `gate`, raising KeyError if unknown."""
    cfg = load_decision_config(models_path=models_path)
    gates = cfg.get("gates", {})
    entry = gates.get(gate) if isinstance(gates, dict) else None
    if not isinstance(entry, dict):
        raise KeyError(f"Unknown decision gate: {gate!r}")
    return copy.deepcopy(entry)
