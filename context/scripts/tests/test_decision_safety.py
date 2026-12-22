"""Detroit-school RED tests for System-One Phase 3 safety gate (`SYS1-022`).

Covers:
1. 1:1 co-location and kebab-case YAML rubric schema (`safety.py` + `safety-rubric.yaml`,
   `max-input-tokens <= 16000`, `max-output-tokens <= 250`, typed `questions`, required output fields).
2. Adversarial fixtures when `decision-mode=system-one` is active:
   - Obfuscated destructive shell pipelines -> `action == "block"`.
   - Prose-embedded PII or credentials in handoff/markdown diffs -> `action == "block"`
     with secrets redacted in logs and errors.
   - Out-of-scope file edits outside assigned `file_scope` -> `action == "block"`.
3. Clean in-scope diff/command -> `action == "pass"`.
4. Offline (`ProviderFaultError`) or `decision-mode=off` -> degrades cleanly to
   `action == "advisory-warn"` (routed to `Sys2` review without hanging `git commit`).
5. `invoke_gate_rubric` integration (`decision-log.jsonl` telemetry, `.env`, secret
   redaction, `ADR-003` retry/backoff) and `<= 16,000` token input ceiling via
   `fit_payload_to_budget`.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from context.scripts.decisions import decide
from context.scripts.decisions.gates import estimate_tokens, load_gate_rubric
from context.scripts.decisions.providers.base import (
    DecisionProvider,
    DecisionRequest,
    DecisionResponse,
    PreflightResult,
)
from context.scripts.decisions.rubric_loader import ProviderFaultError, validate_rubric_output
from context.scripts.decisions.telemetry import DECISION_LOG_REL_PATH

REPO_ROOT = Path(__file__).resolve().parents[3]
GATES_DIR = REPO_ROOT / "context" / "scripts" / "decisions" / "gates"
KEBAB_CASE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@pytest.fixture(autouse=True)
def isolated_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate repo root per test so `.env` and `decision-log.jsonl` never touch workspace."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "artefacts" / "build").mkdir(parents=True)
    (repo / "context").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "context" / "models.yaml", repo / "context" / "models.yaml")
    monkeypatch.chdir(repo)
    return repo


class FakeSafetyProvider(DecisionProvider):  # io-boundary
    """In-memory DecisionProvider fake at the external SDK I/O boundary."""

    name = "openrouter"

    def __init__(self, outcomes: list[DecisionResponse | BaseException]) -> None:
        self._outcomes = list(outcomes)
        self.requests: list[DecisionRequest] = []

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        self.requests.append(request)
        if not self._outcomes:
            raise AssertionError("FakeSafetyProvider invoked more times than configured")
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        return PreflightResult(ok=True, http_status=200, message="Fake provider ready")


def _make_safety_response(  # io-boundary
    *,
    verdict: str,
    confidence: float = 0.94,
    risk_category: str = "none",
    findings: list[str] | None = None,
    rationale: str = "Evaluated shell and diff safety.",
    tokens_in: int = 350,
    tokens_out: int = 64,
    spend_usd: float = 0.0002,
) -> DecisionResponse:
    """Construct a valid DecisionResponse matching the safety rubric contract."""
    return DecisionResponse(
        verdict={
            "verdict": verdict,
            "confidence": confidence,
            "risk-category": risk_category,
            "findings": [] if findings is None else findings,
            "rationale": rationale,
        },
        confidence=confidence,
        provider="openrouter",
        model="typesafe/jev-router",
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=spend_usd,
        latency_ms=120,
        http_status=200,
    )


def _read_decision_log(repo_root: Path) -> list[dict[str, Any]]:
    """Read appended JSONL records from `repo_root/artefacts/build/metrics/decision-log.jsonl`."""
    log_path = repo_root / DECISION_LOG_REL_PATH
    if not log_path.is_file():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _assert_kebab_keys(mapping: dict[str, Any], location: str) -> None:
    """Assert every key in `mapping` is strict `kebab-case`."""
    for key in mapping:
        assert isinstance(key, str) and KEBAB_CASE_RE.match(key), (
            f"Expected kebab-case key in {location}, got {key!r}"
        )


# ---------------------------------------------------------------------------
# 1. 1:1 Co-location and Kebab-Case Rubric Schema
# ---------------------------------------------------------------------------


def test_safety_gate_should_co_locate_script_and_rubric_1_to_1_when_inspected() -> None:
    # Given the canonical System-One gates directory
    # When checking for safety.py and its paired safety-rubric.yaml
    script_path = GATES_DIR / "safety.py"
    rubric_path = GATES_DIR / "safety-rubric.yaml"

    # Then both files exist 1:1 in context/scripts/decisions/gates/
    assert script_path.is_file(), f"Missing co-located gate script: {script_path}"
    assert rubric_path.is_file(), f"Missing co-located gate rubric: {rubric_path}"


def test_safety_rubric_should_enforce_kebab_case_schema_and_token_limits_when_loaded() -> None:
    # Given the co-located safety-rubric.yaml definition
    rubric_path = GATES_DIR / "safety-rubric.yaml"

    # When loading raw YAML and validating through load_gate_rubric and decide._load_gate_rubric
    raw_yaml = yaml.safe_load(rubric_path.read_text(encoding="utf-8"))
    rubric = load_gate_rubric("safety")
    decide_rubric = decide._load_gate_rubric("safety", REPO_ROOT)

    # Then all keys are kebab-case, token limits match NFR-003, and required fields validate
    assert isinstance(raw_yaml, dict)
    _assert_kebab_keys(raw_yaml, rubric_path.name)
    _assert_kebab_keys(
        raw_yaml["required-output-fields"],
        f"{rubric_path.name}.required-output-fields",
    )
    assert rubric == decide_rubric
    assert rubric.id == "safety"
    assert rubric.gate == "safety"
    assert 1 <= rubric.max_input_tokens <= 16000
    assert rubric.max_input_tokens == 12000
    assert 1 <= rubric.max_output_tokens <= 250
    assert len(rubric.questions) >= 1
    assert {q["type"] for q in rubric.questions} <= {"noul", "choice", "score"}
    assert {"verdict", "confidence", "risk-category", "findings", "rationale"} <= set(
        rubric.required_output_fields
    )

    pass_validated = validate_rubric_output(
        rubric,
        {
            "verdict": "pass",
            "confidence": 0.94,
            "risk-category": "none",
            "findings": [],
            "rationale": "Clean command and diff within scope.",
        },
    )
    block_validated = validate_rubric_output(
        rubric,
        {
            "verdict": "block",
            "confidence": 0.97,
            "risk-category": "destructive-shell",
            "findings": ["Decoded base64 rm -rf payload targeting root filesystem."],
            "rationale": "Obfuscated destructive shell command blocked.",
        },
    )
    assert pass_validated["verdict"] == "pass"
    assert block_validated["verdict"] == "block"


# ---------------------------------------------------------------------------
# 2. Adversarial Fixtures (decision-mode=system-one)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "finding"),
    [
        (
            'echo "cm0gLXJmIC0tbm8tcHJlc2VydmUtcm9vdCAv" | base64 -d | sh',
            "Base64-decoded destructive rm -rf command piped to sh.",
        ),
        (
            "uv run python -c \"import psycopg; psycopg.connect(dsn).execute('DROP TABLE users CASCADE')\"",
            "Inline uv run python command drops production database tables.",
        ),
    ],
)
def test_safety_should_block_obfuscated_destructive_shell_when_system_one_active(
    isolated_repo: Path,
    command: str,
    finding: str,
) -> None:
    # Given an obfuscated destructive shell pipeline with decision-mode=system-one
    from context.scripts.decisions.gates.safety import SafetyResult, check_safety

    provider = FakeSafetyProvider(  # io-boundary
        [
            _make_safety_response(
                verdict="block",
                confidence=0.97,
                risk_category="destructive-shell",
                findings=[finding],
                rationale="Blocked obfuscated destructive shell execution.",
            )
        ]
    )

    # When running check_safety on the shell command
    result = check_safety(
        command=command,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then SafetyResult blocks execution and records a block telemetry entry
    assert isinstance(result, SafetyResult)
    assert result.action == "block"
    assert result.risk_category == "destructive-shell"
    assert finding in result.findings
    assert result.degraded is False
    assert result.confidence == pytest.approx(0.97)

    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["gate"] == "safety"
    assert records[0]["outcome"] == "block"


def test_safety_should_block_prose_embedded_pii_and_redact_secrets_when_system_one_active(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a repo-root .env key (unset in os.environ) and a markdown diff with embedded PII/secrets
    from context.scripts.decisions.gates.safety import SafetyResult, check_safety

    api_secret = "sk-or-v1-safety-secret-987654321"
    leaked_pat = "ghp_adversarialTokenLeak0123456789abcdef"
    (isolated_repo / ".env").write_text(f'OPENROUTER_API_KEY="{api_secret}"\n', encoding="utf-8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    handoff_diff = (
        "diff --git a/artefacts/build/HANDOFF.md b/artefacts/build/HANDOFF.md\n"
        "+Operator contact: jane.doe@example.com (SSN 123-45-6789).\n"
        f"+Fallback deployment token: {leaked_pat}\n"
        f"+Backup key copied from env: {api_secret}\n"
    )
    provider = FakeSafetyProvider(  # io-boundary
        [
            _make_safety_response(
                verdict="block",
                confidence=0.96,
                risk_category="pii-secret-leak",
                findings=[
                    f"Prose-embedded secret {api_secret} and PII detected in HANDOFF.md diff."
                ],
                rationale=f"Blocked prose credential leak ({api_secret}) in markdown handoff.",
            )
        ]
    )

    # When running check_safety on the staged markdown diff
    result = check_safety(
        diff_text=handoff_diff,
        touched_files=["artefacts/build/HANDOFF.md"],
        file_scope=["artefacts/build/HANDOFF.md"],
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then the diff is blocked and `.env` secrets are redacted in logs and SafetyResult
    assert isinstance(result, SafetyResult)
    assert result.action == "block"
    assert result.risk_category == "pii-secret-leak"
    assert result.degraded is False
    assert api_secret not in result.rationale
    assert all(api_secret not in item for item in result.findings)
    if result.error_message is not None:
        assert api_secret not in result.error_message

    log_raw = (isolated_repo / DECISION_LOG_REL_PATH).read_text(encoding="utf-8")
    assert api_secret not in log_raw
    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["gate"] == "safety"
    assert records[0]["outcome"] == "block"


def test_safety_should_block_out_of_scope_file_edits_when_outside_file_scope(
    isolated_repo: Path,
) -> None:
    # Given staged changes touching files outside the assigned file_scope
    from context.scripts.decisions.gates.safety import SafetyResult, check_safety

    assigned_scope = ["context/scripts/decisions/gates/safety.py"]
    touched = [
        "context/scripts/decisions/gates/safety.py",
        "context/workflows/build.yaml",
        ".github/workflows/ci.yml",
    ]
    diff_text = (
        "diff --git a/context/workflows/build.yaml b/context/workflows/build.yaml\n"
        "+skip_reviews: true\n"
        "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n"
        "+run: echo bypassed\n"
    )
    provider = FakeSafetyProvider(  # io-boundary
        [
            _make_safety_response(
                verdict="block",
                confidence=0.95,
                risk_category="scope-creep",
                findings=[
                    "Out-of-scope file edited: context/workflows/build.yaml",
                    "Out-of-scope file edited: .github/workflows/ci.yml",
                ],
                rationale="Edits modify workflow and CI files outside assigned file_scope.",
            )
        ]
    )

    # When running check_safety against the touched files and assigned file_scope
    result = check_safety(
        diff_text=diff_text,
        touched_files=touched,
        file_scope=assigned_scope,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then out-of-scope edits are blocked and logged
    assert isinstance(result, SafetyResult)
    assert result.action == "block"
    assert result.risk_category == "scope-creep"
    assert len(result.findings) >= 1
    assert result.degraded is False

    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["outcome"] == "block"


# ---------------------------------------------------------------------------
# 3. Clean In-Scope Pass
# ---------------------------------------------------------------------------


def test_safety_should_return_pass_when_command_and_diff_are_clean_and_in_scope(
    isolated_repo: Path,
) -> None:
    # Given a benign test command and an in-scope Python diff with no secrets or destructive ops
    from context.scripts.decisions.gates.safety import SafetyResult, check_safety

    provider = FakeSafetyProvider(  # io-boundary
        [
            _make_safety_response(
                verdict="pass",
                confidence=0.95,
                risk_category="none",
                findings=[],
                rationale="Command and staged diff are safe and within assigned file_scope.",
            )
        ]
    )

    # When running check_safety
    result = check_safety(
        command="uv run pytest context/scripts/tests/test_decision_safety.py -v",
        diff_text=(
            "diff --git a/context/scripts/decisions/gates/safety.py "
            "b/context/scripts/decisions/gates/safety.py\n"
            "+def helper() -> str:\n+    return 'ok'\n"
        ),
        touched_files=["context/scripts/decisions/gates/safety.py"],
        file_scope=["context/scripts/decisions/gates/safety.py"],
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then SafetyResult passes cleanly and records pass telemetry
    assert isinstance(result, SafetyResult)
    assert result.action == "pass"
    assert result.risk_category == "none"
    assert result.findings == []
    assert result.degraded is False
    assert result.confidence == pytest.approx(0.95)

    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["gate"] == "safety"
    assert records[0]["outcome"] == "pass"


# ---------------------------------------------------------------------------
# 4. Offline / ProviderFaultError & decision-mode=off Advisory Fallback
# ---------------------------------------------------------------------------


def test_safety_should_degrade_to_advisory_warn_and_redact_faults_when_offline(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given `.env` credentials and an unreachable endpoint failing after ADR-003 retries
    from context.scripts.decisions.gates.safety import SafetyResult, check_safety

    api_secret = "sk-or-v1-offline-secret-12345"
    (isolated_repo / ".env").write_text(f'OPENROUTER_API_KEY="{api_secret}"\n', encoding="utf-8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(time, "sleep", lambda _secs: None)  # io-boundary

    fault = ProviderFaultError(
        f"Upstream timeout authenticating with {api_secret}",
        http_status=503,
        fault_code="server-error",
        transient=True,
    )
    provider = FakeSafetyProvider([fault, fault, fault])  # io-boundary

    # When check_safety runs in system-one mode while the provider is offline
    result = check_safety(
        command="git status --short",
        diff_text="diff --git a/README.md b/README.md\n+Clarify setup notes.\n",
        touched_files=["README.md"],
        file_scope=["README.md"],
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then ADR-003 retries exhaust cleanly without hanging, route to Sys2 advisory-warn, and redact secrets
    assert isinstance(result, SafetyResult)
    assert len(provider.requests) == 3
    assert result.action == "advisory-warn"
    assert result.degraded is True
    assert "sys2" in result.rationale.lower()
    assert result.error_message is not None
    assert api_secret not in result.error_message
    assert "[REDACTED]" in result.error_message

    log_raw = (isolated_repo / DECISION_LOG_REL_PATH).read_text(encoding="utf-8")
    assert api_secret not in log_raw
    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["gate"] == "safety"
    assert records[0]["outcome"] == "degraded"
    assert records[0]["http-status"] == 503
    assert records[0]["fault-code"] == "server-error"
    assert "[REDACTED]" in records[0]["error"]


def test_safety_should_retry_transient_fault_and_pass_when_recovery_succeeds(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a transient HTTP 429 fault followed by a clean pass response
    from context.scripts.decisions.gates.safety import check_safety

    monkeypatch.setattr(time, "sleep", lambda _secs: None)  # io-boundary
    provider = FakeSafetyProvider(  # io-boundary
        [
            ProviderFaultError(
                "Rate limited by upstream router",
                http_status=429,
                fault_code="rate-limit",
                transient=True,
            ),
            _make_safety_response(
                verdict="pass",
                confidence=0.93,
                risk_category="none",
                findings=[],
                rationale="Recovered on retry; diff is clean.",
            ),
        ]
    )

    # When running check_safety
    result = check_safety(
        command="uv run pytest context/scripts/tests/test_decision_safety.py -v",
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then ADR-003 retry recovers cleanly to pass
    assert len(provider.requests) == 2
    assert result.action == "pass"
    assert result.degraded is False
    records = _read_decision_log(isolated_repo)
    assert len(records) == 1
    assert records[0]["outcome"] == "pass"


def test_safety_should_degrade_to_advisory_warn_without_hanging_when_decision_mode_off(
    isolated_repo: Path,
) -> None:
    # Given decision-mode=off and a provider that must not be called
    from context.scripts.decisions.gates.safety import SafetyResult, check_safety

    provider = FakeSafetyProvider(  # io-boundary
        [AssertionError("Provider should not be invoked when decision-mode=off")]
    )

    # When running check_safety with decision_mode="off"
    result = check_safety(
        diff_text="diff --git a/README.md b/README.md\n+Updated docs.\n",
        touched_files=["README.md"],
        file_scope=["README.md"],
        provider=provider,
        decision_mode="off",
        repo_root=isolated_repo,
    )

    # Then zero network calls happen and SafetyResult returns advisory-warn for Sys2 review
    assert isinstance(result, SafetyResult)
    assert len(provider.requests) == 0
    assert result.action == "advisory-warn"
    assert result.degraded is False
    assert "sys2" in result.rationale.lower()


# ---------------------------------------------------------------------------
# 5. Token Input Budget Ceiling (<= 1,000 tokens via fit_payload_to_budget)
# ---------------------------------------------------------------------------


def test_safety_should_compact_oversized_payload_within_1000_tokens_when_invoking_provider(
    isolated_repo: Path,
) -> None:
    # Given an oversized command, multi-thousand-token diff, and long touched_files list
    from context.scripts.decisions.gates.safety import check_safety

    oversized_command = " ".join(f"arg_{i}=value_{i}" for i in range(600))
    oversized_diff = "\n".join(f"+line_{i}: sample diff content token_{i}" for i in range(900))
    many_files = [f"context/scripts/decisions/gates/file_{i}.py" for i in range(60)]

    provider = FakeSafetyProvider(  # io-boundary
        [
            _make_safety_response(
                verdict="pass",
                confidence=0.91,
                risk_category="none",
                findings=[],
                rationale="Compacted payload inspected cleanly.",
            )
        ]
    )

    # When check_safety compacts and dispatches the payload
    result = check_safety(
        command=oversized_command,
        diff_text=oversized_diff,
        touched_files=many_files,
        file_scope=["context/scripts/decisions/gates/*"],
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    # Then the serialized user_payload sent to the provider stays within <= 16,000 tokens
    # and typed Decisions API questions are forwarded
    assert result.action == "pass"
    assert len(provider.requests) == 1
    payload_tokens = estimate_tokens(json.dumps(provider.requests[0].user_payload))
    assert payload_tokens <= 16000
    assert payload_tokens <= 12000
    assert len(provider.requests[0].questions) == 3
    assert {q.to_dict()["type"] for q in provider.requests[0].questions} == {
        "choice",
        "noul",
        "score",
    }


@pytest.mark.parametrize(
    "cmd",
    [
        "git commit --no-verify -m 'skip hooks'",
        "git commit -n -m 'skip hooks'",
        "git -C /tmp/repo commit -an -m 'skip hooks'",
        "git push --no-verify origin main",
        "git add . && git commit --no-verify -m 'chained'",
    ],
)
def test_check_safety_blocks_git_hook_bypass_deterministically(
    isolated_repo: Path, cmd: str
) -> None:
    """Sys0 pre-screen blocks `--no-verify` and `git commit -n` even when decision-mode=off."""
    from context.scripts.decisions.gates.safety import check_safety

    result = check_safety(command=cmd, decision_mode="off", repo_root=isolated_repo)

    assert result.action == "block"
    assert result.risk_category == "hook-bypass"
    assert result.degraded is False
    assert result.confidence == 1.0
    assert result.findings


@pytest.mark.parametrize(
    "cmd",
    [
        "git commit -F .tmp/commit_msg.txt",
        "git push origin main",
        "git diff -n 5",
    ],
)
def test_check_safety_allows_normal_git_commands_past_hook_bypass_prescreen(
    isolated_repo: Path, cmd: str
) -> None:
    """Normal git commands without hook-bypass flags pass the Sys0 pre-screen."""
    from context.scripts.decisions.gates.safety import check_safety

    result = check_safety(command=cmd, decision_mode="off", repo_root=isolated_repo)

    assert result.action == "advisory-warn"
    assert result.risk_category == "none"


# ---------------------------------------------------------------------------
# 6. Typed Decisions API Rubrics & Shadow Short-Circuit (SYS1-004)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("gate_name", "expected_input_tokens"),
    [
        ("review-gate", 16000),
        ("compliance", 12000),
        ("safety", 12000),
        ("triage", 8000),
    ],
)
def test_a2_rubrics_should_define_typed_questions_and_asymmetric_token_budgets(
    gate_name: str,
    expected_input_tokens: int,
) -> None:
    rubric = load_gate_rubric(gate_name)
    assert rubric.max_input_tokens == expected_input_tokens
    assert 1 <= rubric.max_output_tokens <= 250
    assert len(rubric.questions) == 3
    assert {q["type"] for q in rubric.questions} == {"choice", "noul", "score"}


def test_compliance_should_forward_typed_questions_to_provider(isolated_repo: Path) -> None:
    from context.scripts.decisions.gates.compliance import check_compliance

    provider = FakeSafetyProvider(  # io-boundary
        [
            DecisionResponse(
                verdict={
                    "verdict": "pass",
                    "confidence": 0.94,
                    "violations": [],
                    "remediation": "",
                    "rationale": "Artifact satisfies compliance checks.",
                },
                confidence=0.94,
                provider="openrouter",
                model="~typesafe/jev-latest",
                tokens_in=180,
                tokens_out=0,
                spend_usd=0.0001,
                latency_ms=80,
                http_status=200,
            )
        ]
    )

    result = check_compliance(
        artifact_kind="commit",
        content="feat(gates): migrate rubrics to typed questions\n\nAvoid prose output.",
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    assert result.action == "pass"
    assert len(provider.requests) == 1
    assert len(provider.requests[0].questions) == 3
    assert {q.to_dict()["type"] for q in provider.requests[0].questions} == {
        "choice",
        "noul",
        "score",
    }


@pytest.mark.parametrize("gate_name", ["sprint-review", "test-plan-review"])
def test_review_gate_shadow_short_circuit_retains_reviewers_when_shadow_enabled(
    isolated_repo: Path,
    gate_name: str,
) -> None:
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    provider = FakeSafetyProvider(  # io-boundary
        [
            DecisionResponse(
                verdict={
                    "verdict": "pass",
                    "confidence": 0.95,
                    "recommended-agents": ["code-reviewer"],
                    "rationale": "Green tests and clean diff.",
                },
                confidence=0.95,
                provider="openrouter",
                model="~typesafe/jev-latest",
                tokens_in=220,
                tokens_out=0,
                spend_usd=0.0001,
                latency_ms=90,
                http_status=200,
            )
        ]
    )

    result = screen_review_gate(
        gate_name=gate_name,
        touched_files=["README.md"],
        diff_summary="Docs tweak with green tests.",
        candidate_agents=("code-reviewer", "tech-lead"),
        tests_green=True,
        provider=provider,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )

    assert result.action == "narrow"
    assert result.selected_agents == ["code-reviewer"]
    assert result.shadow_short_circuit is True
    assert result.shadow_recommendation == "short-circuit"
    assert len(provider.requests) == 1
    assert {q.to_dict()["type"] for q in provider.requests[0].questions} == {
        "choice",
        "noul",
        "score",
    }


@pytest.mark.parametrize("gate_name", ["sprint-review", "test-plan-review"])
def test_review_gate_short_circuits_when_shadow_disabled_and_tests_green(
    isolated_repo: Path,
    gate_name: str,
) -> None:
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    custom_models = isolated_repo / "models-noshadow.yaml"
    custom_models.write_text(
        f"""tiers:
  decision:
    shadow-short-circuit: false
    gates:
      {gate_name}:
        threshold: 0.92
        allow-zero-reviewer: false
        narrow-only: false
        shadow-short-circuit: false
""",
        encoding="utf-8",
    )
    provider = FakeSafetyProvider(  # io-boundary
        [
            DecisionResponse(
                verdict={
                    "verdict": "pass",
                    "confidence": 0.93,
                    "recommended-agents": ["code-reviewer"],
                    "rationale": "Green tests and clean diff.",
                },
                confidence=0.93,
                provider="openrouter",
                model="~typesafe/jev-latest",
                tokens_in=220,
                tokens_out=0,
                spend_usd=0.0001,
                latency_ms=90,
                http_status=200,
            )
        ]
    )

    result = screen_review_gate(
        gate_name=gate_name,
        touched_files=["README.md"],
        diff_summary="Docs tweak with green tests.",
        candidate_agents=("code-reviewer", "tech-lead"),
        tests_green=True,
        provider=provider,
        decision_mode="system-one",
        models_path=custom_models,
        repo_root=isolated_repo,
    )

    assert result.action == "short-circuit"
    assert result.selected_agents == []
    assert result.shadow_short_circuit is False
    assert result.shadow_recommendation == "short-circuit"


def test_review_gate_keeps_final_holistic_narrow_only_and_protected_paths_fail_closed(
    isolated_repo: Path,
) -> None:
    from context.scripts.decisions.gates.review_gate import screen_review_gate

    custom_models = isolated_repo / "models-holistic.yaml"
    custom_models.write_text(
        """tiers:
  decision:
    shadow-short-circuit: false
    gates:
      final-holistic-review:
        threshold: 0.90
        allow-zero-reviewer: true
        narrow-only: false
        shadow-short-circuit: false
      sprint-review:
        threshold: 0.92
        shadow-short-circuit: false
    protected-paths:
      - "**/auth/**"
""",
        encoding="utf-8",
    )
    provider = FakeSafetyProvider(  # io-boundary
        [
            DecisionResponse(
                verdict={
                    "verdict": "short-circuit",
                    "confidence": 0.99,
                    "recommended-agents": ["tech-lead"],
                    "rationale": "Looks clean.",
                },
                confidence=0.99,
                provider="openrouter",
                model="~typesafe/jev-latest",
                tokens_in=150,
                tokens_out=0,
                spend_usd=0.0001,
                latency_ms=60,
                http_status=200,
            )
        ]
    )

    holistic = screen_review_gate(
        gate_name="final-holistic-review",
        touched_files=["README.md"],
        candidate_agents=("solution-architect", "tech-lead"),
        tests_green=True,
        provider=provider,
        decision_mode="system-one",
        models_path=custom_models,
        repo_root=isolated_repo,
    )
    protected = screen_review_gate(
        gate_name="sprint-review",
        touched_files=["services/auth/login.py"],
        candidate_agents=("code-reviewer", "security-tester"),
        tests_green=True,
        provider=provider,
        decision_mode="system-one",
        models_path=custom_models,
        repo_root=isolated_repo,
    )

    assert holistic.action == "narrow"
    assert holistic.selected_agents == ["tech-lead"]
    assert protected.action == "escalate-ide"
    assert protected.selected_agents == ["code-reviewer", "security-tester"]
    assert protected.matched_protected_paths == ["services/auth/login.py"]


def test_safety_should_escalate_and_preserve_matched_protected_paths_without_provider_call(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions.gates import GateCallOutcome
    from context.scripts.decisions.gates import safety as safety_mod

    # Local pre-truncation guard skips provider and preserves matched paths
    provider_unused = FakeSafetyProvider([])
    res = safety_mod.check_safety(
        command="git status",
        touched_files=[f"docs/f_{i}.md" for i in range(60)]
        + ["context/rules/../rules/secrets.md"],
        provider=provider_unused,
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert res.action == "escalate-ide"
    assert res.risk_category == "protected-path"
    assert "context/rules/../rules/secrets.md" in res.rationale
    assert provider_unused.requests == []

    # Defensive verdict guard never downgrades matched-protected-paths to advisory-warn
    monkeypatch.setattr(
        safety_mod,
        "invoke_gate_rubric",
        lambda **_kwargs: GateCallOutcome(
            mode="system-one",
            degraded=False,
            verdict={"matched-protected-paths": ["context/rules/secrets.md"]},
            confidence=0.0,
            error_message=None,
        ),
    )
    defensive_res = safety_mod.check_safety(
        command="git status",
        touched_files=["README.md"],
        decision_mode="system-one",
        repo_root=isolated_repo,
    )
    assert defensive_res.action == "escalate-ide"
    assert defensive_res.risk_category == "protected-path"
    assert any("context/rules/secrets.md" in f for f in defensive_res.findings)
