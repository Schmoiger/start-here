"""Zero-I/O passthrough DecisionProvider for System-One off/offline mode."""

from __future__ import annotations

from pathlib import Path

from context.scripts.decisions.config import get_provider_config
from context.scripts.decisions.providers.base import (
    DecisionProvider,
    DecisionRequest,
    DecisionResponse,
    PreflightResult,
)


class NoopProvider(DecisionProvider):
    """Performs zero network I/O and routes decisions immediately to Sys2."""

    name = "noop"

    def __init__(self, models_path: Path | None = None) -> None:
        self._models_path = models_path

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        """Return an immediate `escalate-ide` passthrough with zero tokens and spend."""
        cfg = get_provider_config(self.name, models_path=self._models_path)
        model_slug = str(cfg.get("model-slug") or self.name)
        return DecisionResponse(
            verdict={
                "verdict": "escalate-ide",
                "action": "escalate-ide",
                "rubric-id": request.rubric_id,
                "rationale": "Noop provider passthrough to Sys2 IDE agent",
            },
            confidence=0.0,
            provider=self.name,
            model=model_slug,
            tokens_in=0,
            tokens_out=0,
            spend_usd=0.0,
            latency_ms=0,
            http_status=200,
        )

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        """Report immediate readiness without performing any network I/O."""
        _ = timeout_seconds
        return PreflightResult(
            ok=True,
            http_status=200,
            message="Noop provider ready (offline passthrough)",
        )
