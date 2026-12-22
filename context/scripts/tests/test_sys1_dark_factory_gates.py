"""Unit tests for System-One dark-factory gates (SYS1-005 RED).

Covers all four new gates specified in D6 / SYS1-005:
1. `intent-check`: compares task acceptance criteria / EARS requirements against
   `git diff` + test names; returns per-criterion `noul` scores
   (`satisfied` / `partial` / `missing`) and flags `scope-creep`.
2. `test-intent`: inspects `**/tests/**` diffs; flags mock-tautologies,
   assertion-free coverage padding, duplicate tests, and slow patterns
   (`time.sleep`, real network/I/O).
3. `route-tier`: classifies diff scope, file count, ambiguity, and
   `protected-paths` into `small` | `medium` | `large` | `max`
   (`protected-paths` never downgrade to `small`).
4. `surface-classify`: runs a 7-`noul` batch (`touches_ui`, `touches_schema`,
   `touches_security`, `touches_python`, `touches_typescript`, `touches_infra`,
   `has_technical_claims`) to skip inapplicable phases/agents across `build`,
   `design`, `bugfix`, `deploy`, and `content` (`protected-paths` always forces
   inclusion).

Also verifies compact rubric input token ceilings (`fitness`, `route-tier`,
`surface-classify` all `max-input-tokens <= 2000`), degraded fallback
(`escalate-ide` / `advisory-warn`), and CLI dispatch via
`decide.py evaluate --gate <name>`.
"""

from __future__ import annotations

import importlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from context.scripts.decisions import decide
from context.scripts.decisions.providers.base import (
    DecisionResponse,
    PreflightResult,
    ProviderFaultError,
)
from context.scripts.decisions.rubric_loader import load_rubric

REPO_ROOT = Path(__file__).resolve().parents[3]
GATES_DIR = REPO_ROOT / "context" / "scripts" / "decisions" / "gates"
MODELS_YAML = REPO_ROOT / "context" / "models.yaml"
KEBAB_CASE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

DARK_FACTORY_GATES = (
    "intent-check",
    "test-intent",
    "route-tier",
    "surface-classify",
)
COMPACT_GATES = ("fitness", "route-tier", "surface-classify")
SURFACE_NOUL_KEYS = (
    "touches_ui",
    "touches_schema",
    "touches_security",
    "touches_python",
    "touches_typescript",
    "touches_infra",
    "has_technical_claims",
)
SUPPORTED_WORKFLOWS = ("build", "design", "bugfix", "deploy", "content")


@pytest.fixture(autouse=True)
def isolated_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate working directory per test so telemetry logs never pollute the repo."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "artefacts" / "build").mkdir(parents=True)
    (repo / "context").mkdir(parents=True)
    shutil.copy2(MODELS_YAML, repo / "context" / "models.yaml")
    monkeypatch.chdir(repo)
    return repo


class FakeGateProvider:  # io-boundary
    """In-memory DecisionProvider fake at the external SDK I/O boundary."""

    def __init__(
        self,
        outcomes: list[DecisionResponse | BaseException],
        *,
        name: str = "openrouter",
    ) -> None:
        self.name = name
        self._outcomes = list(outcomes)
        self.requests: list[Any] = []

    def invoke(self, request: Any) -> DecisionResponse:
        self.requests.append(request)
        if not self._outcomes:
            raise AssertionError("FakeGateProvider invoked more times than configured")
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        return PreflightResult(ok=True, http_status=200, message="Fake provider ready")


def _make_response(
    verdict: dict[str, Any],
    *,
    confidence: float = 0.93,
    tokens_in: int = 420,
    tokens_out: int = 0,
    model: str = "~typesafe/jev-latest",
) -> DecisionResponse:
    return DecisionResponse(
        verdict=verdict,
        confidence=confidence,
        provider="openrouter",
        model=model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=0.00002,
        latency_ms=110,
        http_status=200,
    )


def _assert_kebab_keys(mapping: dict[str, Any], location: str) -> None:
    for key in mapping:
        assert isinstance(key, str) and KEBAB_CASE_RE.match(key), (
            f"Expected kebab-case key in {location}, got {key!r}"
        )


def _import_gate(module_name: str) -> Any:
    """Import a dark-factory gate module lazily so pytest collects cleanly in RED."""
    return importlib.import_module(f"context.scripts.decisions.gates.{module_name}")


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 1. Co-location, Kebab-Case Schema & Compact Rubric Ceilings
# ---------------------------------------------------------------------------


def test_dark_factory_gates_should_co_locate_scripts_and_rubrics_1_to_1_when_inspected() -> None:
    # Given the canonical gates directory
    assert GATES_DIR.is_dir(), f"Missing gates directory: {GATES_DIR}"

    # When inspecting each dark-factory gate script and co-located rubric
    for gate_name in DARK_FACTORY_GATES:
        module_stem = gate_name.replace("-", "_")
        script_path = GATES_DIR / f"{module_stem}.py"
        rubric_path = GATES_DIR / f"{gate_name}-rubric.yaml"

        # Then every gate has a 1:1 Python module and YAML rubric
        assert script_path.is_file(), f"Missing gate module: {script_path}"
        assert rubric_path.is_file(), f"Missing co-located rubric: {rubric_path}"


def test_dark_factory_rubrics_should_load_with_kebab_case_and_output_cap_when_validated() -> None:
    # Given all four dark-factory co-located rubrics
    for gate_name in DARK_FACTORY_GATES:
        rubric_path = GATES_DIR / f"{gate_name}-rubric.yaml"

        # When loading each rubric via rubric_loader and inspecting raw YAML
        rubric = load_rubric(rubric_path)
        raw_yaml = yaml.safe_load(rubric_path.read_text(encoding="utf-8"))

        # Then identifiers match, keys are kebab-case, and output cap <= 250
        assert rubric.id == gate_name
        assert rubric.gate == gate_name
        assert 1 <= rubric.max_output_tokens <= 250
        assert isinstance(raw_yaml, dict)
        _assert_kebab_keys(raw_yaml, rubric_path.name)


@pytest.mark.parametrize("gate_name", COMPACT_GATES)
def test_compact_rubrics_should_enforce_max_input_tokens_at_or_below_2000_when_validated(
    gate_name: str,
) -> None:
    # Given models.yaml and the co-located rubric for each compact gate
    models_data = yaml.safe_load(MODELS_YAML.read_text(encoding="utf-8"))
    models_gate_cfg = models_data["tiers"]["decision"]["gates"][gate_name]
    rubric_path = GATES_DIR / f"{gate_name}-rubric.yaml"

    # When loading the co-located rubric
    rubric = load_rubric(rubric_path)

    # Then both models.yaml and the rubric enforce max-input-tokens <= 2000
    assert models_gate_cfg["max-input-tokens"] <= 2000
    assert 1 <= rubric.max_input_tokens <= 2000


# ---------------------------------------------------------------------------
# 2. intent-check Gate
# ---------------------------------------------------------------------------


def test_intent_check_should_score_criteria_and_clear_scope_when_diff_matches_ac(
    isolated_repo: Path,
) -> None:
    # Given acceptance criteria that match the diff and test names
    mod = _import_gate("intent_check")
    payload = {
        "acceptance-criteria": [
            "WHEN a request fails with 404, the system shall return fault-code endpoint-changed.",
            "The system shall omit rationale on native Decisions API calls.",
        ],
        "diff": "+ if status in (404, 410): raise EndpointChangedError()",
        "test-names": [
            "test_provider_should_return_endpoint_changed_when_404",
            "test_provider_should_omit_rationale_on_decisions_api",
        ],
        "files": ["context/scripts/decisions/providers/openrouter.py"],
    }
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "criteria-scores": [
                        {"criterion": payload["acceptance-criteria"][0], "score": 0.96, "status": "satisfied"},
                        {"criterion": payload["acceptance-criteria"][1], "score": 0.91, "status": "satisfied"},
                    ],
                    "scope-creep": False,
                    "confidence": 0.94,
                },
                confidence=0.94,
            )
        ]
    )

    # When evaluating intent-check
    result = mod.evaluate_intent_check(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then all criteria are satisfied and scope-creep is False
    assert result["degraded"] is False
    assert result["scope-creep"] is False
    statuses = [entry["status"] for entry in result["criteria-scores"]]
    assert statuses == ["satisfied", "satisfied"]
    assert all(0.0 <= entry["score"] <= 1.0 for entry in result["criteria-scores"])


def test_intent_check_should_flag_partial_missing_and_scope_creep_when_diff_drifts(
    isolated_repo: Path,
) -> None:
    # Given criteria with one partial, one missing, and unrelated edits in the diff
    mod = _import_gate("intent_check")
    payload = {
        "acceptance-criteria": [
            "The system shall clamp rationale to 240 chars.",
            "The system shall redact GEMINI_API_KEY from logs.",
        ],
        "diff": "+ def clamp(s): return s[:240]\n+ def unrelated_feature(): pass",
        "test-names": ["test_clamp_truncates"],
        "files": ["context/scripts/decisions/decide.py"],
    }
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "criteria-scores": [
                        {"criterion": payload["acceptance-criteria"][0], "score": 0.55, "status": "partial"},
                        {"criterion": payload["acceptance-criteria"][1], "score": 0.12, "status": "missing"},
                    ],
                    "scope-creep": True,
                    "confidence": 0.90,
                },
                confidence=0.90,
            )
        ]
    )

    # When evaluating intent-check
    result = mod.evaluate_intent_check(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then partial/missing statuses and scope-creep flag are surfaced
    assert result["degraded"] is False
    assert result["scope-creep"] is True
    statuses = [entry["status"] for entry in result["criteria-scores"]]
    assert statuses == ["partial", "missing"]


def test_intent_check_should_handle_missing_inputs_gracefully_when_payload_is_empty(
    isolated_repo: Path,
) -> None:
    # Given an empty payload with no criteria or diff
    mod = _import_gate("intent_check")
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "criteria-scores": [],
                    "scope-creep": False,
                    "confidence": 0.90,
                }
            )
        ]
    )

    # When evaluating intent-check
    result = mod.evaluate_intent_check(
        {},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then it returns a structured result without crashing
    assert isinstance(result, dict)
    assert result["criteria-scores"] == []
    assert "scope-creep" in result


def test_intent_check_should_escalate_when_diff_touches_protected_path(
    isolated_repo: Path,
) -> None:
    # Given a payload touching a protected auth path with high provider confidence
    mod = _import_gate("intent_check")
    payload = {
        "acceptance-criteria": ["Update login guard."],
        "diff": "+ check_token()",
        "test-names": ["test_login_guard"],
        "files": ["services/api/auth/guard.py"],
    }
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "criteria-scores": [{"criterion": "Update login guard.", "score": 0.99, "status": "satisfied"}],
                    "scope-creep": False,
                    "confidence": 0.99,
                },
                confidence=0.99,
            )
        ]
    )

    # When evaluating intent-check
    result = mod.evaluate_intent_check(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then protected-paths override forces escalation
    assert result["action"] == "escalate-ide"
    assert result["protected-path"] is True


def test_intent_check_should_degrade_to_sys2_when_provider_faults(
    isolated_repo: Path,
) -> None:
    # Given a provider fault during evaluation
    mod = _import_gate("intent_check")
    provider = FakeGateProvider(
        [ProviderFaultError("Endpoint unreachable", fault_code="decisions-api-unavailable", http_status=503)]
    )

    # When evaluating intent-check
    result = mod.evaluate_intent_check(
        {"acceptance-criteria": ["AC-1"], "diff": "+ x = 1", "test-names": []},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then degraded fallback hands off to Sys2 via escalate-ide or advisory-warn
    assert result["degraded"] is True
    assert result["action"] in {"escalate-ide", "advisory-warn"}


# ---------------------------------------------------------------------------
# 3. test-intent Gate
# ---------------------------------------------------------------------------


def test_test_intent_should_pass_clean_test_diff_when_assertions_verify_outcomes(
    isolated_repo: Path,
) -> None:
    # Given a clean test diff asserting concrete outcomes
    mod = _import_gate("test_intent")
    payload = {
        "files": ["context/scripts/tests/test_example.py"],
        "diff": (
            "+def test_sum_should_return_total_when_positive():\n"
            "+    assert add(2, 3) == 5\n"
        ),
    }
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "mock-tautology": False,
                    "assertion-free": False,
                    "duplicate-tests": False,
                    "slow-patterns": False,
                    "flags": [],
                    "confidence": 0.95,
                },
                confidence=0.95,
            )
        ]
    )

    # When evaluating test-intent
    result = mod.evaluate_test_intent(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then no anti-patterns are flagged
    assert result["degraded"] is False
    assert result["mock-tautology"] is False
    assert result["assertion-free"] is False
    assert result["duplicate-tests"] is False
    assert result["slow-patterns"] is False
    assert result["flags"] == []


def test_test_intent_should_flag_tautology_padding_duplicates_and_slow_io_when_present(
    isolated_repo: Path,
) -> None:
    # Given a test diff containing all four anti-patterns
    mod = _import_gate("test_intent")
    payload = {
        "files": ["context/scripts/tests/test_bad.py"],
        "diff": (
            "+def test_mock_only():\n"
            "+    m = MagicMock(return_value=42)\n"
            "+    assert m() == 42\n"
            "+def test_no_assert():\n"
            "+    compute()\n"
            "+def test_no_assert_copy():\n"
            "+    compute()\n"
            "+def test_slow():\n"
            "+    time.sleep(2)\n"
            "+    requests.get('https://example.com')\n"
        ),
    }
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "mock-tautology": True,
                    "assertion-free": True,
                    "duplicate-tests": True,
                    "slow-patterns": True,
                    "flags": [
                        "mock-tautology",
                        "assertion-free",
                        "duplicate-tests",
                        "slow-patterns",
                    ],
                    "confidence": 0.94,
                },
                confidence=0.94,
            )
        ]
    )

    # When evaluating test-intent
    result = mod.evaluate_test_intent(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then all four flags are raised
    assert result["degraded"] is False
    assert result["mock-tautology"] is True
    assert result["assertion-free"] is True
    assert result["duplicate-tests"] is True
    assert result["slow-patterns"] is True
    assert set(result["flags"]) >= {
        "mock-tautology",
        "assertion-free",
        "duplicate-tests",
        "slow-patterns",
    }


def test_test_intent_should_skip_cleanly_when_no_test_files_changed(
    isolated_repo: Path,
) -> None:
    # Given a diff that modifies no **/tests/** files
    mod = _import_gate("test_intent")
    provider = FakeGateProvider([])

    # When evaluating test-intent
    result = mod.evaluate_test_intent(
        {"files": ["README.md"], "diff": "+docs update"},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then it does not invoke the provider and returns a safe skip/pass result
    assert provider.requests == []
    assert result["degraded"] is False
    assert result["flags"] == []


def test_test_intent_should_escalate_when_touching_protected_validator_path(
    isolated_repo: Path,
) -> None:
    # Given a diff touching a protected validators path
    mod = _import_gate("test_intent")
    payload = {
        "files": ["context/scripts/validators/tests/test_policy.py"],
        "diff": "+def test_policy(): assert True",
    }
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "mock-tautology": False,
                    "assertion-free": False,
                    "duplicate-tests": False,
                    "slow-patterns": False,
                    "flags": [],
                    "confidence": 0.98,
                },
                confidence=0.98,
            )
        ]
    )

    # When evaluating test-intent
    result = mod.evaluate_test_intent(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then protected-paths override forces escalation
    assert result["action"] == "escalate-ide"
    assert result["protected-path"] is True


def test_test_intent_should_degrade_to_sys2_when_provider_faults(
    isolated_repo: Path,
) -> None:
    # Given a failing provider on a test diff
    mod = _import_gate("test_intent")
    provider = FakeGateProvider(
        [ProviderFaultError("HTTP 404 from /api/alpha/decisions", fault_code="endpoint-changed", http_status=404)]
    )

    # When evaluating test-intent
    result = mod.evaluate_test_intent(
        {"files": ["services/app/tests/test_x.py"], "diff": "+def test_x(): assert 1"},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then degraded fallback routes to Sys2
    assert result["degraded"] is True
    assert result["action"] in {"escalate-ide", "advisory-warn"}


# ---------------------------------------------------------------------------
# 4. route-tier Gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tier", ("small", "medium", "large", "max"))
def test_route_tier_should_classify_valid_model_tier_when_non_protected(
    isolated_repo: Path,
    tier: str,
) -> None:
    # Given a non-protected task payload
    mod = _import_gate("route_tier")
    payload = {
        "files": ["context/scripts/decisions/helper.py"],
        "file-count": 1,
        "diff-lines": 25,
        "ambiguity": "low",
        "task-summary": "Refactor helper formatting.",
    }
    provider = FakeGateProvider(
        [_make_response({"tier": tier, "confidence": 0.91}, confidence=0.91)]
    )

    # When evaluating route-tier
    result = mod.evaluate_route_tier(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then the classified tier matches and is within the canonical 4-tier enum
    assert result["degraded"] is False
    assert result["tier"] == tier
    assert result["tier"] in {"small", "medium", "large", "max"}


def test_route_tier_should_never_downgrade_to_small_when_protected_path_touched(
    isolated_repo: Path,
) -> None:
    # Given a minimal 1-file diff on a protected migrations path where provider picks small
    mod = _import_gate("route_tier")
    payload = {
        "files": ["db/migrations/0042_add_users.sql"],
        "file-count": 1,
        "diff-lines": 4,
        "ambiguity": "low",
        "task-summary": "Add nullable column.",
    }
    provider = FakeGateProvider(
        [_make_response({"tier": "small", "confidence": 0.99}, confidence=0.99)]
    )

    # When evaluating route-tier
    result = mod.evaluate_route_tier(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then protected-paths override forbids downgrading to small
    assert result["protected-path"] is True
    assert result["tier"] != "small"
    assert result["tier"] in {"medium", "large", "max"}


def test_route_tier_should_handle_missing_inputs_gracefully_when_payload_is_empty(
    isolated_repo: Path,
) -> None:
    # Given an empty task payload
    mod = _import_gate("route_tier")
    provider = FakeGateProvider(
        [_make_response({"tier": "medium", "confidence": 0.88}, confidence=0.88)]
    )

    # When evaluating route-tier
    result = mod.evaluate_route_tier(
        {},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then it returns a valid tier without raising
    assert result["tier"] in {"small", "medium", "large", "max"}


def test_route_tier_should_degrade_safely_without_small_downgrade_when_provider_faults(
    isolated_repo: Path,
) -> None:
    # Given a provider fault during routing
    mod = _import_gate("route_tier")
    provider = FakeGateProvider(
        [ProviderFaultError("Timeout", fault_code="decisions-api-unavailable", http_status=504)]
    )

    # When evaluating route-tier
    result = mod.evaluate_route_tier(
        {"files": ["src/app.py"], "file-count": 2},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then degraded fallback avoids small and signals escalate-ide or advisory-warn
    assert result["degraded"] is True
    assert result["action"] in {"escalate-ide", "advisory-warn"}
    assert result.get("tier") != "small"


# ---------------------------------------------------------------------------
# 5. surface-classify Gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("workflow", SUPPORTED_WORKFLOWS)
def test_surface_classify_should_return_7_noul_scores_and_skip_inapplicable_agents(
    isolated_repo: Path,
    workflow: str,
) -> None:
    # Given a Python-only change across each supported workflow
    mod = _import_gate("surface_classify")
    payload = {
        "workflow": workflow,
        "files": ["services/billing/calc.py"],
        "diff": "+def total(a, b): return a + b",
    }
    surfaces = {
        "touches_ui": 0.02,
        "touches_schema": 0.05,
        "touches_security": 0.04,
        "touches_python": 0.98,
        "touches_typescript": 0.01,
        "touches_infra": 0.03,
        "has_technical_claims": 0.06,
    }
    provider = FakeGateProvider(
        [_make_response({"surfaces": surfaces, "confidence": 0.95}, confidence=0.95)]
    )

    # When evaluating surface-classify
    result = mod.evaluate_surface_classify(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then all 7 noul scores are returned and inapplicable agents/phases can be skipped
    assert result["degraded"] is False
    for key in SURFACE_NOUL_KEYS:
        assert key in result["surfaces"]
        assert 0.0 <= result["surfaces"][key] <= 1.0
    assert result["surfaces"]["touches_python"] >= 0.8
    assert isinstance(result["skip-agents"], list)
    assert isinstance(result["include-agents"], list)


def test_surface_classify_should_force_inclusion_when_diff_touches_protected_path(
    isolated_repo: Path,
) -> None:
    # Given a diff touching a protected security/schema path where model predicts low scores
    mod = _import_gate("surface_classify")
    payload = {
        "workflow": "build",
        "files": ["services/api/security/jwt.py", "db/schema.sql"],
        "diff": "+# minor tweak",
    }
    surfaces = {key: 0.01 for key in SURFACE_NOUL_KEYS}
    provider = FakeGateProvider(
        [_make_response({"surfaces": surfaces, "confidence": 0.99}, confidence=0.99)]
    )

    # When evaluating surface-classify
    result = mod.evaluate_surface_classify(
        payload,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then protected-paths override forces inclusion and clears skip-agents for protected surfaces
    assert result["protected-path"] is True
    assert result["skip-agents"] == []
    assert result["action"] == "escalate-ide"


def test_surface_classify_should_handle_missing_inputs_gracefully_when_payload_is_empty(
    isolated_repo: Path,
) -> None:
    # Given an empty payload
    mod = _import_gate("surface_classify")
    provider = FakeGateProvider(
        [
            _make_response(
                {
                    "surfaces": {key: 0.5 for key in SURFACE_NOUL_KEYS},
                    "confidence": 0.86,
                },
                confidence=0.86,
            )
        ]
    )

    # When evaluating surface-classify
    result = mod.evaluate_surface_classify(
        {},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then it returns all 7 keys without crashing
    assert set(result["surfaces"].keys()) == set(SURFACE_NOUL_KEYS)


def test_surface_classify_should_fail_safe_with_no_skips_when_provider_faults(
    isolated_repo: Path,
) -> None:
    # Given a provider fault during surface classification
    mod = _import_gate("surface_classify")
    provider = FakeGateProvider(
        [ProviderFaultError("Service down", fault_code="decisions-api-unavailable", http_status=503)]
    )

    # When evaluating surface-classify
    result = mod.evaluate_surface_classify(
        {"workflow": "build", "files": ["frontend/App.tsx"]},
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then degraded fallback never skips required phases/agents
    assert result["degraded"] is True
    assert result["action"] in {"escalate-ide", "advisory-warn"}
    assert result["skip-agents"] == []


# ---------------------------------------------------------------------------
# 6. CLI Dispatch via decide.py evaluate --gate <name>
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("gate_name", DARK_FACTORY_GATES)
def test_decide_cli_should_register_and_dispatch_dark_factory_gate_when_invoked(
    isolated_repo: Path,
    capsys: pytest.CaptureFixture[str],
    gate_name: str,
) -> None:
    # Given a JSON input payload file and decision-mode=off (zero live network)
    input_path = _write_json(
        isolated_repo / f"{gate_name}-input.json",
        {
            "workflow": "build",
            "files": ["context/scripts/decisions/example.py"],
            "diff": "+pass",
            "acceptance-criteria": ["Example criterion."],
            "test-names": ["test_example"],
        },
    )

    # When invoking decide.py evaluate --gate <name>
    assert gate_name in decide._GATES, f"Gate {gate_name!r} missing from decide._GATES"
    exit_code = decide.main(
        [
            "evaluate",
            "--gate",
            gate_name,
            "--input",
            str(input_path),
            "--decision-mode",
            "off",
        ]
    )
    captured = capsys.readouterr()

    # Then CLI exits 0 and emits valid JSON describing degraded/off handoff
    assert exit_code == 0, f"stderr: {captured.err}"
    payload = json.loads(captured.out)
    assert payload["gate"] == gate_name
    assert payload["degraded"] is True
    assert payload["action"] in {"escalate-ide", "advisory-warn"}


# ---------------------------------------------------------------------------
# 7. Branch Coverage for Normalization, Fallbacks & Edge Cases
# ---------------------------------------------------------------------------


def test_intent_check_helpers_and_verdict_fallbacks_should_normalize_edge_inputs(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions.gates import GateCallOutcome

    mod = _import_gate("intent_check")

    assert mod._clamp_score(True) == 0.0
    assert mod._clamp_score("bad") == 0.0
    assert mod._status_from_score(0.85) == "satisfied"
    assert mod._status_from_score(0.50) == "partial"
    assert mod._status_from_score(0.10) == "missing"
    assert mod._normalize_criteria_scores("not-a-list") == []
    normalized = mod._normalize_criteria_scores(
        [
            "skip-me",
            {"criterion": "c1", "score": 0.9},
            {"criterion": "c2", "score": 0.5},
            {"criterion": "c3", "score": 0.1},
        ]
    )
    assert [entry["status"] for entry in normalized] == ["satisfied", "partial", "missing"]
    assert mod._parse_scope_creep(0.6) is True
    assert mod._parse_scope_creep(0.2) is False
    assert mod._parse_scope_creep("yes") is True
    assert mod._parse_scope_creep("no") is False
    assert mod._parse_scope_creep(None) is False

    monkeypatch.setattr(
        mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={
                "criteria-scores": [{"criterion": "AC-1", "score": 0.95, "status": "satisfied"}],
                "scope-creep-flag": "yes",
                "confidence": 0.92,
            },
            confidence=None,
            error_message=None,
        ),
    )
    result = mod.evaluate_intent_check(
        {"acceptance-criteria": ["AC-1"], "diff": "+pass", "test-names": ["test_a"]},
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert result["scope-creep"] is True
    assert result["confidence"] == pytest.approx(0.92)
    assert result["action"] == "escalate-ide"


def test_test_intent_helpers_and_verdict_fallbacks_should_normalize_edge_inputs(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions.gates import GateCallOutcome

    mod = _import_gate("test_intent")

    assert mod._clean_items("not-a-list") == []
    assert mod._parse_flag(0.8) is True
    assert mod._parse_flag(0.2) is False
    assert mod._parse_flag("flagged") is True
    assert mod._parse_flag(None) is False
    assert mod._clamp_confidence(True) is None
    assert mod._clamp_confidence("bad") is None
    assert mod._clamp_confidence(1.5) == 1.0

    monkeypatch.setattr(
        mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={
                "mock-tautology": True,
                "assertion-free": False,
                "duplicate-tests": False,
                "slow-patterns": False,
                "flags": [],
                "confidence": 0.91,
            },
            confidence=None,
            error_message=None,
        ),
    )
    result = mod.evaluate_test_intent(
        {"files": ["services/app/tests/test_x.py"], "diff": "+assert True"},
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert result["mock-tautology"] is True
    assert "mock-tautology" in result["flags"]
    assert result["confidence"] == pytest.approx(0.91)
    assert result["action"] == "escalate-ide"


def test_route_tier_helpers_and_glob_fallback_should_handle_edge_inputs(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions import gates as gates_pkg
    from context.scripts.decisions.gates import GateCallOutcome

    mod = _import_gate("route_tier")

    assert gates_pkg.extract_payload_paths({"file": "src/main.py"}) == ["src/main.py"]
    assert mod._safe_int(True, default=7) == 7
    assert mod._safe_int("bad", default=3) == 3
    compact = mod._build_compact_payload({"file": "src/main.py", "diff": "+x = 1"}, 1500)
    assert compact["diff"] == "+x = 1"
    assert mod._normalize_tier("unknown", protected=True, ambiguity="high") == "large"
    assert mod._normalize_tier("unknown", protected=False, ambiguity="low") == "medium"

    class _NoFullMatchPath:
        def __init__(self, value: str) -> None:
            self.value = value

    monkeypatch.setattr(gates_pkg, "PurePosixPath", _NoFullMatchPath)
    assert gates_pkg.matches_protected_glob("migrations/001.sql", "**/migrations/**") is True
    assert gates_pkg.matches_protected_glob("services/app.py", "*.ts") is False
    assert gates_pkg.matches_protected_glob("src/app.py", "src/*.py") is True

    monkeypatch.setattr(
        mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={"tier": "medium", "confidence": 0.87},
            confidence=None,
            error_message=None,
        ),
    )
    result = mod.evaluate_route_tier(
        {"file": "src/app.py", "file-count": 1},
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert result["confidence"] == pytest.approx(0.87)
    assert result["tier"] == "medium"

    # Low confidence escalates instead of short-circuiting, reading answers.tier.value
    monkeypatch.setattr(
        mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={"answers": {"tier": {"type": "choice", "value": "small"}}},
            confidence=0.45,
            error_message=None,
        ),
    )
    low_conf = mod.evaluate_route_tier(
        {"file": "README.md", "file-count": 1},
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert low_conf["tier"] == "small"
    assert low_conf["action"] == "escalate-ide"
    assert low_conf["confidence"] == pytest.approx(0.45)


def test_surface_classify_helpers_and_glob_fallback_should_handle_edge_inputs(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions import gates as gates_pkg
    from context.scripts.decisions.gates import GateCallOutcome

    mod = _import_gate("surface_classify")

    assert gates_pkg.extract_payload_paths({"file": "frontend/App.tsx"}) == ["frontend/App.tsx"]
    assert mod._clamp_score(float("nan"), default=0.5) == 0.5
    assert mod._clamp_score(float("inf"), default=0.5) == 0.5

    class _NoFullMatchPath:
        def __init__(self, value: str) -> None:
            self.value = value

    monkeypatch.setattr(gates_pkg, "PurePosixPath", _NoFullMatchPath)
    assert gates_pkg.matches_protected_glob("migrations/001.sql", "**/migrations/**") is True
    assert gates_pkg.matches_protected_glob("services/app.py", "*.ts") is False
    assert gates_pkg.matches_protected_glob("src/app.py", "src/*.py") is True

    surfaces = {key: 0.1 for key in SURFACE_NOUL_KEYS}
    surfaces["touches_python"] = 0.9
    monkeypatch.setattr(
        mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={"surfaces": surfaces, "confidence": 0.88},
            confidence=None,
            error_message=None,
        ),
    )
    result = mod.evaluate_surface_classify(
        {"workflow": "build", "file": "services/app.py"},
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert result["confidence"] == pytest.approx(0.88)
    assert "python-coder" in result["include-agents"]


# ---------------------------------------------------------------------------
# Sprint 2 Review Regression Tests (CR2-001..CR2-008, SEC-H-01..SEC-M-03)
# ---------------------------------------------------------------------------


def test_shared_helpers_should_normalize_dotdot_and_reject_non_finite_floats() -> None:
    from context.scripts.decisions import gates as gates_pkg

    assert gates_pkg.matches_protected_glob(
        "context/rules/../rules/secrets.md", "context/rules/secrets.md"
    )
    assert decide._matches_glob("context/rules/../rules/secrets.md", "context/rules/secrets.md")
    assert gates_pkg.safe_unit_float(True) is None
    assert gates_pkg.safe_unit_float(float("nan")) is None
    assert gates_pkg.safe_unit_float(float("inf")) is None
    assert gates_pkg.safe_unit_float("0.9") is None
    assert gates_pkg.safe_unit_float(1.5) == 1.0
    assert gates_pkg.safe_unit_float(-0.2) == 0.0
    assert gates_pkg.safe_unit_float(0.85) == pytest.approx(0.85)


def test_intent_check_should_escalate_on_nan_scores_empty_criteria_scores_and_protected_alias(
    isolated_repo: Path,
) -> None:
    mod = _import_gate("intent_check")

    # Protected alias path with .. traversal short-circuits BEFORE provider invocation
    provider_unused = FakeGateProvider([])
    protected_res = mod.evaluate_intent_check(
        {
            "acceptance-criteria": ["Keep secrets safe."],
            "touched-files": ["context/rules/../rules/secrets.md"],
        },
        provider=provider_unused,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert protected_res["action"] == "escalate-ide"
    assert protected_res["protected-path"] is True
    assert provider_unused.requests == []

    # NaN score and NaN confidence never turn into 1.0 / satisfied / pass
    nan_provider = FakeGateProvider(
        [
            _make_response(
                {
                    "criteria-scores": [
                        {"criterion": "AC1", "score": float("nan"), "status": "unknown"},
                    ],
                    "scope-creep": float("nan"),
                    "confidence": float("nan"),
                },
                confidence=float("nan"),
            )
        ]
    )
    nan_res = mod.evaluate_intent_check(
        {"acceptance-criteria": ["AC1"], "files": ["README.md"]},
        provider=nan_provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert nan_res["action"] == "escalate-ide"
    assert nan_res["criteria-scores"][0]["score"] == 0.0
    assert nan_res["criteria-scores"][0]["status"] == "missing"
    assert nan_res["scope-creep"] is True
    assert nan_res["confidence"] is None

    # Empty criteria-scores escalates when AC present and no valid alignment >= 0.80
    empty_provider = FakeGateProvider(
        [_make_response({"verdict": "pass", "confidence": 0.95}, confidence=0.95)]
    )
    empty_res = mod.evaluate_intent_check(
        {"acceptance-criteria": ["AC1"], "files": ["README.md"]},
        provider=empty_provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert empty_res["action"] == "escalate-ide"

    # Explicit verdict="block" or missing-criteria escalates
    block_provider = FakeGateProvider(
        [
            _make_response(
                {
                    "verdict": "block",
                    "missing-criteria": ["AC1"],
                    "answers": {"criteria-alignment": {"type": "noul", "value": 0.95}},
                },
                confidence=0.95,
            )
        ]
    )
    block_res = mod.evaluate_intent_check(
        {"acceptance-criteria": ["AC1"], "files": ["README.md"]},
        provider=block_provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert block_res["action"] == "escalate-ide"


def test_test_intent_should_block_non_test_protected_path_and_reject_nan_confidence(
    isolated_repo: Path,
) -> None:
    mod = _import_gate("test_intent")

    # Non-test protected file short-circuits BEFORE skip or provider invocation
    provider_unused = FakeGateProvider([])
    non_test_res = mod.evaluate_test_intent(
        {"files": ["context/rules/../rules/secrets.md"], "diff": "+secret"},
        provider=provider_unused,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert non_test_res["action"] == "escalate-ide"
    assert non_test_res["protected-path"] is True
    assert non_test_res["skipped"] is False
    assert provider_unused.requests == []

    # Mixed test + non-test protected path short-circuits BEFORE provider invocation
    mixed_res = mod.evaluate_test_intent(
        {
            "files": ["services/api/tests/test_ok.py", "context/rules/secrets.md"],
            "diff": "+def test_ok(): assert True",
        },
        provider=provider_unused,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert mixed_res["action"] == "escalate-ide"
    assert mixed_res["protected-path"] is True
    assert provider_unused.requests == []

    # NaN confidence never becomes 1.0
    nan_provider = FakeGateProvider(
        [_make_response({"verdict": "pass", "confidence": float("nan")}, confidence=float("nan"))]
    )
    nan_res = mod.evaluate_test_intent(
        {"files": ["services/api/tests/test_ok.py"], "diff": "+def test_ok(): assert True"},
        provider=nan_provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert nan_res["action"] == "escalate-ide"
    assert nan_res["confidence"] is None

    # Native Decisions API answers flag escalates
    answers_provider = FakeGateProvider(
        [
            _make_response(
                {
                    "verdict": "pass",
                    "answers": {"mock-tautology": {"type": "noul", "value": 0.92}},
                },
                confidence=0.95,
            )
        ]
    )
    answers_res = mod.evaluate_test_intent(
        {"files": ["services/api/tests/test_ok.py"], "diff": "+mock.return_value = 1"},
        provider=answers_provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert answers_res["action"] == "escalate-ide"
    assert answers_res["mock-tautology"] is True
    assert "mock-tautology" in answers_res["flags"]


def test_route_tier_and_surface_classify_should_skip_provider_for_protected_path_past_index_40(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions.gates import GateCallOutcome

    route_mod = _import_gate("route_tier")
    surface_mod = _import_gate("surface_classify")
    files = [f"docs/page_{i}.md" for i in range(45)] + ["context/rules/../rules/secrets.md"]

    provider_unused = FakeGateProvider([])
    rt_res = route_mod.evaluate_route_tier(
        {"files": files, "ambiguity": "high"},
        provider=provider_unused,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    sc_res = surface_mod.evaluate_surface_classify(
        {"workflow": "build", "files": files},
        provider=provider_unused,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    assert provider_unused.requests == []
    assert rt_res["action"] == "escalate-ide"
    assert rt_res["protected-path"] is True
    assert rt_res["tier"] == "large"
    assert sc_res["action"] == "escalate-ide"
    assert sc_res["protected-path"] is True
    assert sc_res["skip-agents"] == []

    # Fallback confidence rejects bool / NaN
    monkeypatch.setattr(
        route_mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={"tier": "small", "confidence": True},
            confidence=None,
            error_message=None,
        ),
    )
    monkeypatch.setattr(
        surface_mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={"surfaces": {}, "confidence": float("nan")},
            confidence=None,
            error_message=None,
        ),
    )
    rt_bool = route_mod.evaluate_route_tier(
        {"file": "README.md"}, decision_mode="system-one", repo_root=isolated_repo
    )
    sc_nan = surface_mod.evaluate_surface_classify(
        {"workflow": "build", "file": "README.md"},
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert rt_bool["confidence"] is None
    assert sc_nan["confidence"] is None
