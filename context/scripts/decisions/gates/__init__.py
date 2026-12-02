"""Phase 1 System-One co-located decision gates and shared payload helpers."""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from context.scripts.decisions.mode import resolve_mode
from context.scripts.decisions.providers.base import (
    DecisionProvider,
    DecisionRequest,
    ProviderFaultError,
    get_provider,
)
from context.scripts.decisions.rubric_loader import Rubric, load_rubric

MAX_SYS1_INPUT_TOKENS = 1000
_GATES_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class GateCallOutcome:
    """Normalized outcome of invoking a System-One gate rubric."""

    degraded: bool
    mode: str
    verdict: dict[str, Any] | None
    confidence: float | None
    error_message: str | None = None


def estimate_tokens(text: str) -> int:
    """Estimate token count conservatively from word and character lengths."""
    if not text.strip():
        return 0
    return max(len(text.split()), math.ceil(len(text) / 4))


def truncate_to_token_budget(text: str, max_tokens: int) -> str:
    """Truncate `text` so `estimate_tokens(result) <= max_tokens`."""
    cleaned = text.strip()
    if max_tokens <= 0:
        return ""
    if not cleaned or estimate_tokens(cleaned) <= max_tokens:
        return cleaned

    words = cleaned.split()
    suffix = "..."
    lo, hi = 0, len(words)
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = " ".join(words[:mid]).strip()
        if candidate:
            candidate = f"{candidate}{suffix}"
        if estimate_tokens(candidate) <= max_tokens:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1

    if best:
        return best

    max_chars = max(1, max_tokens * 4 - len(suffix))
    if max_tokens * 4 <= len(suffix):
        return cleaned[: max_tokens * 4]
    return f"{cleaned[:max_chars]}{suffix}"


def _payload_tokens(payload: dict[str, Any]) -> int:
    """Return conservative token estimate for JSON-serialized `payload`."""
    return estimate_tokens(json.dumps(payload))


def fit_payload_to_budget(
    payload: dict[str, Any],
    max_tokens: int,
    *,
    text_keys: Sequence[str] = (),
    list_keys: Sequence[str] = (),
) -> dict[str, Any]:
    """Compact `payload` deterministically so serialized JSON stays within `max_tokens`."""
    ceiling = max(1, min(max_tokens, MAX_SYS1_INPUT_TOKENS))
    compacted = copy.deepcopy(payload)
    if _payload_tokens(compacted) <= ceiling:
        return compacted

    for key in text_keys:
        val = compacted.get(key)
        if not isinstance(val, str) or not val:
            continue
        budget = max(16, estimate_tokens(val) // 2)
        while _payload_tokens(compacted) > ceiling and budget >= 8:
            compacted[key] = truncate_to_token_budget(val, budget)
            if budget == 8:
                break
            budget = max(8, budget // 2)
        if _payload_tokens(compacted) <= ceiling:
            return compacted

    for key in list_keys:
        items = compacted.get(key)
        if not isinstance(items, list):
            continue
        while items and _payload_tokens(compacted) > ceiling:
            items.pop()
        if _payload_tokens(compacted) <= ceiling:
            return compacted

    for key, val in list(compacted.items()):
        if _payload_tokens(compacted) <= ceiling:
            break
        if isinstance(val, str) and val:
            compacted[key] = truncate_to_token_budget(val, 16)
        elif isinstance(val, list):
            while val and _payload_tokens(compacted) > ceiling:
                val.pop()

    return compacted


def load_gate_rubric(gate_name: str) -> Rubric:
    """Load and validate the co-located `<gate>-rubric.yaml` file."""
    return load_rubric(_GATES_DIR / f"{gate_name}-rubric.yaml")


def invoke_gate_rubric(
    *,
    rubric: Rubric,
    user_payload: dict[str, Any],
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
) -> GateCallOutcome:
    """Resolve mode/provider and execute one bounded System-One rubric call."""
    active_provider = provider
    if decision_mode is not None:
        normalized_mode = decision_mode.strip().lower()
    elif active_provider is not None:
        normalized_mode = "system-one"
    else:
        resolved = resolve_mode()
        normalized_mode = resolved.decision_mode
        if normalized_mode == "system-one":
            try:
                active_provider = get_provider(resolved.provider)
            except (ProviderFaultError, ValueError, KeyError) as exc:
                return GateCallOutcome(
                    degraded=True,
                    mode="system-one",
                    verdict=None,
                    confidence=None,
                    error_message=str(exc),
                )

    if normalized_mode == "off":
        return GateCallOutcome(
            degraded=False,
            mode="off",
            verdict=None,
            confidence=None,
        )

    if active_provider is None:
        resolved = resolve_mode(decision_mode="system-one")
        try:
            active_provider = get_provider(resolved.provider)
        except (ProviderFaultError, ValueError, KeyError) as exc:
            return GateCallOutcome(
                degraded=True,
                mode="system-one",
                verdict=None,
                confidence=None,
                error_message=str(exc),
            )

    request = DecisionRequest(
        rubric_id=rubric.id,
        system_prompt=rubric.system_prompt,
        user_payload=user_payload,
        response_schema=rubric.required_output_fields,
        max_tokens=rubric.max_output_tokens,
    )
    try:
        response = active_provider.invoke(request)
    except Exception as exc:
        return GateCallOutcome(
            degraded=True,
            mode="system-one",
            verdict=None,
            confidence=None,
            error_message=str(exc),
        )

    return GateCallOutcome(
        degraded=False,
        mode="system-one",
        verdict=dict(response.verdict),
        confidence=float(response.confidence),
    )


__all__ = [
    "GateCallOutcome",
    "MAX_SYS1_INPUT_TOKENS",
    "estimate_tokens",
    "fit_payload_to_budget",
    "invoke_gate_rubric",
    "load_gate_rubric",
    "truncate_to_token_budget",
]
