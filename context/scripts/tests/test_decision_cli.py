"""Detroit-school RED tests for telemetry.py and decide.py CLI (SYS1-007).

Covers:
1. telemetry.py append-only kebab-case JSONL writer and secret redaction.
2. decide.py bounded exponential backoff on transient faults (429/503/timeout)
   and immediate verbatim error surfacing with zero retries on hard faults
   (401/402/invalid-schema), with zero .git/.decision-circuit.json creation.
3. decide.py CLI subcommands (evaluate, preflight, status) and decision-mode=off
   zero-spend passthrough.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DECIDE_SCRIPT = REPO_ROOT / "context" / "scripts" / "decisions" / "decide.py"
MODELS_YAML_SRC = REPO_ROOT / "context" / "models.yaml"

REQUIRED_TELEMETRY_KEYS = {
    "ts",
    "branch",
    "task-id",
    "workflow",
    "gate",
    "provider",
    "model",
    "tokens-in",
    "tokens-out",
    "spend-usd",
    "latency-ms",
    "confidence",
    "http-status",
    "outcome",
}

ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")


class FakeProvider:  # io-boundary
    """In-memory fake DecisionProvider at the external SDK I/O boundary."""

    def __init__(
        self,
        outcomes: list[Any] | None = None,
        preflight_result: tuple[bool, int | None, str] = (True, 200, "OpenRouter key valid"),
        name: str = "openrouter",
    ) -> None:
        self.name = name
        self._outcomes = list(outcomes or [])
        self._preflight_result = preflight_result
        self.calls = 0
        self.preflight_calls = 0
        self.requests: list[Any] = []

    def invoke(self, request: Any) -> Any:
        self.calls += 1
        self.requests.append(request)
        if not self._outcomes:
            raise AssertionError("FakeProvider invoked more times than expected")
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def preflight(self, timeout_seconds: float = 5.0) -> tuple[bool, int | None, str]:
        self.preflight_calls += 1
        return self._preflight_result


def _make_response(
    *,
    verdict: dict[str, Any] | None = None,
    confidence: float = 0.94,
    provider: str = "openrouter",
    model: str = "typesafe/jev-latest",
    tokens_in: int = 412,
    tokens_out: int = 68,
    spend_usd: float = 0.0003,
    latency_ms: int = 385,
    http_status: int = 200,
) -> Any:
    from context.scripts.decisions.providers.base import DecisionResponse

    return DecisionResponse(
        verdict=verdict
        or {
            "verdict": "pass",
            "confidence": confidence,
            "recommended-agents": [],
            "rationale": "Low-risk change within calibrated gate threshold.",
        },
        confidence=confidence,
        provider=provider,
        model=model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=spend_usd,
        latency_ms=latency_ms,
        http_status=http_status,
    )


def _make_fault(
    message: str,
    *,
    http_status: int | None = None,
    fault_code: str = "transport-error",
    transient: bool = False,
) -> Exception:
    from context.scripts.decisions.providers.base import ProviderFaultError

    return ProviderFaultError(
        message,
        http_status=http_status,
        fault_code=fault_code,
        transient=transient,
    )


@pytest.fixture
def tmp_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create an isolated repo directory with .git, HANDOFF.md, and context/models.yaml."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "artefacts" / "build").mkdir(parents=True)
    (repo / "artefacts" / "build" / "HANDOFF.md").write_text("# Handoff\nInitial state.\n")
    (repo / "context").mkdir(parents=True)
    shutil.copy2(MODELS_YAML_SRC, repo / "context" / "models.yaml")
    monkeypatch.chdir(repo)
    return repo


def _write_payload(repo: Path, payload: dict[str, Any] | None = None) -> Path:
    payload_file = repo / "payload.json"
    data = payload or {
        "task-id": "SYS1-007",
        "files": ["context/scripts/decisions/decide.py"],
        "summary": "Review unit changes for decision CLI.",
    }
    payload_file.write_text(json.dumps(data))
    return payload_file


# ---------------------------------------------------------------------------
# 1. telemetry.py — Append-only kebab-case JSONL writer
# ---------------------------------------------------------------------------


def test_telemetry_should_append_immutable_kebab_case_jsonl_record_when_called(
    tmp_repo: Path,
) -> None:
    # Given a clean repo without artefacts/build/metrics/decision-log.jsonl
    from context.scripts.decisions import telemetry

    log_path = tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    assert not log_path.exists()

    # When two decision records are appended sequentially
    telemetry.append_record(
        repo_root=tmp_repo,
        branch="feat/system-one",
        task_id="BUILD-001",
        workflow="build",
        gate="tasks-review",
        provider="openrouter",
        model="typesafe/jev-latest",
        tokens_in=412,
        tokens_out=68,
        spend_usd=0.0003,
        latency_ms=385,
        confidence=0.94,
        outcome="short-circuit",
        http_status=200,
    )
    first_snapshot = log_path.read_text()

    telemetry.append_record(
        repo_root=tmp_repo,
        branch="feat/system-one",
        task_id="BUILD-002",
        workflow="build",
        gate="sprint-review",
        provider="openrouter",
        model="typesafe/jev-latest",
        tokens_in=250,
        tokens_out=40,
        spend_usd=0.0002,
        latency_ms=210,
        confidence=0.71,
        outcome="escalate",
        http_status=200,
    )

    # Then two immutable single-line JSONL records exist with all 14 kebab-case fields
    content = log_path.read_text()
    assert content.startswith(first_snapshot)
    lines = [line for line in content.splitlines() if line.strip()]
    assert len(lines) == 2

    first_rec = json.loads(lines[0])
    second_rec = json.loads(lines[1])
    assert REQUIRED_TELEMETRY_KEYS.issubset(first_rec.keys())
    assert REQUIRED_TELEMETRY_KEYS.issubset(second_rec.keys())
    assert ISO_UTC_RE.match(first_rec["ts"])
    assert first_rec["task-id"] == "BUILD-001"
    assert first_rec["tokens-in"] == 412
    assert first_rec["tokens-out"] == 68
    assert first_rec["spend-usd"] == pytest.approx(0.0003)
    assert first_rec["latency-ms"] == 385
    assert first_rec["confidence"] == pytest.approx(0.94)
    assert first_rec["http-status"] == 200
    assert first_rec["outcome"] == "short-circuit"
    assert second_rec["outcome"] == "escalate"


def test_telemetry_should_redact_secrets_and_preserve_fault_fields_when_degraded(
    tmp_repo: Path,
) -> None:
    # Given a degraded record containing an upstream API key in the error message
    from context.scripts.decisions import telemetry

    sentinel = "sk-or-v1-dummy-test-value-987654"

    # When append_record logs the degraded event with optional fault_code and error
    telemetry.append_record(
        repo_root=tmp_repo,
        branch="feat/system-one",
        task_id="SYS1-007",
        workflow="build",
        gate="review-gate",
        provider="openrouter",
        model="typesafe/jev-latest",
        tokens_in=0,
        tokens_out=0,
        spend_usd=0.0,
        latency_ms=115,
        confidence=None,
        outcome="degraded",
        http_status=401,
        fault_code="auth-error",
        error=f"Unauthorized for value {sentinel}",
        secrets=[sentinel],
    )

    # Then the JSONL line preserves fault metadata while redacting every sentinel character
    log_path = tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    raw_text = log_path.read_text()
    assert sentinel not in raw_text
    rec = json.loads(raw_text.strip())
    assert rec["outcome"] == "degraded"
    assert rec["confidence"] is None
    assert rec["http-status"] == 401
    assert rec["fault-code"] == "auth-error"
    assert "Unauthorized for value" in rec["error"]


def test_telemetry_should_reject_invalid_outcome_when_appending(
    tmp_repo: Path,
) -> None:
    # Given an outcome outside the permitted enum
    from context.scripts.decisions import telemetry

    # When append_record is called with an invalid outcome
    # Then a ValueError is raised and no corrupt line is written
    with pytest.raises(ValueError, match="outcome"):
        telemetry.append_record(
            repo_root=tmp_repo,
            branch="feat/system-one",
            task_id="SYS1-007",
            workflow="build",
            gate="review-gate",
            provider="openrouter",
            model="typesafe/jev-latest",
            tokens_in=10,
            tokens_out=5,
            spend_usd=0.0,
            latency_ms=50,
            confidence=0.95,
            outcome="approved",
            http_status=200,
        )

    log_path = tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    assert not log_path.exists()


# ---------------------------------------------------------------------------
# 2. decide.py — Transient Backoff & Hard Fault Handling (ADR-003)
# ---------------------------------------------------------------------------


def test_evaluate_should_retry_with_bounded_backoff_and_succeed_when_transient_429_recovers(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given system-one mode and a provider returning transient 429 twice before succeeding
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo)
    fake = FakeProvider(
        outcomes=[
            _make_fault("HTTP 429 Too Many Requests", http_status=429, fault_code="rate-limit", transient=True),
            _make_fault("HTTP 429 Too Many Requests", http_status=429, fault_code="rate-limit", transient=True),
            _make_response(confidence=0.94, tokens_in=310, tokens_out=45, spend_usd=0.0002),
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When decide.py evaluate runs on tasks-review
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
            "--task-id",
            "SYS1-007",
            "--workflow",
            "build",
        ]
    )

    # Then it retries with bounded positive backoff, succeeds, logs short-circuit, and leaves no circuit file
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "short-circuit"
    assert out["degraded"] is False
    assert out["confidence"] == pytest.approx(0.94)
    assert out["tokens-in"] == 310
    assert out["tokens-out"] == 45
    assert out["spend-usd"] == pytest.approx(0.0002)
    assert fake.calls == 3
    assert len(sleep_delays) == 2
    assert all(0.0 < d <= 10.0 for d in sleep_delays)
    assert sum(sleep_delays) > 0.5
    assert not (tmp_repo / ".git" / ".decision-circuit.json").exists()

    log_lines = (tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().splitlines()
    assert len(log_lines) == 1
    assert json.loads(log_lines[0])["outcome"] == "short-circuit"


def test_evaluate_should_escalate_and_log_degraded_when_transient_503_and_timeout_exhaust_retries(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a provider failing with transient 503 and timeout faults beyond retry-max-attempts (3)
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo)
    handoff_before = (tmp_repo / "artefacts" / "build" / "HANDOFF.md").read_text()
    fake = FakeProvider(
        outcomes=[
            _make_fault("HTTP 503 Service Unavailable", http_status=503, fault_code="server-error", transient=True),
            _make_fault("Request timed out after 10s", http_status=None, fault_code="timeout", transient=True),
            _make_fault("HTTP 503 Service Unavailable", http_status=503, fault_code="server-error", transient=True),
            _make_fault("HTTP 503 Service Unavailable", http_status=503, fault_code="server-error", transient=True),
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When decide.py evaluate executes
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
            "--task-id",
            "SYS1-007",
            "--workflow",
            "build",
        ]
    )

    # Then retries stop at retry-max-attempts (3), action escalates safely, degraded record is logged, and HANDOFF.md is untouched
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["degraded"] is True
    assert out["spend-usd"] == 0.0
    assert "503" in (out["error-message"] or "")
    assert "503" in captured.err
    assert fake.calls == 3
    assert len(sleep_delays) == 2
    assert not (tmp_repo / ".git" / ".decision-circuit.json").exists()
    assert (tmp_repo / "artefacts" / "build" / "HANDOFF.md").read_text() == handoff_before

    rec = json.loads((tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().strip())
    assert rec["outcome"] == "degraded"
    assert rec["confidence"] is None
    assert rec["spend-usd"] == 0.0
    assert rec["http-status"] == 503


def test_evaluate_should_fail_immediately_without_retries_when_hard_401_occurs(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given OPENROUTER_API_KEY in env and a hard HTTP 401 fault that echoes the key
    from context.scripts.decisions import decide

    secret = "sk-or-v1-supersecret999"
    monkeypatch.setenv("OPENROUTER_API_KEY", secret)
    payload_path = _write_payload(tmp_repo)
    fake = FakeProvider(
        outcomes=[
            _make_fault(
                f"Invalid API key provided: {secret}",
                http_status=401,
                fault_code="auth-error",
                transient=False,
            )
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When decide.py evaluate runs
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
            "--task-id",
            "SYS1-007",
            "--workflow",
            "build",
        ]
    )

    # Then zero retries happen, secret is redacted everywhere, degraded 401 is logged, and no circuit file is created
    captured = capsys.readouterr()
    assert rc == 0
    assert fake.calls == 1
    assert sleep_delays == []
    assert secret not in captured.out
    assert secret not in captured.err

    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["degraded"] is True
    assert out["http-status"] == 401
    assert "Invalid API key provided:" in (out["error-message"] or "")
    assert "Invalid API key provided:" in captured.err
    assert not (tmp_repo / ".git" / ".decision-circuit.json").exists()

    raw_log = (tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text()
    assert secret not in raw_log
    rec = json.loads(raw_log.strip())
    assert rec["outcome"] == "degraded"
    assert rec["http-status"] == 401
    assert rec["spend-usd"] == 0.0


def test_evaluate_should_surface_verbatim_402_message_without_retries_when_credits_exhausted(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a hard HTTP 402 Insufficient Credits response from OpenRouter
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo)
    handoff_before = (tmp_repo / "artefacts" / "build" / "HANDOFF.md").read_text()
    verbatim = "Insufficient credits on OpenRouter account"
    fake = FakeProvider(
        outcomes=[
            _make_fault(
                verbatim,
                http_status=402,
                fault_code="insufficient-credits",
                transient=False,
            )
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When decide.py evaluate runs
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
            "--task-id",
            "SYS1-007",
            "--workflow",
            "build",
        ]
    )

    # Then zero retries happen, verbatim 402 error is surfaced, degraded 402 is logged, and HANDOFF.md stays clean
    captured = capsys.readouterr()
    assert rc == 0
    assert fake.calls == 1
    assert sleep_delays == []
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["degraded"] is True
    assert out["http-status"] == 402
    assert out["error-message"] == verbatim
    assert verbatim in captured.err
    assert not (tmp_repo / ".git" / ".decision-circuit.json").exists()
    assert (tmp_repo / "artefacts" / "build" / "HANDOFF.md").read_text() == handoff_before

    rec = json.loads((tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().strip())
    assert rec["outcome"] == "degraded"
    assert rec["http-status"] == 402
    assert rec["spend-usd"] == 0.0


def test_evaluate_should_fail_immediately_without_retries_when_invalid_schema_occurs(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a hard invalid-schema fault from rubric validation or malformed model JSON
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo)
    fault_msg = "Missing required output field: confidence"
    fake = FakeProvider(
        outcomes=[
            _make_fault(
                fault_msg,
                http_status=None,
                fault_code="invalid-schema",
                transient=False,
            )
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When decide.py evaluate runs
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then zero retries happen, error is surfaced immediately, degraded record is logged, and no circuit file is created
    captured = capsys.readouterr()
    assert rc == 0
    assert fake.calls == 1
    assert sleep_delays == []
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["degraded"] is True
    assert out["http-status"] is None
    assert fault_msg in (out["error-message"] or "")
    assert fault_msg in captured.err
    assert not (tmp_repo / ".git" / ".decision-circuit.json").exists()

    rec = json.loads((tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().strip())
    assert rec["outcome"] == "degraded"
    assert rec["confidence"] is None


# ---------------------------------------------------------------------------
# 3. decide.py — Gate Decisions, Protected Paths, and decision-mode=off
# ---------------------------------------------------------------------------


def test_evaluate_should_passthrough_escalate_with_zero_spend_when_decision_mode_off(
    tmp_repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given decision-mode=off and a valid payload file
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo)

    # When decide.py evaluate executes with --decision-mode off
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "off",
            "--task-id",
            "SYS1-007",
            "--workflow",
            "build",
        ]
    )

    # Then it returns zero-cost passthrough escalate-ide with 0 tokens and $0.0 spend
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["decision-mode"] == "off"
    assert out["provider"] == "noop"
    assert out["degraded"] is False
    assert out["tokens-in"] == 0
    assert out["tokens-out"] == 0
    assert out["spend-usd"] == 0.0
    assert not (tmp_repo / ".git" / ".decision-circuit.json").exists()


def test_evaluate_should_escalate_to_sys2_when_protected_path_matched_despite_high_confidence(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a payload touching a Sys0 protected path (migrations or secrets.md)
    from context.scripts.decisions import decide

    payload_path = _write_payload(
        tmp_repo,
        {
            "task-id": "SYS1-007",
            "files": ["db/migrations/001_add_users.sql", "context/rules/secrets.md"],
            "summary": "Schema migration and secret rule update.",
        },
    )
    fake = FakeProvider(outcomes=[_make_response(confidence=0.99)])
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary

    # When decide.py evaluate runs on tasks-review
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then Sys0 protected-paths invariant forces escalate-ide and never short-circuits or passes
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"


def test_evaluate_should_escalate_when_confidence_below_threshold(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given tasks-review (threshold 0.90) and a provider returning confidence 0.72
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo)
    fake = FakeProvider(outcomes=[_make_response(confidence=0.72)])
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary

    # When decide.py evaluate runs
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then action is escalate-ide, threshold is 0.90, and decision-log records outcome=escalate
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["confidence"] == pytest.approx(0.72)
    assert out["threshold"] == pytest.approx(0.90)
    assert out["degraded"] is False

    rec = json.loads((tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().strip())
    assert rec["outcome"] == "escalate"


def test_evaluate_should_narrow_never_short_circuit_when_final_holistic_review(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given final-holistic-review (narrow-only: true, threshold 0.90) and high confidence 0.96
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo)
    fake = FakeProvider(outcomes=[_make_response(confidence=0.96)])
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary

    # When decide.py evaluate runs
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "final-holistic-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then action is narrow (never zero-reviewer short-circuit) and telemetry logs narrow
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "narrow"
    assert out["degraded"] is False

    rec = json.loads((tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().strip())
    assert rec["outcome"] == "narrow"


def test_evaluate_should_pass_when_non_build_gate_triage_meets_confidence(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a Phase 1 triage gate call returning pass with confidence 0.92
    from context.scripts.decisions import decide

    payload_path = _write_payload(tmp_repo, {"trace": "KeyError: 'missing'", "attempts": 2})
    fake = FakeProvider(
        outcomes=[
            _make_response(
                verdict={"verdict": "pass", "confidence": 0.92, "rationale": "Duplicate failure loop."},
                confidence=0.92,
            )
        ]
    )
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary

    # When decide.py evaluate runs for --gate triage
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "triage",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then stdout JSON reports action=pass and telemetry logs outcome=pass
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "pass"
    rec = json.loads((tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().strip())
    assert rec["outcome"] == "pass"


def test_evaluate_should_read_payload_from_stdin_when_input_is_dash(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given JSON payload piped on stdin with --input -
    from context.scripts.decisions import decide

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"task-id": "SYS1-007", "files": ["README.md"]})))

    # When decide.py evaluate runs with --decision-mode off --input -
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "prune",
            "--input",
            "-",
            "--decision-mode",
            "off",
        ]
    )

    # Then it exits 0 and emits valid structured JSON
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["decision-mode"] == "off"


def test_evaluate_should_return_exit_2_when_input_file_missing(
    tmp_repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a missing --input path
    from context.scripts.decisions import decide

    missing = tmp_repo / "does-not-exist.json"

    # When decide.py evaluate runs
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--input",
            str(missing),
            "--decision-mode",
            "off",
        ]
    )

    # Then exit code is 2 and diagnostics are printed to stderr
    captured = capsys.readouterr()
    assert rc == 2
    assert captured.err.strip()


# ---------------------------------------------------------------------------
# 4. decide.py — preflight and status subcommands
# ---------------------------------------------------------------------------


def test_preflight_should_return_zero_json_when_provider_ready(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a ready provider preflight probe
    from context.scripts.decisions import decide

    fake = FakeProvider(preflight_result=(True, 200, "OpenRouter key valid"))
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary

    # When decide.py preflight runs
    rc = decide.main(["preflight", "--provider", "openrouter", "--timeout", "5"])

    # Then exit code is 0 and stdout emits valid structured JSON indicating ready
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["ready"] is True
    assert out["provider"] == "openrouter"
    assert out["http-status"] == 200
    assert fake.preflight_calls == 1


def test_preflight_should_return_one_and_surface_redacted_error_when_credit_402(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a preflight failure with HTTP 402 that contains a secret key
    from context.scripts.decisions import decide

    secret = "sk-or-v1-preflight-secret-555"
    monkeypatch.setenv("OPENROUTER_API_KEY", secret)
    fake = FakeProvider(
        preflight_result=(False, 402, f"Insufficient credits for key {secret}")
    )
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake)  # io-boundary

    # When decide.py preflight runs
    rc = decide.main(["preflight", "--provider", "openrouter", "--timeout", "5"])

    # Then exit code is 1, stdout JSON reports failure and HTTP 402, and secret is redacted everywhere
    captured = capsys.readouterr()
    assert rc == 1
    assert secret not in captured.out
    assert secret not in captured.err
    out = json.loads(captured.out)
    assert out["ready"] is False
    assert out["http-status"] == 402
    assert "Insufficient credits" in (out["error-message"] or "")
    assert "Insufficient credits" in captured.err


def test_status_should_print_resolved_mode_source_provider_and_model_json(
    tmp_repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given .agent-targets configuring openrouter and system-one
    from context.scripts.decisions import decide

    (tmp_repo / ".agent-targets").write_text(
        "runtimes=cline\ndecision-engine=openrouter\ndecision-mode=system-one\n"
    )

    # When decide.py status runs for branch feat/system-one
    rc = decide.main(["status", "--branch", "feat/system-one"])

    # Then exit code is 0 and stdout emits resolved decision-mode, source, decision-engine, and model slug
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["decision-mode"] == "system-one"
    assert out["source"]
    assert out["decision-engine"] == "openrouter"
    assert (out.get("model") or out.get("model-slug")) == "~typesafe/jev-latest"


def test_cli_subprocess_should_emit_valid_json_for_status_and_off_evaluate(
    tmp_repo: Path,
) -> None:
    # Given a clean temporary repo isolated from host HANDOFF.md / env overrides
    payload_path = _write_payload(tmp_repo)
    clean_env = {**os.environ, "DECISION_MODE": "off"}

    # When decide.py status and decide.py evaluate (--decision-mode off) run via subprocess CLI
    status_proc = subprocess.run(
        [sys.executable, str(DECIDE_SCRIPT), "status", "--branch", "main"],
        cwd=tmp_repo,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    eval_proc = subprocess.run(
        [
            sys.executable,
            str(DECIDE_SCRIPT),
            "evaluate",
            "--gate",
            "review-gate",
            "--build-gate",
            "tasks-review",
            "--input",
            str(payload_path),
            "--decision-mode",
            "off",
        ],
        cwd=tmp_repo,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )

    # Then both commands exit 0 and write valid structured JSON to stdout
    assert status_proc.returncode == 0
    status_json = json.loads(status_proc.stdout)
    assert status_json["decision-mode"] == "off"

    assert eval_proc.returncode == 0
    eval_json = json.loads(eval_proc.stdout)
    assert eval_json["action"] == "escalate-ide"
    assert eval_json["decision-mode"] == "off"
    assert eval_json["tokens-in"] == 0
    assert eval_json["spend-usd"] == 0.0
    assert not (tmp_repo / ".git" / ".decision-circuit.json").exists()


# ---------------------------------------------------------------------------
# 5. decide.py — Edge paths, Phase 1 degradation, preflight errors, parser
# ---------------------------------------------------------------------------


def test_decide_helpers_should_cover_repo_root_fallback_secrets_and_verdict_mapping(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a plain directory without .git in any ancestor
    from context.scripts.decisions import decide

    plain_dir = tmp_path / "plain_workspace"
    plain_dir.mkdir(parents=True)
    monkeypatch.chdir(plain_dir)

    # When resolving repo root, model slug fallback, secrets, failure outputs, and extra verdicts
    # Then each helper handles missing/non-standard shapes gracefully
    assert decide._resolve_repo_root() == plain_dir.resolve()
    assert decide._provider_model_slug("unknown-provider", None) == "unknown-provider"

    monkeypatch.setenv("CUSTOM_TEST_KEY", "secret-val-123")
    secrets = decide._collect_secrets(
        {"providers": {"malformed": "not-a-dict", "custom": {"api-key-env": "CUSTOM_TEST_KEY"}}}
    )
    assert secrets == ("secret-val-123",)

    assert decide._extract_failure_outputs({"failure-outputs": "ValueError: single string"}) == [
        "ValueError: single string"
    ]
    assert decide._extract_failure_outputs({"unrelated": 1}) == []

    assert decide._map_verdict_to_action(
        gate="prune",
        build_gate=None,
        verdict={"verdict": "advisory-warn"},
        confidence=0.95,
        threshold=0.85,
        allow_zero_reviewer=False,
        narrow_only=False,
    ) == ("advisory-warn", "pass", "advisory-warning")

    assert decide._map_verdict_to_action(
        gate="prune",
        build_gate=None,
        verdict={"verdict": "short-circuit"},
        confidence=0.95,
        threshold=0.85,
        allow_zero_reviewer=False,
        narrow_only=False,
    ) == ("short-circuit", "short-circuit", "confidence-met")


def test_evaluate_direct_should_handle_protected_string_path_unknown_provider_and_unexpected_exception(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a secret in environment and direct Python decide.evaluate calls
    from context.scripts.decisions import decide

    secret = "sk-or-direct-secret-777"
    monkeypatch.setenv("OPENROUTER_API_KEY", secret)
    high_conf_provider = FakeProvider(outcomes=[_make_response(confidence=0.99)])

    # When user_payload specifies a single string "file" touching a protected path
    protected_res = decide.evaluate(
        gate="review-gate",
        user_payload={"file": "db/migrations/002_alter.sql"},
        decision_mode="system-one",
        provider=high_conf_provider,
        repo_root=tmp_repo,
    )

    # Then protected-path guard escalates without invoking the provider
    assert protected_res.action == "escalate-ide"
    assert protected_res.reason == "protected-path"
    assert protected_res.degraded is False
    assert high_conf_provider.calls == 0

    # When evaluate is called with an unknown provider name
    bad_provider_res = decide.evaluate(
        gate="review-gate",
        user_payload={"files": ["README.md"]},
        decision_mode="system-one",
        provider_name="nonexistent-provider",
        repo_root=tmp_repo,
    )

    # Then configuration-error degrades safely and logs degraded telemetry
    assert bad_provider_res.degraded is True
    assert bad_provider_res.outcome == "degraded"
    assert bad_provider_res.fault_code == "configuration-error"

    # When a provider raises an unexpected non-ProviderFaultError containing a secret
    crashing_provider = FakeProvider(outcomes=[RuntimeError(f"Socket crashed with {secret}")])
    crash_res = decide.evaluate(
        gate="review-gate",
        user_payload={"files": ["README.md"]},
        decision_mode="system-one",
        provider=crashing_provider,
        repo_root=tmp_repo,
    )

    # Then evaluate degrades immediately with zero retries and redacts the secret
    assert crash_res.degraded is True
    assert crash_res.fault_code == "transport-error"
    assert crash_res.error_message is not None
    assert secret not in crash_res.error_message
    assert crashing_provider.calls == 1


def test_cli_evaluate_should_return_exit_2_on_malformed_non_object_or_unreadable_input(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given malformed JSON, non-object JSON array, and an unreadable input file
    from context.scripts.decisions import decide

    bad_json = tmp_repo / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")

    array_json = tmp_repo / "array.json"
    array_json.write_text("[1, 2, 3]", encoding="utf-8")

    unreadable_json = tmp_repo / "unreadable.json"
    unreadable_json.write_text('{"ok": true}', encoding="utf-8")

    # When running decide.main evaluate on malformed and array JSON
    rc_bad = decide.main(["evaluate", "--gate", "review-gate", "--input", str(bad_json)])
    err_bad = capsys.readouterr().err
    rc_arr = decide.main(["evaluate", "--gate", "review-gate", "--input", str(array_json)])
    err_arr = capsys.readouterr().err

    orig_read_text = Path.read_text

    def _raise_oserror(self: Path, *args: Any, **kwargs: Any) -> str:  # io-boundary
        if self == unreadable_json:
            raise OSError("Permission denied")
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _raise_oserror)  # io-boundary
    rc_err = decide.main(["evaluate", "--gate", "review-gate", "--input", str(unreadable_json)])
    err_read = capsys.readouterr().err

    # Then all three exit 2 with descriptive diagnostics on stderr
    assert rc_bad == 2
    assert "Invalid JSON" in err_bad
    assert rc_arr == 2
    assert "JSON object" in err_arr
    assert rc_err == 2
    assert "Failed to read input file" in err_read


def test_cli_evaluate_phase1_gates_should_degrade_safely_and_handle_triage_string_failures(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a Phase 1 CLI call whose provider raises a hard HTTP 402 fault
    from context.scripts.decisions import decide

    payload_path = _write_payload(
        tmp_repo,
        {
            "task-id": "TRI-STR",
            "failure-outputs": "Traceback:\n  line 1\nRuntimeError: single string trace",
            "summary": "Triage single-string trace.",
        },
    )
    failing_provider = FakeProvider(
        outcomes=[
            _make_fault(
                "Insufficient credits on OpenRouter account",
                http_status=402,
                fault_code="billing-error",
                transient=False,
            )
        ]
    )
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: failing_provider)  # io-boundary

    # When decide.py evaluate runs --gate triage
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "triage",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then CLI emits degraded escalate-ide JSON with gate payload, logs degraded telemetry, and exits 0
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "escalate-ide"
    assert out["degraded"] is True
    assert out["http-status"] == 402
    assert out["payload"]["escalation-action"] == "forward_to_human"

    rec = json.loads(
        (tmp_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl").read_text().strip()
    )
    assert rec["outcome"] == "degraded"
    assert rec["gate"] == "triage"


def test_cli_preflight_should_accept_preflight_result_and_handle_provider_exceptions(
    tmp_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a provider returning PreflightResult directly and another raising an exception with a secret
    from context.scripts.decisions import decide
    from context.scripts.decisions.providers.base import PreflightResult

    class _ObjPreflightProvider:  # io-boundary
        name = "openrouter"

        def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
            return PreflightResult(ok=True, http_status=200, message="Ready via PreflightResult")

    monkeypatch.setattr(
        decide, "get_provider", lambda *_args, **_kwargs: _ObjPreflightProvider()  # io-boundary
    )
    rc_ok = decide.main(["preflight", "--provider", "openrouter"])
    out_ok = json.loads(capsys.readouterr().out)
    assert rc_ok == 0
    assert out_ok["ready"] is True
    assert out_ok["message"] == "Ready via PreflightResult"

    secret = "sk-or-preflight-crash-secret"
    monkeypatch.setenv("OPENROUTER_API_KEY", secret)

    def _crash_provider(*_args: Any, **_kwargs: Any) -> Any:  # io-boundary
        raise RuntimeError(f"Connection boom with {secret}")

    monkeypatch.setattr(decide, "get_provider", _crash_provider)  # io-boundary

    # When preflight runs without and with --offline-ok
    rc_fail = decide.main(["preflight", "--provider", "openrouter"])
    cap_fail = capsys.readouterr()
    out_fail = json.loads(cap_fail.out)

    rc_offline_ok = decide.main(["preflight", "--provider", "openrouter", "--offline-ok"])
    cap_offline = capsys.readouterr()
    out_offline = json.loads(cap_offline.out)

    # Then exception path redacts secret, returns 1 normally, and returns 0 with --offline-ok
    assert rc_fail == 1
    assert out_fail["ready"] is False
    assert secret not in cap_fail.out
    assert secret not in cap_fail.err
    assert rc_offline_ok == 0
    assert out_offline["ready"] is False


def test_cli_main_should_return_exit_codes_for_help_and_invalid_subcommand(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given CLI help and invalid subcommand invocations
    from context.scripts.decisions import decide

    # When calling decide.main
    rc_help = decide.main(["--help"])
    _ = capsys.readouterr()
    rc_bad = decide.main(["nonexistent-subcommand"])
    _ = capsys.readouterr()

    # Then SystemExit codes map cleanly to integer exit statuses
    assert rc_help == 0
    assert rc_bad == 2
