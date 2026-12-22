"""Phase 1 System-One gate: failure-loop and escalation triage."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from context.scripts.decisions.gates import (
    estimate_tokens,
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

_ESCALATION_ACTION_MAP: dict[str, str] = {
    "resolve-dispatch": "resolve_dispatch",
    "resolve_dispatch": "resolve_dispatch",
    "resolve-document": "resolve_document",
    "resolve_document": "resolve_document",
    "forward-to-human": "forward_to_human",
    "forward_to_human": "forward_to_human",
}

_EXCEPTION_LINE_RE = re.compile(
    r"^(?:[A-Za-z0-9_.]+(?:Error|Exception|Fault|Exit|Interrupt)\b|ERROR:|FATAL:|FAIL:)"
)
_ISO_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\s+")
_NORMALIZE_NOISE_RE = re.compile(r"(?:\bline\s+\d+\b|0x[0-9a-fA-F]+|\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\b)")


@dataclass(frozen=True)
class TriageResult:
    """Compact off-context failure triage and escalation classification result."""

    same_root_failure: bool
    escalation_action: str
    root_cause: str
    summary: str
    summary_tokens: int
    degraded: bool
    confidence: float | None = None
    rationale: str = ""
    error_message: str | None = None


def _extract_root_line(log_text: str) -> str:
    """Extract the most specific trailing root exception or error line from a log."""
    lines = [line.strip() for line in log_text.splitlines() if line.strip()]
    if not lines:
        return ""
    for line in reversed(lines):
        cleaned = _ISO_PREFIX_RE.sub("", line).strip()
        if _EXCEPTION_LINE_RE.match(cleaned):
            return cleaned
    return _ISO_PREFIX_RE.sub("", lines[-1]).strip()


def _normalize_signature(root_line: str) -> str:
    """Normalize a root error line for consecutive failure-loop comparison."""
    stripped = _NORMALIZE_NOISE_RE.sub("", root_line)
    return " ".join(stripped.lower().split())


def _detect_same_root(failure_outputs: Sequence[str]) -> tuple[bool, str]:
    """Detect consecutive identical root exceptions across `failure_outputs`."""
    roots = [_extract_root_line(output) for output in failure_outputs if output and output.strip()]
    if not roots:
        return False, "No failure output provided."
    if len(roots) < 2:
        return False, roots[-1]

    normalized = [_normalize_signature(root) for root in roots]
    same = any(bool(prev) and prev == curr for prev, curr in zip(normalized, normalized[1:]))
    return same, roots[-1]


def _compact_failure_logs(failure_outputs: Sequence[str]) -> list[dict[str, Any]]:
    """Compact raw multi-line stack traces into bounded root-plus-tail descriptors."""
    compacted: list[dict[str, Any]] = []
    for index, raw in enumerate(failure_outputs[-4:], start=1):
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        root = _extract_root_line(raw)
        tail = " | ".join(lines[-4:]) if lines else ""
        compacted.append(
            {
                "attempt": index,
                "root": truncate_to_token_budget(root, 40),
                "tail": truncate_to_token_budget(tail, 50),
            }
        )
    return compacted


def _parse_bool_flag(raw: Any, *, default: bool) -> bool:
    """Parse string `'true'`/`'false'` or bool values cleanly."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        cleaned = raw.strip().lower()
        if cleaned == "true":
            return True
        if cleaned == "false":
            return False
    return default


def triage_failure(
    *,
    failure_outputs: Sequence[str],
    escalation_context: str = "",
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    max_summary_tokens: int = 300,
) -> TriageResult:
    """Classify failure loops and subagent escalations off-context within token budgets."""
    rubric = load_gate_rubric("triage")
    det_same_root, det_root = _detect_same_root(failure_outputs)

    raw_payload: dict[str, Any] = {
        "escalation-context": truncate_to_token_budget(escalation_context, 1000),
        "deterministic-same-root": det_same_root,
        "failures": _compact_failure_logs(failure_outputs),
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("escalation-context",),
        list_keys=("failures",),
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
    )

    if outcome.verdict is not None and not outcome.degraded:
        raw_verdict = str(outcome.verdict.get("verdict") or "forward-to-human").strip().lower()
        escalation_action = _ESCALATION_ACTION_MAP.get(raw_verdict, "forward_to_human")
        same_root_failure = _parse_bool_flag(
            outcome.verdict.get("same-root-failure"),
            default=det_same_root,
        )
        root_cause = str(outcome.verdict.get("root-cause") or det_root).strip()
        raw_summary = str(outcome.verdict.get("summary") or f"Root cause: {root_cause}").strip()
        rationale = str(outcome.verdict.get("rationale") or "")
    else:
        same_root_failure = det_same_root
        escalation_action = "forward_to_human"
        root_cause = det_root
        prefix = "Repeated root failure loop" if same_root_failure else "Failure triage escalated"
        mode_tag = "degraded" if outcome.degraded else "mode=off"
        raw_summary = f"{prefix} ({mode_tag}): {root_cause}"
        rationale = outcome.error_message or "Fallback triage forwarded to human."

    bounded_summary = truncate_to_token_budget(raw_summary, max(1, max_summary_tokens - 1))
    summary_tokens = estimate_tokens(bounded_summary)

    return TriageResult(
        same_root_failure=same_root_failure,
        escalation_action=escalation_action,
        root_cause=root_cause,
        summary=bounded_summary,
        summary_tokens=summary_tokens,
        degraded=outcome.degraded,
        confidence=outcome.confidence,
        rationale=rationale,
        error_message=outcome.error_message,
    )


__all__ = ["TriageResult", "triage_failure"]
