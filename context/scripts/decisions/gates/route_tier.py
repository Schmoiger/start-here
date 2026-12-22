"""Dark-factory System-One gate: model tier router (`route-tier`)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from context.scripts.decisions.config import get_gate_config
from context.scripts.decisions.gates import (
    extract_payload_paths,
    find_protected_matches,
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    load_protected_patterns,
    safe_unit_float,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

_VALID_TIERS = ("small", "medium", "large", "max")


def _safe_int(value: Any, default: int = 0) -> int:
    """Convert numeric input to non-negative int without raising."""
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return max(0, int(value))
    try:
        return max(0, int(str(value).strip()))
    except (ValueError, TypeError):
        return default


def _build_compact_payload(payload: Mapping[str, Any], max_input_tokens: int) -> dict[str, Any]:
    """Build a bounded compact routing payload within `max_input_tokens`."""
    files = extract_payload_paths(payload)
    file_count = _safe_int(payload.get("file-count", payload.get("file_count")), len(files))
    diff_lines = _safe_int(payload.get("diff-lines", payload.get("diff_lines")), 0)
    ambiguity = str(payload.get("ambiguity") or "unknown").strip().lower()
    summary = str(payload.get("task-summary") or payload.get("task_summary") or "").strip()
    diff = str(payload.get("diff") or "").strip()

    raw_payload: dict[str, Any] = {
        "files": files[:40],
        "file-count": file_count,
        "diff-lines": diff_lines,
        "ambiguity": ambiguity,
        "task-summary": truncate_to_token_budget(summary, 160),
    }
    if diff:
        raw_payload["diff"] = truncate_to_token_budget(diff, 400)

    return fit_payload_to_budget(
        raw_payload,
        max_input_tokens,
        text_keys=("diff", "task-summary"),
        list_keys=("files",),
    )


def _normalize_tier(raw_tier: Any, *, protected: bool, ambiguity: str) -> str:
    """Normalize a raw tier verdict and forbid `small` when protected."""
    candidate = str(raw_tier or "").strip().lower()
    if candidate not in _VALID_TIERS:
        return "large" if protected and ambiguity in {"high", "critical"} else "medium"
    if protected and candidate == "small":
        return "large" if ambiguity in {"high", "critical"} else "medium"
    return candidate


def evaluate_route_tier(
    payload: Mapping[str, Any],
    *,
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Classify task scope, ambiguity, and protected-path risk into a model tier."""
    rubric = load_gate_rubric("route-tier")
    protected_patterns = load_protected_patterns(repo_root=repo_root)
    matched_protected = find_protected_matches(payload, protected_patterns)
    is_protected = bool(matched_protected)
    ambiguity = str(payload.get("ambiguity") or "unknown").strip().lower()

    if is_protected:
        fallback_tier = "large" if ambiguity in {"high", "critical"} else "medium"
        return {
            "gate": "route-tier",
            "degraded": False,
            "action": "escalate-ide",
            "tier": fallback_tier,
            "protected-path": True,
            "matched-protected-paths": matched_protected,
            "confidence": 0.0,
            "error-message": None,
        }

    bounded_payload = _build_compact_payload(payload, rubric.max_input_tokens)
    outcome = invoke_gate_rubric(
        rubric=rubric,
        user_payload=bounded_payload,
        provider=provider,
        decision_mode=decision_mode,
        task_id=task_id,
        workflow=workflow,
        branch=branch,
        repo_root=repo_root,
    )

    if outcome.degraded or outcome.verdict is None:
        fallback_tier = "large" if is_protected and ambiguity in {"high", "critical"} else "medium"
        return {
            "gate": "route-tier",
            "degraded": True,
            "action": "escalate-ide",
            "tier": fallback_tier,
            "protected-path": is_protected,
            "matched-protected-paths": matched_protected,
            "confidence": outcome.confidence,
            "error-message": outcome.error_message,
        }

    verdict = outcome.verdict
    raw_tier = verdict.get("tier")
    if raw_tier is None:
        answers = verdict.get("answers")
        tier_answer = answers.get("tier") if isinstance(answers, Mapping) else None
        if isinstance(tier_answer, Mapping):
            raw_tier = tier_answer.get("value")
    tier = _normalize_tier(raw_tier, protected=is_protected, ambiguity=ambiguity)
    confidence = safe_unit_float(outcome.confidence)
    if confidence is None:
        confidence = safe_unit_float(verdict.get("confidence"))

    models_path = (repo_root / "context" / "models.yaml") if repo_root else None
    gate_cfg = get_gate_config("route-tier", models_path=models_path if (models_path and models_path.is_file()) else None)
    threshold = float(gate_cfg.get("confidence-threshold", 0.85))
    below_threshold = confidence is None or confidence < threshold
    action = "escalate-ide" if (is_protected or below_threshold) else "short-circuit"
    return {
        "gate": "route-tier",
        "degraded": False,
        "action": action,
        "tier": tier,
        "protected-path": is_protected,
        "matched-protected-paths": matched_protected,
        "confidence": confidence,
        "error-message": outcome.error_message,
    }
