"""Phase 3 System-One gate: semantic workflow and pre-commit compliance screener."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from context.scripts.decisions.gates import (
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import (
    ChoiceQuestion,
    DecisionProvider,
    DecisionQuestion,
    DecisionRequest,
    DecisionResponse,
    NoulQuestion,
    PreflightResult,
    ScoreQuestion,
)

_DEFAULT_GATE_THRESHOLD = 0.85


def _build_typed_questions(raw_questions: Sequence[dict[str, Any]]) -> tuple[DecisionQuestion, ...]:
    """Convert rubric question mappings into typed Decisions API question objects."""
    typed: list[DecisionQuestion] = []
    for item in raw_questions:
        q_type = str(item.get("type") or "")
        q_id = str(item.get("id") or "")
        prompt = str(item.get("prompt") or "")
        if q_type == "noul":
            typed.append(NoulQuestion(id=q_id, prompt=prompt))
        elif q_type == "choice":
            options = tuple(str(opt) for opt in item.get("options", ()))
            typed.append(ChoiceQuestion(id=q_id, prompt=prompt, options=options))
        elif q_type == "score":
            min_score = int(item.get("min", item.get("min-score", 0)))
            max_score = int(item.get("max", item.get("max-score", 4)))
            raw_legend = item.get("legend")
            legend = (
                {str(k): str(v) for k, v in raw_legend.items()}
                if isinstance(raw_legend, dict)
                else None
            )
            typed.append(
                ScoreQuestion(
                    id=q_id,
                    prompt=prompt,
                    min_score=min_score,
                    max_score=max_score,
                    legend=legend,
                )
            )
    return tuple(typed)


class _QuestionsProviderProxy(DecisionProvider):
    """Forward typed rubric questions to `provider` when `DecisionRequest.questions` is empty."""

    def __init__(
        self,
        provider: DecisionProvider,
        questions: tuple[DecisionQuestion, ...],
    ) -> None:
        self._provider = provider
        self._questions = questions
        self.name = str(getattr(provider, "name", "openrouter"))

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        if not request.questions and self._questions:
            request = replace(request, questions=self._questions)
        return self._provider.invoke(request)

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        return self._provider.preflight(timeout_seconds=timeout_seconds)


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
        "content": truncate_to_token_budget(content, 10000),
        "changed-files": cleaned_files,
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("content",),
        list_keys=("changed-files",),
    )

    typed_questions = _build_typed_questions(rubric.questions)
    active_provider = (
        _QuestionsProviderProxy(provider, typed_questions)
        if provider is not None and typed_questions
        else provider
    )

    outcome = invoke_gate_rubric(
        rubric=rubric,
        user_payload=bounded_payload,
        provider=active_provider,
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
