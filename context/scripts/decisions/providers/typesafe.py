"""Direct TypeSafe System-One DecisionProvider adapter."""

from __future__ import annotations

import os
from pathlib import Path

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


class TypeSafeProvider(DecisionProvider):
    """DecisionProvider communicating directly with the TypeSafe System-One API."""

    name = "typesafe"

    def __init__(self, models_path: Path | None = None) -> None:
        self._models_path = models_path

    def _load_settings(self) -> tuple[str, str, str, str]:
        cfg = get_provider_config(self.name, models_path=self._models_path)
        api_key_env = str(cfg.get("api-key-env") or "TYPESAFE_API_KEY")
        api_key = os.environ.get(api_key_env, "").strip()
        base_url = str(cfg["base-url"])
        model_slug = str(cfg["model-slug"])
        return api_key_env, api_key, base_url, model_slug

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        """Invoke the TypeSafe API and translate the response to a DecisionResponse."""
        api_key_env, api_key, base_url, model_slug = self._load_settings()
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
            zero_spend=False,
            secrets=(api_key,),
        )

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        """Verify `TYPESAFE_API_KEY` presence and TypeSafe API endpoint readiness."""
        api_key_env, api_key, base_url, _ = self._load_settings()
        if not api_key:
            return PreflightResult(
                ok=False,
                http_status=None,
                message=f"Missing required environment variable: {api_key_env}",
            )

        return http_get_preflight(
            f"{base_url.rstrip('/')}/models",
            timeout_seconds=timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}"},
            secrets=(api_key,),
            success_message="TypeSafe endpoint reachable",
        )
