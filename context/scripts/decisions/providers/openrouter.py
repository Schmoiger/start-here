"""OpenRouter DecisionProvider using the official OpenAI Python SDK."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from openai import OpenAI

from context.scripts.decisions.config import get_provider_config
from context.scripts.decisions.providers.base import (
    DecisionProvider,
    DecisionRequest,
    DecisionResponse,
    PreflightResult,
    ProviderFaultError,
    http_get_preflight,
    invoke_openai_compatible,
)


def _to_float(value: Any) -> float | None:
    """Convert a JSON numeric field to float when possible."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _extract_credit_metrics(body: Any) -> tuple[float | None, float | None, float | None]:
    """Return ``(remaining, usage, limit)`` credit metrics from `/auth/key` JSON."""
    if not isinstance(body, dict):
        return None, None, None
    data = body.get("data")
    if not isinstance(data, dict):
        return None, None, None
    limit = _to_float(data.get("limit"))
    usage = _to_float(data.get("usage"))
    remaining = _to_float(data.get("limit_remaining"))
    if remaining is None and limit is not None and usage is not None:
        remaining = limit - usage
    return remaining, usage, limit


def _format_credit_details(
    remaining: float | None,
    usage: float | None,
    limit: float | None,
) -> str:
    """Format non-null OpenRouter credit metrics into a concise status suffix."""
    parts: list[str] = []
    if remaining is not None:
        parts.append(f"remaining=${remaining:.2f}")
    if usage is not None:
        parts.append(f"usage=${usage:.2f}")
    if limit is not None:
        parts.append(f"limit=${limit:.2f}")
    return ", ".join(parts)


def _remaining_credit_exhausted(body: Any) -> bool:
    """Return True when OpenRouter `/auth/key` payload reports zero remaining balance."""
    remaining, _, _ = _extract_credit_metrics(body)
    return remaining is not None and remaining <= 0.0


def _evaluate_openrouter_auth_body(body: Any) -> PreflightResult:
    """Validate remaining credit balance from OpenRouter `/auth/key` JSON body."""
    remaining, usage, limit = _extract_credit_metrics(body)
    details = _format_credit_details(remaining, usage, limit)
    if remaining is not None and remaining <= 0.0:
        msg = "OpenRouter account has zero remaining credits"
        if details:
            msg = f"{msg} ({details})"
        return PreflightResult(
            ok=False,
            http_status=200,
            message=msg,
        )
    msg = (
        f"OpenRouter key verified ({details})"
        if details
        else "OpenRouter key verified with available credits"
    )
    return PreflightResult(
        ok=True,
        http_status=200,
        message=msg,
    )


class OpenRouterProvider(DecisionProvider):
    """DecisionProvider backed by OpenRouter via the official OpenAI Python SDK."""

    name = "openrouter"

    def __init__(self, models_path: Path | None = None) -> None:
        self._models_path = models_path

    def _load_settings(self) -> tuple[str, str, str, str, str]:
        cfg = get_provider_config(self.name, models_path=self._models_path)
        api_key_env = str(cfg.get("api-key-env") or "OPENROUTER_API_KEY")
        api_key = os.environ.get(api_key_env, "").strip()
        base_url = str(cfg["base-url"])
        model_slug = str(cfg["model-slug"])
        preflight_url = str(cfg.get("preflight-endpoint") or f"{base_url.rstrip('/')}/auth/key")
        return api_key_env, api_key, base_url, model_slug, preflight_url

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        """Call OpenRouter chat completions with usage accounting and validate JSON output."""
        api_key_env, api_key, base_url, model_slug, _ = self._load_settings()
        if not api_key:
            raise ProviderFaultError(
                f"Missing required environment variable: {api_key_env}",
                fault_code="auth-error",
                transient=False,
            )

        return invoke_openai_compatible(
            provider_name=self.name,
            client_cls=OpenAI,
            base_url=base_url,
            api_key=api_key,
            model_slug=model_slug,
            request=request,
            default_headers={"X-Title": "agent-harness"},
            extra_body={"usage": {"include": True}},
            zero_spend=False,
            secrets=(api_key,),
        )

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        """Query OpenRouter `/api/v1/auth/key` to verify credentials and credit balance."""
        api_key_env, api_key, _, _, preflight_url = self._load_settings()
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
            on_success=_evaluate_openrouter_auth_body,
        )
