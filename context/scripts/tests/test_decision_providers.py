"""Unit tests for System-One decision provider adapters (SYS1-006)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace
from typing import Any

import httpx
import pytest


def _make_request(**overrides: Any) -> Any:
    from context.scripts.decisions.providers.base import DecisionRequest

    defaults: dict[str, Any] = {
        "rubric_id": "review-gate",
        "system_prompt": "You are a calibrated software engineering classifier. Return JSON only.",
        "user_payload": {"gate": "tasks-review", "diff_lines": 12},
        "response_schema": {
            "verdict": ["pass", "narrow", "escalate"],
            "confidence": "float(0.0..1.0)",
            "rationale": "str(max-chars=240)",
        },
        "max_tokens": 256,
        "temperature": 0.0,
        "timeout_seconds": 10.0,
    }
    defaults.update(overrides)
    return DecisionRequest(**defaults)


def _make_chat_completion(
    content: str,
    *,
    prompt_tokens: int = 100,
    completion_tokens: int = 25,
    cost: float | None = 0.0003,
    model: str = "typesafe/jev-latest",
) -> Any:
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        cost=cost,
    )
    message = SimpleNamespace(content=content)
    choice = SimpleNamespace(message=message)
    return SimpleNamespace(choices=[choice], usage=usage, model=model)


def _patch_openai_client(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    *,
    response: Any = None,
    error: Exception | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    init_calls: list[dict[str, Any]] = []
    create_calls: list[dict[str, Any]] = []

    class _FakeCompletions:  # io-boundary
        def create(self, **kwargs: Any) -> Any:
            create_calls.append(kwargs)
            if error is not None:
                raise error
            return response

    class _FakeClient:  # io-boundary
        def __init__(self, **kwargs: Any) -> None:
            init_calls.append(kwargs)
            self.chat = SimpleNamespace(completions=_FakeCompletions())

    if hasattr(module, "OpenAI"):
        monkeypatch.setattr(module, "OpenAI", _FakeClient)  # io-boundary

    import openai

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)  # io-boundary
    return init_calls, create_calls


def _patch_httpx(
    monkeypatch: pytest.MonkeyPatch,
    *,
    status_code: int = 200,
    json_body: dict[str, Any] | None = None,
    text_body: str = "",
    error: Exception | None = None,
) -> list[dict[str, Any]]:
    requests_log: list[dict[str, Any]] = []

    def _build_response(url: str) -> httpx.Response:
        req = httpx.Request("GET", url)
        if json_body is not None:
            return httpx.Response(status_code, json=json_body, request=req)
        return httpx.Response(status_code, text=text_body, request=req)

    def _fake_request(method: str, url: str, **kwargs: Any) -> httpx.Response:  # io-boundary
        requests_log.append({"method": method, "url": str(url), **kwargs})
        if error is not None:
            raise error
        return _build_response(str(url))

    class _FakeHttpxClient:  # io-boundary
        def __init__(self, **kwargs: Any) -> None:
            self._init_kwargs = kwargs

        def __enter__(self) -> _FakeHttpxClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, url: str, **kwargs: Any) -> httpx.Response:
            return _fake_request("GET", url, **kwargs)

        def post(self, url: str, **kwargs: Any) -> httpx.Response:
            return _fake_request("POST", url, **kwargs)

        def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
            return _fake_request(method, url, **kwargs)

    monkeypatch.setattr(
        httpx, "get", lambda url, **kw: _fake_request("GET", url, **kw)  # io-boundary
    )
    monkeypatch.setattr(
        httpx, "post", lambda url, **kw: _fake_request("POST", url, **kw)  # io-boundary
    )
    monkeypatch.setattr(httpx, "Client", _FakeHttpxClient)  # io-boundary
    return requests_log


def _make_openai_status_error(status_code: int, message: str) -> Exception:
    import openai

    req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    resp = httpx.Response(
        status_code,
        json={"error": {"message": message, "code": status_code}},
        request=req,
    )
    if status_code == 401:
        return openai.AuthenticationError(
            message, response=resp, body={"error": {"message": message}}
        )
    if status_code == 429:
        return openai.RateLimitError(
            message, response=resp, body={"error": {"message": message}}
        )
    if status_code >= 500:
        return openai.InternalServerError(
            message, response=resp, body={"error": {"message": message}}
        )
    return openai.APIStatusError(
        message, response=resp, body={"error": {"message": message}}
    )


def _preflight_text(result: Any) -> str:
    return " ".join(str(v) for v in vars(result).values()) if hasattr(result, "__dict__") else str(result)


# ---------------------------------------------------------------------------
# base.py: Dataclasses, ABC, ProviderFaultError, and get_provider factory
# ---------------------------------------------------------------------------


def test_decision_request_should_use_defaults_and_be_frozen_when_constructed() -> None:
    # Given minimal required DecisionRequest fields
    from context.scripts.decisions.providers.base import DecisionRequest

    # When DecisionRequest is instantiated without optional overrides
    req = DecisionRequest(
        rubric_id="prune",
        system_prompt="Select relevant rules.",
        user_payload={"task": "SYS1-006"},
        response_schema={"selected": "list[str]"},
    )

    # Then default bounds match architecture specification and instance is immutable
    assert req.max_tokens == 256
    assert req.temperature == 0.0
    assert req.timeout_seconds == 10.0
    with pytest.raises(FrozenInstanceError):
        req.max_tokens = 512  # type: ignore[misc]


def test_decision_response_should_default_http_status_200_and_be_frozen() -> None:
    # Given DecisionResponse fields without explicit http_status
    from context.scripts.decisions.providers.base import DecisionResponse

    # When DecisionResponse is constructed
    resp = DecisionResponse(
        verdict={"verdict": "pass"},
        confidence=0.94,
        provider="openrouter",
        model="typesafe/jev-latest",
        tokens_in=412,
        tokens_out=68,
        spend_usd=0.0003,
        latency_ms=385,
    )

    # Then http_status defaults to 200 and mutation raises FrozenInstanceError
    assert resp.http_status == 200
    with pytest.raises(FrozenInstanceError):
        resp.confidence = 0.5  # type: ignore[misc]


def test_provider_fault_error_should_preserve_metadata_fields_when_raised() -> None:
    # Given an upstream billing error condition
    from context.scripts.decisions.providers.base import ProviderFaultError

    # When ProviderFaultError is constructed with explicit status and transient flag
    err = ProviderFaultError(
        "Insufficient credits on OpenRouter account",
        http_status=402,
        fault_code="billing-error",
        transient=False,
    )

    # Then message and structured fault metadata are retained
    assert str(err) == "Insufficient credits on OpenRouter account"
    assert err.http_status == 402
    assert err.fault_code == "billing-error"
    assert err.transient is False


def test_decision_provider_abc_should_forbid_direct_instantiation() -> None:
    # Given the abstract DecisionProvider base class
    from context.scripts.decisions.providers.base import DecisionProvider

    # When attempting to instantiate DecisionProvider directly
    # Then TypeError is raised for unimplemented abstract methods
    with pytest.raises(TypeError):
        DecisionProvider()  # type: ignore[abstract]


@pytest.mark.parametrize(
    ("provider_name", "module_path", "class_name"),
    [
        ("noop", "context.scripts.decisions.providers.noop", "NoopProvider"),
        ("openrouter", "context.scripts.decisions.providers.openrouter", "OpenRouterProvider"),
        ("typesafe", "context.scripts.decisions.providers.typesafe", "TypeSafeProvider"),
        ("local", "context.scripts.decisions.providers.local", "LocalProvider"),
    ],
)
def test_get_provider_should_return_expected_adapter_when_name_is_valid(
    provider_name: str,
    module_path: str,
    class_name: str,
) -> None:
    # Given a known provider registry name
    import importlib

    from context.scripts.decisions.providers.base import DecisionProvider, get_provider

    expected_cls = getattr(importlib.import_module(module_path), class_name)

    # When get_provider resolves the name
    provider = get_provider(provider_name)

    # Then it returns an instance of the matching DecisionProvider subclass
    assert isinstance(provider, DecisionProvider)
    assert isinstance(provider, expected_cls)
    assert provider.name == provider_name


@pytest.mark.parametrize("unknown_name", ["unknown-provider", "", "anthropic"])
def test_get_provider_should_raise_value_error_when_name_is_unknown(unknown_name: str) -> None:
    # Given an unregistered provider name
    from context.scripts.decisions.providers.base import get_provider

    # When get_provider is called
    # Then ValueError is raised
    with pytest.raises(ValueError):
        get_provider(unknown_name)


# ---------------------------------------------------------------------------
# noop.py: NoopProvider
# ---------------------------------------------------------------------------


def test_noop_provider_should_return_zero_cost_passthrough_when_invoked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a NoopProvider and a forbidden network boundary guard
    from context.scripts.decisions.providers.noop import NoopProvider

    _patch_httpx(
        monkeypatch,
        error=AssertionError("NoopProvider must not perform network I/O"),  # io-boundary
    )
    provider = NoopProvider()
    request = _make_request()

    # When invoke is called
    resp = provider.invoke(request)

    # Then a zero-token, zero-spend passthrough DecisionResponse is returned
    assert resp.provider == "noop"
    assert resp.tokens_in == 0
    assert resp.tokens_out == 0
    assert resp.spend_usd == 0.0
    assert resp.confidence == 0.0
    assert resp.http_status == 200
    assert isinstance(resp.verdict, dict)


def test_noop_provider_should_pass_preflight_without_network_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a NoopProvider with network access blocked
    from context.scripts.decisions.providers.base import PreflightResult
    from context.scripts.decisions.providers.noop import NoopProvider

    _patch_httpx(
        monkeypatch,
        error=AssertionError("NoopProvider preflight must not perform network I/O"),  # io-boundary
    )
    provider = NoopProvider()

    # When preflight is called
    result = provider.preflight()

    # Then PreflightResult reports ok=True
    assert isinstance(result, PreflightResult)
    assert result.ok is True


# ---------------------------------------------------------------------------
# openrouter.py: OpenRouterProvider
# ---------------------------------------------------------------------------


def test_openrouter_provider_should_use_openai_sdk_and_extract_usage_cost_when_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given OPENROUTER_API_KEY and an OpenAI SDK boundary returning valid JSON with usage.cost
    import context.scripts.decisions.providers.openrouter as openrouter_mod
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    completion = _make_chat_completion(
        '{"verdict": "pass", "confidence": 0.94, "rationale": "Clean diff"}',
        prompt_tokens=412,
        completion_tokens=68,
        cost=0.0003,
        model="typesafe/jev-latest",
    )
    init_calls, create_calls = _patch_openai_client(
        monkeypatch, openrouter_mod, response=completion
    )
    provider = OpenRouterProvider()
    request = _make_request(max_tokens=180)

    # When invoke is called
    resp = provider.invoke(request)

    # Then OpenAI SDK is configured for OpenRouter and tokens/cost/verdict are extracted
    assert len(init_calls) >= 1
    assert init_calls[0].get("base_url") == "https://openrouter.ai/api/v1"
    assert init_calls[0].get("api_key") == "sk-or-test-key-123456"
    assert len(create_calls) == 1
    assert create_calls[0].get("response_format") == {"type": "json_object"}
    assert create_calls[0].get("extra_body") == {"usage": {"include": True}}
    assert create_calls[0].get("max_tokens") == 180
    assert resp.provider == "openrouter"
    assert resp.confidence == 0.94
    assert resp.verdict.get("verdict") == "pass"
    assert resp.tokens_in == 412
    assert resp.tokens_out == 68
    assert resp.spend_usd == pytest.approx(0.0003)
    assert resp.http_status == 200
    assert resp.latency_ms >= 0


def test_openrouter_provider_should_raise_non_transient_fault_when_api_key_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given OPENROUTER_API_KEY is absent from environment
    from context.scripts.decisions.providers.base import ProviderFaultError
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    provider = OpenRouterProvider()

    # When invoke is called
    # Then ProviderFaultError(transient=False) is raised immediately
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is False


@pytest.mark.parametrize(
    ("status_code", "error_msg"),
    [
        (401, "Invalid OpenRouter API key"),
        (402, "Insufficient credits on OpenRouter account"),
    ],
)
def test_openrouter_provider_should_raise_non_transient_fault_when_http_401_or_402(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    error_msg: str,
) -> None:
    # Given OPENROUTER_API_KEY set and OpenAI SDK boundary raising HTTP 401 or 402
    import context.scripts.decisions.providers.openrouter as openrouter_mod
    from context.scripts.decisions.providers.base import ProviderFaultError
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    sdk_err = _make_openai_status_error(status_code, error_msg)
    _patch_openai_client(monkeypatch, openrouter_mod, error=sdk_err)
    provider = OpenRouterProvider()

    # When invoke is called
    # Then ProviderFaultError is raised with transient=False, matching status, and verbatim message
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is False
    assert exc_info.value.http_status == status_code
    assert error_msg in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_content",
    [
        "not-valid-json{",
        "{}",
        '{"verdict": "pass", "confidence": 1.5, "rationale": "Out of bounds"}',
        '{"verdict": "pass", "confidence": "high", "rationale": "Wrong type"}',
    ],
)
def test_openrouter_provider_should_raise_non_transient_fault_when_response_schema_invalid(
    monkeypatch: pytest.MonkeyPatch,
    bad_content: str,
) -> None:
    # Given OpenAI SDK boundary returning malformed JSON or schema-violating fields
    import context.scripts.decisions.providers.openrouter as openrouter_mod
    from context.scripts.decisions.providers.base import ProviderFaultError
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    completion = _make_chat_completion(bad_content)
    _patch_openai_client(monkeypatch, openrouter_mod, response=completion)
    provider = OpenRouterProvider()

    # When invoke is called
    # Then ProviderFaultError(transient=False) is raised
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is False


@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_openrouter_provider_should_raise_transient_fault_when_http_429_or_5xx(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    # Given OpenAI SDK boundary raising transient HTTP 429 or 5xx error
    import context.scripts.decisions.providers.openrouter as openrouter_mod
    from context.scripts.decisions.providers.base import ProviderFaultError
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    sdk_err = _make_openai_status_error(status_code, f"Upstream transient HTTP {status_code}")
    _patch_openai_client(monkeypatch, openrouter_mod, error=sdk_err)
    provider = OpenRouterProvider()

    # When invoke is called
    # Then ProviderFaultError is raised with transient=True and matching http_status
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is True
    assert exc_info.value.http_status == status_code


def test_openrouter_provider_should_raise_transient_fault_when_request_times_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given OpenAI SDK boundary raising APITimeoutError
    import context.scripts.decisions.providers.openrouter as openrouter_mod
    from context.scripts.decisions.providers.base import ProviderFaultError
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    import openai
    req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    _patch_openai_client(monkeypatch, openrouter_mod, error=openai.APITimeoutError(request=req))
    provider = OpenRouterProvider()

    # When invoke is called
    # Then ProviderFaultError(transient=True) is raised
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is True


def test_openrouter_provider_should_pass_preflight_when_auth_key_has_credits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given OPENROUTER_API_KEY and /api/v1/auth/key returning HTTP 200 with positive remaining credit
    from context.scripts.decisions.providers.base import PreflightResult
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    requests_log = _patch_httpx(
        monkeypatch,
        status_code=200,
        json_body={"data": {"label": "dev", "limit": 10.0, "usage": 1.25, "limit_remaining": 8.75}},
    )
    provider = OpenRouterProvider()

    # When preflight is called
    result = provider.preflight(timeout_seconds=3.0)

    # Then preflight checks /api/v1/auth/key and returns ok=True
    assert isinstance(result, PreflightResult)
    assert result.ok is True
    assert result.http_status == 200
    assert any("/api/v1/auth/key" in r["url"] for r in requests_log)


def test_openrouter_provider_should_fail_preflight_when_api_key_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given OPENROUTER_API_KEY is missing
    from context.scripts.decisions.providers.base import PreflightResult
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    requests_log = _patch_httpx(monkeypatch, status_code=200, json_body={"data": {}})
    provider = OpenRouterProvider()

    # When preflight is called
    result = provider.preflight()

    # Then PreflightResult returns ok=False without making network calls
    assert isinstance(result, PreflightResult)
    assert result.ok is False
    assert requests_log == []


@pytest.mark.parametrize(
    ("status_code", "body"),
    [
        (401, {"error": {"message": "Invalid credentials"}}),
        (402, {"error": {"message": "Insufficient credits"}}),
        (200, {"data": {"limit": 5.0, "usage": 5.0, "limit_remaining": 0.0}}),
    ],
)
def test_openrouter_provider_should_fail_preflight_when_auth_rejected_or_credits_exhausted(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    body: dict[str, Any],
) -> None:
    # Given /api/v1/auth/key returns 401, 402, or zero remaining balance
    from context.scripts.decisions.providers.base import PreflightResult
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    _patch_httpx(monkeypatch, status_code=status_code, json_body=body)
    provider = OpenRouterProvider()

    # When preflight is called
    result = provider.preflight()

    # Then PreflightResult returns ok=False
    assert isinstance(result, PreflightResult)
    assert result.ok is False


# ---------------------------------------------------------------------------
# local.py: LocalProvider
# ---------------------------------------------------------------------------


def test_local_provider_should_return_zero_spend_response_when_endpoint_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given LOCAL_DECISION_URL and a local OpenAI-compatible boundary returning valid JSON
    import context.scripts.decisions.providers.local as local_mod
    from context.scripts.decisions.providers.local import LocalProvider

    monkeypatch.setenv("LOCAL_DECISION_URL", "http://127.0.0.1:11434/v1")
    completion = _make_chat_completion(
        '{"verdict": "pass", "confidence": 0.88, "rationale": "Local evaluation"}',
        prompt_tokens=120,
        completion_tokens=30,
        cost=None,
        model="so1",
    )
    init_calls, _ = _patch_openai_client(monkeypatch, local_mod, response=completion)
    provider = LocalProvider()

    # When invoke is called
    resp = provider.invoke(_make_request())

    # Then spend_usd is strictly 0.0 and verdict/tokens are populated
    assert len(init_calls) >= 1
    assert init_calls[0].get("base_url") == "http://127.0.0.1:11434/v1"
    assert resp.provider == "local"
    assert resp.spend_usd == 0.0
    assert resp.tokens_in == 120
    assert resp.tokens_out == 30
    assert resp.confidence == 0.88
    assert resp.verdict.get("verdict") == "pass"


def test_local_provider_should_raise_transient_fault_when_endpoint_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a local OpenAI SDK boundary raising APIConnectionError
    import context.scripts.decisions.providers.local as local_mod
    from context.scripts.decisions.providers.base import ProviderFaultError
    from context.scripts.decisions.providers.local import LocalProvider

    req = httpx.Request("POST", "http://127.0.0.1:11434/v1/chat/completions")
    import openai
    _patch_openai_client(
        monkeypatch, local_mod, error=openai.APIConnectionError(request=req)
    )
    provider = LocalProvider()

    # When invoke is called
    # Then ProviderFaultError(transient=True) is raised
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is True


def test_local_provider_should_report_preflight_ok_when_reachable_and_fail_when_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a reachable local endpoint returning HTTP 200
    from context.scripts.decisions.providers.base import PreflightResult
    from context.scripts.decisions.providers.local import LocalProvider

    _patch_httpx(monkeypatch, status_code=200, json_body={"data": [{"id": "so1"}]})
    provider = LocalProvider()

    # When preflight is called
    ok_result = provider.preflight()

    # Then preflight succeeds
    assert isinstance(ok_result, PreflightResult)
    assert ok_result.ok is True

    # Given the local endpoint becomes unreachable
    _patch_httpx(monkeypatch, error=httpx.ConnectError("Connection refused"))

    # When preflight is called
    fail_result = provider.preflight()

    # Then preflight fails cleanly
    assert isinstance(fail_result, PreflightResult)
    assert fail_result.ok is False


# ---------------------------------------------------------------------------
# typesafe.py: TypeSafeProvider
# ---------------------------------------------------------------------------


def test_typesafe_provider_should_handle_missing_api_key_cleanly_on_preflight_and_invoke(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given TYPESAFE_API_KEY is unset
    from context.scripts.decisions.providers.base import PreflightResult, ProviderFaultError
    from context.scripts.decisions.providers.typesafe import TypeSafeProvider

    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    provider = TypeSafeProvider()

    # When preflight is called
    preflight_result = provider.preflight()

    # Then preflight reports ok=False and names TYPESAFE_API_KEY
    assert isinstance(preflight_result, PreflightResult)
    assert preflight_result.ok is False
    assert "TYPESAFE_API_KEY" in _preflight_text(preflight_result)

    # When invoke is called without an API key
    # Then ProviderFaultError(transient=False) is raised cleanly
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is False


def test_typesafe_provider_should_translate_response_when_api_key_is_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given TYPESAFE_API_KEY set and fake SDK/HTTP boundary returning a valid decision
    import context.scripts.decisions.providers.typesafe as typesafe_mod
    from context.scripts.decisions.providers.typesafe import TypeSafeProvider

    monkeypatch.setenv("TYPESAFE_API_KEY", "ts-test-key-789")
    payload = {"verdict": "pass", "confidence": 0.91, "rationale": "TypeSafe classification"}
    completion = _make_chat_completion(
        '{"verdict": "pass", "confidence": 0.91, "rationale": "TypeSafe classification"}',
        prompt_tokens=200,
        completion_tokens=40,
        cost=0.0002,
        model="jev-latest",
    )
    _patch_openai_client(monkeypatch, typesafe_mod, response=completion)
    _patch_httpx(monkeypatch, status_code=200, json_body=payload)
    provider = TypeSafeProvider()

    # When invoke is called
    resp = provider.invoke(_make_request())

    # Then DecisionResponse reflects typesafe provider and parsed verdict
    assert resp.provider == "typesafe"
    assert resp.confidence == 0.91
    assert resp.verdict.get("verdict") == "pass"
    assert resp.http_status == 200


@pytest.mark.parametrize(
    ("status_code", "expected_transient"),
    [
        (401, False),
        (503, True),
    ],
)
def test_typesafe_provider_should_map_hard_and_transient_faults(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    expected_transient: bool,
) -> None:
    # Given TYPESAFE_API_KEY set and boundary returning HTTP 401 or 503
    import context.scripts.decisions.providers.typesafe as typesafe_mod
    from context.scripts.decisions.providers.base import ProviderFaultError
    from context.scripts.decisions.providers.typesafe import TypeSafeProvider

    monkeypatch.setenv("TYPESAFE_API_KEY", "ts-test-key-789")
    sdk_err = _make_openai_status_error(status_code, f"TypeSafe HTTP {status_code}")
    _patch_openai_client(monkeypatch, typesafe_mod, error=sdk_err)
    _patch_httpx(
        monkeypatch,
        status_code=status_code,
        json_body={"error": {"message": f"TypeSafe HTTP {status_code}"}},
    )
    provider = TypeSafeProvider()

    # When invoke is called
    # Then ProviderFaultError preserves transient classification and HTTP status
    with pytest.raises(ProviderFaultError) as exc_info:
        provider.invoke(_make_request())

    assert exc_info.value.transient is expected_transient
    assert exc_info.value.http_status == status_code


# ---------------------------------------------------------------------------
# base.py & openrouter.py edge branches
# ---------------------------------------------------------------------------


def test_map_sdk_error_should_classify_http_400_openai_httpx_and_rethrow_unknown() -> None:
    # Given SDK, httpx, and non-SDK exceptions containing a secret
    import openai

    from context.scripts.decisions.providers.base import map_sdk_error

    secret = "sk-or-secret-xyz"
    err_400 = _make_openai_status_error(400, f"Bad request {secret}")
    generic_openai = openai.OpenAIError(f"Generic SDK failure {secret}")
    httpx_timeout = httpx.ReadTimeout(f"Read timeout {secret}")
    httpx_http = httpx.ConnectError(f"Connect failed {secret}")

    # When mapping each error through map_sdk_error
    fault_400 = map_sdk_error(err_400, secrets=(secret,))
    fault_openai = map_sdk_error(generic_openai, secrets=(secret,))
    fault_timeout = map_sdk_error(httpx_timeout, secrets=(secret,))
    fault_http = map_sdk_error(httpx_http, secrets=(secret,))

    # Then fault codes, transient flags, and secret redaction hold
    assert fault_400.fault_code == "http-error"
    assert fault_400.transient is False
    assert secret not in str(fault_400)

    assert fault_openai.fault_code == "transport-error"
    assert fault_openai.transient is False
    assert secret not in str(fault_openai)

    assert fault_timeout.fault_code == "timeout"
    assert fault_timeout.transient is True
    assert secret not in str(fault_timeout)

    assert fault_http.fault_code == "connection-error"
    assert fault_http.transient is True
    assert secret not in str(fault_http)

    # And unrecognized non-SDK exceptions are re-raised unchanged
    with pytest.raises(RuntimeError, match="unexpected internal failure"):
        map_sdk_error(RuntimeError("unexpected internal failure"))


def test_validate_decision_payload_should_reject_empty_non_object_and_invalid_confidence() -> None:
    # Given requests with standard and relaxed schemas to exercise confidence guards
    from context.scripts.decisions.providers.base import (
        ProviderFaultError,
        validate_decision_payload,
    )

    req_std = _make_request()
    req_no_conf_rule = _make_request(response_schema={"verdict": ["pass"]})
    req_wide_conf = _make_request(
        response_schema={"verdict": ["pass"], "confidence": "float(0.0..2.0)"}
    )

    # When validating empty content, JSON array, boolean confidence, and out-of-range confidence
    # Then each raises non-transient ProviderFaultError(fault_code="invalid-schema")
    for bad_raw in ("", "   ", None, '["not", "an", "object"]'):
        with pytest.raises(ProviderFaultError) as exc_info:
            validate_decision_payload(req_std, bad_raw)
        assert exc_info.value.fault_code == "invalid-schema"
        assert exc_info.value.transient is False

    with pytest.raises(ProviderFaultError, match="must be float") as bool_exc:
        validate_decision_payload(req_no_conf_rule, '{"verdict": "pass", "confidence": true}')
    assert bool_exc.value.fault_code == "invalid-schema"

    with pytest.raises(ProviderFaultError, match="outside") as range_exc:
        validate_decision_payload(req_wide_conf, '{"verdict": "pass", "confidence": 1.5}')
    assert range_exc.value.fault_code == "invalid-schema"


def test_invoke_openai_compatible_should_passthrough_provider_fault_and_reject_empty_choices() -> None:
    # Given a client raising ProviderFaultError directly and another returning empty choices
    from context.scripts.decisions.providers.base import (
        ProviderFaultError,
        invoke_openai_compatible,
    )

    class _FaultClient:  # io-boundary
        def __init__(self, **kwargs: Any) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=self._raise_fault,
                )
            )

        def _raise_fault(self, **kwargs: Any) -> Any:
            raise ProviderFaultError("Direct fault", http_status=402, fault_code="billing-error")

    class _EmptyChoicesClient:  # io-boundary
        def __init__(self, **kwargs: Any) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kw: SimpleNamespace(choices=[]),
                )
            )

    # When invoke_openai_compatible runs against both fake clients
    # Then ProviderFaultError propagates untouched and empty choices raise invalid-schema
    with pytest.raises(ProviderFaultError) as fault_exc:
        invoke_openai_compatible(
            provider_name="openrouter",
            client_cls=_FaultClient,
            base_url="https://example.invalid/v1",
            api_key="key",
            model_slug="m",
            request=_make_request(),
        )
    assert fault_exc.value.http_status == 402

    with pytest.raises(ProviderFaultError, match="no completion choices") as empty_exc:
        invoke_openai_compatible(
            provider_name="openrouter",
            client_cls=_EmptyChoicesClient,
            base_url="https://example.invalid/v1",
            api_key="key",
            model_slug="m",
            request=_make_request(),
        )
    assert empty_exc.value.fault_code == "invalid-schema"


def test_http_error_extraction_preflight_non_json_and_get_provider_with_models_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    # Given non-JSON and top-level-message HTTP error responses and a custom models.yaml
    import shutil
    from pathlib import Path

    from context.scripts.decisions.providers.base import (
        PreflightResult,
        extract_http_error_message,
        get_provider,
        http_get_preflight,
    )

    secret = "sk-secret-abc"
    req = httpx.Request("GET", "https://example.invalid/auth")
    resp_text = httpx.Response(502, text=f"Bad Gateway {secret}", request=req)
    resp_msg = httpx.Response(400, json={"message": f"Top-level failure {secret}"}, request=req)

    # When extracting redacted error messages
    msg_text = extract_http_error_message(resp_text, secrets=(secret,))
    msg_json = extract_http_error_message(resp_msg, secrets=(secret,))

    # Then both formats are extracted and redacted
    assert "Bad Gateway" in msg_text
    assert secret not in msg_text
    assert "Top-level failure" in msg_json
    assert secret not in msg_json

    # When http_get_preflight receives HTTP 200 with non-JSON text and an on_success callback
    _patch_httpx(monkeypatch, status_code=200, text_body="plain text ok")
    seen_bodies: list[Any] = []
    preflight_res = http_get_preflight(
        "https://example.invalid/health",
        on_success=lambda body: (seen_bodies.append(body) or PreflightResult(ok=True, http_status=200, message="ok")),
    )
    assert preflight_res.ok is True
    assert seen_bodies == [None]

    # When get_provider is called with an explicit models_path
    models_copy = Path(tmp_path) / "models.yaml"
    repo_models = Path(__file__).resolve().parents[3] / "context" / "models.yaml"
    shutil.copy2(repo_models, models_copy)
    provider = get_provider("openrouter", models_path=models_copy)
    assert provider.name == "openrouter"
    assert getattr(provider, "_models_path") == models_copy


@pytest.mark.parametrize(
    ("text_body", "json_body", "expected_ok"),
    [
        ("non-json-body", None, True),
        (None, {"data": "not-a-dict"}, True),
        (None, {"data": {"limit": 10.0, "usage": 10.0}}, False),
        (None, {"data": {"limit": 10.0, "usage": 2.5}}, True),
        (None, {"data": {}}, True),
    ],
)
def test_openrouter_preflight_should_handle_limit_usage_fallback_and_non_dict_bodies(
    monkeypatch: pytest.MonkeyPatch,
    text_body: str | None,
    json_body: dict[str, Any] | None,
    expected_ok: bool,
) -> None:
    # Given OPENROUTER_API_KEY and /auth/key returning varied balance/body shapes
    from context.scripts.decisions.providers.openrouter import OpenRouterProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key-123456")
    _patch_httpx(
        monkeypatch,
        status_code=200,
        json_body=json_body,
        text_body=text_body or "",
    )
    provider = OpenRouterProvider()

    # When preflight evaluates the /auth/key payload
    result = provider.preflight()

    # Then limit-minus-usage zero credits fails preflight while other shapes pass safely
    assert result.ok is expected_ok
