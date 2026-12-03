"""Schema tests for `tiers.decision` in `context/models.yaml` (SYS1-004)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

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

    # Then kebab-case default provider, token budget, and retry budget are declared
    assert decision["default-provider"] == "openrouter"
    assert isinstance(decision["max-total-tokens"], int)
    assert not isinstance(decision["max-total-tokens"], bool)
    assert 0 < decision["max-total-tokens"] <= 1000
    assert isinstance(decision["retry-max-attempts"], int)
    assert not isinstance(decision["retry-max-attempts"], bool)
    assert decision["retry-max-attempts"] >= 1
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
                "model-slug": "typesafe/jev-router",
                "base-url": "https://openrouter.ai/api/v1",
                "preflight-endpoint": "https://openrouter.ai/api/v1/auth/key",
                "api-key-env": "OPENROUTER_API_KEY",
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
    expected_fields: dict[str, str],
) -> None:
    # Given the canonical context/models.yaml configuration
    # When tiers.decision.providers is inspected for each supported Sys1 provider
    providers = _load_decision_tier()["providers"]

    # Then the provider exists with kebab-case metadata matching architecture-harness.md
    assert provider_name in providers
    entry = providers[provider_name]
    for key, expected_value in expected_fields.items():
        assert entry[key] == expected_value
    assert isinstance(entry["resolution"], str)
    assert entry["resolution"].strip() != ""
    for forbidden_snake_key in ("runtime_alias", "model_slug", "base_url", "api_key_env", "preflight_endpoint"):
        assert forbidden_snake_key not in entry


@pytest.mark.parametrize(
    ("gate_name", "expected_threshold", "expected_allow_zero", "expected_narrow_only"),
    [
        ("tasks-review", 0.90, True, None),
        ("test-plan-review", 0.85, False, True),
        ("sprint-review", 0.85, False, True),
        ("final-holistic-review", 0.90, False, True),
    ],
)
def test_decision_gates_should_declare_calibrated_thresholds_and_narrow_policy_when_loaded(
    gate_name: str,
    expected_threshold: float,
    expected_allow_zero: bool,
    expected_narrow_only: bool | None,
) -> None:
    # Given the canonical context/models.yaml configuration
    # When tiers.decision.gates is inspected for Phase 2 build.yaml gates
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
