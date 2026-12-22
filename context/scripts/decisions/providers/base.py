"""Base contracts, fault mapping, shared SDK helpers, and registry for System-One providers."""

from __future__ import annotations

import inspect
import json
import math
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import openai

from context.scripts.decisions.config import split_engine_spec
from context.scripts.decisions.env_loader import redact_secrets
from context.scripts.decisions.rubric_loader import (
    ProviderFaultError,
    Rubric,
    clamp_text_field,
    validate_rubric_output,
)

ENDPOINT_CHANGED_FAULT = "endpoint-changed"
DECISIONS_API_UNAVAILABLE_FAULT = "decisions-api-unavailable"
HEADLESS_RUNTIME_UNAVAILABLE_FAULT = "headless-runtime-unavailable"


class RuntimeDelegationRequired(Exception):
    """Non-degraded signal requesting in-session runtime delegation (e.g. flash_lite)."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "agy",
        reason: str = "",
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.reason = reason
        self.request_id = request_id


@dataclass(frozen=True)
class NoulQuestion:
    """Typed boolean/probability (`noul`) question for the Decisions API."""

    id: str
    prompt: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this question into the Decisions API wire format."""
        return {"id": self.id, "type": "noul", "prompt": self.prompt}


@dataclass(frozen=True)
class ChoiceQuestion:
    """Typed categorical (`choice`) question for the Decisions API."""

    id: str
    prompt: str
    options: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize this question into the Decisions API wire format."""
        return {
            "id": self.id,
            "type": "choice",
            "prompt": self.prompt,
            "options": list(self.options),
        }


@dataclass(frozen=True)
class ScoreQuestion:
    """Typed bounded numeric (`score`) question for the Decisions API."""

    id: str
    prompt: str
    min_score: int = 0
    max_score: int = 4
    legend: dict[str, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this question into the Decisions API wire format."""
        payload: dict[str, Any] = {
            "id": self.id,
            "type": "score",
            "prompt": self.prompt,
            "min": self.min_score,
            "max": self.max_score,
        }
        if self.legend is not None:
            payload["legend"] = dict(self.legend)
        return payload


DecisionQuestion = NoulQuestion | ChoiceQuestion | ScoreQuestion


@dataclass(frozen=True)
class DecisionRequest:
    """Immutable input payload for a System-One decision provider call."""

    rubric_id: str
    system_prompt: str
    user_payload: dict[str, Any]
    response_schema: dict[str, Any]
    max_tokens: int = 256
    temperature: float = 0.0
    timeout_seconds: float = 10.0
    questions: tuple[DecisionQuestion, ...] = ()


@dataclass(frozen=True)
class DecisionResponse:
    """Immutable normalized response returned by a DecisionProvider."""

    verdict: dict[str, Any]
    confidence: float
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    spend_usd: float
    latency_ms: int
    http_status: int = 200


@dataclass(frozen=True)
class PreflightResult:
    """Outcome of a provider credential and endpoint readiness check."""

    ok: bool
    http_status: int | None = None
    message: str = ""


class DecisionProvider(ABC):
    """Abstract base class for System-One decision provider adapters."""

    name: str

    @abstractmethod
    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        """Execute a structured decision request and return a validated response."""

    @abstractmethod
    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        """Verify provider credentials, reachability, and readiness."""


def _fault_code_for_status(status_code: int | None) -> str:
    """Map an HTTP status code to a normalized provider fault code."""
    if status_code in (401, 403):
        return "auth-error"
    if status_code == 402:
        return "billing-error"
    if status_code in (404, 410):
        return ENDPOINT_CHANGED_FAULT
    if status_code == 429:
        return "rate-limit"
    if status_code is not None and status_code >= 500:
        return "server-error"
    return "http-error"


def map_sdk_error(exc: Exception, secrets: tuple[str, ...] = ()) -> ProviderFaultError:
    """Translate an OpenAI SDK or httpx exception into a ProviderFaultError."""
    sanitized = redact_secrets(str(exc), secrets)

    if isinstance(exc, openai.APITimeoutError):
        return ProviderFaultError(sanitized, fault_code="timeout", transient=True)
    if isinstance(exc, openai.APIConnectionError):
        return ProviderFaultError(sanitized, fault_code="connection-error", transient=True)
    if isinstance(exc, openai.APIStatusError):
        status = getattr(exc, "status_code", None)
        transient = status == 429 or (status is not None and status >= 500)
        return ProviderFaultError(
            sanitized,
            http_status=status,
            fault_code=_fault_code_for_status(status),
            transient=transient,
        )
    if isinstance(exc, openai.OpenAIError):
        return ProviderFaultError(sanitized, fault_code="transport-error", transient=False)
    if isinstance(exc, httpx.TimeoutException):
        return ProviderFaultError(sanitized, fault_code="timeout", transient=True)
    if isinstance(exc, httpx.HTTPError):
        return ProviderFaultError(sanitized, fault_code="connection-error", transient=True)

    raise exc


def validate_decision_payload(
    request: DecisionRequest,
    raw_content: str | None,
) -> tuple[dict[str, Any], float]:
    """Parse JSON content and validate it against `request.response_schema`."""
    if not isinstance(raw_content, str) or not raw_content.strip():
        raise ProviderFaultError(
            "Provider returned empty response content",
            fault_code="invalid-schema",
            transient=False,
        )

    try:
        parsed = json.loads(raw_content)
    except json.JSONDecodeError as exc:
        raise ProviderFaultError(
            f"Malformed JSON in provider response: {exc}",
            fault_code="invalid-schema",
            transient=False,
        ) from exc

    if not isinstance(parsed, dict):
        raise ProviderFaultError(
            "Provider response JSON must decode to an object",
            fault_code="invalid-schema",
            transient=False,
        )

    rubric = Rubric(
        id=request.rubric_id,
        version="1.0.0",
        gate=request.rubric_id,
        max_input_tokens=1,
        max_output_tokens=request.max_tokens,
        system_prompt=request.system_prompt,
        required_output_fields=request.response_schema,
    )
    validated = validate_rubric_output(rubric, parsed)

    raw_confidence = validated.get("confidence", 0.0)
    if isinstance(raw_confidence, bool) or not isinstance(raw_confidence, (int, float)):
        raise ProviderFaultError(
            "Field 'confidence' must be float",
            fault_code="invalid-schema",
            transient=False,
        )
    confidence = float(raw_confidence)
    if not math.isfinite(confidence) or not (0.0 <= confidence <= 1.0):
        raise ProviderFaultError(
            f"Field 'confidence'={confidence} outside [0.0, 1.0]",
            fault_code="invalid-schema",
            transient=False,
        )
    return validated, confidence


def invoke_openai_compatible(
    *,
    provider_name: str,
    client_cls: type[Any],
    base_url: str,
    api_key: str,
    model_slug: str,
    request: DecisionRequest,
    default_headers: dict[str, str] | None = None,
    extra_body: dict[str, Any] | None = None,
    zero_spend: bool = False,
    secrets: tuple[str, ...] = (),
) -> DecisionResponse:
    """Invoke an OpenAI-compatible chat completions endpoint and normalize its response."""
    client_kwargs: dict[str, Any] = {
        "base_url": base_url,
        "api_key": api_key,
        "timeout": request.timeout_seconds,
    }
    if default_headers:
        client_kwargs["default_headers"] = default_headers

    system_content = request.system_prompt
    if request.response_schema:
        schema_str = json.dumps(request.response_schema, separators=(",", ":"))
        system_content = f"{system_content}\nRequired JSON schema: {schema_str}"

    create_kwargs: dict[str, Any] = {
        "model": model_slug,
        "messages": [
            {"role": "system", "content": system_content},
            {"role": "user", "content": json.dumps(request.user_payload)},
        ],
        "max_tokens": request.max_tokens,
        "temperature": request.temperature,
        "response_format": {"type": "json_object"},
    }
    if extra_body:
        create_kwargs["extra_body"] = extra_body

    started = time.perf_counter()
    try:
        client = client_cls(**client_kwargs)
        completion = client.chat.completions.create(**create_kwargs)
    except ProviderFaultError:
        raise
    except Exception as exc:
        raise map_sdk_error(exc, secrets=secrets) from exc

    latency_ms = max(0, int((time.perf_counter() - started) * 1000))
    choices = getattr(completion, "choices", None)
    if not choices:
        raise ProviderFaultError(
            "Provider returned no completion choices",
            fault_code="invalid-schema",
            transient=False,
        )

    message = getattr(choices[0], "message", None)
    verdict, confidence = validate_decision_payload(request, getattr(message, "content", None))

    usage = getattr(completion, "usage", None)
    tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
    tokens_out = int(getattr(usage, "completion_tokens", 0) or 0)
    raw_cost = getattr(usage, "cost", None)
    spend_usd = 0.0 if zero_spend or raw_cost is None else float(raw_cost)
    model_used = str(getattr(completion, "model", None) or model_slug)

    return DecisionResponse(
        verdict=verdict,
        confidence=confidence,
        provider=provider_name,
        model=model_used,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=spend_usd,
        latency_ms=latency_ms,
        http_status=200,
    )


def extract_http_error_message(response: httpx.Response, secrets: tuple[str, ...] = ()) -> str:
    """Extract and redact an upstream HTTP error message from a response body."""
    raw_message = response.text or f"HTTP {response.status_code}"
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        error_obj = body.get("error")
        if isinstance(error_obj, dict) and error_obj.get("message"):
            raw_message = str(error_obj["message"])
        elif body.get("message"):
            raw_message = str(body["message"])
    return redact_secrets(raw_message, secrets)


def http_get_preflight(
    url: str,
    *,
    timeout_seconds: float = 5.0,
    headers: dict[str, str] | None = None,
    secrets: tuple[str, ...] = (),
    success_message: str = "Endpoint reachable",
    on_success: Callable[[Any], PreflightResult] | None = None,
) -> PreflightResult:
    """Execute a bounded HTTP GET preflight probe and return a PreflightResult."""
    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            response = client.get(url, headers=headers or {})
    except httpx.HTTPError as exc:
        return PreflightResult(
            ok=False,
            http_status=None,
            message=redact_secrets(str(exc), secrets),
        )

    if not (200 <= response.status_code < 300):
        return PreflightResult(
            ok=False,
            http_status=response.status_code,
            message=extract_http_error_message(response, secrets),
        )

    if on_success is not None:
        try:
            body = response.json()
        except ValueError:
            body = None
        return on_success(body)

    return PreflightResult(
        ok=True,
        http_status=response.status_code,
        message=success_message,
    )


def get_provider(name: str, models_path: Path | None = None) -> DecisionProvider:
    """Instantiate and return a concrete DecisionProvider by registry name or `<runtime>:<model>` spec."""
    if not name.strip():
        raise ValueError(f"Unknown decision provider: {name!r}")

    runtime, model_alias = split_engine_spec(name)
    key = "noop" if runtime == "off" else runtime

    if key == "agy":
        try:
            from context.scripts.decisions.providers.agy import AgyProvider
        except ModuleNotFoundError as exc:
            raise ProviderFaultError(
                "AGY provider module is unavailable in this runtime",
                fault_code=HEADLESS_RUNTIME_UNAVAILABLE_FAULT,
                transient=False,
            ) from exc
        provider_cls: type[DecisionProvider] = AgyProvider
    else:
        from context.scripts.decisions.providers.local import LocalProvider
        from context.scripts.decisions.providers.noop import NoopProvider
        from context.scripts.decisions.providers.openrouter import OpenRouterProvider
        from context.scripts.decisions.providers.typesafe import TypeSafeProvider

        registry: dict[str, type[DecisionProvider]] = {
            "noop": NoopProvider,
            "openrouter": OpenRouterProvider,
            "typesafe": TypeSafeProvider,
            "local": LocalProvider,
        }
        resolved_cls = registry.get(key)
        if resolved_cls is None:
            raise ValueError(f"Unknown decision provider: {name!r}")
        provider_cls = resolved_cls

    init_kwargs: dict[str, Any] = {}
    params = inspect.signature(provider_cls.__init__).parameters
    if models_path is not None and "models_path" in params:
        init_kwargs["models_path"] = models_path
    if model_alias is not None and "model_alias" in params:
        init_kwargs["model_alias"] = model_alias
    return provider_cls(**init_kwargs)


__all__ = [
    "ChoiceQuestion",
    "DECISIONS_API_UNAVAILABLE_FAULT",
    "DecisionProvider",
    "DecisionQuestion",
    "DecisionRequest",
    "DecisionResponse",
    "ENDPOINT_CHANGED_FAULT",
    "HEADLESS_RUNTIME_UNAVAILABLE_FAULT",
    "NoulQuestion",
    "PreflightResult",
    "ProviderFaultError",
    "RuntimeDelegationRequired",
    "ScoreQuestion",
    "clamp_text_field",
    "extract_http_error_message",
    "get_provider",
    "http_get_preflight",
    "invoke_openai_compatible",
    "map_sdk_error",
    "validate_decision_payload",
]
