"""System-One decision provider adapters and registry factory."""

from context.scripts.decisions.providers.base import (
    DecisionProvider,
    DecisionRequest,
    DecisionResponse,
    PreflightResult,
    ProviderFaultError,
    get_provider,
)
from context.scripts.decisions.providers.local import LocalProvider
from context.scripts.decisions.providers.noop import NoopProvider
from context.scripts.decisions.providers.openrouter import OpenRouterProvider
from context.scripts.decisions.providers.typesafe import TypeSafeProvider

__all__ = [
    "DecisionProvider",
    "DecisionRequest",
    "DecisionResponse",
    "LocalProvider",
    "NoopProvider",
    "OpenRouterProvider",
    "PreflightResult",
    "ProviderFaultError",
    "TypeSafeProvider",
    "get_provider",
]
