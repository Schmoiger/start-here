"""Detroit-school RED tests for Phase 2 System-One review gate (`SYS1-018`)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from context.scripts.decisions.gates import estimate_tokens, load_gate_rubric
from context.scripts.decisions.providers.base import (
    DecisionProvider,
    DecisionRequest,
    DecisionResponse,
    PreflightResult,
)
from context.scripts.decisions.rubric_loader import ProviderFaultError, validate_rubric_output
from context.scripts.decisions.telemetry import DECISION_LOG_REL_PATH

_REPO_ROOT = Path(__file__).resolve().parents[3]
_MODELS_YAML = _REPO_ROOT / "context" / "models.yaml"


class _FakeGateProvider(DecisionProvider):  # io-boundary
    """Deterministic I/O-boundary provider stub returning scripted responses or faults."""

    name = "openrouter"

    def __init__(self, outcomes: list[DecisionResponse | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.requests: list[DecisionRequest] = []

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        self.requests.append(request)
        if not self._outcomes:
            raise AssertionError("FakeGateProvider exhausted scripted outcomes")
        item = self._outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        return PreflightResult(ok=True, http_status=200, message="ok")


def _make_response(  # io-boundary
    *,
    verdict: str = "pass",
    confidence: float = 0.95,
    recommended_agents: list[str] | None = None,
    rationale: str = "Low-risk change within calibrated gate threshold.",
    tokens_in: int = 320,
    tokens_out: int = 48,
    spend_usd: float = 0.0002,
) -> DecisionResponse:
    """Build a valid DecisionResponse matching the review-gate rubric contract."""
    return DecisionResponse(
        verdict={
            "verdict": verdict,
            "confidence": confidence,
            "recommended-agents": [] if recommended_agents is None else recommended_agents,
            "rationale": rationale,
        },
        confidence=confidence,
        provider="openrouter",
        model="typesafe/jev-router",
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=spend_usd,
        latency_ms=110,
        http_status=200,
    )


def _read_decision_log(repo_root: Path) -> list[dict[str, Any]]:
    """Read appended JSONL telemetry records from `repo_root/artefacts/build/metrics/decision-log.jsonl`."""
    log_path = repo_root / DECISION_LOG_REL_PATH
    if not log_path.is_file():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_review_gate_rubric_should_define_valid_schema_and_token_headroom_when_loaded() -> None:
    # Given the co-located review-gate rubric YAML
    # When loading and validating a sample review-gate verdict payload
    rubric = load_gate_rubric("review-gate")
    validated = validate_rubric_output(
        rubric,
        {
            "verdict": "narrow",
            "confidence": 0.91,
            "recommended-agents": ["tech-lead"],
            "rationale": "Routine docs and unit test update; single specialist suffices.",
        },
    )

    # Then schema limits and required fields match ADR-001 and NFR-003
    assert rubric.id == "review-gate"
    assert rubric.gate == "review-gate"
    assert 0 < rubric.max_input_tokens <= 16000
    assert 1 <= rubric.max_output_tokens <= 250
    assert {"verdict", "confidence", "recommended-agents", "rationale"} <= set(
        rubric.required_output_fields
    )
    assert validated["verdict"] == "narrow"


@pytest.mark.parametrize(
    ("gate_name", "expected_threshold", "panel"),
    [
        ("tasks-review", 0.90, ("tech-lead", "solution-architect", "principles-reviewer")),
        ("test-plan-review", 0.92, ("code-reviewer",)),
        ("sprint-review", 0.92, ("code-reviewer", "ui-tester", "security-tester")),
        (
            "final-holistic-review",
            0.90,
            ("solution-architect", "tech-lead", "ui-designer", "principles-reviewer"),
        ),
    ],
)
def test_review_gate_should_load_calibrated_thresholds_from_models_yaml_when_evaluated(
    tmp_path: Path,
    gate_name: str,
    expected_threshold: float,
    panel: tuple[str, ...],
) -> None:
    # Given the canonical context/models.yaml thresholds and a clean diff
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.96, recommended_agents=[panel[0]])]
    )

    # When screening the review gate against context/models.yaml
    result = screen_review_gate(
        gate_name=gate_name,
        touched_files=["README.md"],
        diff_summary="Clarify setup instructions in README.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then the loaded gate threshold matches the calibrated value in context/models.yaml
    assert result.threshold == pytest.approx(expected_threshold)
    assert result.degraded is False


def test_review_gate_should_respect_custom_models_yaml_thresholds_and_protected_paths_when_overridden(
    tmp_path: Path,
) -> None:
    # Given a custom models.yaml raising tasks-review threshold to 0.95 and protecting billing paths
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    custom_models = tmp_path / "models.yaml"
    custom_models.write_text(
        """tiers:
  decision:
    gates:
      tasks-review:
        threshold: 0.95
        allow-zero-reviewer: true
    protected-paths:
      - "**/billing/**"
""",
        encoding="utf-8",
    )
    panel = ("tech-lead", "solution-architect", "principles-reviewer")

    # When confidence 0.92 is below the custom 0.95 threshold on a clean file
    below_provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.92)]
    )
    below_result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["context/scripts/README.md"],
        diff_summary="Update scripts README.",
        candidate_agents=panel,
        provider=below_provider,
        decision_mode="system-one",
        models_path=custom_models,
        repo_root=tmp_path,
    )

    # And when a file matches the custom protected-paths glob despite 0.99 confidence
    protected_provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.99)]
    )
    protected_result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["services/billing/invoice.py"],
        diff_summary="Adjust invoice rounding.",
        candidate_agents=panel,
        provider=protected_provider,
        decision_mode="system-one",
        models_path=custom_models,
        repo_root=tmp_path,
    )

    # Then both evaluations escalate to the full Sys2 panel
    assert below_result.threshold == pytest.approx(0.95)
    assert below_result.action == "escalate-ide"
    assert below_result.selected_agents == list(panel)

    assert protected_result.action == "escalate-ide"
    assert protected_result.selected_agents == list(panel)
    assert "services/billing/invoice.py" in protected_result.matched_protected_paths


def test_review_gate_should_short_circuit_tasks_review_when_confidence_meets_threshold_and_paths_clean(
    tmp_path: Path,
) -> None:
    # Given tasks-review with clean non-protected files and confidence at the 0.90 boundary
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("tech-lead", "solution-architect", "principles-reviewer")
    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.90, recommended_agents=[])]
    )

    # When screening tasks-review
    result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["artefacts/build/subtask-plan.yaml"],
        diff_summary="Subtask plan for docs cleanup.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then tasks-review short-circuits with zero Sys2 reviewers and zero protected matches
    assert result.action == "short-circuit"
    assert result.selected_agents == []
    assert result.matched_protected_paths == []
    assert result.confidence == pytest.approx(0.90)
    assert result.degraded is False


@pytest.mark.parametrize("gate_name", ["test-plan-review", "sprint-review"])
def test_review_gate_should_narrow_test_plan_and_sprint_review_when_confidence_meets_threshold(
    tmp_path: Path,
    gate_name: str,
) -> None:
    # Given test-plan-review or sprint-review (narrow-only at 0.92) with clean files
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("code-reviewer", "ui-tester", "security-tester")
    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.92, recommended_agents=["code-reviewer"])]
    )

    # When screening the gate at exact 0.92 boundary confidence
    result = screen_review_gate(
        gate_name=gate_name,
        touched_files=["context/scripts/decisions/gates/review_gate.py"],
        diff_summary="Add unit-tested review gate helper.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then action is narrow (never zero-reviewer short-circuit) with the pertinent specialist
    assert result.action == "narrow"
    assert result.selected_agents == ["code-reviewer"]
    assert result.threshold == pytest.approx(0.92)
    assert result.degraded is False


def test_review_gate_should_never_short_circuit_final_holistic_review_when_confidence_is_max(
    tmp_path: Path,
) -> None:
    # Given final-holistic-review with 0.99 confidence, verdict="pass", and empty/invalid recommendations
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("solution-architect", "tech-lead", "ui-designer", "principles-reviewer")
    empty_rec_provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.99, recommended_agents=[])]
    )
    filtered_rec_provider = _FakeGateProvider(  # io-boundary
        [
            _make_response(
                verdict="pass",
                confidence=0.95,
                recommended_agents=["tech-lead", "hallucinated-agent"],
            )
        ]
    )

    # When screening final-holistic-review without protected paths
    empty_rec_result = screen_review_gate(
        gate_name="final-holistic-review",
        touched_files=["README.md"],
        diff_summary="Final documentation polish.",
        candidate_agents=panel,
        provider=empty_rec_provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )
    filtered_rec_result = screen_review_gate(
        gate_name="final-holistic-review",
        touched_files=["README.md"],
        diff_summary="Final documentation polish.",
        candidate_agents=panel,
        provider=filtered_rec_provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then final-holistic-review is strictly narrow-only and retains at least one valid Sys2 reviewer
    assert empty_rec_result.action == "narrow"
    assert empty_rec_result.action != "short-circuit"
    assert len(empty_rec_result.selected_agents) >= 1
    assert set(empty_rec_result.selected_agents) <= set(panel)

    assert filtered_rec_result.action == "narrow"
    assert filtered_rec_result.selected_agents == ["tech-lead"]


@pytest.mark.parametrize(
    "protected_file",
    [
        "supabase/migrations/001.sql",
        "migrations/001.sql",
        "db/user_schema_v2.sql",
        "services/auth/login.py",
        "services/security/rbac.py",
        "artefacts/architecture/openapi.yaml",
        "openapi.yaml",
        "context/rules/secrets.md",
        "context/scripts/validators/secrets.py",
    ],
)
def test_review_gate_should_force_escalate_ide_when_touched_file_matches_protected_paths(
    tmp_path: Path,
    protected_file: str,
) -> None:
    # Given a touched file matching Sys0 protected-paths and a high-confidence Sys1 pass verdict
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("tech-lead", "solution-architect", "principles-reviewer")
    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.99, recommended_agents=[])]
    )

    # When screening tasks-review with the protected file in touched_files
    result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["README.md", protected_file],
        diff_summary="Update protected surface alongside README.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then Sys0 forces full Sys2 escalation regardless of Sys1 confidence
    assert result.action == "escalate-ide"
    assert result.selected_agents == list(panel)
    assert protected_file in result.matched_protected_paths
    assert result.degraded is False


@pytest.mark.parametrize(
    ("gate_name", "confidence", "expected_threshold"),
    [
        ("tasks-review", 0.89, 0.90),
        ("test-plan-review", 0.91, 0.92),
        ("sprint-review", 0.91, 0.92),
        ("final-holistic-review", 0.89, 0.90),
    ],
)
def test_review_gate_should_escalate_ide_when_confidence_is_below_threshold(
    tmp_path: Path,
    gate_name: str,
    confidence: float,
    expected_threshold: float,
) -> None:
    # Given clean touched files and Sys1 confidence strictly below the calibrated gate threshold
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("solution-architect", "tech-lead", "principles-reviewer")
    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=confidence, recommended_agents=["tech-lead"])]
    )

    # When screening the review gate
    result = screen_review_gate(
        gate_name=gate_name,
        touched_files=["context/scripts/decisions/gates/review_gate.py"],
        diff_summary="Ambiguous architectural refactor.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then below-threshold confidence forces escalate-ide with 100% of candidate Sys2 reviewers
    assert result.action == "escalate-ide"
    assert result.selected_agents == list(panel)
    assert result.threshold == pytest.approx(expected_threshold)
    assert result.confidence == pytest.approx(confidence)
    assert result.degraded is False


def test_review_gate_should_escalate_ide_when_model_verdict_is_escalate_despite_high_confidence(
    tmp_path: Path,
) -> None:
    # Given high confidence (0.95) paired with an explicit Sys1 "escalate" verdict
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("tech-lead", "solution-architect", "principles-reviewer")
    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="escalate", confidence=0.95, recommended_agents=[])]
    )

    # When screening tasks-review
    result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["context/workflows/build.yaml"],
        diff_summary="Modify workflow phase ordering.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then the explicit escalate verdict dispatches the full Sys2 panel
    assert result.action == "escalate-ide"
    assert result.selected_agents == list(panel)
    assert result.degraded is False


def test_review_gate_should_escalate_ide_safely_when_decision_mode_is_off(tmp_path: Path) -> None:
    # Given decision-mode=off
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("tech-lead", "solution-architect", "principles-reviewer")
    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.99)]
    )

    # When screening tasks-review with decision_mode="off"
    result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["README.md"],
        diff_summary="Typo fix.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="off",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then zero Sys1 provider calls occur and full Sys2 panel is preserved safely
    assert result.action == "escalate-ide"
    assert result.selected_agents == list(panel)
    assert result.degraded is False
    assert provider.requests == []


def test_review_gate_should_degrade_to_escalate_ide_and_redact_secrets_when_provider_faults(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a repo .env secret and a provider raising a hard HTTP 402 ProviderFaultError
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    secret_val = "sk-or-secret-test-key-402"
    (tmp_path / ".env").write_text(f"OPENROUTER_API_KEY={secret_val}\n", encoding="utf-8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    panel = ("tech-lead", "solution-architect", "principles-reviewer")
    provider = _FakeGateProvider(  # io-boundary
        [
            ProviderFaultError(
                f"Insufficient credits for key {secret_val}",
                http_status=402,
                fault_code="billing-error",
                transient=False,
            )
        ]
    )

    # When screening tasks-review via invoke_gate_rubric
    result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["README.md"],
        diff_summary="Docs update.",
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        task_id="SYS1-018",
        workflow="build",
        branch="feat/system-one",
        repo_root=tmp_path,
    )

    # Then gate degrades safely to escalate-ide with full panel, redacted error, and telemetry log
    assert result.action == "escalate-ide"
    assert result.degraded is True
    assert result.selected_agents == list(panel)
    assert result.error_message is not None
    assert secret_val not in result.error_message

    records = _read_decision_log(tmp_path)
    assert len(records) == 1
    assert records[0]["outcome"] == "degraded"
    assert records[0]["http-status"] == 402
    assert records[0]["fault-code"] == "billing-error"
    assert secret_val not in json.dumps(records[0])


def test_review_gate_should_retry_transient_fault_and_log_healthy_telemetry_when_recovered(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a transient HTTP 429 fault followed by a healthy 0.94 pass response
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    monkeypatch.setattr(time, "sleep", lambda _seconds: None)  # io-boundary
    panel = ("tech-lead", "solution-architect", "principles-reviewer")
    recovering_provider = _FakeGateProvider(  # io-boundary
        [
            ProviderFaultError(
                "Rate limited upstream",
                http_status=429,
                fault_code="rate-limit",
                transient=True,
            ),
            _make_response(verdict="pass", confidence=0.94, recommended_agents=[]),
        ]
    )

    # When screening tasks-review through invoke_gate_rubric
    recovered = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["README.md"],
        diff_summary="Clean README edit.",
        candidate_agents=panel,
        provider=recovering_provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        task_id="SYS1-018",
        workflow="build",
        branch="feat/system-one",
        repo_root=tmp_path,
    )

    # Then ADR-003 backoff recovers cleanly and logs healthy telemetry
    assert recovered.action == "short-circuit"
    assert recovered.degraded is False
    assert recovered.selected_agents == []
    assert len(recovering_provider.requests) == 2

    records = _read_decision_log(tmp_path)
    assert len(records) == 1
    assert records[0]["outcome"] == "short-circuit"
    assert records[0]["confidence"] == pytest.approx(0.94)
    assert records[0]["tokens-in"] == 320
    assert records[0]["tokens-out"] == 48
    assert records[0]["spend-usd"] == pytest.approx(0.0002)

    # And when transient retries exhaust completely, gate degrades safely to escalate-ide
    exhausted_provider = _FakeGateProvider(  # io-boundary
        [
            ProviderFaultError("Rate limit 1", http_status=429, fault_code="rate-limit", transient=True),
            ProviderFaultError("Rate limit 2", http_status=429, fault_code="rate-limit", transient=True),
            ProviderFaultError("Rate limit 3", http_status=429, fault_code="rate-limit", transient=True),
        ]
    )
    exhausted = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["README.md"],
        diff_summary="Clean README edit.",
        candidate_agents=panel,
        provider=exhausted_provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )
    assert exhausted.action == "escalate-ide"
    assert exhausted.degraded is True
    assert exhausted.selected_agents == list(panel)


def test_review_gate_should_compact_oversized_payload_within_sys1_token_budget(
    tmp_path: Path,
) -> None:
    # Given a huge diff summary and hundreds of clean touched files
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    rubric = load_gate_rubric("review-gate")
    oversized_diff = " ".join(f"refactor-token-{i}" for i in range(4000))
    many_files = [f"context/scripts/module_{i}.py" for i in range(200)]
    panel = ("tech-lead", "solution-architect", "principles-reviewer")
    provider = _FakeGateProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.93)]
    )

    # When screening tasks-review
    result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=many_files,
        diff_summary=oversized_diff,
        candidate_agents=panel,
        provider=provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )

    # Then the Sys1 payload stays bounded within rubric.max_input_tokens and <= 16,000 tokens
    assert result.action == "short-circuit"
    assert len(provider.requests) == 1
    payload_tokens = estimate_tokens(json.dumps(provider.requests[0].user_payload))
    assert payload_tokens <= rubric.max_input_tokens
    assert payload_tokens <= 16000


def test_review_gate_should_reject_nan_confidence_and_block_short_circuit_when_tests_red(
    tmp_path: Path,
) -> None:
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    panel = ("tech-lead", "solution-architect", "principles-reviewer")

    # NaN confidence escalates instead of bypassing threshold
    nan_provider = _FakeGateProvider(
        [_make_response(verdict="pass", confidence=float("nan"))]
    )
    nan_result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["README.md"],
        diff_summary="Docs update.",
        candidate_agents=panel,
        tests_green=True,
        provider=nan_provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )
    assert nan_result.action == "escalate-ide"
    assert nan_result.selected_agents == list(panel)
    assert nan_result.confidence is None

    # tests_green=False on non-shadow short-circuit gate (tasks-review) MUST NOT short-circuit
    red_provider = _FakeGateProvider(
        [_make_response(verdict="pass", confidence=0.98, recommended_agents=["tech-lead"])]
    )
    red_result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["README.md"],
        diff_summary="Docs update.",
        candidate_agents=panel,
        tests_green=False,
        provider=red_provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )
    assert red_result.action == "narrow"
    assert red_result.selected_agents == ["tech-lead"]

    # Typed questions are attached by decide.evaluate directly (no proxy wrapper needed)
    assert len(red_provider.requests[0].questions) >= 1

    # Normalized .. traversal matches protected-paths and skips provider
    unused_provider = _FakeGateProvider([])
    protected_result = screen_review_gate(
        gate_name="tasks-review",
        touched_files=["context/rules/../rules/secrets.md"],
        diff_summary="Touches secrets.",
        candidate_agents=panel,
        tests_green=True,
        provider=unused_provider,
        decision_mode="system-one",
        models_path=_MODELS_YAML,
        repo_root=tmp_path,
    )
    assert protected_result.action == "escalate-ide"
    assert protected_result.matched_protected_paths == ["context/rules/../rules/secrets.md"]
    assert unused_provider.requests == []
