"""Local OpenAI-compatible DecisionProvider (e.g. Laya / so1) with zero USD spend."""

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
    http_get_preflight,
    invoke_openai_compatible,
)


class LocalProvider(DecisionProvider):
    """DecisionProvider targeting a local OpenAI-compatible inference server."""

    name = "local"

    def __init__(self, models_path: Path | None = None) -> None:
        self._models_path = models_path

    def _load_settings(self) -> tuple[str, str]:
        cfg = get_provider_config(self.name, models_path=self._models_path)
        base_url = os.environ.get("LOCAL_DECISION_URL", "").strip() or str(cfg["base-url"])
        model_slug = os.environ.get("LOCAL_DECISION_MODEL", "").strip() or str(cfg["model-slug"])
        return base_url, model_slug

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        """Invoke the local OpenAI-compatible endpoint with `spend_usd` forced to `0.0`."""
        base_url, model_slug = self._load_settings()
        return invoke_openai_compatible(
            provider_name=self.name,
            client_cls=OpenAI,
            base_url=base_url,
            api_key="local",
            model_slug=model_slug,
            request=request,
            zero_spend=True,
        )

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        """Check reachability of the local OpenAI-compatible `/models` endpoint."""
        base_url, _ = self._load_settings()
        return http_get_preflight(
            f"{base_url.rstrip('/')}/models",
            timeout_seconds=timeout_seconds,
            success_message="Local decision endpoint reachable",
        )
