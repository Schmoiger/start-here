"""Phase 2 System-One gate: calibrated review-gate screener with Sys0 protected-path guard."""

from __future__ import annotations

import fnmatch
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from context.scripts.decisions import decide
from context.scripts.decisions.config import get_gate_config, load_decision_config
from context.scripts.decisions.gates import (
    fit_payload_to_budget,
    load_gate_rubric,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

_DEFAULT_GATE_THRESHOLD = 0.85


@dataclass(frozen=True)
class ReviewGateResult:
    """Structured outcome of screening a Sys2 review gate via System-One."""

    gate_name: str
    action: str
    selected_agents: list[str]
    matched_protected_paths: list[str]
    threshold: float
    degraded: bool
    confidence: float | None = None
    rationale: str = ""
    error_message: str | None = None
    recommended_agents: list[str] = field(default_factory=list)


def _dedupe_non_empty(values: Sequence[str]) -> list[str]:
    """Return unique non-empty stripped strings preserving first-seen order."""
    seen: set[str] = set()
    ordered: list[str] = []
    for item in values:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


def _matches_glob(rel_path: str, pattern: str) -> bool:
    """Return True if `rel_path` matches a `protected-paths` glob pattern."""
    normalized = rel_path.replace("\\", "/").lstrip("./")
    posix_path = PurePosixPath(normalized)
    if hasattr(posix_path, "full_match"):
        return bool(posix_path.full_match(pattern))
    return fnmatch.fnmatch(normalized, pattern) or (
        pattern.startswith("**/") and fnmatch.fnmatch(normalized, pattern[3:])
    )


def _find_protected_matches(touched_files: Sequence[str], patterns: Sequence[str]) -> list[str]:
    """Return touched file paths matching any `Sys0` protected-path glob."""
    return [
        path
        for path in touched_files
        if any(_matches_glob(path, pattern) for pattern in patterns)
    ]


def _select_narrow_agents(
    raw_recommended: Any,
    panel: Sequence[str],
) -> list[str]:
    """Filter Sys1 recommended agents to valid `panel` members, retaining at least one."""
    panel_set = set(panel)
    selected: list[str] = []
    if isinstance(raw_recommended, list):
        for agent in _dedupe_non_empty([a for a in raw_recommended if isinstance(a, str)]):
            if agent in panel_set:
                selected.append(agent)
    if not selected and panel:
        return [panel[0]]
    return selected


def screen_review_gate(
    *,
    gate_name: str,
    touched_files: Sequence[str],
    diff_summary: str = "",
    candidate_agents: Sequence[str] = (),
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    models_path: Path | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> ReviewGateResult:
    """Screen a Sys2 review gate through Sys0 protected-paths and calibrated Sys1 rubric."""
    rubric = load_gate_rubric("review-gate")
    cfg = load_decision_config(models_path=models_path)
    gate_cfg = get_gate_config(gate_name, models_path=models_path)

    threshold = float(gate_cfg.get("threshold", _DEFAULT_GATE_THRESHOLD))
    allow_zero_reviewer = bool(gate_cfg.get("allow-zero-reviewer", False))
    narrow_only = bool(gate_cfg.get("narrow-only", False))
    protected_patterns = tuple(str(p) for p in cfg.get("protected-paths", []))

    panel = _dedupe_non_empty(candidate_agents)
    cleaned_files = _dedupe_non_empty(touched_files)
    matched_protected = _find_protected_matches(cleaned_files, protected_patterns)

    if matched_protected:
        return ReviewGateResult(
            gate_name=gate_name,
            action="escalate-ide",
            selected_agents=list(panel),
            matched_protected_paths=matched_protected,
            threshold=threshold,
            degraded=False,
            confidence=0.0,
            rationale=f"Sys0 protected path match forced Sys2 escalation: {', '.join(matched_protected)}",
        )

    raw_payload: dict[str, Any] = {
        "gate": gate_name,
        "candidate-agents": list(panel),
        "touched-files": list(cleaned_files),
        "diff-summary": truncate_to_token_budget(diff_summary, 250),
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("diff-summary",),
        list_keys=("touched-files",),
    )

    eval_result = decide.evaluate(
        gate=rubric.gate,
        build_gate=gate_name,
        rubric=rubric,
        user_payload=bounded_payload,
        decision_mode=decision_mode,
        provider=provider,
        task_id=task_id,
        workflow=workflow,
        branch=branch,
        repo_root=repo_root,
    )

    if eval_result.decision_mode == "off":
        return ReviewGateResult(
            gate_name=gate_name,
            action="escalate-ide",
            selected_agents=list(panel),
            matched_protected_paths=[],
            threshold=threshold,
            degraded=False,
            confidence=None,
            rationale="Decision mode is off; escalated to full Sys2 panel.",
        )

    if eval_result.degraded or eval_result.verdict is None:
        return ReviewGateResult(
            gate_name=gate_name,
            action="escalate-ide",
            selected_agents=list(panel),
            matched_protected_paths=[],
            threshold=threshold,
            degraded=True,
            confidence=None,
            rationale=eval_result.error_message or "Sys1 degraded; escalated to full Sys2 panel.",
            error_message=eval_result.error_message,
        )

    verdict_dict = eval_result.verdict
    confidence = (
        float(eval_result.confidence)
        if eval_result.confidence is not None
        else float(verdict_dict.get("confidence", 0.0))
    )
    raw_verdict = str(verdict_dict.get("verdict") or "").strip().lower()
    rationale = str(verdict_dict.get("rationale") or "")
    raw_recommended = verdict_dict.get("recommended-agents", [])
    narrow_agents = _select_narrow_agents(raw_recommended, panel)

    if confidence < threshold or raw_verdict not in {"pass", "narrow", "short-circuit"}:
        return ReviewGateResult(
            gate_name=gate_name,
            action="escalate-ide",
            selected_agents=list(panel),
            matched_protected_paths=[],
            threshold=threshold,
            degraded=False,
            confidence=confidence,
            rationale=rationale or "Confidence below threshold or explicit escalation.",
            recommended_agents=narrow_agents,
        )

    if narrow_only or not allow_zero_reviewer or raw_verdict == "narrow":
        return ReviewGateResult(
            gate_name=gate_name,
            action="narrow",
            selected_agents=narrow_agents,
            matched_protected_paths=[],
            threshold=threshold,
            degraded=False,
            confidence=confidence,
            rationale=rationale,
            recommended_agents=narrow_agents,
        )

    return ReviewGateResult(
        gate_name=gate_name,
        action="short-circuit",
        selected_agents=[],
        matched_protected_paths=[],
        threshold=threshold,
        degraded=False,
        confidence=confidence,
        rationale=rationale,
        recommended_agents=[],
    )


__all__ = ["ReviewGateResult", "screen_review_gate"]
