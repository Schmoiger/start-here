"""Phase 3 System-One gate: semantic workflow and pre-commit compliance screener."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from context.scripts.decisions.gates import (
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

_DEFAULT_GATE_THRESHOLD = 0.85


@dataclass(frozen=True)
class ComplianceResult:
    """Structured semantic compliance outcome for workflow, test, commit, bug, and prose artifacts."""

    action: str
    artifact_kind: str
    degraded: bool
    confidence: float | None = None
    violations: list[str] = field(default_factory=list)
    remediation: str = ""
    rationale: str = ""
    error_message: str | None = None


def _clean_items(values: Sequence[Any]) -> list[str]:
    """Return unique non-empty stripped strings preserving first-seen order."""
    seen: set[str] = set()
    ordered: list[str] = []
    for item in values:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                ordered.append(cleaned)
    return ordered


def check_compliance(
    *,
    artifact_kind: str,
    content: str,
    changed_files: Sequence[str] = (),
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> ComplianceResult:
    """Screen an artifact against `compliance-rubric.yaml` within Sys1 token budgets."""
    rubric = load_gate_rubric("compliance")
    normalized_kind = artifact_kind.strip().lower()
    cleaned_files = _clean_items(changed_files)

    raw_payload: dict[str, Any] = {
        "artifact-kind": normalized_kind,
        "content": truncate_to_token_budget(content, 450),
        "changed-files": cleaned_files,
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("content",),
        list_keys=("changed-files",),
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

    if outcome.mode == "off" or outcome.degraded or outcome.verdict is None:
        fallback_remediation = (
            "Sys1 compliance check skipped (decision-mode=off); verify compliance via Sys2."
            if outcome.mode == "off"
            else "Sys1 compliance check degraded; verify compliance via Sys2."
        )
        return ComplianceResult(
            action="advisory-warn",
            artifact_kind=normalized_kind,
            degraded=outcome.degraded,
            confidence=None,
            violations=[],
            remediation=fallback_remediation,
            rationale=outcome.error_message or fallback_remediation,
            error_message=outcome.error_message,
        )

    verdict_dict = outcome.verdict
    raw_verdict = str(verdict_dict.get("verdict") or "").strip().lower()
    confidence = outcome.confidence
    raw_violations = verdict_dict.get("violations")
    violations = _clean_items(raw_violations) if isinstance(raw_violations, list) else []
    remediation = str(verdict_dict.get("remediation") or "").strip()
    rationale = str(verdict_dict.get("rationale") or "").strip()

    if (
        confidence is None
        or confidence < _DEFAULT_GATE_THRESHOLD
        or raw_verdict not in {"pass", "block"}
    ):
        return ComplianceResult(
            action="advisory-warn",
            artifact_kind=normalized_kind,
            degraded=False,
            confidence=confidence,
            violations=violations,
            remediation=remediation or "Sys1 compliance verdict uncertain; verify via Sys2 review.",
            rationale=rationale or "Confidence below threshold or non-terminal verdict.",
        )

    return ComplianceResult(
        action=raw_verdict,
        artifact_kind=normalized_kind,
        degraded=False,
        confidence=confidence,
        violations=violations,
        remediation=remediation,
        rationale=rationale,
    )


__all__ = ["ComplianceResult", "check_compliance"]
