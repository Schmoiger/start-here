"""RED unit tests for OpenRouter Decisions API, agy:gemini transport, and clamping (SYS1-002)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest


def _make_request(**overrides: Any) -> Any:
    from context.scripts.decisions.providers.base import DecisionRequest

    defaults: dict[str, Any] = {
        "rubric_id": "review-gate",
        "system_prompt": "Evaluate the diff against the rubric criteria.",
        "user_payload": {
            "gate": "sprint-review",
            "diff_summary": "Updated provider adapter.",
            "questions": [
                {
                    "id": "safe",
                    "type": "noul",
                    "prompt": "Is this diff free of obvious security defects?",
                },
                {
                    "id": "verdict",
                    "type": "choice",
                    "prompt": "Select the appropriate gate verdict.",
                    "options": ["pass", "narrow", "escalate"],
                },
                {
                    "id": "risk",
                    "type": "score",
                    "prompt": "Rate overall change risk from 0 to 4.",
                    "min": 0,
                    "max": 4,
                    "legend": {"0": "trivial", "4": "critical"},
                },
            ],
        },
        "response_schema": {
            "verdict": ["pass", "narrow", "escalate"],
            "confidence": "float(0.0..1.0)",
            "rationale": "str(max-chars=240)",
        },
        "max_tokens": 250,
        "temperature": 0.0,
        "timeout_seconds": 10.0,
    }
    defaults.update(overrides)
    return DecisionRequest(**defaults)


def _patch_httpx_responses(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[httpx.Response | Exception],
) -> list[dict[str, Any]]:
    """Patch `httpx.Client` to replay scripted HTTP responses without network I/O."""
    requests_log: list[dict[str, Any]] = []
    index = {"i": 0}

    def _next(method: str, url: str, **kwargs: Any) -> httpx.Response:  # io-boundary
        requests_log.append({"method": method, "url": str(url), **kwargs})
        pos = min(index["i"], len(responses) - 1)
        index["i"] += 1
        item = responses[pos]
        if isinstance(item, Exception):
            raise item
        return item

    class _FakeHttpxClient:  # io-boundary
        def __init__(self, **kwargs: Any) -> None:
            self._init_kwargs = kwargs

        def __enter__(self) -> _FakeHttpxClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, url: str, **kwargs: Any) -> httpx.Response:
            return _next("GET", url, **kwargs)

        def post(self, url: str, **kwargs: Any) -> httpx.Response:
            return _next("POST", url, **kwargs)

    monkeypatch.setattr(httpx, "Client", _FakeHttpxClient)  # io-boundary
    return requests_log


def _json_response(
    url: str,
    body: dict[str, Any],
    *,
    status_code: int = 200,
    method: str = "POST",
) -> httpx.Response:
    return httpx.Response(
        status_code,
        json=body,
        request=httpx.Request(method, url),
    )


def _forbid_openai_chat(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record and fail if any code attempts to fall back to OpenAI chat completions."""
    calls: list[dict[str, Any]] = []

    class _ForbiddenCompletions:  # io-boundary
        def create(self, **kwargs: Any) -> Any:
            calls.append(kwargs)
            raise AssertionError("Unexpected fallback to /api/v1/chat/completions")

    class _ForbiddenClient:  # io-boundary
        def __init__(self, **kwargs: Any) -> None:
            from types import SimpleNamespace

            self.chat = SimpleNamespace(completions=_ForbiddenCompletions())

    import openai

    from context.scripts.decisions.providers import openrouter as openrouter_mod

    monkeypatch.setattr(openai, "OpenAI", _ForbiddenClient)  # io-boundary
    if hasattr(openrouter_mod, "OpenAI"):
        monkeypatch.setattr(openrouter_mod, "OpenAI", _ForbiddenClient)  # io-boundary
    return calls


# ---------------------------------------------------------------------------
# 1. <runtime>:<model> parsing (init_repo.py, config.py, mode.py)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_runtime", "raw_model", "expected"),
    [
        ("openrouter", None, "openrouter:jev"),
        ("openrouter", "jev", "openrouter:jev"),
        ("openrouter", "gemini", "openrouter:gemini"),
        ("openrouter", "haiku", "openrouter:haiku"),
        ("openrouter:gemini", None, "openrouter:gemini"),
        ("agy", None, "agy:gemini"),
        ("agy", "gemini", "agy:gemini"),
        ("typesafe", None, "typesafe"),
        ("local", None, "local"),
        ("off", None, "off"),
    ],
)
def test_init_repo_should_normalize_runtime_and_model_when_given_engine_args(
    raw_runtime: str,
    raw_model: str | None,
    expected: str,
) -> None:
    # Given
    from context.scripts.setup.init_repo import _normalize_decision_engine

    # When
    result = _normalize_decision_engine(raw_runtime, raw_model)

    # Then
    assert result == expected


@pytest.mark.parametrize(
    ("spec", "expected_slug"),
    [
        ("openrouter", "~typesafe/jev-latest"),
        ("openrouter:jev", "~typesafe/jev-latest"),
        ("openrouter:gemini", "~google/gemini-decision-latest"),
        ("openrouter:haiku", "anthropic/claude-haiku-5.5"),
        ("agy", "gemini-4-hydrogen-low"),
        ("agy:gemini", "gemini-4-hydrogen-low"),
    ],
)
def test_config_should_resolve_model_slug_when_given_qualified_engine_spec(
    spec: str,
    expected_slug: str,
) -> None:
    # Given
    from context.scripts.decisions.config import get_provider_config

    # When
    cfg = get_provider_config(spec)

    # Then
    assert cfg["model-slug"] == expected_slug
    assert "jev-router" not in cfg["model-slug"]


def test_mode_should_preserve_qualified_engine_when_reading_agent_targets(
    tmp_path: Path,
) -> None:
    # Given
    from context.scripts.decisions.mode import resolve_mode

    (tmp_path / ".agent-targets").write_text(
        "decision-mode=system-one\ndecision-engine=openrouter:gemini\n",
        encoding="utf-8",
    )

    # When
    resolved = resolve_mode(branch="nonexistent", repo_root=tmp_path, environ={})

    # Then
    assert resolved.decision_mode == "system-one"
    assert resolved.provider == "openrouter:gemini"
    assert resolved.source == "agent-targets"


# ---------------------------------------------------------------------------
# 2. OpenRouter Decisions API request formatting
# ---------------------------------------------------------------------------


def test_openrouter_provider_should_post_decisions_api_payload_when_invoked_with_jev(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-1234")
    chat_calls = _forbid_openai_chat(monkeypatch)
    decision_body = {
        "model": "~typesafe/jev-latest",
        "answers": {
            "safe": {"type": "noul", "value": 0.94},
            "verdict": {
                "type": "choice",
                "value": "pass",
                "probabilities": {"pass": 0.94, "narrow": 0.05, "escalate": 0.01},
                "confidence": 0.94,
            },
            "risk": {
                "type": "score",
                "value": 1,
                "legend": {"0": "trivial", "4": "critical"},
            },
        },
        "usage": {"prompt_tokens": 1200, "completion_tokens": 0, "cost": 0.0000504},
    }
    requests_log = _patch_httpx_responses(
        monkeypatch,
        [_json_response("https://openrouter.ai/api/alpha/decisions", decision_body)],
    )
    provider = OpenRouterProvider()

    # When
    response = provider.invoke(_make_request())

    # Then
    assert chat_calls == []
    assert len(requests_log) == 1
    req = requests_log[0]
    assert req["method"] == "POST"
    assert req["url"] == "https://openrouter.ai/api/alpha/decisions"
    payload = req["json"]
    assert payload["model"] == "~typesafe/jev-latest"
    assert "jev-router" not in payload["model"]
    assert "state" in payload
    assert "questions" in payload
    assert isinstance(payload["questions"], dict)
    assert set(payload["questions"].keys()) == {"safe", "verdict", "risk"}
    assert all("id" not in q for q in payload["questions"].values())
    question_types = {q["type"] for q in payload["questions"].values()}
    assert {"noul", "choice", "score"}.issubset(question_types)
    assert response.provider == "openrouter"
    assert response.model == "~typesafe/jev-latest"


def test_openrouter_provider_should_accept_typed_question_models_when_building_request() -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import (
        ChoiceQuestion,
        NoulQuestion,
        ScoreQuestion,
    )

    # When
    noul_q = NoulQuestion(id="safe", prompt="Is it safe?")
    choice_q = ChoiceQuestion(
        id="verdict",
        prompt="Pick verdict",
        options=("pass", "narrow", "escalate"),
    )
    score_q = ScoreQuestion(
        id="risk",
        prompt="Score risk",
        min_score=0,
        max_score=4,
        legend={"0": "trivial", "4": "critical"},
    )

    # Then
    assert noul_q.to_dict()["type"] == "noul"
    assert choice_q.to_dict()["type"] == "choice"
    assert choice_q.to_dict()["options"] == ["pass", "narrow", "escalate"]
    assert score_q.to_dict()["type"] == "score"
    assert score_q.to_dict()["legend"] == {"0": "trivial", "4": "critical"}


# ---------------------------------------------------------------------------
# 3. Parsing typed responses (noul, choice, score)
# ---------------------------------------------------------------------------


def test_openrouter_provider_should_parse_typed_answers_when_decisions_api_returns_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-parse")
    _forbid_openai_chat(monkeypatch)
    body = {
        "model": "~typesafe/jev-latest",
        "answers": {
            "safe": {"type": "noul", "value": 0.91},
            "verdict": {
                "type": "choice",
                "value": "narrow",
                "probabilities": {"pass": 0.12, "narrow": 0.85, "escalate": 0.03},
                "confidence": 0.85,
            },
            "risk": {
                "type": "score",
                "value": 2,
                "legend": {"0": "trivial", "2": "moderate", "4": "critical"},
            },
        },
        "usage": {"prompt_tokens": 500, "completion_tokens": 0, "cost": 0.000021},
    }
    _patch_httpx_responses(
        monkeypatch,
        [_json_response("https://openrouter.ai/api/alpha/decisions", body)],
    )
    provider = OpenRouterProvider()

    # When
    response = provider.invoke(_make_request())

    # Then
    assert response.confidence == pytest.approx(0.85)
    assert response.verdict["verdict"] == "narrow"
    assert response.verdict["answers"]["safe"]["value"] == pytest.approx(0.91)
    assert response.verdict["answers"]["verdict"]["probabilities"]["narrow"] == pytest.approx(0.85)
    assert response.verdict["answers"]["risk"]["value"] == 2
    assert response.verdict["answers"]["risk"]["legend"]["2"] == "moderate"
    assert response.tokens_in == 500
    assert response.tokens_out == 0


# ---------------------------------------------------------------------------
# 4. Billing calculation: prefer usage.cost, fallback per-model estimates
# ---------------------------------------------------------------------------


def test_openrouter_provider_should_prefer_api_reported_usage_cost_when_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-cost")
    _forbid_openai_chat(monkeypatch)
    body = {
        "model": "~typesafe/jev-latest",
        "answers": {
            "verdict": {
                "type": "choice",
                "value": "pass",
                "probabilities": {"pass": 0.96},
                "confidence": 0.96,
            }
        },
        "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 0, "cost": 0.0123},
    }
    _patch_httpx_responses(
        monkeypatch,
        [_json_response("https://openrouter.ai/api/alpha/decisions", body)],
    )
    provider = OpenRouterProvider()

    # When
    response = provider.invoke(_make_request())

    # Then
    assert response.spend_usd == pytest.approx(0.0123)


@pytest.mark.parametrize(
    ("model_alias", "expected_model", "expected_cost_per_million"),
    [
        ("openrouter:jev", "~typesafe/jev-latest", 0.042),
        ("openrouter:gemini", "~google/gemini-decision-latest", 0.10),
    ],
)
def test_openrouter_provider_should_estimate_billing_when_usage_cost_is_absent(
    monkeypatch: pytest.MonkeyPatch,
    model_alias: str,
    expected_model: str,
    expected_cost_per_million: float,
) -> None:
    # Given
    from context.scripts.decisions.providers.base import get_provider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-est")
    _forbid_openai_chat(monkeypatch)
    body = {
        "model": expected_model,
        "answers": {
            "verdict": {
                "type": "choice",
                "value": "pass",
                "probabilities": {"pass": 0.95},
                "confidence": 0.95,
            }
        },
        "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 0},
    }
    _patch_httpx_responses(
        monkeypatch,
        [_json_response("https://openrouter.ai/api/alpha/decisions", body)],
    )
    provider = get_provider(model_alias)

    # When
    response = provider.invoke(_make_request())

    # Then
    assert response.model == expected_model
    assert response.tokens_out == 0
    assert response.spend_usd == pytest.approx(expected_cost_per_million)


# ---------------------------------------------------------------------------
# 5. HTTP 429/5xx retry behaviour & 401/402 hard-fail behaviour
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status_code", "expected_fault_code", "expected_transient"),
    [
        (429, "rate-limit", True),
        (500, "server-error", True),
        (503, "server-error", True),
        (401, "auth-error", False),
        (402, "billing-error", False),
    ],
)
def test_openrouter_provider_should_map_http_status_when_decisions_api_errors(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    expected_fault_code: str,
    expected_transient: bool,
) -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider
    from context.scripts.decisions.rubric_loader import ProviderFaultError

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-err")
    _forbid_openai_chat(monkeypatch)
    _patch_httpx_responses(
        monkeypatch,
        [
            _json_response(
                "https://openrouter.ai/api/alpha/decisions",
                {"error": {"message": f"HTTP {status_code} fault"}},
                status_code=status_code,
            )
        ],
    )
    provider = OpenRouterProvider()

    # When / Then
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.http_status == status_code
    assert exc_info.value.fault_code == expected_fault_code
    assert exc_info.value.transient is expected_transient


def test_decide_should_retry_on_429_and_succeed_without_retrying_on_401(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Given
    from context.scripts.decisions import decide

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-retry")
    monkeypatch.setattr(decide.time, "sleep", lambda _s: None)  # io-boundary
    _forbid_openai_chat(monkeypatch)
    ok_body = {
        "model": "~typesafe/jev-latest",
        "answers": {
            "verdict": {
                "type": "choice",
                "value": "pass",
                "probabilities": {"pass": 0.95},
                "confidence": 0.95,
            }
        },
        "usage": {"prompt_tokens": 200, "completion_tokens": 0, "cost": 0.00001},
    }
    requests_log = _patch_httpx_responses(
        monkeypatch,
        [
            _json_response(
                "https://openrouter.ai/api/alpha/decisions",
                {"error": {"message": "rate limited"}},
                status_code=429,
            ),
            _json_response("https://openrouter.ai/api/alpha/decisions", ok_body, status_code=200),
        ],
    )

    # When
    res_retry = decide.evaluate(
        gate="review-gate",
        user_payload={"diff_lines": 10},
        decision_mode="system-one",
        provider_name="openrouter:jev",
        repo_root=tmp_path,
        record_telemetry=False,
    )

    # Then
    assert not res_retry.degraded
    assert len(requests_log) == 2

    # Given (401 hard fail must NOT retry)
    auth_log = _patch_httpx_responses(
        monkeypatch,
        [
            _json_response(
                "https://openrouter.ai/api/alpha/decisions",
                {"error": {"message": "invalid key"}},
                status_code=401,
            )
        ],
    )

    # When
    res_auth = decide.evaluate(
        gate="review-gate",
        user_payload={"diff_lines": 10},
        decision_mode="system-one",
        provider_name="openrouter:jev",
        repo_root=tmp_path,
        record_telemetry=False,
    )

    # Then
    assert res_auth.degraded is True
    assert res_auth.fault_code == "auth-error"
    assert len(auth_log) == 1


# ---------------------------------------------------------------------------
# 6. Explicit endpoint-changed error (404/410 & schema mismatch, zero fallback)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status_code", [404, 410])
def test_openrouter_provider_should_raise_endpoint_changed_when_decisions_api_returns_404_or_410(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider
    from context.scripts.decisions.rubric_loader import ProviderFaultError

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-ep")
    chat_calls = _forbid_openai_chat(monkeypatch)
    requests_log = _patch_httpx_responses(
        monkeypatch,
        [
            _json_response(
                "https://openrouter.ai/api/alpha/decisions",
                {"error": {"message": "Not Found"}},
                status_code=status_code,
            )
        ],
    )
    provider = OpenRouterProvider()

    # When / Then
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert chat_calls == []
    assert len(requests_log) == 1
    assert exc_info.value.fault_code == "endpoint-changed"
    assert exc_info.value.transient is False
    msg = str(exc_info.value).lower()
    assert "endpoint" in msg
    assert "https://openrouter.ai/api/alpha/decisions" in str(exc_info.value)


def test_openrouter_provider_should_raise_endpoint_changed_when_response_schema_is_incompatible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider
    from context.scripts.decisions.rubric_loader import ProviderFaultError

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-schema")
    chat_calls = _forbid_openai_chat(monkeypatch)
    _patch_httpx_responses(
        monkeypatch,
        [
            _json_response(
                "https://openrouter.ai/api/alpha/decisions",
                {"unexpected": "payload", "items": []},
                status_code=200,
            )
        ],
    )
    provider = OpenRouterProvider()

    # When / Then
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert chat_calls == []
    assert exc_info.value.fault_code == "endpoint-changed"
    assert exc_info.value.transient is False
    assert "https://openrouter.ai/api/alpha/decisions" in str(exc_info.value)


def test_decide_cli_should_emit_fault_code_endpoint_changed_without_chat_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    from context.scripts.decisions import decide

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-cli")
    chat_calls = _forbid_openai_chat(monkeypatch)
    _patch_httpx_responses(
        monkeypatch,
        [
            _json_response(
                "https://openrouter.ai/api/alpha/decisions",
                {"error": {"message": "Gone"}},
                status_code=410,
            )
        ],
    )
    payload_file = tmp_path / "payload.json"
    payload_file.write_text(json.dumps({"diff_lines": 5}), encoding="utf-8")
    monkeypatch.setattr(decide, "_resolve_repo_root", lambda: tmp_path)

    # When
    exit_code = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--input",
            str(payload_file),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter:jev",
        ]
    )
    out = json.loads(capsys.readouterr().out)

    # Then
    assert exit_code == 0
    assert chat_calls == []
    assert out["degraded"] is True
    assert out["fault-code"] == "endpoint-changed"
    assert "https://openrouter.ai/api/alpha/decisions" in out["error-message"]
    assert "may have changed" in out["error-message"].lower()


# ---------------------------------------------------------------------------
# 7. Lean agy:gemini transport (subprocess, delegate-runtime, headless skip)
# ---------------------------------------------------------------------------


def test_agy_provider_should_invoke_agy_print_subprocess_when_cli_is_accessible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    from context.scripts.decisions.providers.base import get_provider

    recorded_cmds: list[list[str]] = []
    monkeypatch.setattr("shutil.which", lambda name: "/usr/local/bin/agy" if name == "agy" else None)

    def _fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:  # io-boundary
        recorded_cmds.append(list(cmd))
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps(
                {
                    "verdict": "pass",
                    "confidence": 0.93,
                    "rationale": "Looks clean.",
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", _fake_run)  # io-boundary
    provider = get_provider("agy:gemini")

    # When
    response = provider.invoke(_make_request())

    # Then
    assert len(recorded_cmds) == 1
    cmd = recorded_cmds[0]
    assert cmd[0] in ("agy", "/usr/local/bin/agy")
    assert "--print" in cmd
    assert "gemini-4-hydrogen-low" in cmd
    assert "--effort" in cmd and "none" in cmd
    assert "--output-format" in cmd and "json" in cmd
    assert "--json-schema" in cmd
    assert "--disable-slash-commands" in cmd
    assert "--print-timeout" in cmd and "15s" in cmd
    assert "--server" in cmd
    assert response.provider == "agy"
    assert response.verdict["verdict"] == "pass"
    assert response.confidence == pytest.approx(0.93)


def test_decide_should_return_delegate_runtime_when_agy_is_sandbox_blocked(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    from context.scripts.decisions import decide

    monkeypatch.setattr("shutil.which", lambda name: "/usr/local/bin/agy" if name == "agy" else None)
    monkeypatch.setattr(decide, "_resolve_repo_root", lambda: tmp_path)

    def _fake_blocked(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:  # io-boundary
        return subprocess.CompletedProcess(
            cmd,
            1,
            stdout="",
            stderr="PermissionError: cannot read ~/.gemini/antigravity-cli",
        )

    monkeypatch.setattr(subprocess, "run", _fake_blocked)  # io-boundary
    payload_file = tmp_path / "payload.json"
    payload_file.write_text(json.dumps({"diff_lines": 5}), encoding="utf-8")

    # When
    exit_code = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--input",
            str(payload_file),
            "--decision-mode",
            "system-one",
            "--provider",
            "agy:gemini",
        ]
    )
    out = json.loads(capsys.readouterr().out)

    # Then
    assert exit_code == 0
    assert out["action"] == "delegate-runtime"
    assert out["degraded"] is False


def test_decide_finalize_should_correlate_single_telemetry_record_when_request_id_given(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    from context.scripts.decisions import decide

    monkeypatch.setattr(decide, "_resolve_repo_root", lambda: tmp_path)
    payload_file = tmp_path / "payload.json"
    verdict_file = tmp_path / "verdict.json"
    payload_file.write_text(json.dumps({"diff_lines": 5}), encoding="utf-8")
    verdict_file.write_text(
        json.dumps({"verdict": "pass", "confidence": 0.94, "rationale": "Clean"}),
        encoding="utf-8",
    )

    # When
    exit_code = decide.main(
        [
            "finalize",
            "--gate",
            "review-gate",
            "--input",
            str(payload_file),
            "--verdict-json",
            str(verdict_file),
            "--request-id",
            "req-abc-123",
        ]
    )
    out = json.loads(capsys.readouterr().out)

    # Then
    assert exit_code == 0
    assert out["request-id"] == "req-abc-123"
    log_path = tmp_path / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    assert log_path.is_file()
    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1
    assert lines[0]["request-id"] == "req-abc-123"


def test_decide_should_emit_headless_runtime_unavailable_without_billing_openrouter_when_agy_absent(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    from context.scripts.decisions import decide

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-must-not-be-used")
    monkeypatch.setattr("shutil.which", lambda _name: None)
    monkeypatch.setattr(decide, "_resolve_repo_root", lambda: tmp_path)
    chat_calls = _forbid_openai_chat(monkeypatch)
    requests_log = _patch_httpx_responses(monkeypatch, [])
    payload_file = tmp_path / "payload.json"
    payload_file.write_text(json.dumps({"diff_lines": 5}), encoding="utf-8")

    # When
    exit_code = decide.main(
        [
            "evaluate",
            "--gate",
            "review-gate",
            "--input",
            str(payload_file),
            "--decision-mode",
            "system-one",
            "--provider",
            "agy:gemini",
        ]
    )
    out = json.loads(capsys.readouterr().out)

    # Then
    assert exit_code == 0
    assert out["action"] == "advisory-warn"
    assert out["fault-code"] == "headless-runtime-unavailable"
    assert requests_log == []
    assert chat_calls == []


# ---------------------------------------------------------------------------
# 8. Secret redaction including GEMINI_API_KEY via providers.agy.api-key-env
# ---------------------------------------------------------------------------


def test_decide_should_collect_and_redact_gemini_api_key_from_provider_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    from context.scripts.decisions import decide
    from context.scripts.decisions.config import load_decision_config
    from context.scripts.decisions.env_loader import redact_secrets

    secret = "AIzaSyTestSecretKey987654321"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    cfg = load_decision_config()

    # When
    secrets = decide._collect_secrets(cfg)
    redacted = redact_secrets(f"Request failed with key={secret}", secrets)

    # Then
    assert secret in secrets
    assert secret not in redacted
    assert "[REDACTED]" in redacted


# ---------------------------------------------------------------------------
# 9. Server-side clamping of over-length rationale / remediation (> 240 chars)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("field_name", ["rationale", "remediation"])
def test_validate_rubric_output_should_clamp_over_length_text_instead_of_raising_invalid_schema(
    field_name: str,
) -> None:
    # Given
    from context.scripts.decisions.rubric_loader import Rubric, validate_rubric_output

    rubric = Rubric(
        id="review-gate",
        version="1.0.0",
        gate="review-gate",
        max_input_tokens=16000,
        max_output_tokens=250,
        system_prompt="Return JSON only.",
        required_output_fields={
            "verdict": ["pass", "narrow", "escalate"],
            "confidence": "float(0.0..1.0)",
            field_name: "str(max-chars=240)",
        },
    )
    long_text = "x" * 350

    # When
    validated = validate_rubric_output(
        rubric,
        {"verdict": "narrow", "confidence": 0.88, field_name: long_text},
    )

    # Then
    assert isinstance(validated[field_name], str)
    assert len(validated[field_name]) <= 240


# ---------------------------------------------------------------------------
# 10. Coverage gate branch tests (config, providers __init__, agy, openrouter, rubric_loader)
# ---------------------------------------------------------------------------


def test_config_should_handle_edge_cases_for_split_and_yaml_loading(
    tmp_path: Path,
) -> None:
    from context.scripts.decisions.config import (
        DEFAULT_DECISION_LUT,
        get_provider_config,
        load_decision_config,
        split_engine_spec,
    )

    # off/noop with colon suffix -> ("off", None)
    assert split_engine_spec("off:jev") == ("off", None)
    assert split_engine_spec(":jev") == ("off", None)

    # Non-dict YAML file falls back to DEFAULT_DECISION_LUT
    list_yaml = tmp_path / "list.yaml"
    list_yaml.write_text("- item1\n- item2\n", encoding="utf-8")
    assert load_decision_config(models_path=list_yaml) == DEFAULT_DECISION_LUT

    # YAML dict missing tiers.decision falls back to DEFAULT_DECISION_LUT
    no_decision_yaml = tmp_path / "no-decision.yaml"
    no_decision_yaml.write_text("tiers:\n  small: foo\n", encoding="utf-8")
    assert load_decision_config(models_path=no_decision_yaml) == DEFAULT_DECISION_LUT

    # Non-dict providers section raises KeyError
    bad_providers_yaml = tmp_path / "bad-providers.yaml"
    bad_providers_yaml.write_text(
        "tiers:\n  decision:\n    providers: not-a-mapping\n",
        encoding="utf-8",
    )
    with pytest.raises(KeyError, match="Unknown decision provider"):
        get_provider_config("openrouter", models_path=bad_providers_yaml)


def test_providers_package_should_lazily_export_agy_and_reject_unknown_attr() -> None:
    import context.scripts.decisions.providers as providers_pkg
    from context.scripts.decisions.providers.agy import AgyProvider

    assert providers_pkg.__getattr__("AgyProvider") is AgyProvider
    with pytest.raises(AttributeError):
        providers_pkg.__getattr__("DoesNotExistProvider")


def test_agy_provider_should_cover_secrets_exceptions_and_preflight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions.providers.agy import AgyProvider
    from context.scripts.decisions.providers.base import RuntimeDelegationRequired
    from context.scripts.decisions.rubric_loader import ProviderFaultError

    provider = AgyProvider()
    provider.api_key_env = ""
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaCoverageSecret")
    assert "AIzaCoverageSecret" in provider._collect_secrets()

    # Preflight when agy is absent
    monkeypatch.setattr("shutil.which", lambda _name: None)
    pf_missing = provider.preflight()
    assert pf_missing.ok is False
    assert pf_missing.http_status is None

    # Preflight when agy is present
    monkeypatch.setattr("shutil.which", lambda name: "/usr/local/bin/agy" if name == "agy" else None)
    pf_ok = provider.preflight()
    assert pf_ok.ok is True
    assert pf_ok.http_status == 200

    # PermissionError -> RuntimeDelegationRequired
    def _raise_perm(*_args: Any, **_kwargs: Any) -> Any:
        raise PermissionError("denied")

    monkeypatch.setattr(subprocess, "run", _raise_perm)
    with pytest.raises(RuntimeDelegationRequired):
        provider.invoke(_make_request())

    # FileNotFoundError -> headless-runtime-unavailable
    def _raise_fnf(*_args: Any, **_kwargs: Any) -> Any:
        raise FileNotFoundError("agy vanished")

    monkeypatch.setattr(subprocess, "run", _raise_fnf)
    with pytest.raises(ProviderFaultError) as fnf_exc:
        provider.invoke(_make_request())
    assert fnf_exc.value.fault_code == "headless-runtime-unavailable"
    assert fnf_exc.value.transient is False

    # TimeoutExpired -> transient timeout
    def _raise_timeout(cmd: list[str], **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=20.0)

    monkeypatch.setattr(subprocess, "run", _raise_timeout)
    with pytest.raises(ProviderFaultError) as to_exc:
        provider.invoke(_make_request())
    assert to_exc.value.fault_code == "timeout"
    assert to_exc.value.transient is True

    # Non-zero exit without sandbox marker -> transport-error
    def _fail_exit(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 2, stdout="", stderr="boom failure")

    monkeypatch.setattr(subprocess, "run", _fail_exit)
    with pytest.raises(ProviderFaultError) as exit_exc:
        provider.invoke(_make_request())
    assert exit_exc.value.fault_code == "transport-error"
    assert exit_exc.value.transient is False


def test_openrouter_provider_should_cover_error_parsing_and_request_edge_cases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.decisions.providers.base import ChoiceQuestion
    from context.scripts.decisions.providers.openrouter import (
        DEFAULT_DECISIONS_ENDPOINT,
        OpenRouterProvider,
        _build_questions,
        _fault_for_http_status,
        _parse_decisions_response,
        _parse_typed_answer,
    )
    from context.scripts.decisions.rubric_loader import ProviderFaultError

    # _fault_for_http_status fallback 400 -> http-error
    resp_400 = _json_response(
        DEFAULT_DECISIONS_ENDPOINT,
        {"error": {"message": "Bad Request"}},
        status_code=400,
    )
    err_400 = _fault_for_http_status(resp_400, DEFAULT_DECISIONS_ENDPOINT, secrets=())
    assert err_400.fault_code == "http-error"
    assert err_400.http_status == 400

    # _build_questions with typed question objects
    req_typed = _make_request(
        questions=(ChoiceQuestion(id="verdict", prompt="Pick", options=("pass", "escalate")),)
    )
    typed_questions = _build_questions(req_typed)
    assert isinstance(typed_questions, dict)
    assert "id" not in typed_questions["verdict"]
    assert typed_questions["verdict"]["criteria"] == {
        "pass": "pass",
        "escalate": "escalate",
    }

    # _build_questions fallback when payload has no questions and schema verdict is not a list
    req_fallback = _make_request(user_payload={"diff": "x"}, response_schema={})
    fallback_questions = _build_questions(req_fallback)
    assert isinstance(fallback_questions, dict)
    assert "id" not in fallback_questions["verdict"]
    assert fallback_questions["verdict"]["criteria"] == {
        "pass": "pass",
        "narrow": "narrow",
        "escalate": "escalate",
    }

    # _to_wire_question sorts numeric score legend keys numerically (2 before 10)
    from context.scripts.decisions.providers.openrouter import _to_wire_question

    score_wire = _to_wire_question(
        {"type": "score", "legend": {"10": "ten", "2": "two", "0": "zero"}}
    )
    assert score_wire["criteria"] == ["zero", "two", "ten"]

    # _parse_typed_answer edge cases
    with pytest.raises(ProviderFaultError) as e_not_dict:
        _parse_typed_answer("a", "not-a-dict", DEFAULT_DECISIONS_ENDPOINT)
    assert e_not_dict.value.fault_code == "endpoint-changed"

    with pytest.raises(ProviderFaultError) as e_bad_noul:
        _parse_typed_answer("n", {"type": "noul", "value": "bad"}, DEFAULT_DECISIONS_ENDPOINT)
    assert e_bad_noul.value.fault_code == "endpoint-changed"

    with pytest.raises(ProviderFaultError) as e_bad_type:
        _parse_typed_answer("u", {"type": "unknown"}, DEFAULT_DECISIONS_ENDPOINT)
    assert e_bad_type.value.fault_code == "endpoint-changed"

    # _parse_decisions_response non-dict body
    with pytest.raises(ProviderFaultError) as e_body:
        _parse_decisions_response(
            ["not-a-dict"],
            endpoint=DEFAULT_DECISIONS_ENDPOINT,
            model_slug="~typesafe/jev-latest",
            latency_ms=10,
            http_status=200,
            provider_name="openrouter",
        )
    assert e_body.value.fault_code == "endpoint-changed"

    # _parse_decisions_response verdict in body & rationale clamping
    resp_verdict_body = _parse_decisions_response(
        {
            "verdict": "pass",
            "confidence": 0.91,
            "rationale": "r" * 300,
            "answers": {"safe": {"type": "noul", "value": 0.91}},
        },
        endpoint=DEFAULT_DECISIONS_ENDPOINT,
        model_slug="~typesafe/jev-latest",
        latency_ms=5,
        http_status=200,
        provider_name="openrouter",
    )
    assert resp_verdict_body.verdict["verdict"] == "pass"
    assert len(resp_verdict_body.verdict["rationale"]) == 240

    # _parse_decisions_response missing verdict and confidence -> falls back to choice_confidence / noul
    resp_no_verdict = _parse_decisions_response(
        {
            "answers": {"safe": {"type": "noul", "value": 0.87}},
        },
        endpoint=DEFAULT_DECISIONS_ENDPOINT,
        model_slug="~typesafe/jev-latest",
        latency_ms=5,
        http_status=200,
        provider_name="openrouter",
    )
    assert resp_no_verdict.confidence == pytest.approx(0.87)

    # _parse_decisions_response invalid confidence -> endpoint-changed
    with pytest.raises(ProviderFaultError) as e_conf:
        _parse_decisions_response(
            {
                "verdict": "pass",
                "confidence": 1.5,
                "answers": {"safe": {"type": "noul", "value": 0.9}},
            },
            endpoint=DEFAULT_DECISIONS_ENDPOINT,
            model_slug="~typesafe/jev-latest",
            latency_ms=5,
            http_status=200,
            provider_name="openrouter",
        )
    assert e_conf.value.fault_code == "endpoint-changed"

    # _invoke_decisions_api re-raises ProviderFaultError
    provider = OpenRouterProvider()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-pf")
    _patch_httpx_responses(
        monkeypatch,
        [ProviderFaultError("direct fault", fault_code="auth-error", transient=False)],
    )
    with pytest.raises(ProviderFaultError) as e_direct:
        provider.invoke(_make_request())
    assert e_direct.value.fault_code == "auth-error"

    # _invoke_decisions_api maps transport Exception via map_sdk_error
    _patch_httpx_responses(monkeypatch, [httpx.ConnectError("socket boom")])
    with pytest.raises(ProviderFaultError):
        provider.invoke(_make_request())

    # _invoke_decisions_api non-JSON response -> endpoint-changed
    _patch_httpx_responses(
        monkeypatch,
        [
            httpx.Response(
                200,
                text="<html>not json</html>",
                request=httpx.Request("POST", DEFAULT_DECISIONS_ENDPOINT),
            )
        ],
    )
    with pytest.raises(ProviderFaultError) as e_non_json:
        provider.invoke(_make_request())
    assert e_non_json.value.fault_code == "endpoint-changed"

    # jev-router slug rejected as invalid-model
    monkeypatch.setattr(
        provider,
        "_load_settings",
        lambda: (
            "OPENROUTER_API_KEY",
            "sk-or-test-key-router",
            "https://openrouter.ai/api/v1",
            "typesafe/jev-router",
            DEFAULT_DECISIONS_ENDPOINT,
            "https://openrouter.ai/api/v1/auth/key",
            "jev",
        ),
    )
    with pytest.raises(ProviderFaultError) as e_router:
        provider.invoke(_make_request())
    assert e_router.value.fault_code == "invalid-model"


def test_rubric_loader_should_cover_remaining_validation_branches(
    tmp_path: Path,
) -> None:
    from context.scripts.decisions.rubric_loader import (
        ProviderFaultError,
        Rubric,
        clamp_text_field,
        load_rubric,
        validate_rubric_output,
    )

    # clamp_text_field short and tiny max_chars
    assert clamp_text_field("abc", 10) == "abc"
    assert clamp_text_field("abcdef", 3) == "abc"

    # validate_rubric_output with non-dict payload
    rubric = Rubric(
        id="test-rubric",
        version="1.0.0",
        gate="test-gate",
        max_input_tokens=1000,
        max_output_tokens=100,
        system_prompt="Prompt",
        required_output_fields={
            "summary": "str(max-chars=5)",
            "weird": "unknown-spec",
        },
    )
    with pytest.raises(ProviderFaultError) as e_not_dict:
        validate_rubric_output(rubric, "not-a-dict")  # type: ignore[arg-type]
    assert e_not_dict.value.fault_code == "invalid-schema"

    # str(max-chars=...) with non-string value
    with pytest.raises(ProviderFaultError) as e_non_str:
        validate_rubric_output(rubric, {"summary": 123, "weird": "x"})
    assert e_non_str.value.fault_code == "invalid-schema"

    # str(max-chars=...) exceeding max_chars on non-clampable field
    with pytest.raises(ProviderFaultError) as e_too_long:
        validate_rubric_output(rubric, {"summary": "123456", "weird": "x"})
    assert e_too_long.value.fault_code == "invalid-schema"

    # unrecognized field spec
    with pytest.raises(ProviderFaultError) as e_spec:
        validate_rubric_output(rubric, {"summary": "ok", "weird": "x"})
    assert e_spec.value.fault_code == "invalid-schema"

    # load_rubric with empty required-output-fields
    empty_fields_yaml = tmp_path / "empty-fields-rubric.yaml"
    empty_fields_yaml.write_text(
        "id: r\nversion: '1.0'\ngate: g\nmax-input-tokens: 100\n"
        "max-output-tokens: 50\nsystem-prompt: hi\nrequired-output-fields: {}\n",
        encoding="utf-8",
    )
    with pytest.raises(ProviderFaultError) as e_empty_fields:
        load_rubric(empty_fields_yaml)
    assert e_empty_fields.value.fault_code == "invalid-schema"

    # load_rubric with blank system-prompt (_validate_non_empty_str)
    blank_str_yaml = tmp_path / "blank-str-rubric.yaml"
    blank_str_yaml.write_text(
        "id: r\nversion: '1.0'\ngate: g\nmax-input-tokens: 100\n"
        "max-output-tokens: 50\nsystem-prompt: '   '\n"
        "required-output-fields:\n  verdict: [pass]\n",
        encoding="utf-8",
    )
    with pytest.raises(ProviderFaultError) as e_blank:
        load_rubric(blank_str_yaml)
    assert e_blank.value.fault_code == "invalid-schema"

    # load_rubric with invalid questions
    bad_q_yaml = tmp_path / "bad-q-rubric.yaml"
    bad_q_yaml.write_text(
        "id: r\nversion: '1.0'\ngate: g\nmax-input-tokens: 100\n"
        "max-output-tokens: 50\nsystem-prompt: hi\n"
        "required-output-fields:\n  verdict: [pass]\n"
        "questions:\n  - not-a-dict\n",
        encoding="utf-8",
    )
    with pytest.raises(ProviderFaultError) as e_bad_q:
        load_rubric(bad_q_yaml)
    assert e_bad_q.value.fault_code == "invalid-schema"

    # load_rubric with valid questions list
    good_q_yaml = tmp_path / "good-q-rubric.yaml"
    good_q_yaml.write_text(
        "id: r\nversion: '1.0'\ngate: g\nmax-input-tokens: 100\n"
        "max-output-tokens: 50\nsystem-prompt: hi\n"
        "required-output-fields:\n  verdict: [pass]\n"
        "questions:\n  - id: q1\n    type: noul\n    prompt: Safe?\n",
        encoding="utf-8",
    )
    loaded = load_rubric(good_q_yaml)
    assert len(loaded.questions) == 1
    assert loaded.questions[0]["id"] == "q1"


# ---------------------------------------------------------------------------
# Sprint 1 review fixes (CR-001, SEC-M-01, CR-004 / SEC-M-02)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_choice_answer",
    [
        {"type": "choice", "confidence": 0.99},
        {"type": "choice", "value": None, "confidence": 0.99},
        {"type": "choice", "value": "", "confidence": 0.99},
        {"type": "choice", "value": "   ", "confidence": 0.99},
        {"type": "choice", "value": 123, "confidence": 0.99},
    ],
)
def test_openrouter_should_raise_endpoint_changed_when_choice_value_missing_or_invalid(
    monkeypatch: pytest.MonkeyPatch,
    bad_choice_answer: dict[str, Any],
) -> None:
    # Given
    from context.scripts.decisions.providers.openrouter import (
        DEFAULT_DECISIONS_ENDPOINT,
        OpenRouterProvider,
    )
    from context.scripts.decisions.rubric_loader import ProviderFaultError

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-cr001")
    _patch_httpx_responses(
        monkeypatch,
        [
            _json_response(
                DEFAULT_DECISIONS_ENDPOINT,
                {
                    "model": "~typesafe/jev-latest",
                    "answers": {"verdict": bad_choice_answer},
                    "usage": {"prompt_tokens": 50, "completion_tokens": 0},
                },
            )
        ],
    )
    provider = OpenRouterProvider()

    # When / Then
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.fault_code == "endpoint-changed"
    assert exc_info.value.transient is False
    assert DEFAULT_DECISIONS_ENDPOINT in str(exc_info.value)


def test_map_verdict_to_action_should_escalate_when_verdict_and_action_missing() -> None:
    # Given
    from context.scripts.decisions.decide import _map_verdict_to_action

    # When
    action, outcome, reason = _map_verdict_to_action(
        gate="review-gate",
        build_gate=None,
        verdict={"verdict": None, "rationale": "Missing verdict"},
        confidence=0.99,
        threshold=0.80,
        allow_zero_reviewer=True,
        narrow_only=False,
    )

    # Then
    assert (action, outcome, reason) == ("escalate-ide", "escalate", "unknown-verdict")


@pytest.mark.parametrize(
    "bad_verdict",
    [
        {"confidence": 0.95, "rationale": "No verdict or action"},
        {"verdict": None, "confidence": 0.95},
        {"verdict": "   ", "confidence": 0.95},
        {"verdict": 42, "confidence": 0.95},
    ],
)
def test_decide_finalize_should_exit_2_when_verdict_and_action_missing_or_invalid(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    bad_verdict: dict[str, Any],
) -> None:
    # Given
    from context.scripts.decisions import decide

    monkeypatch.setattr(decide, "_resolve_repo_root", lambda: tmp_path)
    payload_file = tmp_path / "payload.json"
    verdict_file = tmp_path / "verdict.json"
    payload_file.write_text(json.dumps({"diff_lines": 5}), encoding="utf-8")
    verdict_file.write_text(json.dumps(bad_verdict), encoding="utf-8")

    # When
    exit_code = decide.main(
        [
            "finalize",
            "--gate",
            "review-gate",
            "--input",
            str(payload_file),
            "--verdict-json",
            str(verdict_file),
            "--request-id",
            "req-missing-verdict",
        ]
    )

    # Then
    assert exit_code == 2
    assert "verdict" in capsys.readouterr().err.lower()


def test_agy_provider_should_strip_unrelated_api_keys_from_subprocess_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    from context.scripts.decisions.providers.agy import AgyProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret-do-not-leak")
    monkeypatch.setenv("TYPESAFE_API_KEY", "ts-secret-do-not-leak")
    monkeypatch.setenv("UNRELATED_VENDOR_API_KEY", "vendor-secret-do-not-leak")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", "/Users/tester")
    monkeypatch.setenv("USER", "tester")
    monkeypatch.setenv("TMPDIR", "/tmp/tester")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("XDG_CONFIG_HOME", "/Users/tester/.config")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/local/bin/agy" if name == "agy" else None)

    captured_env: dict[str, str] = {}

    def _fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:  # io-boundary
        captured_env.update(kwargs.get("env") or {})
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps({"verdict": "pass", "confidence": 0.9, "rationale": "ok"}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", _fake_run)  # io-boundary
    provider = AgyProvider()

    # When
    provider.invoke(_make_request())

    # Then
    assert "OPENROUTER_API_KEY" not in captured_env
    assert "TYPESAFE_API_KEY" not in captured_env
    assert "UNRELATED_VENDOR_API_KEY" not in captured_env
    assert captured_env["PATH"] == "/usr/bin:/bin"
    assert captured_env["HOME"] == "/Users/tester"
    assert captured_env["USER"] == "tester"
    assert captured_env["TMPDIR"] == "/tmp/tester"
    assert captured_env["LANG"] == "en_US.UTF-8"
    assert captured_env["LC_ALL"] == "en_US.UTF-8"
    assert captured_env["TERM"] == "xterm-256color"
    assert captured_env["XDG_CONFIG_HOME"] == "/Users/tester/.config"


@pytest.mark.parametrize(
    "stderr_msg",
    [
        "ValueError: corrupted config at ~/.gemini/antigravity-cli/config.json",
        "cannot read malformed JSON input from stdin",
        "Error: unknown flag --sandbox-mode",
    ],
)
def test_agy_provider_should_not_delegate_for_non_permission_cli_errors(
    monkeypatch: pytest.MonkeyPatch,
    stderr_msg: str,
) -> None:
    # Given
    from context.scripts.decisions.providers.agy import AgyProvider
    from context.scripts.decisions.rubric_loader import ProviderFaultError

    monkeypatch.setattr("shutil.which", lambda name: "/usr/local/bin/agy" if name == "agy" else None)

    def _fake_fail(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:  # io-boundary
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=stderr_msg)

    monkeypatch.setattr(subprocess, "run", _fake_fail)  # io-boundary
    provider = AgyProvider()

    # When / Then
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.fault_code == "transport-error"
    assert exc_info.value.transient is False
