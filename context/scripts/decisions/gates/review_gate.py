"""Phase 2 System-One gate: calibrated review-gate screener with Sys0 protected-path guard."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from context.scripts.decisions import decide
from context.scripts.decisions.config import get_gate_config, load_decision_config
from context.scripts.decisions.gates import (
    find_protected_matches,
    fit_payload_to_budget,
    load_gate_rubric,
    safe_unit_float,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

logger = logging.getLogger(__name__)
_DEFAULT_GATE_THRESHOLD = 0.85
_SHORT_CIRCUIT_MIN_CONFIDENCE = 0.92
_SHADOW_SHORT_CIRCUIT_GATES = frozenset({"sprint-review", "test-plan-review"})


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
    shadow_short_circuit: bool = False
    shadow_recommendation: str | None = None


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
    tests_green: bool = True,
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
    narrow_only = (
        bool(gate_cfg.get("narrow-only", False)) or gate_name == "final-holistic-review"
    )
    if "shadow-short-circuit" in gate_cfg:
        shadow_mode = bool(gate_cfg["shadow-short-circuit"])
    elif "shadow-short-circuit" in cfg:
        shadow_mode = bool(cfg["shadow-short-circuit"])
    else:
        shadow_mode = True
    protected_patterns = tuple(str(p) for p in cfg.get("protected-paths", []))

    panel = _dedupe_non_empty(candidate_agents)
    cleaned_files = _dedupe_non_empty(touched_files)
    matched_protected = find_protected_matches({"touched-files": cleaned_files}, protected_patterns)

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
        "tests-green": bool(tests_green),
        "diff-summary": truncate_to_token_budget(diff_summary, 12000),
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
    confidence = safe_unit_float(eval_result.confidence)
    if confidence is None:
        confidence = safe_unit_float(verdict_dict.get("confidence"))
    raw_verdict = str(verdict_dict.get("verdict") or "").strip().lower()
    rationale = str(verdict_dict.get("rationale") or "")
    raw_recommended = verdict_dict.get("recommended-agents", [])
    narrow_agents = _select_narrow_agents(raw_recommended, panel)

    if (
        confidence is None
        or confidence < threshold
        or raw_verdict not in {"pass", "narrow", "short-circuit"}
    ):
        return ReviewGateResult(
            gate_name=gate_name,
            action="escalate-ide",
            selected_agents=list(panel),
            matched_protected_paths=[],
            threshold=threshold,
            degraded=False,
            confidence=confidence,
            rationale=rationale or "Confidence invalid/below threshold or explicit escalation.",
            recommended_agents=narrow_agents,
        )

    if (
        gate_name in _SHADOW_SHORT_CIRCUIT_GATES
        and not narrow_only
        and raw_verdict in {"pass", "short-circuit"}
        and tests_green
        and confidence >= _SHORT_CIRCUIT_MIN_CONFIDENCE
    ):
        if shadow_mode:
            shadow_note = (
                f"Shadow short-circuit recommended for {gate_name} at confidence={confidence:.2f}; "
                "retaining reviewers while shadow-short-circuit is enabled."
            )
            logger.info("%s", shadow_note)
            return ReviewGateResult(
                gate_name=gate_name,
                action="narrow",
                selected_agents=narrow_agents,
                matched_protected_paths=[],
                threshold=threshold,
                degraded=False,
                confidence=confidence,
                rationale=f"{rationale} ({shadow_note})" if rationale else shadow_note,
                recommended_agents=narrow_agents,
                shadow_short_circuit=True,
                shadow_recommendation="short-circuit",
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
            shadow_short_circuit=False,
            shadow_recommendation="short-circuit",
        )

    if narrow_only or not allow_zero_reviewer or raw_verdict == "narrow" or not tests_green:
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
