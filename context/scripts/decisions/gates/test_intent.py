"""System-One dark-factory gate: `test-intent` (Detroit-school test diff screener)."""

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

_GATE_NAME = "test-intent"
_DEFAULT_THRESHOLD = 0.85
_ANTI_PATTERN_KEYS = (
    "mock-tautology",
    "assertion-free",
    "duplicate-tests",
    "slow-patterns",
)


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


def _is_test_path(path: str) -> bool:
    """Return True if `path` looks like a test file under `**/tests/**` or common conventions."""
    normalized = path.replace("\\", "/").lstrip("./").lower()
    parts = normalized.split("/")
    filename = parts[-1] if parts else ""
    if "tests" in parts[:-1] or "__tests__" in parts[:-1]:
        return True
    return (
        filename.startswith("test_")
        or filename.endswith("_test.py")
        or ".test." in filename
        or ".spec." in filename
    )


def _parse_flag(value: Any) -> bool:
    """Interpret boolean, string, or `noul` score representations of an anti-pattern flag."""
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


def _clamp_confidence(value: Any) -> float | None:
    """Coerce a finite confidence value into `[0.0, 1.0]`, returning `None` otherwise."""
    return safe_unit_float(value)


def _extract_answer_value(answers: dict[str, Any], key: str) -> Any:
    """Read a native Decisions API typed answer value if present."""
    entry = answers.get(key)
    if isinstance(entry, dict) and "value" in entry:
        return entry["value"]
    return entry


def evaluate_test_intent(
    payload: dict[str, Any] | None = None,
    *,
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Inspect `**/tests/**` diffs for mock-tautology, padding, duplicate, and slow patterns.

    Skips provider invocation cleanly when no test files changed. Protected-path
    matches force `action="escalate-ide"` and `protected-path=True`. Provider
    faults or `decision-mode=off` fail open to Sys2 (`degraded=True`).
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
            "skipped": False,
            "protected-path": True,
            "matched-protected-paths": matched_protected,
            "mock-tautology": False,
            "assertion-free": False,
            "duplicate-tests": False,
            "slow-patterns": False,
            "flags": [],
            "confidence": 0.0,
            "rationale": "Protected path touched; human/Sys2 review required.",
        }

    files = _clean_items(extract_payload_paths(source))
    diff = source.get("diff") if isinstance(source.get("diff"), str) else ""
    test_files = [path for path in files if _is_test_path(path)]

    if not test_files:
        return {
            "gate": _GATE_NAME,
            "action": "pass",
            "degraded": False,
            "skipped": True,
            "protected-path": False,
            "mock-tautology": False,
            "assertion-free": False,
            "duplicate-tests": False,
            "slow-patterns": False,
            "flags": [],
            "confidence": None,
            "rationale": "No test files changed; test-intent gate skipped.",
        }

    raw_payload: dict[str, Any] = {
        "files": test_files,
        "diff": diff,
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("diff",),
        list_keys=("files",),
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
            "skipped": False,
            "protected-path": True,
            "matched-protected-paths": matched,
            "mock-tautology": False,
            "assertion-free": False,
            "duplicate-tests": False,
            "slow-patterns": False,
            "flags": [],
            "confidence": outcome.confidence,
            "rationale": "Protected path touched; human/Sys2 review required.",
        }

    if outcome.mode == "off" or outcome.degraded or outcome.verdict is None:
        reason = (
            "Sys1 test-intent skipped (decision-mode=off); inspect tests via Sys2."
            if outcome.mode == "off"
            else "Sys1 test-intent degraded; inspect tests via Sys2."
        )
        return {
            "gate": _GATE_NAME,
            "action": "escalate-ide",
            "degraded": True,
            "skipped": False,
            "protected-path": False,
            "mock-tautology": False,
            "assertion-free": False,
            "duplicate-tests": False,
            "slow-patterns": False,
            "flags": [],
            "confidence": None,
            "rationale": outcome.error_message or reason,
            "error-message": outcome.error_message,
        }

    verdict = outcome.verdict
    answers = verdict.get("answers") if isinstance(verdict.get("answers"), dict) else {}
    parsed_flags = {
        key: _parse_flag(
            verdict.get(key)
            if key in verdict and verdict.get(key) is not None
            else _extract_answer_value(answers, key)
        )
        for key in _ANTI_PATTERN_KEYS
    }
    explicit_flags = _clean_items(verdict.get("flags"))
    combined_flags = list(explicit_flags)
    for key in _ANTI_PATTERN_KEYS:
        if parsed_flags[key] and key not in combined_flags:
            combined_flags.append(key)

    confidence = _clamp_confidence(outcome.confidence)
    if confidence is None:
        confidence = _clamp_confidence(verdict.get("confidence"))

    raw_verdict = str(verdict.get("verdict") or "").strip().lower()
    low_confidence = confidence is None or confidence < _DEFAULT_THRESHOLD
    action = (
        "escalate-ide"
        if (combined_flags or low_confidence or raw_verdict == "block")
        else "pass"
    )

    return {
        "gate": _GATE_NAME,
        "action": action,
        "degraded": False,
        "skipped": False,
        "protected-path": False,
        "mock-tautology": parsed_flags["mock-tautology"],
        "assertion-free": parsed_flags["assertion-free"],
        "duplicate-tests": parsed_flags["duplicate-tests"],
        "slow-patterns": parsed_flags["slow-patterns"],
        "flags": combined_flags,
        "confidence": confidence,
        "rationale": str(verdict.get("rationale") or "").strip(),
    }


__all__ = ["evaluate_test_intent"]
