"""Schema and config-loader tests for `tiers.decision` in `context/models.yaml` (SYS1-001)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from context.scripts.decisions.config import (
    DEFAULT_DECISION_LUT,
    get_provider_config,
    split_engine_spec,
)
from context.scripts.decisions.mode import resolve_mode

REPO_ROOT = Path(__file__).resolve().parents[3]
MODELS_YAML_PATH = REPO_ROOT / "context" / "models.yaml"


def _load_decision_tier() -> dict[str, Any]:
    """Load `tiers.decision` from canonical `context/models.yaml`."""
    data = yaml.safe_load(MODELS_YAML_PATH.read_text(encoding="utf-8"))
    return data["tiers"]["decision"]


def test_decision_tier_should_declare_defaults_and_retry_budget_when_loaded() -> None:
    # Given the canonical context/models.yaml configuration
    # When tiers.decision is loaded
    decision = _load_decision_tier()

    # Then kebab-case default provider, model, token budgets, retry budget, and shadow flag match
    assert decision["default-provider"] == "openrouter"
    assert decision["default-model"] == "~typesafe/jev-latest"
    assert isinstance(decision["max-total-tokens"], int)
    assert not isinstance(decision["max-total-tokens"], bool)
    assert decision["max-total-tokens"] == 16000
    assert isinstance(decision["max-output-tokens"], int)
    assert not isinstance(decision["max-output-tokens"], bool)
    assert decision["max-output-tokens"] == 250
    assert isinstance(decision["retry-max-attempts"], int)
    assert not isinstance(decision["retry-max-attempts"], bool)
    assert decision["retry-max-attempts"] >= 1
    assert decision["shadow-short-circuit"] is True
    assert "default_provider" not in decision
    assert "max_total_tokens" not in decision
    assert "retry_max_attempts" not in decision


@pytest.mark.parametrize(
    ("provider_name", "expected_fields"),
    [
        (
            "openrouter",
            {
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
            },
        ),
        (
            "agy",
            {
                "family": "gemini",
                "runtime-alias": "gemini-4-hydrogen-low",
                "model-slug": "gemini-4-hydrogen-low",
                "default-model": "gemini-4-hydrogen-low",
                "models": {
                    "gemini": "gemini-4-hydrogen-low",
                },
                "base-url": "",
                "api-key-env": "GEMINI_API_KEY",
            },
        ),
        (
            "typesafe",
            {
                "family": "jev",
                "runtime-alias": "~typesafe/jev-latest",
                "model-slug": "jev-latest",
                "base-url": "https://api.typesafe.ai/v1",
                "api-key-env": "TYPESAFE_API_KEY",
            },
        ),
        (
            "local",
            {
                "family": "open-weights",
                "runtime-alias": "local/so1",
                "model-slug": "so1",
                "base-url": "http://127.0.0.1:11434/v1",
                "api-key-env": "",
            },
        ),
        (
            "noop",
            {
                "family": "none",
                "runtime-alias": "noop",
                "model-slug": "noop",
                "base-url": "",
                "api-key-env": "",
            },
        ),
    ],
)
def test_decision_providers_should_declare_kebab_case_entries_when_loaded(
    provider_name: str,
    expected_fields: dict[str, Any],
) -> None:
    # Given the canonical context/models.yaml configuration
    # When tiers.decision.providers is inspected for each supported Sys1 provider
    providers = _load_decision_tier()["providers"]

    # Then the provider exists with kebab-case metadata matching the canonical LUT
    assert provider_name in providers
    entry = providers[provider_name]
    for key, expected_value in expected_fields.items():
        assert entry[key] == expected_value
    assert isinstance(entry["resolution"], str)
    assert entry["resolution"].strip() != ""
    for forbidden_snake_key in (
        "runtime_alias",
        "model_slug",
        "base_url",
        "api_key_env",
        "preflight_endpoint",
        "decisions_endpoint",
    ):
        assert forbidden_snake_key not in entry


@pytest.mark.parametrize(
    ("gate_name", "expected_threshold", "expected_allow_zero", "expected_narrow_only"),
    [
        ("tasks-review", 0.90, True, None),
        ("test-plan-review", 0.92, False, False),
        ("sprint-review", 0.92, False, False),
        ("final-holistic-review", 0.90, False, True),
        ("compliance", 0.90, False, None),
        ("safety", 0.90, False, None),
        ("fitness", 0.85, True, None),
        ("prune", 0.90, True, None),
        ("derive-drift", 0.85, True, None),
        ("triage", 0.85, True, None),
        ("intent-check", 0.85, False, None),
        ("test-intent", 0.85, False, None),
        ("route-tier", 0.85, True, None),
        ("surface-classify", 0.85, True, None),
    ],
)
def test_decision_gates_should_declare_calibrated_thresholds_and_narrow_policy_when_loaded(
    gate_name: str,
    expected_threshold: float,
    expected_allow_zero: bool,
    expected_narrow_only: bool | None,
) -> None:
    # Given the canonical context/models.yaml configuration
    # When tiers.decision.gates is inspected for all configured gates
    gates = _load_decision_tier()["gates"]

    # Then each gate declares calibrated threshold and zero-reviewer / narrow-only policy
    assert gate_name in gates
    gate = gates[gate_name]
    assert gate["threshold"] == pytest.approx(expected_threshold)
    assert 0.0 < gate["threshold"] <= 1.0
    assert gate["allow-zero-reviewer"] is expected_allow_zero
    assert "allow_zero_reviewer" not in gate
    assert "narrow_only" not in gate
    if expected_narrow_only is not None:
        assert gate["narrow-only"] is expected_narrow_only


def test_default_decision_lut_should_match_canonical_models_yaml_when_compared() -> None:
    # Given the canonical tiers.decision block and DEFAULT_DECISION_LUT
    decision = _load_decision_tier()

    # Then top-level settings, providers, gates, and protected-paths stay in lockstep
    assert DEFAULT_DECISION_LUT["default-provider"] == decision["default-provider"]
    assert DEFAULT_DECISION_LUT["default-model"] == decision["default-model"]
    assert DEFAULT_DECISION_LUT["max-total-tokens"] == decision["max-total-tokens"]
    assert DEFAULT_DECISION_LUT["max-output-tokens"] == decision["max-output-tokens"]
    assert DEFAULT_DECISION_LUT["retry-max-attempts"] == decision["retry-max-attempts"]
    assert DEFAULT_DECISION_LUT["shadow-short-circuit"] == decision["shadow-short-circuit"]
    assert DEFAULT_DECISION_LUT["providers"] == decision["providers"]
    assert DEFAULT_DECISION_LUT["gates"] == decision["gates"]
    assert DEFAULT_DECISION_LUT["protected-paths"] == decision["protected-paths"]


def test_decision_protected_paths_should_cover_critical_risk_surfaces_when_loaded() -> None:
    # Given the canonical context/models.yaml configuration
    # When tiers.decision.protected-paths is inspected
    decision = _load_decision_tier()
    protected_paths = decision["protected-paths"]

    # Then deterministic Sys0 protected-path globs cover migrations, auth, security, contracts, and validators
    assert isinstance(protected_paths, list)
    assert "protected_paths" not in decision
    expected_globs = {
        "**/migrations/**",
        "**/*schema*.sql",
        "**/auth/**",
        "**/security/**",
        "**/openapi.yaml",
        "context/rules/secrets.md",
        "context/scripts/validators/**",
    }
    assert expected_globs.issubset(set(protected_paths))
    assert all(isinstance(glob, str) and glob.strip() != "" for glob in protected_paths)


@pytest.mark.parametrize(
    ("raw_engine", "expected"),
    [
        ("openrouter:jev", ("openrouter", "jev")),
        ("openrouter", ("openrouter", "jev")),
        ("openrouter:gemini", ("openrouter", "gemini")),
        ("openrouter:haiku", ("openrouter", "haiku")),
        ("agy", ("agy", "gemini")),
        ("agy:gemini", ("agy", "gemini")),
        ("typesafe", ("typesafe", None)),
        ("local", ("local", None)),
        ("off", ("off", None)),
        ("noop", ("off", None)),
        (' "OPENROUTER:Gemini" ', ("openrouter", "gemini")),
        ("openrouter:", ("openrouter", "jev")),
        ("", ("off", None)),
    ],
)
def test_split_engine_spec_should_parse_runtime_and_model_alias_when_given_bare_or_qualified_spec(
    raw_engine: str,
    expected: tuple[str, str | None],
) -> None:
    # Given a bare or `<runtime>:<model>` engine specifier
    # When split_engine_spec parses it
    # Then it returns the normalized (runtime, model_alias) pair
    assert split_engine_spec(raw_engine) == expected


@pytest.mark.parametrize(
    ("engine_spec", "expected_slug"),
    [
        ("openrouter", "~typesafe/jev-latest"),
        ("openrouter:jev", "~typesafe/jev-latest"),
        ("openrouter:gemini", "~google/gemini-decision-latest"),
        ("openrouter:haiku", "anthropic/claude-haiku-5.5"),
        ("openrouter:unknown-alias", "~typesafe/jev-latest"),
        ("agy", "gemini-4-hydrogen-low"),
        ("agy:gemini", "gemini-4-hydrogen-low"),
        ("typesafe", "jev-latest"),
        ("local", "so1"),
        ("noop", "noop"),
        ("off", "noop"),
    ],
)
def test_get_provider_config_should_resolve_runtime_and_model_alias_when_requested(
    engine_spec: str,
    expected_slug: str,
) -> None:
    # Given canonical context/models.yaml
    # When get_provider_config is called with bare or `<runtime>:<model>` specs
    cfg = get_provider_config(engine_spec, models_path=MODELS_YAML_PATH)

    # Then runtime config is returned with model-slug resolved from models.<alias> or fallback
    assert cfg["model-slug"] == expected_slug


def test_get_provider_config_should_raise_key_error_when_runtime_unknown() -> None:
    # Given canonical context/models.yaml
    # When requesting an unknown runtime
    # Then KeyError is raised
    with pytest.raises(KeyError):
        get_provider_config("unknown-runtime:model", models_path=MODELS_YAML_PATH)


@pytest.mark.parametrize(
    ("engine_value", "expected_provider"),
    [
        ("openrouter", "openrouter"),
        ("openrouter:jev", "openrouter:jev"),
        ("openrouter:gemini", "openrouter:gemini"),
        ("openrouter:haiku", "openrouter:haiku"),
        ("agy", "agy"),
        ("agy:gemini", "agy:gemini"),
        ("typesafe", "typesafe"),
        ("openrouter:", "openrouter"),
    ],
)
def test_mode_should_preserve_bare_and_qualified_engine_specs_from_agent_targets(
    tmp_path: Path,
    engine_value: str,
    expected_provider: str,
) -> None:
    # Given .agent-targets configuring decision-engine with bare or `<runtime>:<model>` syntax
    (tmp_path / ".agent-targets").write_text(
        f"runtimes=cline\ndecision-mode=system-one\ndecision-engine={engine_value}\n",
        encoding="utf-8",
    )

    # When resolving decision-mode
    resolved = resolve_mode(branch="main", repo_root=tmp_path, environ={})

    # Then mode is system-one and provider matches the normalized engine spec
    assert resolved.decision_mode == "system-one"
    assert resolved.provider == expected_provider


def test_mode_should_prefer_cli_and_env_qualified_engine_specs_over_agent_targets(
    tmp_path: Path,
) -> None:
    # Given .agent-targets with openrouter:jev
    (tmp_path / ".agent-targets").write_text(
        "decision-mode=system-one\ndecision-engine=openrouter:jev\n",
        encoding="utf-8",
    )

    # When DECISION_ENGINE overrides .agent-targets
    env_resolved = resolve_mode(
        branch="main",
        repo_root=tmp_path,
        environ={"DECISION_ENGINE": "openrouter:gemini"},
    )
    # And when CLI overrides DECISION_ENGINE
    cli_resolved = resolve_mode(
        provider="openrouter:haiku",
        branch="main",
        repo_root=tmp_path,
        environ={"DECISION_ENGINE": "openrouter:gemini"},
    )

    # Then precedence is preserved cleanly
    assert env_resolved.provider == "openrouter:gemini"
    assert cli_resolved.provider == "openrouter:haiku"
