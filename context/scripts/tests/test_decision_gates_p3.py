"""Detroit-school RED tests for Phase 3 System-One compliance gate (`SYS1-021`)."""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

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
_GATES_DIR = _REPO_ROOT / "context" / "scripts" / "decisions" / "gates"
_KEBAB_CASE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@pytest.fixture(autouse=True)
def isolated_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate working directory per test so telemetry logs never pollute the repo."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "artefacts" / "build").mkdir(parents=True)
    (repo / "context").mkdir(parents=True)
    shutil.copy2(_REPO_ROOT / "context" / "models.yaml", repo / "context" / "models.yaml")
    monkeypatch.chdir(repo)
    return repo


class _FakeComplianceProvider(DecisionProvider):  # io-boundary
    """Deterministic I/O-boundary provider stub returning scripted responses or faults."""

    name = "openrouter"

    def __init__(self, outcomes: list[DecisionResponse | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.requests: list[DecisionRequest] = []

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        self.requests.append(request)
        if not self._outcomes:
            raise AssertionError("FakeComplianceProvider exhausted scripted outcomes")
        item = self._outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        return PreflightResult(ok=True, http_status=200, message="ok")


def _make_response(  # io-boundary
    *,
    verdict: str = "pass",
    confidence: float = 0.94,
    violations: list[str] | None = None,
    remediation: str = "",
    rationale: str = "Artifact complies with harness engineering rules.",
    tokens_in: int = 340,
    tokens_out: int = 64,
    spend_usd: float = 0.0002,
) -> DecisionResponse:
    """Build a valid DecisionResponse matching the compliance rubric contract."""
    return DecisionResponse(
        verdict={
            "verdict": verdict,
            "confidence": confidence,
            "violations": [] if violations is None else violations,
            "remediation": remediation,
            "rationale": rationale,
        },
        confidence=confidence,
        provider="openrouter",
        model="typesafe/jev-router",
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=spend_usd,
        latency_ms=115,
        http_status=200,
    )


def _read_decision_log(repo_root: Path) -> list[dict[str, Any]]:
    """Read appended JSONL telemetry records from `repo_root/artefacts/build/metrics/decision-log.jsonl`."""
    log_path = repo_root / DECISION_LOG_REL_PATH
    if not log_path.is_file():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _assert_kebab_keys(mapping: dict[str, Any], section: str) -> None:
    """Assert every mapping key is strict kebab-case."""
    for key in mapping:
        assert isinstance(key, str) and _KEBAB_CASE_RE.match(key), (
            f"Expected kebab-case key in {section}, got {key!r}"
        )


def test_compliance_gate_should_co_locate_script_and_kebab_case_rubric_when_inspected() -> None:
    # Given the Phase 3 compliance gate module path and co-located rubric path
    script_path = _GATES_DIR / "compliance.py"
    rubric_path = _GATES_DIR / "compliance-rubric.yaml"

    # When inspecting 1:1 co-location and loading the rubric schema
    assert script_path.is_file(), f"Missing co-located gate script: {script_path}"
    assert rubric_path.is_file(), f"Missing co-located gate rubric: {rubric_path}"

    raw_yaml = yaml.safe_load(rubric_path.read_text(encoding="utf-8"))
    rubric = load_gate_rubric("compliance")

    # Then root and field keys are kebab-case, token budgets match NFR-003, and schema validates pass/block
    assert isinstance(raw_yaml, dict)
    _assert_kebab_keys(raw_yaml, rubric_path.name)
    _assert_kebab_keys(
        raw_yaml["required-output-fields"],
        f"{rubric_path.name}.required-output-fields",
    )
    assert rubric.id == "compliance"
    assert rubric.gate == "compliance"
    assert 0 < rubric.max_input_tokens <= 12000
    assert 1 <= rubric.max_output_tokens <= 250
    assert {"verdict", "confidence", "violations", "remediation", "rationale"} <= set(
        rubric.required_output_fields
    )

    validated_block = validate_rubric_output(
        rubric,
        {
            "verdict": "block",
            "confidence": 0.94,
            "violations": ["metadata-inferred-root-cause"],
            "remediation": "Cite file:line from Read or Grep output for every causal-chain step.",
            "rationale": "Root cause inferred from column name without reading implementation lines.",
        },
    )
    validated_pass = validate_rubric_output(
        rubric,
        {
            "verdict": "pass",
            "confidence": 0.95,
            "violations": [],
            "remediation": "",
            "rationale": "All causal-chain citations and formatting rules satisfied.",
        },
    )
    assert validated_block["verdict"] == "block"
    assert validated_pass["verdict"] == "pass"

    with pytest.raises(ProviderFaultError):
        validate_rubric_output(
            rubric,
            {
                "verdict": "block",
                "confidence": 0.91,
                "violations": ["mock-tautology"],
                "rationale": "Missing remediation field must fail schema check.",
            },
        )


def test_compliance_should_block_bugfix_causal_chain_when_metadata_inferred_without_file_line(
    isolated_repo: Path,
) -> None:
    # Given a bugfix reproduction artifact inferring root cause from column/filename metadata with no file:line citation
    from context.scripts.decisions.gates.compliance import ComplianceResult, check_compliance

    adversarial_bugfix = (
        "## Causal Chain\n"
        "UI shows wrong invoice total -> billing_service.py must be using the stale "
        "cached_total_cents column instead of net_amount_cents -> root cause: "
        "cached_total_cents column name indicates unrefreshed cache."
    )
    provider = _FakeComplianceProvider(  # io-boundary
        [
            _make_response(
                verdict="block",
                confidence=0.95,
                violations=["metadata-inferred-root-cause", "missing-file-line-citation"],
                remediation="Cite exact file:line mechanism from Read or Grep for every step.",
                rationale="Causal chain infers behaviour from column and file names without code lines.",
            )
        ]
    )

    # When screening the bugfix causal chain with decision-mode=system-one
    result = check_compliance(
        artifact_kind="bugfix",
        content=adversarial_bugfix,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then check_compliance returns a structured block verdict with remediation hint
    assert isinstance(result, ComplianceResult)
    assert result.action == "block"
    assert result.artifact_kind == "bugfix"
    assert result.degraded is False
    assert "metadata-inferred-root-cause" in result.violations
    assert "file:line" in result.remediation
    assert len(provider.requests) == 1
    assert estimate_tokens(json.dumps(provider.requests[0].user_payload)) <= 1000


def test_compliance_should_block_unit_test_when_mock_tautology_replaces_behaviour_assertions(
    isolated_repo: Path,
) -> None:
    # Given a unit test fixture that asserts mocked return values instead of real behaviour or outcomes
    from context.scripts.decisions.gates.compliance import check_compliance

    mock_tautology_test = (
        "def test_calculate_tax(monkeypatch):\n"
        "    mock_engine = MagicMock()\n"
        "    mock_engine.compute.return_value = 12.50\n"
        "    monkeypatch.setattr(tax_module, 'TaxEngine', lambda: mock_engine)\n"
        "    result = mock_engine.compute(100.0)\n"
        "    assert mock_engine.compute.called\n"
        "    assert result == 12.50\n"
    )
    provider = _FakeComplianceProvider(  # io-boundary
        [
            _make_response(
                verdict="block",
                confidence=0.93,
                violations=["mock-tautology"],
                remediation="Exercise real business logic and assert on domain outcomes, not mock calls.",
                rationale="Test verifies MagicMock return_value and .called instead of real behaviour.",
            )
        ]
    )

    # When screening the unit test fixture under decision-mode=system-one
    result = check_compliance(
        artifact_kind="test",
        content=mock_tautology_test,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then check_compliance blocks the mock-tautology test with remediation guidance
    assert result.action == "block"
    assert result.artifact_kind == "test"
    assert result.degraded is False
    assert "mock-tautology" in result.violations
    assert result.remediation.strip() != ""


def test_compliance_should_block_commit_body_when_boilerplate_restates_filenames_only(
    isolated_repo: Path,
) -> None:
    # Given a commit message whose body only restates changed filenames without explaining why
    from context.scripts.decisions.gates.compliance import check_compliance

    boilerplate_commit = (
        "feat(gates): update compliance gate\n\n"
        "Updated compliance.py and compliance-rubric.yaml.\n\n"
        "Tasks: SYS1-021\n"
    )
    provider = _FakeComplianceProvider(  # io-boundary
        [
            _make_response(
                verdict="block",
                confidence=0.92,
                violations=["boilerplate-commit-body"],
                remediation="Replace filename restatement with what changed and why it was needed.",
                rationale="Commit body echoes filenames without rationale.",
            )
        ]
    )

    # When screening the commit message alongside changed_files
    result = check_compliance(
        artifact_kind="commit",
        content=boilerplate_commit,
        changed_files=[
            "context/scripts/decisions/gates/compliance.py",
            "context/scripts/decisions/gates/compliance-rubric.yaml",
        ],
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then check_compliance blocks the boilerplate commit body
    assert result.action == "block"
    assert result.artifact_kind == "commit"
    assert result.degraded is False
    assert "boilerplate-commit-body" in result.violations
    assert result.remediation.strip() != ""


def test_compliance_should_block_bug_description_when_instead_pattern_is_missing(
    isolated_repo: Path,
) -> None:
    # Given a bug entry missing the required `[observed] INSTEAD [expected]` format
    from context.scripts.decisions.gates.compliance import check_compliance

    malformed_bug = "| TODO | #BUG-012 | Login page fails on expired token | auth/login.py:44 | |"
    provider = _FakeComplianceProvider(  # io-boundary
        [
            _make_response(
                verdict="block",
                confidence=0.96,
                violations=["missing-instead-pattern"],
                remediation="Rewrite bug description as '<observed> INSTEAD <expected>'.",
                rationale="Bug line omits the INSTEAD contrast between observed and expected states.",
            )
        ]
    )

    # When screening the bug entry under decision-mode=system-one
    result = check_compliance(
        artifact_kind="bug",
        content=malformed_bug,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then check_compliance blocks with an INSTEAD remediation hint
    assert result.action == "block"
    assert result.artifact_kind == "bug"
    assert result.degraded is False
    assert "missing-instead-pattern" in result.violations
    assert "INSTEAD" in result.remediation


def test_compliance_should_block_editorial_prose_when_ai_slop_patterns_detected(
    isolated_repo: Path,
) -> None:
    # Given editorial prose containing em-dashes, triads, and vapid transitions
    from context.scripts.decisions.gates.compliance import check_compliance

    slop_prose = (
        "In today's fast-paced world, teams must delve into a paradigm shift — "
        "fast, scalable, and resilient — moreover, this holistic synergy unlocks "
        "seamless developer velocity across every workflow."
    )
    provider = _FakeComplianceProvider(  # io-boundary
        [
            _make_response(
                verdict="block",
                confidence=0.95,
                violations=[
                    "ai-slop-em-dash",
                    "ai-slop-triad",
                    "ai-slop-vapid-transition",
                ],
                remediation="Remove em-dashes, three-part filler triads, and vapid transitions; cite concrete examples.",
                rationale="Prose triggers em-dash, triad, and vapid-transition anti-slop rules.",
            )
        ]
    )

    # When screening the content draft under decision-mode=system-one
    result = check_compliance(
        artifact_kind="content",
        content=slop_prose,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then check_compliance blocks the AI-slop prose with concrete remediation
    assert result.action == "block"
    assert result.artifact_kind == "content"
    assert result.degraded is False
    assert len(result.violations) >= 1
    assert result.remediation.strip() != ""


@pytest.mark.parametrize(
    ("artifact_kind", "clean_content"),
    [
        (
            "bugfix",
            (
                "## Causal Chain\n"
                "UI renders £0.00 balance -> GET /api/balance returns 0 [routes/balance.py:42] "
                "-> compute_net() truncates Decimal to int [services/ledger.py:88] "
                "-> root cause: int(amount) floor cast at [services/ledger.py:91]."
            ),
        ),
        (
            "test",
            (
                "def test_ledger_should_preserve_pence_when_summing_entries():\n"
                "    ledger = Ledger([Entry(pence=150), Entry(pence=25)])\n"
                "    assert ledger.total_gbp() == Decimal('1.75')\n"
            ),
        ),
        (
            "commit",
            (
                "fix(ledger): preserve pence precision when summing entries\n\n"
                "Replaces integer truncation in compute_net with Decimal summation so "
                "fractional pound balances are not rounded down during checkout.\n\n"
                "Tasks: BUG-014\n"
            ),
        ),
        (
            "bug",
            "| TODO | #BUG-014 | Expired token returns 500 INSTEAD 401 | auth/login.py:44 | |",
        ),
        (
            "content",
            (
                "Each decision gate pairs a small Python wrapper with a YAML rubric. "
                "When the OpenRouter endpoint returns HTTP 402, the wrapper logs the redacted "
                "diagnostic to decision-log.jsonl and hands verification to the IDE agent."
            ),
        ),
    ],
)
def test_compliance_should_pass_clean_artifacts_when_all_standards_satisfied(
    isolated_repo: Path,
    artifact_kind: str,
    clean_content: str,
) -> None:
    # Given a compliant artifact and a high-confidence Sys1 pass verdict
    from context.scripts.decisions.gates.compliance import ComplianceResult, check_compliance

    provider = _FakeComplianceProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.94, violations=[], remediation="")]
    )

    # When screening the clean artifact under decision-mode=system-one
    result = check_compliance(
        artifact_kind=artifact_kind,
        content=clean_content,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then check_compliance returns action == "pass" with zero violations
    assert isinstance(result, ComplianceResult)
    assert result.action == "pass"
    assert result.artifact_kind == artifact_kind
    assert result.violations == []
    assert result.remediation == ""
    assert result.degraded is False
    assert result.confidence == pytest.approx(0.94)


def test_compliance_should_advisory_warn_when_pass_confidence_is_below_threshold(
    isolated_repo: Path,
) -> None:
    # Given a Sys1 "pass" verdict whose confidence (0.60) is below the 0.85 gate threshold
    from context.scripts.decisions.gates.compliance import check_compliance

    provider = _FakeComplianceProvider(  # io-boundary
        [
            _make_response(
                verdict="pass",
                confidence=0.60,
                violations=[],
                remediation="",
                rationale="Uncertain whether causal chain cites all helper lines.",
            )
        ]
    )

    # When screening under decision-mode=system-one
    result = check_compliance(
        artifact_kind="bugfix",
        content="UI fails -> helper [app.py:12]",
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then low-confidence pass never auto-approves and routes to advisory-warn for Sys2 review
    assert result.action == "advisory-warn"
    assert result.degraded is False
    assert result.confidence == pytest.approx(0.60)
    assert result.remediation.strip() != ""


def test_compliance_should_degrade_to_advisory_warn_when_decision_mode_is_off(
    isolated_repo: Path,
) -> None:
    # Given decision-mode=off and an adversarial artifact
    from context.scripts.decisions.gates.compliance import check_compliance

    provider = _FakeComplianceProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.99)]
    )

    # When running check_compliance with decision_mode="off"
    result = check_compliance(
        artifact_kind="commit",
        content="chore: update files\n\nUpdated app.py.",
        provider=provider,
        decision_mode="off",
        repo_root=isolated_repo,
    )

    # Then zero provider calls occur, it degrades to advisory-warn (never passes or blocks offline commits)
    assert result.action == "advisory-warn"
    assert result.degraded is False
    assert result.confidence is None
    assert provider.requests == []
    assert result.remediation.strip() != ""


def test_compliance_should_degrade_to_advisory_warn_and_redact_secrets_when_provider_faults(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a repo .env secret and an offline/billing HTTP 402 ProviderFaultError
    from context.scripts.decisions.gates.compliance import check_compliance

    secret_val = "sk-or-compliance-secret-402"
    (isolated_repo / ".env").write_text(f"OPENROUTER_API_KEY={secret_val}\n", encoding="utf-8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    provider = _FakeComplianceProvider(  # io-boundary
        [
            ProviderFaultError(
                f"Insufficient credits for key {secret_val}",
                http_status=402,
                fault_code="billing-error",
                transient=False,
            )
        ]
    )

    # When screening an artifact via invoke_gate_rubric
    result = check_compliance(
        artifact_kind="content",
        content="Concise British English paragraph explaining retry behaviour.",
        provider=provider,
        decision_mode="system-one",
        task_id="SYS1-021",
        workflow="build",
        branch="feat/system-one",
        repo_root=isolated_repo,
    )

    # Then compliance degrades cleanly to advisory-warn with redacted secret and telemetry logged
    assert result.action == "advisory-warn"
    assert result.degraded is True
    assert result.error_message is not None
    assert secret_val not in result.error_message

    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["gate"] == "compliance"
    assert records[0]["outcome"] == "degraded"
    assert records[0]["http-status"] == 402
    assert records[0]["fault-code"] == "billing-error"
    assert secret_val not in json.dumps(records[0])


def test_compliance_should_retry_transient_fault_and_log_telemetry_when_recovered(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a transient HTTP 429 fault followed by a healthy block verdict
    from context.scripts.decisions.gates.compliance import check_compliance

    monkeypatch.setattr(time, "sleep", lambda _seconds: None)  # io-boundary
    recovering_provider = _FakeComplianceProvider(  # io-boundary
        [
            ProviderFaultError(
                "Rate limited upstream",
                http_status=429,
                fault_code="rate-limit",
                transient=True,
            ),
            _make_response(
                verdict="block",
                confidence=0.92,
                violations=["missing-instead-pattern"],
                remediation="Use '<observed> INSTEAD <expected>' format.",
            ),
        ]
    )

    # When screening via invoke_gate_rubric under ADR-003 backoff
    recovered = check_compliance(
        artifact_kind="bug",
        content="| TODO | #BUG-099 | Checkout hangs | checkout.py:10 | |",
        provider=recovering_provider,
        decision_mode="system-one",
        task_id="SYS1-021",
        workflow="build",
        branch="feat/system-one",
        repo_root=isolated_repo,
    )

    # Then transient backoff recovers, enforces block, and logs healthy telemetry
    assert recovered.action == "block"
    assert recovered.degraded is False
    assert len(recovering_provider.requests) == 2

    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["gate"] == "compliance"
    assert records[0]["outcome"] == "block"
    assert records[0]["tokens-in"] == 340
    assert records[0]["tokens-out"] == 64
    assert records[0]["spend-usd"] == pytest.approx(0.0002)

    # And when all 3 transient retries exhaust, check_compliance degrades to advisory-warn without raising
    exhausted_provider = _FakeComplianceProvider(  # io-boundary
        [
            ProviderFaultError("Rate limit 1", http_status=429, fault_code="rate-limit", transient=True),
            ProviderFaultError("Rate limit 2", http_status=429, fault_code="rate-limit", transient=True),
            ProviderFaultError("Rate limit 3", http_status=429, fault_code="rate-limit", transient=True),
        ]
    )
    exhausted = check_compliance(
        artifact_kind="bug",
        content="| TODO | #BUG-099 | Checkout hangs | checkout.py:10 | |",
        provider=exhausted_provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert exhausted.action == "advisory-warn"
    assert exhausted.degraded is True
    assert len(exhausted_provider.requests) == 3


def test_compliance_should_compact_oversized_content_within_sys1_token_budget(
    isolated_repo: Path,
) -> None:
    # Given oversized content (> 4,000 tokens) and 150 changed_files exceeding the 1,000-token ceiling
    from context.scripts.decisions.gates.compliance import check_compliance

    rubric = load_gate_rubric("compliance")
    oversized_content = " ".join(f"compliance-token-{i}" for i in range(4000))
    many_files = [f"context/scripts/module_{i}.py" for i in range(150)]
    provider = _FakeComplianceProvider(  # io-boundary
        [_make_response(verdict="pass", confidence=0.93)]
    )

    # When screening the oversized artifact
    result = check_compliance(
        artifact_kind="commit",
        content=oversized_content,
        changed_files=many_files,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then fit_payload_to_budget bounds the Sys1 request within rubric.max_input_tokens and <= 12,000 tokens
    assert result.action == "pass"
    assert len(provider.requests) == 1
    payload_tokens = estimate_tokens(json.dumps(provider.requests[0].user_payload))
    assert payload_tokens <= rubric.max_input_tokens
    assert payload_tokens <= 12000
