"""System-One decision provider adapters and registry factory."""

from typing import Any

from context.scripts.decisions.providers.base import (
    ChoiceQuestion,
    DecisionProvider,
    DecisionQuestion,
    DecisionRequest,
    DecisionResponse,
    NoulQuestion,
    PreflightResult,
    ProviderFaultError,
    RuntimeDelegationRequired,
    ScoreQuestion,
    get_provider,
)
from context.scripts.decisions.providers.local import LocalProvider
from context.scripts.decisions.providers.noop import NoopProvider
from context.scripts.decisions.providers.openrouter import OpenRouterProvider
from context.scripts.decisions.providers.typesafe import TypeSafeProvider


def __getattr__(name: str) -> Any:
    """Lazily expose optional provider adapters such as AgyProvider."""
    if name == "AgyProvider":
        from context.scripts.decisions.providers.agy import AgyProvider

        return AgyProvider
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "AgyProvider",
    "ChoiceQuestion",
    "DecisionProvider",
    "DecisionQuestion",
    "DecisionRequest",
    "DecisionResponse",
    "LocalProvider",
    "NoopProvider",
    "NoulQuestion",
    "OpenRouterProvider",
    "PreflightResult",
    "ProviderFaultError",
    "RuntimeDelegationRequired",
    "ScoreQuestion",
    "TypeSafeProvider",
    "get_provider",
]
