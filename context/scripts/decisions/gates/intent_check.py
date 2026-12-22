"""System-One dark-factory gate: `intent-check` (acceptance criteria vs diff)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from context.scripts.decisions.gates import (
    extract_payload_paths,
    find_protected_matches,
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    load_protected_patterns,
    safe_unit_float,
)
from context.scripts.decisions.providers.base import DecisionProvider

_GATE_NAME = "intent-check"
_DEFAULT_THRESHOLD = 0.85
_VALID_STATUSES = frozenset({"satisfied", "partial", "missing"})
_SATISFIED_SCORE_FLOOR = 0.80
_PARTIAL_SCORE_FLOOR = 0.40


def _clean_items(values: Any) -> list[str]:
    """Return unique non-empty stripped strings preserving first-seen order."""
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        return []
    seen: set[str] = set()
    ordered: list[str] = []
    for item in values:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                ordered.append(cleaned)
    return ordered


def _clamp_score(value: Any) -> float:
    """Coerce a numeric score into `[0.0, 1.0]`, defaulting invalid/non-finite values to `0.0`."""
    score = safe_unit_float(value)
    return 0.0 if score is None else score


def _status_from_score(score: float) -> str:
    """Map a normalised `noul` score in `[0.0, 1.0]` to its discrete status."""
    if score >= _SATISFIED_SCORE_FLOOR:
        return "satisfied"
    if score >= _PARTIAL_SCORE_FLOOR:
        return "partial"
    return "missing"


def _normalize_criteria_scores(raw_scores: Any) -> list[dict[str, Any]]:
    """Normalise per-criterion score entries from provider verdict payloads."""
    if not isinstance(raw_scores, list):
        return []
    normalized: list[dict[str, Any]] = []
    for entry in raw_scores:
        if not isinstance(entry, dict):
            continue
        criterion = str(entry.get("criterion") or "").strip()
        score = _clamp_score(entry.get("score"))
        raw_status = str(entry.get("status") or "").strip().lower()
        status = raw_status if raw_status in _VALID_STATUSES else _status_from_score(score)
        normalized.append(
            {
                "criterion": criterion,
                "score": score,
                "status": status,
            }
        )
    return normalized


def _parse_scope_creep(value: Any) -> bool:
    """Interpret boolean, string, or `noul` score representations of `scope-creep`."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num):
            return True
        return num >= 0.5
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1", "flagged"}
    return False


def _extract_answer_value(answers: dict[str, Any], key: str) -> Any:
    """Read a native Decisions API typed answer value if present."""
    entry = answers.get(key)
    if isinstance(entry, dict) and "value" in entry:
        return entry["value"]
    return entry


def evaluate_intent_check(
    payload: dict[str, Any] | None = None,
    *,
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Compare acceptance criteria / EARS requirements against diff and test names.

    Returns a JSON-serialisable dict containing `gate`, `action`, `degraded`,
    `protected-path`, `criteria-scores`, `scope-creep`, and `confidence`.
    Protected-path matches always force `action="escalate-ide"` and
    `protected-path=True`. Provider faults or `decision-mode=off` fail open to
    Sys2 (`degraded=True`, `action="escalate-ide"`).
    """
    rubric = load_gate_rubric(_GATE_NAME)
    source = payload if isinstance(payload, dict) else {}

    protected_patterns = load_protected_patterns(repo_root=repo_root)
    matched_protected = _clean_items(find_protected_matches(source, protected_patterns))
    if matched_protected:
        return {
            "gate": _GATE_NAME,
            "action": "escalate-ide",
            "degraded": False,
            "protected-path": True,
            "matched-protected-paths": matched_protected,
            "criteria-scores": [],
            "scope-creep": False,
            "confidence": 0.0,
            "rationale": "Protected path touched; human/Sys2 review required.",
        }

    criteria = _clean_items(source.get("acceptance-criteria") or source.get("acceptance_criteria"))
    diff = source.get("diff") if isinstance(source.get("diff"), str) else ""
    test_names = _clean_items(source.get("test-names") or source.get("test_names"))
    files = _clean_items(extract_payload_paths(source))

    raw_payload: dict[str, Any] = {
        "acceptance-criteria": criteria,
        "diff": diff,
        "test-names": test_names,
        "files": files,
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("diff",),
        list_keys=("acceptance-criteria", "test-names", "files"),
    )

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

    if isinstance(outcome.verdict, dict) and "matched-protected-paths" in outcome.verdict:
        matched = _clean_items(outcome.verdict.get("matched-protected-paths"))
        return {
            "gate": _GATE_NAME,
            "action": "escalate-ide",
            "degraded": False,
            "protected-path": True,
            "matched-protected-paths": matched,
            "criteria-scores": [],
            "scope-creep": False,
            "confidence": outcome.confidence,
            "rationale": "Protected path touched; human/Sys2 review required.",
        }

    if outcome.mode == "off" or outcome.degraded or outcome.verdict is None:
        reason = (
            "Sys1 intent-check skipped (decision-mode=off); verify criteria via Sys2."
            if outcome.mode == "off"
            else "Sys1 intent-check degraded; verify criteria via Sys2."
        )
        return {
            "gate": _GATE_NAME,
            "action": "escalate-ide",
            "degraded": True,
            "protected-path": False,
            "criteria-scores": [],
            "scope-creep": False,
            "confidence": None,
            "rationale": outcome.error_message or reason,
            "error-message": outcome.error_message,
        }

    verdict = outcome.verdict
    answers = verdict.get("answers") if isinstance(verdict.get("answers"), dict) else {}
    criteria_scores = _normalize_criteria_scores(verdict.get("criteria-scores"))
    missing_criteria = _clean_items(
        verdict.get("missing-criteria") or verdict.get("missing_criteria")
    )
    partial_criteria = _clean_items(
        verdict.get("partial-criteria") or verdict.get("partial_criteria")
    )
    raw_verdict = str(verdict.get("verdict") or "").strip().lower()
    raw_scope = verdict.get("scope-creep")
    if raw_scope is None:
        raw_scope = verdict.get("scope-creep-flag")
    if raw_scope is None:
        raw_scope = _extract_answer_value(answers, "scope-creep")
    scope_creep = _parse_scope_creep(raw_scope)
    confidence = safe_unit_float(outcome.confidence)
    if confidence is None:
        confidence = safe_unit_float(verdict.get("confidence"))

    coverage_status = str(_extract_answer_value(answers, "coverage-status") or "").strip().lower()
    criteria_alignment = safe_unit_float(_extract_answer_value(answers, "criteria-alignment"))

    has_gap = (
        any(entry["status"] in {"partial", "missing"} for entry in criteria_scores)
        or raw_verdict in {"partial", "block", "missing", "escalate"}
        or bool(missing_criteria or partial_criteria)
        or coverage_status in {"partial", "missing"}
    )
    if not criteria_scores and criteria:
        if criteria_alignment is None or criteria_alignment < _SATISFIED_SCORE_FLOOR:
            has_gap = True

    low_confidence = confidence is None or confidence < _DEFAULT_THRESHOLD
    action = "escalate-ide" if (scope_creep or has_gap or low_confidence) else "pass"

    return {
        "gate": _GATE_NAME,
        "action": action,
        "degraded": False,
        "protected-path": False,
        "criteria-scores": criteria_scores,
        "scope-creep": scope_creep,
        "confidence": confidence,
        "rationale": str(verdict.get("rationale") or "").strip(),
    }


__all__ = ["evaluate_intent_check"]
