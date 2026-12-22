"""Append-only kebab-case JSONL telemetry writer for System-One decisions."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from context.scripts.decisions.env_loader import redact_secrets

VALID_OUTCOMES: frozenset[str] = frozenset(
    {
        "short-circuit",
        "narrow",
        "escalate",
        "pass",
        "block",
        "degraded",
        "delegate-runtime",
        "advisory-warn",
    }
)

DECISION_LOG_REL_PATH = Path("artefacts") / "build" / "metrics" / "decision-log.jsonl"


def _utc_timestamp() -> str:
    """Return the current UTC timestamp formatted as ISO 8601 (`YYYY-MM-DDTHH:MM:SSZ`)."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_confidence(confidence: float | None) -> float | None:
    """Validate optional confidence score is None or a finite float in [0.0, 1.0]."""
    if confidence is None:
        return None
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise ValueError(f"Invalid decision telemetry confidence {confidence!r}: expected float or None")
    value = float(confidence)
    if not math.isfinite(value) or not (0.0 <= value <= 1.0):
        raise ValueError(f"Invalid decision telemetry confidence {value}: must be within [0.0, 1.0]")
    return value


def append_record(
    *,
    repo_root: Path | str,
    branch: str,
    task_id: str,
    workflow: str,
    gate: str,
    provider: str,
    model: str,
    tokens_in: int,
    tokens_out: int,
    spend_usd: float,
    latency_ms: int,
    confidence: float | None,
    outcome: str,
    http_status: int | None = None,
    fault_code: str | None = None,
    error: str | None = None,
    request_id: str | None = None,
    secrets: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Validate and append one immutable kebab-case JSONL record to `decision-log.jsonl`."""
    if outcome not in VALID_OUTCOMES:
        raise ValueError(
            f"Invalid decision telemetry outcome {outcome!r}; "
            f"expected one of {sorted(VALID_OUTCOMES)}"
        )

    validated_confidence = _validate_confidence(confidence)
    secret_tuple = tuple(s for s in (secrets or ()) if s)

    record: dict[str, Any] = {
        "ts": _utc_timestamp(),
        "branch": redact_secrets(branch, secret_tuple),
        "task-id": redact_secrets(task_id, secret_tuple),
        "workflow": redact_secrets(workflow, secret_tuple),
        "gate": redact_secrets(gate, secret_tuple),
        "provider": provider,
        "model": model,
        "tokens-in": int(tokens_in),
        "tokens-out": int(tokens_out),
        "spend-usd": float(spend_usd),
        "latency-ms": int(latency_ms),
        "confidence": validated_confidence,
        "http-status": http_status,
        "outcome": outcome,
    }
    if fault_code is not None:
        record["fault-code"] = redact_secrets(fault_code, secret_tuple)
    if error is not None:
        record["error"] = redact_secrets(error, secret_tuple)
    if request_id is not None:
        record["request-id"] = redact_secrets(request_id, secret_tuple)

    log_path = Path(repo_root) / DECISION_LOG_REL_PATH
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")

    return record


__all__ = [
    "DECISION_LOG_REL_PATH",
    "VALID_OUTCOMES",
    "append_record",
]
