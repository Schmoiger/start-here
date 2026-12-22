"""Phase 1 System-One gate: small-task H1-H8 heuristics and R1-R7 rubric screener."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from context.scripts.decisions.gates import (
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

_SEVERITY = {"GREEN": 0, "AMBER": 1, "RED": 2}
_RUBRIC_IDS = tuple(f"R{i}" for i in range(1, 8))
_DEFAULT_RUBRIC_PROMPTS = {
    "R1": "One coherent change with decided end state?",
    "R2": "Would independent reviewer materially change outcome?",
    "R3": "Part of effort already in flight under another workflow?",
    "R4": "Durable keep or throwaway exploration?",
    "R5": "Human wants it in-session (HITL) or async?",
    "R6": "Could git+human rebuild without tasks doc?",
    "R7": "Skill, standard, or rule covers dominant work class?",
}


@dataclass(frozen=True)
class FitnessResult:
    """Structured pre-flight fitness screening outcome for `small-task.yaml`."""

    verdict: str
    heuristics: dict[str, str]
    rubric_scores: dict[str, str]
    recommended_workflow: str
    requires_human_approval: bool
    human_approved: bool
    degraded: bool
    confidence: float | None = None
    lean_away_items: list[str] = field(default_factory=list)
    rationale: str = ""
    error_message: str | None = None


def _evaluate_heuristics(metrics: Mapping[str, Any]) -> dict[str, str]:
    """Deterministically evaluate small-task H1-H8 numeric heuristics."""
    files = int(metrics.get("estimated_primary_files", 0) or 0)
    lines = int(metrics.get("estimated_changed_lines", 0) or 0)
    raw_units = metrics.get("bundled_logical_units")
    units = 1 if raw_units is None else int(raw_units)

    if files > 5 or lines > 200:
        h1 = "RED"
    elif files > 3 or lines > 100:
        h1 = "AMBER"
    else:
        h1 = "GREEN"

    return {
        "H1": h1,
        "H2": "RED" if bool(metrics.get("needs_task_decomposition", False)) else "GREEN",
        "H3": "RED" if bool(metrics.get("requires_evidence_gate", False)) else "GREEN",
        "H4": "RED" if bool(metrics.get("output_consumed_by_later_phase", False)) else "GREEN",
        "H5": "RED" if bool(metrics.get("requires_multi_role_parallel", False)) else "GREEN",
        "H6": "RED" if bool(metrics.get("touches_irreversible_surface", False)) else "GREEN",
        "H7": (
            "AMBER"
            if bool(metrics.get("framework_improvement_needing_measurement", False))
            else "GREEN"
        ),
        "H8": "RED" if units > 1 else "GREEN",
    }


def _load_rubric_questions(workflow_path: Path | None) -> dict[str, str]:
    """Extract compact R1-R7 question summaries from `small-task.yaml` when available."""
    questions = dict(_DEFAULT_RUBRIC_PROMPTS)
    if workflow_path is None or not workflow_path.is_file():
        return questions

    try:
        parsed = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return questions

    if not isinstance(parsed, dict):
        return questions
    fitness_block = parsed.get("fitness")
    rubric_block = fitness_block.get("rubric") if isinstance(fitness_block, dict) else None
    raw_questions = rubric_block.get("questions") if isinstance(rubric_block, dict) else None
    if not isinstance(raw_questions, list):
        return questions

    for item in raw_questions:
        if not isinstance(item, dict):
            continue
        qid = str(item.get("id") or "").strip().upper()
        qtext = str(item.get("question") or "").strip()
        if qid in questions and qtext:
            questions[qid] = truncate_to_token_budget(qtext, 16)
    return questions


def screen_fitness(
    *,
    task_summary: str,
    metrics: Mapping[str, Any],
    provider: DecisionProvider | None = None,
    workflow_path: Path | None = None,
    decision_mode: str | None = None,
) -> FitnessResult:
    """Screen `small-task.yaml` H1-H8 heuristics and R1-R7 rubric into GREEN/AMBER/RED."""
    rubric = load_gate_rubric("fitness")
    heuristics = _evaluate_heuristics(metrics)
    heuristic_verdict = max(heuristics.values(), key=lambda val: _SEVERITY[val])

    raw_payload: dict[str, Any] = {
        "task-summary": truncate_to_token_budget(task_summary, 120),
        "metrics": dict(metrics),
        "heuristics": heuristics,
        "rubric-questions": _load_rubric_questions(workflow_path),
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("task-summary",),
    )
    if rubric.questions:
        bounded_payload["questions"] = [dict(q) for q in rubric.questions]

    outcome = invoke_gate_rubric(
        rubric=rubric,
        user_payload=bounded_payload,
        provider=provider,
        decision_mode=decision_mode,
    )

    rubric_scores = {rid: "GREEN" for rid in _RUBRIC_IDS}
    lean_away_items: list[str] = []

    has_gate_verdict = (
        outcome.verdict is not None
        and not outcome.degraded
        and str(outcome.verdict.get("verdict") or "").strip().lower() != "escalate-ide"
    )
    if has_gate_verdict and outcome.verdict is not None:
        raw_verdict = str(outcome.verdict.get("verdict") or "amber").strip().upper()
        if raw_verdict not in _SEVERITY:
            raw_verdict = "AMBER"

        raw_lean = outcome.verdict.get("lean-away-items", [])
        if isinstance(raw_lean, list):
            for item in raw_lean:
                if isinstance(item, str):
                    rid = item.strip().upper()
                    if rid in rubric_scores and rid not in lean_away_items:
                        lean_away_items.append(rid)

        lean_status = "RED" if raw_verdict == "RED" else "AMBER"
        for rid in lean_away_items:
            rubric_scores[rid] = lean_status

        if lean_away_items and raw_verdict == "GREEN":
            raw_verdict = "AMBER"

        final_verdict = (
            heuristic_verdict
            if _SEVERITY[heuristic_verdict] >= _SEVERITY[raw_verdict]
            else raw_verdict
        )
        sys1_workflow = str(outcome.verdict.get("recommended-workflow") or "small-task").strip()
        if final_verdict == "RED" and sys1_workflow in {"", "small-task"}:
            recommended_workflow = "build"
        else:
            recommended_workflow = sys1_workflow or "small-task"
        rationale = str(outcome.verdict.get("rationale") or "")
    else:
        rubric_scores = {rid: "AMBER" for rid in _RUBRIC_IDS}
        if heuristic_verdict == "RED":
            final_verdict = "RED"
            recommended_workflow = "build"
        else:
            final_verdict = "AMBER"
            recommended_workflow = "small-task"
        rationale = (
            outcome.error_message
            or "Sys1 unavailable or off; deterministic H1-H8 enforced with human hitl confirmation."
        )

    return FitnessResult(
        verdict=final_verdict,
        heuristics=heuristics,
        rubric_scores=rubric_scores,
        recommended_workflow=recommended_workflow,
        requires_human_approval=True,
        human_approved=False,
        degraded=outcome.degraded,
        confidence=outcome.confidence,
        lean_away_items=lean_away_items,
        rationale=rationale,
        error_message=outcome.error_message,
    )


__all__ = ["FitnessResult", "screen_fitness"]
