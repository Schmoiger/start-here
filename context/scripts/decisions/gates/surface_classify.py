"""Dark-factory System-One gate: 7-noul surface classifier (`surface-classify`)."""

from __future__ import annotations

from collections.abc import Mapping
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
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

SURFACE_NOUL_KEYS = (
    "touches_ui",
    "touches_schema",
    "touches_security",
    "touches_python",
    "touches_typescript",
    "touches_infra",
    "has_technical_claims",
)
SUPPORTED_WORKFLOWS = ("build", "design", "bugfix", "deploy", "content")
_INCLUDE_THRESHOLD = 0.35

_SURFACE_AGENTS: dict[str, tuple[str, ...]] = {
    "touches_ui": ("ui-designer", "ui-tester"),
    "touches_schema": ("devops",),
    "touches_security": ("security-tester",),
    "touches_python": ("python-coder",),
    "touches_typescript": ("typescript-coder",),
    "touches_infra": ("devops",),
    "has_technical_claims": ("documentation",),
}


def _all_mapped_agents() -> list[str]:
    """Return deduplicated list of all agents mapped to surface predicates."""
    seen: set[str] = set()
    ordered: list[str] = []
    for agents in _SURFACE_AGENTS.values():
        for agent in agents:
            if agent not in seen:
                seen.add(agent)
                ordered.append(agent)
    return ordered


def _clamp_score(value: Any, default: float = 0.5) -> float:
    """Normalize a raw noul probability score into `[0.0, 1.0]`."""
    score = safe_unit_float(value)
    return default if score is None else score


def _extract_surfaces(verdict: Mapping[str, Any], *, default: float = 0.5) -> dict[str, float]:
    """Extract and normalize all 7 surface noul scores from a gate verdict."""
    nested = verdict.get("surfaces")
    source: Mapping[str, Any] = nested if isinstance(nested, Mapping) else verdict
    scores: dict[str, float] = {}
    for key in SURFACE_NOUL_KEYS:
        kebab_key = key.replace("_", "-")
        raw = source.get(key) if key in source else source.get(kebab_key)
        scores[key] = _clamp_score(raw, default=default)
    return scores


def _classify_agents(
    surfaces: Mapping[str, float],
    *,
    force_include: bool,
) -> tuple[list[str], list[str]]:
    """Partition mapped agents into `(include_agents, skip_agents)` from surface scores."""
    all_agents = _all_mapped_agents()
    if force_include:
        return (all_agents, [])

    included_set: set[str] = set()
    for key, agents in _SURFACE_AGENTS.items():
        if surfaces.get(key, 0.5) >= _INCLUDE_THRESHOLD:
            included_set.update(agents)

    include_agents = [agent for agent in all_agents if agent in included_set]
    skip_agents = [agent for agent in all_agents if agent not in included_set]
    return (include_agents, skip_agents)


def _build_compact_payload(payload: Mapping[str, Any], max_input_tokens: int) -> dict[str, Any]:
    """Build a bounded compact surface-classification payload within `max_input_tokens`."""
    workflow_name = str(payload.get("workflow") or "build").strip().lower()
    files = extract_payload_paths(payload)
    diff = str(payload.get("diff") or "").strip()

    raw_payload: dict[str, Any] = {
        "workflow": workflow_name,
        "files": files[:40],
    }
    if diff:
        raw_payload["diff"] = truncate_to_token_budget(diff, 450)

    return fit_payload_to_budget(
        raw_payload,
        max_input_tokens,
        text_keys=("diff",),
        list_keys=("files",),
    )


def evaluate_surface_classify(
    payload: Mapping[str, Any],
    *,
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Run the 7-noul surface classifier to determine included and skippable agents."""
    rubric = load_gate_rubric("surface-classify")
    protected_patterns = load_protected_patterns(repo_root=repo_root)
    matched_protected = find_protected_matches(payload, protected_patterns)
    is_protected = bool(matched_protected)
    workflow_name = str(workflow or payload.get("workflow") or "build").strip().lower()

    if is_protected:
        neutral_surfaces = {key: 0.5 for key in SURFACE_NOUL_KEYS}
        return {
            "gate": "surface-classify",
            "workflow": workflow_name,
            "degraded": False,
            "action": "escalate-ide",
            "surfaces": neutral_surfaces,
            "include-agents": _all_mapped_agents(),
            "skip-agents": [],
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
        workflow=workflow_name,
        branch=branch,
        repo_root=repo_root,
    )

    if outcome.degraded or outcome.verdict is None:
        neutral_surfaces = {key: 0.5 for key in SURFACE_NOUL_KEYS}
        return {
            "gate": "surface-classify",
            "workflow": workflow_name,
            "degraded": True,
            "action": "escalate-ide",
            "surfaces": neutral_surfaces,
            "include-agents": _all_mapped_agents(),
            "skip-agents": [],
            "protected-path": is_protected,
            "matched-protected-paths": matched_protected,
            "confidence": outcome.confidence,
            "error-message": outcome.error_message,
        }

    verdict = outcome.verdict
    surfaces = _extract_surfaces(verdict, default=0.5)
    include_agents, skip_agents = _classify_agents(surfaces, force_include=is_protected)
    confidence = safe_unit_float(outcome.confidence)
    if confidence is None:
        confidence = safe_unit_float(verdict.get("confidence"))

    action = "escalate-ide" if is_protected else "short-circuit"
    return {
        "gate": "surface-classify",
        "workflow": workflow_name,
        "degraded": False,
        "action": action,
        "surfaces": surfaces,
        "include-agents": include_agents,
        "skip-agents": skip_agents,
        "protected-path": is_protected,
        "matched-protected-paths": matched_protected,
        "confidence": confidence,
        "error-message": outcome.error_message,
    }
