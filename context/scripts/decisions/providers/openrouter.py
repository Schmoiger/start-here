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


def _remaining_credit_exhausted(body: Any) -> bool:
    """Return True when OpenRouter `/auth/key` payload reports zero remaining balance."""
    if not isinstance(body, dict):
        return False
    data = body.get("data")
    if not isinstance(data, dict):
        return False
    remaining = data.get("limit_remaining")
    if remaining is not None:
        return float(remaining) <= 0.0
    limit = data.get("limit")
    usage = data.get("usage")
    if limit is not None and usage is not None:
        return float(limit) - float(usage) <= 0.0
    return False


def _evaluate_openrouter_auth_body(body: Any) -> PreflightResult:
    """Validate remaining credit balance from OpenRouter `/auth/key` JSON body."""
    if _remaining_credit_exhausted(body):
        return PreflightResult(
            ok=False,
            http_status=200,
            message="OpenRouter account has zero remaining credits",
        )
    return PreflightResult(
        ok=True,
        http_status=200,
        message="OpenRouter key verified with available credits",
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
