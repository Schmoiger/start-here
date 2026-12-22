"""OpenRouter DecisionProvider supporting the native Decisions API and explicit Haiku chat."""

from __future__ import annotations

import math
import os
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
from openai import OpenAI

from context.scripts.decisions.config import get_provider_config
from context.scripts.decisions.providers.base import (
    ENDPOINT_CHANGED_FAULT,
    ChoiceQuestion,
    DecisionProvider,
    DecisionQuestion,
    DecisionRequest,
    DecisionResponse,
    NoulQuestion,
    PreflightResult,
    ProviderFaultError,
    ScoreQuestion,
    clamp_text_field,
    extract_http_error_message,
    http_get_preflight,
    invoke_openai_compatible,
    map_sdk_error,
)

DEFAULT_DECISIONS_ENDPOINT = "https://openrouter.ai/api/alpha/decisions"
CHAT_COMPLETIONS_MAX_TOKENS = 250
CLAMP_TEXT_MAX_CHARS = 240
_HAIKU_MODEL_ALIAS = "haiku"
_HAIKU_MODEL_SLUG = "anthropic/claude-haiku-5.5"

_DECISIONS_INPUT_RATE_PER_MILLION: dict[str, float] = {
    "~typesafe/jev-latest": 0.042,
    "~google/gemini-decision-latest": 0.10,
}


def _endpoint_changed_error(
    endpoint: str,
    detail: str,
    *,
    http_status: int | None = None,
) -> ProviderFaultError:
    """Build a non-retryable `endpoint-changed` fault referencing the configured endpoint."""
    message = (
        f"OpenRouter Decisions API endpoint {endpoint} may have changed: {detail}. "
        "Verify providers.openrouter.decisions-endpoint in context/models.yaml."
    )
    return ProviderFaultError(
        message,
        http_status=http_status,
        fault_code=ENDPOINT_CHANGED_FAULT,
        transient=False,
    )


def _fault_for_http_status(
    response: httpx.Response,
    endpoint: str,
    secrets: tuple[str, ...],
) -> ProviderFaultError:
    """Map a non-2xx Decisions API HTTP response to a typed ProviderFaultError."""
    status = response.status_code
    detail = extract_http_error_message(response, secrets=secrets)
    if status in (404, 410):
        return _endpoint_changed_error(
            endpoint,
            f"HTTP {status} ({detail})",
            http_status=status,
        )
    if status == 429:
        return ProviderFaultError(
            detail,
            http_status=status,
            fault_code="rate-limit",
            transient=True,
        )
    if status >= 500:
        return ProviderFaultError(
            detail,
            http_status=status,
            fault_code="server-error",
            transient=True,
        )
    if status in (401, 403):
        return ProviderFaultError(
            detail,
            http_status=status,
            fault_code="auth-error",
            transient=False,
        )
    if status == 402:
        return ProviderFaultError(
            detail,
            http_status=status,
            fault_code="billing-error",
            transient=False,
        )
    return ProviderFaultError(
        detail,
        http_status=status,
        fault_code="http-error",
        transient=False,
    )


def _to_wire_question(item: dict[str, Any]) -> dict[str, Any]:
    """Convert internal rubric question dict to OpenRouter Decisions API Zod schema."""
    q_type = str(item.get("type") or "choice")
    instructions = str(item.get("instructions") or item.get("prompt") or "")
    wire: dict[str, Any] = {"type": q_type}
    if instructions:
        wire["instructions"] = instructions

    if "criteria" in item:
        wire["criteria"] = item["criteria"]
    elif q_type == "choice":
        options = item.get("options") or ()
        wire["criteria"] = {str(opt): str(opt) for opt in options}
    elif q_type == "noul":
        wire["criteria"] = {
            "true": str(item.get("true") or "Yes / condition holds."),
            "false": str(item.get("false") or "No / condition does not hold."),
        }
    elif q_type == "score":
        legend = item.get("legend")
        if isinstance(legend, dict) and legend:
            wire["criteria"] = [
                str(v)
                for _, v in sorted(
                    legend.items(),
                    key=lambda kv: (0, int(kv[0]))
                    if str(kv[0]).lstrip("-").isdigit()
                    else (1, str(kv[0])),
                )
            ]
        else:
            lo = int(item.get("min", item.get("min-score", 0)))
            hi = int(item.get("max", item.get("max-score", 4)))
            wire["criteria"] = [str(level) for level in range(lo, hi + 1)]
    return wire


def _build_questions(request: DecisionRequest) -> dict[str, dict[str, Any]]:
    """Build the Decisions API `questions` record from typed objects, payload, or schema."""
    if request.questions:
        items = [question.to_dict() for question in request.questions]
    else:
        raw_questions = request.user_payload.get("questions")
        if isinstance(raw_questions, list) and raw_questions:
            items = [dict(item) for item in raw_questions if isinstance(item, dict)]
        else:
            verdict_spec = request.response_schema.get("verdict")
            if isinstance(verdict_spec, list) and verdict_spec:
                options = [str(opt) for opt in verdict_spec]
            else:
                options = ["pass", "narrow", "escalate"]

            items = [
                ChoiceQuestion(
                    id="verdict",
                    prompt=request.system_prompt,
                    options=tuple(options),
                ).to_dict()
            ]

    return {
        str(item["id"]): _to_wire_question(item)
        for item in items
    }


def _build_state(request: DecisionRequest) -> dict[str, Any]:
    """Serialize the request context into the Decisions API `state` object."""
    state_input = {
        key: value for key, value in request.user_payload.items() if key != "questions"
    }
    return {
        "rubric_id": request.rubric_id,
        "instructions": request.system_prompt,
        "input": state_input,
    }


def _parse_typed_answer(
    answer_id: str,
    raw_answer: Any,
    endpoint: str,
) -> tuple[dict[str, Any], float | None]:
    """Validate and normalize a single `noul`, `choice`, or `score` answer entry."""
    if not isinstance(raw_answer, dict):
        raise _endpoint_changed_error(
            endpoint,
            f"answer {answer_id!r} is not an object",
        )

    answer_type = raw_answer.get("type")
    if answer_type == "noul":
        value = raw_answer.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _endpoint_changed_error(
                endpoint,
                f"noul answer {answer_id!r} has non-numeric value",
            )
        prob = float(value)
        return {"type": "noul", "value": prob}, prob

    if answer_type == "choice":
        value = raw_answer.get("value") if "value" in raw_answer else raw_answer.get("choice")
        if not isinstance(value, str) or not value.strip():
            raise _endpoint_changed_error(
                endpoint,
                f"choice answer {answer_id!r} missing non-empty string value",
            )
        entry: dict[str, Any] = {
            "type": "choice",
            "value": value,
        }
        probs = raw_answer.get("probabilities")
        if isinstance(probs, dict):
            entry["probabilities"] = {
                str(k): float(v)
                for k, v in probs.items()
                if not isinstance(v, bool) and isinstance(v, (int, float))
            }
        raw_conf = raw_answer.get("confidence")
        conf: float | None = None
        if not isinstance(raw_conf, bool) and isinstance(raw_conf, (int, float)):
            conf = float(raw_conf)
            entry["confidence"] = conf
        return entry, conf

    if answer_type == "score":
        entry = {
            "type": "score",
            "value": raw_answer.get("value"),
        }
        legend = raw_answer.get("legend")
        if isinstance(legend, dict):
            entry["legend"] = {str(k): str(v) for k, v in legend.items()}
        return entry, None

    raise _endpoint_changed_error(
        endpoint,
        f"unsupported answer type {answer_type!r} for {answer_id!r}",
    )


def _compute_decisions_spend(
    usage: dict[str, Any],
    *,
    model_used: str,
    model_slug: str,
    tokens_in: int,
) -> float:
    """Prefer API-reported `usage.cost`; otherwise estimate from per-model input rates."""
    raw_cost = usage.get("cost")
    if raw_cost is not None and not isinstance(raw_cost, bool):
        return float(raw_cost)
    rate = _DECISIONS_INPUT_RATE_PER_MILLION.get(
        model_used,
        _DECISIONS_INPUT_RATE_PER_MILLION.get(model_slug, 0.0),
    )
    return (tokens_in / 1_000_000.0) * rate


def _parse_decisions_response(
    body: Any,
    *,
    endpoint: str,
    model_slug: str,
    latency_ms: int,
    http_status: int,
    provider_name: str,
) -> DecisionResponse:
    """Parse and validate a native OpenRouter Decisions API JSON payload."""
    if not isinstance(body, dict):
        raise _endpoint_changed_error(
            endpoint,
            "response body is not a JSON object",
            http_status=http_status,
        )

    raw_answers = body.get("answers")
    if not isinstance(raw_answers, dict) or not raw_answers:
        raise _endpoint_changed_error(
            endpoint,
            "response body missing non-empty 'answers' object",
            http_status=http_status,
        )

    parsed_answers: dict[str, dict[str, Any]] = {}
    choice_confidence: float | None = None
    first_noul_confidence: float | None = None
    for answer_id, raw_answer in raw_answers.items():
        entry, inferred_conf = _parse_typed_answer(str(answer_id), raw_answer, endpoint)
        parsed_answers[str(answer_id)] = entry
        if entry["type"] == "choice" and inferred_conf is not None and choice_confidence is None:
            choice_confidence = inferred_conf
        if entry["type"] == "noul" and inferred_conf is not None and first_noul_confidence is None:
            first_noul_confidence = inferred_conf

    verdict: dict[str, Any] = {"answers": parsed_answers}
    verdict_answer = parsed_answers.get("verdict")
    if verdict_answer is not None and "value" in verdict_answer:
        verdict["verdict"] = verdict_answer["value"]
        confidence = verdict_answer.get("confidence")
    elif "verdict" in body:
        verdict["verdict"] = body["verdict"]
        confidence = body.get("confidence")
    else:
        confidence = body.get("confidence")

    if confidence is None:
        confidence = (
            choice_confidence if choice_confidence is not None else (first_noul_confidence or 0.0)
        )
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(float(confidence))
        or not (0.0 <= float(confidence) <= 1.0)
    ):
        raise _endpoint_changed_error(
            endpoint,
            f"invalid confidence value {confidence!r}",
            http_status=http_status,
        )

    for text_field in ("rationale", "remediation"):
        raw_text = body.get(text_field)
        if isinstance(raw_text, str):
            verdict[text_field] = clamp_text_field(raw_text, max_chars=CLAMP_TEXT_MAX_CHARS)

    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    tokens_in = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    tokens_out = 0
    model_used = str(body.get("model") or model_slug)
    spend_usd = _compute_decisions_spend(
        usage,
        model_used=model_used,
        model_slug=model_slug,
        tokens_in=tokens_in,
    )

    return DecisionResponse(
        verdict=verdict,
        confidence=float(confidence),
        provider=provider_name,
        model=model_used,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=spend_usd,
        latency_ms=latency_ms,
        http_status=http_status,
    )


class OpenRouterProvider(DecisionProvider):
    """DecisionProvider backed by OpenRouter native Decisions API and explicit Haiku chat."""

    name = "openrouter"

    def __init__(
        self,
        models_path: Path | None = None,
        model_alias: str | None = None,
    ) -> None:
        self._models_path = models_path
        self._model_alias = model_alias

    def _load_settings(self) -> tuple[str, str, str, str, str, str, str]:
        spec = f"{self.name}:{self._model_alias}" if self._model_alias else self.name
        cfg = get_provider_config(spec, models_path=self._models_path)
        api_key_env = str(cfg.get("api-key-env") or "OPENROUTER_API_KEY")
        api_key = os.environ.get(api_key_env, "").strip()
        base_url = str(cfg["base-url"])
        model_slug = str(cfg["model-slug"])
        decisions_endpoint = str(cfg.get("decisions-endpoint") or DEFAULT_DECISIONS_ENDPOINT)
        preflight_url = str(cfg.get("preflight-endpoint") or f"{base_url.rstrip('/')}/auth/key")
        selected_alias = str(cfg.get("selected-model-alias") or self._model_alias or "jev")
        return (
            api_key_env,
            api_key,
            base_url,
            model_slug,
            decisions_endpoint,
            preflight_url,
            selected_alias,
        )

    def _invoke_decisions_api(
        self,
        *,
        api_key: str,
        model_slug: str,
        decisions_endpoint: str,
        request: DecisionRequest,
    ) -> DecisionResponse:
        """POST a typed decision request to the configured OpenRouter Decisions API."""
        payload = {
            "model": model_slug,
            "state": _build_state(request),
            "questions": _build_questions(request),
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-Title": "agent-harness",
        }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=request.timeout_seconds) as client:
                response = client.post(decisions_endpoint, json=payload, headers=headers)
        except ProviderFaultError:
            raise
        except Exception as exc:
            raise map_sdk_error(exc, secrets=(api_key,)) from exc

        latency_ms = max(0, int((time.perf_counter() - started) * 1000))
        if not (200 <= response.status_code < 300):
            raise _fault_for_http_status(response, decisions_endpoint, secrets=(api_key,))

        try:
            body = response.json()
        except ValueError as exc:
            raise _endpoint_changed_error(
                decisions_endpoint,
                f"non-JSON response body ({exc})",
                http_status=response.status_code,
            ) from exc

        return _parse_decisions_response(
            body,
            endpoint=decisions_endpoint,
            model_slug=model_slug,
            latency_ms=latency_ms,
            http_status=response.status_code,
            provider_name=self.name,
        )

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        """Invoke OpenRouter Decisions API for jev/gemini or chat completions for explicit haiku."""
        (
            api_key_env,
            api_key,
            base_url,
            model_slug,
            decisions_endpoint,
            _,
            selected_alias,
        ) = self._load_settings()
        if not api_key:
            raise ProviderFaultError(
                f"Missing required environment variable: {api_key_env}",
                fault_code="auth-error",
                transient=False,
            )

        if "jev-router" in model_slug:
            raise ProviderFaultError(
                f"Unsupported routing model slug: {model_slug}",
                fault_code="invalid-model",
                transient=False,
            )

        if selected_alias == _HAIKU_MODEL_ALIAS or model_slug == _HAIKU_MODEL_SLUG:
            bounded_request = (
                replace(request, max_tokens=CHAT_COMPLETIONS_MAX_TOKENS)
                if request.max_tokens > CHAT_COMPLETIONS_MAX_TOKENS
                else request
            )
            return invoke_openai_compatible(
                provider_name=self.name,
                client_cls=OpenAI,
                base_url=base_url,
                api_key=api_key,
                model_slug=model_slug,
                request=bounded_request,
                default_headers={"X-Title": "agent-harness"},
                extra_body={"usage": {"include": True}},
                zero_spend=False,
                secrets=(api_key,),
            )

        return self._invoke_decisions_api(
            api_key=api_key,
            model_slug=model_slug,
            decisions_endpoint=decisions_endpoint,
            request=request,
        )

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        """Query OpenRouter `/api/v1/auth/key` to verify credentials."""
        api_key_env, api_key, _, _, _, preflight_url, _ = self._load_settings()
        if not api_key:
            return PreflightResult(
                ok=False,
                http_status=None,
                message=f"Missing required environment variable: {api_key_env}",
            )

        return http_get_preflight(
            preflight_url,
            timeout_seconds=timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}"},
            secrets=(api_key,),
        )


__all__ = [
    "ChoiceQuestion",
    "DEFAULT_DECISIONS_ENDPOINT",
    "DecisionQuestion",
    "NoulQuestion",
    "OpenRouterProvider",
    "ScoreQuestion",
]
