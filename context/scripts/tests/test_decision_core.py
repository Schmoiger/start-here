"""Unit tests for System-One core decision modules (SYS1-005 RED).

Covers:
- context.scripts.decisions.config (models.yaml LUT + DEFAULT_DECISION_LUT fallback)
- context.scripts.decisions.env_loader (.env loading under env -i + secret redaction)
- context.scripts.decisions.mode (4-level / 16-case decision-mode precedence)
- context.scripts.decisions.rubric_loader (kebab-case YAML rubric & output validation)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from context.scripts.decisions.config import (
    DEFAULT_DECISION_LUT,
    get_gate_config,
    get_provider_config,
    load_decision_config,
)
from context.scripts.decisions.env_loader import load_dotenv, redact_secrets
from context.scripts.decisions.mode import ResolvedMode, resolve_mode
from context.scripts.decisions.rubric_loader import (
    ProviderFaultError,
    Rubric,
    load_rubric,
    validate_rubric_output,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def _write_valid_rubric(path: Path) -> Path:
    path.write_text(
        """id: "review-gate"
version: "1.0.0"
gate: "review-gate"
max-input-tokens: 700
max-output-tokens: 256
system-prompt: |
  You are a calibrated software engineering classifier. Return JSON only matching the schema.
required-output-fields:
  verdict: ["pass", "narrow", "escalate"]
  confidence: "float(0.0..1.0)"
  recommended-agents: "list[str]"
  rationale: "str(max-chars=240)"
""",
        encoding="utf-8",
    )
    return path


# ---------------------------------------------------------------------------
# 1. config.py — models.yaml LUT and DEFAULT_DECISION_LUT fallback
# ---------------------------------------------------------------------------


def test_config_should_define_default_decision_lut_matching_contract_when_imported() -> None:
    # Given the module-top fallback LUT constant in config.py
    lut = DEFAULT_DECISION_LUT

    # When inspecting top-level settings, providers, gates, and protected paths
    # Then all contracted defaults match context/models.yaml and architecture-harness.md
    assert lut["default-provider"] == "openrouter"
    assert lut["max-total-tokens"] == 16000
    assert lut["retry-max-attempts"] == 3
    assert set(lut["providers"].keys()) == {"openrouter", "agy", "typesafe", "local", "noop"}
    assert lut["providers"]["openrouter"]["model-slug"] == "~typesafe/jev-latest"
    assert lut["providers"]["openrouter"]["base-url"] == "https://openrouter.ai/api/v1"
    assert lut["providers"]["openrouter"]["api-key-env"] == "OPENROUTER_API_KEY"
    assert lut["gates"]["tasks-review"]["threshold"] == 0.90
    assert lut["gates"]["tasks-review"]["allow-zero-reviewer"] is True
    assert lut["gates"]["test-plan-review"]["threshold"] == 0.92
    assert lut["gates"]["sprint-review"]["threshold"] == 0.92
    assert lut["gates"]["final-holistic-review"]["threshold"] == 0.90
    assert lut["gates"]["final-holistic-review"]["narrow-only"] is True
    assert "**/migrations/**" in lut["protected-paths"]
    assert "context/scripts/validators/**" in lut["protected-paths"]


def test_config_should_load_tiers_decision_from_models_yaml_when_file_exists(
    tmp_path: Path,
) -> None:
    # Given a custom models.yaml overriding threshold and retry-max-attempts
    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(
        """tiers:
  decision:
    default-provider: "local"
    max-total-tokens: 900
    retry-max-attempts: 5
    providers:
      local:
        family: "open-weights"
        runtime-alias: "local/so1"
        model-slug: "so1"
        base-url: "http://127.0.0.1:11434/v1"
        api-key-env: ""
    gates:
      tasks-review:
        threshold: 0.92
        allow-zero-reviewer: true
""",
        encoding="utf-8",
    )

    # When loading decision configuration from that YAML path
    cfg = load_decision_config(models_path=models_yaml)

    # Then YAML values take precedence over fallback constants
    assert cfg["default-provider"] == "local"
    assert cfg["max-total-tokens"] == 900
    assert cfg["retry-max-attempts"] == 5
    assert cfg["gates"]["tasks-review"]["threshold"] == 0.92


def test_config_should_fall_back_to_default_lut_when_models_yaml_is_missing(
    tmp_path: Path,
) -> None:
    # Given a models.yaml path that does not exist on disk
    missing_path = tmp_path / "missing-models.yaml"

    # When loading decision configuration
    cfg = load_decision_config(models_path=missing_path)

    # Then configuration falls back cleanly to DEFAULT_DECISION_LUT
    assert cfg["default-provider"] == "openrouter"
    assert cfg["max-total-tokens"] == 16000
    assert cfg["retry-max-attempts"] == 3
    assert cfg["providers"]["openrouter"]["model-slug"] == "~typesafe/jev-latest"
    assert cfg["gates"]["final-holistic-review"]["narrow-only"] is True
    assert len(cfg["protected-paths"]) >= 7


def test_config_should_fill_missing_subkeys_from_default_lut_when_yaml_is_partial(
    tmp_path: Path,
) -> None:
    # Given a partial models.yaml specifying only default-provider
    partial_yaml = tmp_path / "models.yaml"
    partial_yaml.write_text(
        """tiers:
  decision:
    default-provider: "typesafe"
""",
        encoding="utf-8",
    )

    # When loading decision configuration
    cfg = load_decision_config(models_path=partial_yaml)

    # Then overridden key is preserved and omitted subkeys fall back to DEFAULT_DECISION_LUT
    assert cfg["default-provider"] == "typesafe"
    assert cfg["max-total-tokens"] == 16000
    assert cfg["retry-max-attempts"] == 3
    assert "openrouter" in cfg["providers"]
    assert "tasks-review" in cfg["gates"]
    assert "**/openapi.yaml" in cfg["protected-paths"]


def test_config_should_resolve_provider_and_gate_configs_when_canonical_models_loaded() -> None:
    # Given the repository canonical context/models.yaml
    canonical_models = REPO_ROOT / "context" / "models.yaml"

    # When resolving provider and gate entries
    openrouter = get_provider_config("openrouter", models_path=canonical_models)
    local = get_provider_config("local", models_path=canonical_models)
    tasks_gate = get_gate_config("tasks-review", models_path=canonical_models)
    final_gate = get_gate_config("final-holistic-review", models_path=canonical_models)

    # Then resolved dictionaries reflect canonical LUT metadata
    assert openrouter["model-slug"] == "~typesafe/jev-latest"
    assert openrouter["preflight-endpoint"] == "https://openrouter.ai/api/v1/auth/key"
    assert local["base-url"] == "http://127.0.0.1:11434/v1"
    assert local["model-slug"] == "so1"
    assert tasks_gate["threshold"] == 0.90
    assert tasks_gate["allow-zero-reviewer"] is True
    assert final_gate["allow-zero-reviewer"] is False
    assert final_gate["narrow-only"] is True


def test_config_should_raise_error_when_unknown_provider_or_gate_requested(
    tmp_path: Path,
) -> None:
    # Given a missing models.yaml (forcing fallback LUT)
    missing_path = tmp_path / "models.yaml"

    # When requesting an unknown provider or gate
    # Then a KeyError or ValueError is raised explicitly
    with pytest.raises((KeyError, ValueError)):
        get_provider_config("nonexistent-provider", models_path=missing_path)

    with pytest.raises((KeyError, ValueError)):
        get_gate_config("nonexistent-gate", models_path=missing_path)


# ---------------------------------------------------------------------------
# 2. env_loader.py — .env fallback loading and secret redaction
# ---------------------------------------------------------------------------


def test_env_loader_should_load_api_keys_from_dotenv_when_absent_from_environ(
    tmp_path: Path,
) -> None:
    # Given a local .env file with comments, quotes, equals signs in values, and blank lines
    env_file = tmp_path / ".env"
    env_file.write_text(
        """# Local workstation secrets
OPENROUTER_API_KEY="sk-or-v1-test-key-12345"

export TYPESAFE_API_KEY='ts-key-67890'
BASE64_SECRET=YWJjZGVm==
""",
        encoding="utf-8",
    )
    environ: dict[str, str] = {}

    # When loading .env into an empty environment mapping (simulating env -i)
    loaded = load_dotenv(env_file, environ=environ)

    # Then unset keys are populated cleanly with quotes stripped and values preserved
    assert environ["OPENROUTER_API_KEY"] == "sk-or-v1-test-key-12345"
    assert environ["TYPESAFE_API_KEY"] == "ts-key-67890"
    assert environ["BASE64_SECRET"] == "YWJjZGVm=="
    assert loaded["OPENROUTER_API_KEY"] == "sk-or-v1-test-key-12345"


def test_env_loader_should_load_dotenv_under_clean_env_i_subprocess_when_direnv_absent(
    tmp_path: Path,
) -> None:
    # Given a repo-like temp directory with .env and a clean env -i subprocess without direnv
    env_file = tmp_path / ".env"
    env_file.write_text('OPENROUTER_API_KEY="sk-or-v1-subshell-secret-999"\n', encoding="utf-8")
    script = (
        "import os; "
        "from pathlib import Path; "
        "from context.scripts.decisions.env_loader import load_dotenv; "
        f"load_dotenv(Path({str(env_file)!r})); "
        "print(os.environ.get('OPENROUTER_API_KEY', ''))"
    )

    # When executing Python under env -i from repo root (without direnv)
    proc = subprocess.run(
        ["env", "-i", sys.executable, "-c", script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )

    # Then the subshell resolves OPENROUTER_API_KEY from the local .env file
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "sk-or-v1-subshell-secret-999"


def test_env_loader_should_never_overwrite_existing_environ_values_when_already_set(
    tmp_path: Path,
) -> None:
    # Given os.environ already defines OPENROUTER_API_KEY and .env defines a different value
    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENROUTER_API_KEY=sk-or-v1-dotenv-value\nTYPESAFE_API_KEY=ts-dotenv-value\n",
        encoding="utf-8",
    )
    environ: dict[str, str] = {"OPENROUTER_API_KEY": "sk-or-v1-exported-winner"}

    # When loading .env
    loaded = load_dotenv(env_file, environ=environ)

    # Then existing environ value is preserved while missing keys are loaded
    assert environ["OPENROUTER_API_KEY"] == "sk-or-v1-exported-winner"
    assert environ["TYPESAFE_API_KEY"] == "ts-dotenv-value"
    assert "OPENROUTER_API_KEY" not in loaded
    assert loaded["TYPESAFE_API_KEY"] == "ts-dotenv-value"


def test_env_loader_should_return_empty_dict_when_dotenv_file_missing(tmp_path: Path) -> None:
    # Given a missing .env path and an empty environ
    missing_env = tmp_path / ".env"
    environ: dict[str, str] = {}

    # When loading .env
    loaded = load_dotenv(missing_env, environ=environ)

    # Then no error is raised and nothing is loaded
    assert loaded == {}
    assert environ == {}


def test_env_loader_should_redact_secrets_from_error_strings_when_secrets_present() -> None:
    # Given an error message containing loaded API keys and an empty-string edge case
    raw_error = (
        "OpenRouter HTTP 401 for key sk-or-v1-secret-alpha-1111 "
        "(secondary ts-secret-beta-2222 failed)"
    )

    # When redacting secrets from the error string
    sanitised = redact_secrets(
        raw_error,
        secrets=["sk-or-v1-secret-alpha-1111", "ts-secret-beta-2222", ""],
    )

    # Then zero credential characters remain while non-secret diagnostic context survives
    assert "sk-or-v1-secret-alpha-1111" not in sanitised
    assert "alpha-1111" not in sanitised
    assert "ts-secret-beta-2222" not in sanitised
    assert "beta-2222" not in sanitised
    assert "OpenRouter HTTP 401" in sanitised


# ---------------------------------------------------------------------------
# 3. mode.py — 4-level / 16-case decision-mode precedence & .agent-targets
# ---------------------------------------------------------------------------

# 16 combinations of (L1 CLI/env, L2a tasks-{branch}.md, L2b HANDOFF.md, L3 .agent-targets)
# Values: None (absent) or "system-one" / "off" to prove higher level always wins.
PRECEDENCE_CASES: list[tuple[str | None, str | None, str | None, str | None, str, str]] = [
    # L1,         L2a(tasks),   L2b(handoff), L3(targets),  expected_mode, expected_provider
    ("system-one", "off",       "off",        "off",        "system-one",  "openrouter"),
    ("system-one", "off",       "off",        None,         "system-one",  "openrouter"),
    ("system-one", "off",       None,         "off",        "system-one",  "openrouter"),
    ("system-one", "off",       None,         None,         "system-one",  "openrouter"),
    ("system-one", None,        "off",        "off",        "system-one",  "openrouter"),
    ("system-one", None,        "off",        None,         "system-one",  "openrouter"),
    ("system-one", None,        None,         "off",        "system-one",  "openrouter"),
    ("system-one", None,        None,         None,         "system-one",  "openrouter"),
    (None,         "system-one", "off",       "off",        "system-one",  "openrouter"),
    (None,         "system-one", "off",       None,         "system-one",  "openrouter"),
    (None,         "system-one", None,        "off",        "system-one",  "openrouter"),
    (None,         "system-one", None,        None,         "system-one",  "openrouter"),
    (None,         None,        "system-one", "off",        "system-one",  "openrouter"),
    (None,         None,        "system-one", None,         "system-one",  "openrouter"),
    (None,         None,        None,         "system-one", "system-one",  "openrouter"),
    (None,         None,        None,         None,         "off",         "noop"),
]


@pytest.mark.parametrize(
    ("l1_env", "l2_tasks", "l2_handoff", "l3_targets", "expected_mode", "expected_provider"),
    PRECEDENCE_CASES,
)
def test_mode_should_resolve_four_level_precedence_when_truth_table_evaluated(
    tmp_path: Path,
    l1_env: str | None,
    l2_tasks: str | None,
    l2_handoff: str | None,
    l3_targets: str | None,
    expected_mode: str,
    expected_provider: str,
) -> None:
    # Given any of the 16 combinations across L1 (env), L2 (tasks/HANDOFF), L3 (.agent-targets)
    build_dir = tmp_path / "artefacts" / "build"
    build_dir.mkdir(parents=True)

    if l2_tasks is not None:
        (build_dir / "tasks-feat-system-one.md").write_text(
            f"# Tasks\n\nDecision-Mode: {l2_tasks}\n",
            encoding="utf-8",
        )
    if l2_handoff is not None:
        (build_dir / "HANDOFF.md").write_text(
            f"# Handoff\n\n**Decision-Mode**: {l2_handoff}\n",
            encoding="utf-8",
        )
    if l3_targets is not None:
        (tmp_path / ".agent-targets").write_text(
            f"runtimes=cline\ndecision-engine=openrouter\ndecision-mode={l3_targets}\n",
            encoding="utf-8",
        )

    environ: dict[str, str] = {}
    if l1_env is not None:
        environ["DECISION_MODE"] = l1_env

    # When resolving active decision-mode for branch feat/system-one
    resolved = resolve_mode(
        branch="feat/system-one",
        repo_root=tmp_path,
        environ=environ,
    )

    # Then ResolvedMode reflects the highest-precedence setting or safe off/noop fallback
    assert isinstance(resolved, ResolvedMode)
    assert resolved.decision_mode == expected_mode
    assert resolved.provider == expected_provider
    assert resolved.source


def test_mode_should_prefer_cli_flags_over_env_vars_when_both_provided(
    tmp_path: Path,
) -> None:
    # Given DECISION_MODE=system-one in env but CLI flags requesting off / local
    environ = {"DECISION_MODE": "system-one", "DECISION_ENGINE": "openrouter"}

    # When resolving mode with explicit CLI decision_mode="off"
    resolved_off = resolve_mode(
        decision_mode="off",
        branch="main",
        repo_root=tmp_path,
        environ=environ,
    )
    # And when resolving mode with CLI decision_mode="system-one" and provider="local"
    resolved_local = resolve_mode(
        decision_mode="system-one",
        provider="local",
        branch="main",
        repo_root=tmp_path,
        environ={"DECISION_MODE": "off", "DECISION_ENGINE": "typesafe"},
    )

    # Then CLI arguments override environment variables
    assert resolved_off.decision_mode == "off"
    assert resolved_off.provider == "noop"
    assert resolved_local.decision_mode == "system-one"
    assert resolved_local.provider == "local"


def test_mode_should_fallback_to_off_noop_when_agent_targets_uses_legacy_bare_lines(
    tmp_path: Path,
) -> None:
    # Given a legacy .agent-targets file with bare runtime lines and no L1/L2 overrides
    (tmp_path / ".agent-targets").write_text("cline\nclaude\n", encoding="utf-8")

    # When resolving decision-mode
    resolved = resolve_mode(branch="main", repo_root=tmp_path, environ={})

    # Then legacy bare lines are treated as unset and fall back safely to off / noop
    assert resolved.decision_mode == "off"
    assert resolved.provider == "noop"


def test_mode_should_use_agent_targets_engine_when_decision_mode_system_one_active(
    tmp_path: Path,
) -> None:
    # Given .agent-targets configuring decision-engine=typesafe and decision-mode=system-one
    (tmp_path / ".agent-targets").write_text(
        "runtimes=cline,gemini\ndecision-engine=typesafe\ndecision-mode=system-one\n",
        encoding="utf-8",
    )

    # When resolving decision-mode without L1/L2 overrides
    resolved = resolve_mode(branch="main", repo_root=tmp_path, environ={})

    # Then both mode and configured decision-engine are resolved from .agent-targets
    assert resolved.decision_mode == "system-one"
    assert resolved.provider == "typesafe"


# ---------------------------------------------------------------------------
# 4. rubric_loader.py — kebab-case YAML rubric & output schema validation
# ---------------------------------------------------------------------------


def test_rubric_loader_should_load_valid_kebab_case_rubric_when_schema_matches(
    tmp_path: Path,
) -> None:
    # Given a well-formed kebab-case *-rubric.yaml matching architecture-harness.md §4.4
    rubric_path = _write_valid_rubric(tmp_path / "review-gate-rubric.yaml")

    # When loading the rubric
    rubric = load_rubric(rubric_path)

    # Then all rubric fields are populated accurately
    assert isinstance(rubric, Rubric)
    assert rubric.id == "review-gate"
    assert rubric.version == "1.0.0"
    assert rubric.gate == "review-gate"
    assert rubric.max_input_tokens == 700
    assert rubric.max_output_tokens == 256
    assert "calibrated software engineering classifier" in rubric.system_prompt
    assert rubric.required_output_fields["verdict"] == ["pass", "narrow", "escalate"]
    assert rubric.required_output_fields["confidence"] == "float(0.0..1.0)"


@pytest.mark.parametrize(
    "bad_yaml",
    [
        # Missing required-output-fields
        'id: "x"\nversion: "1.0.0"\ngate: "x"\nmax-input-tokens: 500\nmax-output-tokens: 128\nsystem-prompt: "hi"\n',
        # snake_case key instead of kebab-case
        'id: "x"\nversion: "1.0.0"\ngate: "x"\nmax_input_tokens: 500\nmax-output-tokens: 128\nsystem-prompt: "hi"\nrequired-output-fields:\n  confidence: "float(0.0..1.0)"\n',
        # Non-positive token ceiling
        'id: "x"\nversion: "1.0.0"\ngate: "x"\nmax-input-tokens: 500\nmax-output-tokens: 0\nsystem-prompt: "hi"\nrequired-output-fields:\n  confidence: "float(0.0..1.0)"\n',
        # Invalid YAML syntax
        "id: [unterminated\n",
        # Empty file
        "",
    ],
)
def test_rubric_loader_should_reject_rubric_when_malformed_or_non_kebab(
    tmp_path: Path,
    bad_yaml: str,
) -> None:
    # Given a malformed, non-kebab-case, or syntactically invalid rubric YAML file
    rubric_path = tmp_path / "bad-rubric.yaml"
    rubric_path.write_text(bad_yaml, encoding="utf-8")

    # When loading the rubric
    # Then ProviderFaultError(fault_code="invalid-schema", transient=False) is raised
    with pytest.raises(ProviderFaultError) as exc_info:
        load_rubric(rubric_path)

    assert exc_info.value.fault_code == "invalid-schema"
    assert exc_info.value.transient is False


@pytest.mark.parametrize("confidence", [0.0, 0.94, 1.0])
def test_rubric_loader_should_accept_valid_output_when_confidence_at_bounds(
    tmp_path: Path,
    confidence: float,
) -> None:
    # Given a valid review-gate rubric and compliant model JSON output
    rubric = load_rubric(_write_valid_rubric(tmp_path / "review-gate-rubric.yaml"))
    payload: dict[str, Any] = {
        "verdict": "pass",
        "confidence": confidence,
        "recommended-agents": ["@python-coder"],
        "rationale": "Low-risk documentation-only delta.",
    }

    # When validating the output against the rubric
    validated = validate_rubric_output(rubric, payload)

    # Then the validated payload is returned unchanged
    assert validated["verdict"] == "pass"
    assert validated["confidence"] == confidence
    assert validated["recommended-agents"] == ["@python-coder"]


@pytest.mark.parametrize("bad_confidence", [-0.01, 1.01, "0.94", True, None])
def test_rubric_loader_should_reject_payload_when_confidence_invalid(
    tmp_path: Path,
    bad_confidence: Any,
) -> None:
    # Given a valid rubric and an output payload with invalid confidence
    rubric = load_rubric(_write_valid_rubric(tmp_path / "review-gate-rubric.yaml"))
    payload: dict[str, Any] = {
        "verdict": "pass",
        "confidence": bad_confidence,
        "recommended-agents": [],
        "rationale": "Reasonable.",
    }

    # When validating the output
    # Then ProviderFaultError(fault_code="invalid-schema", transient=False) is raised
    with pytest.raises(ProviderFaultError) as exc_info:
        validate_rubric_output(rubric, payload)

    assert exc_info.value.fault_code == "invalid-schema"
    assert exc_info.value.transient is False


@pytest.mark.parametrize(
    "mutated_fields",
    [
        {"verdict": "auto-approve"},  # invalid enum option
        {"recommended-agents": [123]},  # non-str element in list[str]
        {"verdict": None},  # null required field
    ],
)
def test_rubric_loader_should_reject_payload_when_field_constraints_violated(
    tmp_path: Path,
    mutated_fields: dict[str, Any],
) -> None:
    # Given a valid rubric and a payload violating enum, list[str], or null constraints
    rubric = load_rubric(_write_valid_rubric(tmp_path / "review-gate-rubric.yaml"))
    payload: dict[str, Any] = {
        "verdict": "narrow",
        "confidence": 0.90,
        "recommended-agents": ["@security-tester"],
        "rationale": "Valid rationale.",
    }
    payload.update(mutated_fields)

    # When validating the output
    # Then ProviderFaultError(fault_code="invalid-schema", transient=False) is raised
    with pytest.raises(ProviderFaultError) as exc_info:
        validate_rubric_output(rubric, payload)

    assert exc_info.value.fault_code == "invalid-schema"
    assert exc_info.value.transient is False


def test_rubric_loader_should_clamp_rationale_when_exceeding_max_chars(
    tmp_path: Path,
) -> None:
    # Given a valid rubric and a rationale exceeding str(max-chars=240) (D4 clamps instead of raising)
    rubric = load_rubric(_write_valid_rubric(tmp_path / "review-gate-rubric.yaml"))
    payload: dict[str, Any] = {
        "verdict": "narrow",
        "confidence": 0.90,
        "recommended-agents": ["@security-tester"],
        "rationale": "x" * 241,
    }

    # When validating the output
    validated = validate_rubric_output(rubric, payload)

    # Then rationale is clamped to 240 characters ending with ellipsis
    assert len(validated["rationale"]) == 240
    assert validated["rationale"].endswith("...")


def test_rubric_loader_should_reject_output_when_required_field_missing(
    tmp_path: Path,
) -> None:
    # Given a valid rubric and an output missing required 'rationale'
    rubric = load_rubric(_write_valid_rubric(tmp_path / "review-gate-rubric.yaml"))
    payload: dict[str, Any] = {
        "verdict": "pass",
        "confidence": 0.95,
        "recommended-agents": [],
    }

    # When validating the output
    # Then ProviderFaultError(fault_code="invalid-schema", transient=False) is raised
    with pytest.raises(ProviderFaultError) as exc_info:
        validate_rubric_output(rubric, payload)

    assert exc_info.value.fault_code == "invalid-schema"
    assert exc_info.value.transient is False
