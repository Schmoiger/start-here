"""Phase 1 System-One gate: JIT context, standards, rules, and skills pruner."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from context.scripts.decisions.gates import (
    estimate_tokens,
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider


@dataclass(frozen=True)
class PruneResult:
    """Result of pruning candidate standards, rules, and skills for a subagent prompt."""

    standard_citations: list[str]
    selected_rules: list[str]
    selected_skills: list[str]
    overhead_tokens: int
    degraded: bool
    confidence: float | None = None
    rationale: str = ""
    error_message: str | None = None


def _citation_id(item: Mapping[str, Any]) -> str:
    """Return canonical `path§section` citation ID for a standard entry."""
    path = str(item.get("path") or "").strip()
    section = str(item.get("section") or "").strip()
    return f"{path}§{section}" if section else path


def _item_tokens(item: Mapping[str, Any]) -> int:
    """Return declared token cost or conservative estimate for a candidate item."""
    raw = item.get("tokens")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return max(1, estimate_tokens(str(item.get("summary") or item.get("path") or "")))


def _compact_candidates(
    items: Sequence[Mapping[str, Any]],
    *,
    is_standard: bool,
) -> list[dict[str, Any]]:
    """Build compact candidate descriptors for <= 1,000-token Sys1 payloads."""
    compacted: list[dict[str, Any]] = []
    for item in items:
        cid = _citation_id(item) if is_standard else str(item.get("path") or "").strip()
        if not cid:
            continue
        entry: dict[str, Any] = {
            "id": cid,
            "tokens": _item_tokens(item),
            "summary": truncate_to_token_budget(str(item.get("summary") or ""), 16),
        }
        if is_standard and item.get("rubric"):
            entry["rubric"] = True
        compacted.append(entry)
    return compacted


def _dedupe(values: Sequence[str]) -> list[str]:
    """Return unique non-empty strings preserving first-seen order."""
    seen: set[str] = set()
    ordered: list[str] = []
    for val in values:
        cleaned = val.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


def prune_context(
    *,
    task_prompt: str,
    standards: Sequence[Mapping[str, Any]],
    rules: Sequence[Mapping[str, Any]] = (),
    skills: Sequence[Mapping[str, Any]] = (),
    role: str = "implementer",
    baseline_citations: Sequence[str] | None = None,
    provider: DecisionProvider | None = None,
    token_budget: int = 2500,
    decision_mode: str | None = None,
) -> PruneResult:
    """Prune context candidates via `prune-rubric.yaml` while enforcing parity and budget."""
    rubric = load_gate_rubric("prune")

    std_map: dict[str, Mapping[str, Any]] = {}
    for item in standards:
        cid = _citation_id(item)
        if cid:
            std_map[cid] = item
    rule_map = {str(item["path"]).strip(): item for item in rules if item.get("path")}
    skill_map = {str(item["path"]).strip(): item for item in skills if item.get("path")}

    baseline_list = _dedupe(list(baseline_citations or ()))
    rubric_standard_ids = [cid for cid, item in std_map.items() if item.get("rubric")]

    raw_payload: dict[str, Any] = {
        "task-prompt": truncate_to_token_budget(task_prompt, 120),
        "role": role,
        "baseline-citations": baseline_list,
        "standards": _compact_candidates(standards, is_standard=True),
        "rules": _compact_candidates(rules, is_standard=False),
        "skills": _compact_candidates(skills, is_standard=False),
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("task-prompt",),
        list_keys=("skills", "rules", "standards"),
    )
    if rubric.questions:
        bounded_payload["questions"] = [dict(q) for q in rubric.questions]

    outcome = invoke_gate_rubric(
        rubric=rubric,
        user_payload=bounded_payload,
        provider=provider,
        decision_mode=decision_mode,
    )

    has_gate_verdict = (
        outcome.verdict is not None
        and not outcome.degraded
        and str(outcome.verdict.get("verdict") or "").strip().lower() != "escalate-ide"
    )
    if has_gate_verdict and outcome.verdict is not None:
        raw_stds = _dedupe(
            [
                s
                for s in outcome.verdict.get("selected-standards", [])
                if isinstance(s, str) and s.strip() in std_map
            ]
        )
        raw_rules = _dedupe(
            [
                r
                for r in outcome.verdict.get("selected-rules", [])
                if isinstance(r, str) and r.strip() in rule_map
            ]
        )
        raw_skills = _dedupe(
            [
                s
                for s in outcome.verdict.get("selected-skills", [])
                if isinstance(s, str) and s.strip() in skill_map
            ]
        )
        rationale = str(outcome.verdict.get("rationale") or "")
    else:
        raw_stds = list(rubric_standard_ids)
        raw_rules = []
        raw_skills = []
        rationale = (
            outcome.error_message
            or "Sys1 unavailable or off; preserved baseline rubric citations within budget."
        )

    selected_stds: list[str] = []
    selected_std_set: set[str] = set()
    overhead = 0
    strict_ceiling = max(1, token_budget)

    for cid in baseline_list:
        tok = _item_tokens(std_map[cid]) if cid in std_map else max(1, estimate_tokens(cid))
        if overhead + tok < strict_ceiling or not selected_stds:
            selected_stds.append(cid)
            selected_std_set.add(cid)
            overhead += tok

    prioritized_stds = [cid for cid in raw_stds if cid in rubric_standard_ids] + [
        cid for cid in raw_stds if cid not in rubric_standard_ids
    ]
    for cid in prioritized_stds:
        if cid in selected_std_set:
            continue
        tok = _item_tokens(std_map[cid])
        if overhead + tok < strict_ceiling:
            selected_stds.append(cid)
            selected_std_set.add(cid)
            overhead += tok

    final_rules: list[str] = []
    for path in raw_rules:
        tok = _item_tokens(rule_map[path])
        if overhead + tok < strict_ceiling:
            final_rules.append(path)
            overhead += tok

    final_skills: list[str] = []
    for path in raw_skills:
        tok = _item_tokens(skill_map[path])
        if overhead + tok < strict_ceiling:
            final_skills.append(path)
            overhead += tok

    return PruneResult(
        standard_citations=selected_stds,
        selected_rules=final_rules,
        selected_skills=final_skills,
        overhead_tokens=overhead,
        degraded=outcome.degraded,
        confidence=outcome.confidence,
        rationale=rationale,
        error_message=outcome.error_message,
    )


__all__ = ["PruneResult", "prune_context"]
