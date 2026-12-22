"""Phase 2 System-One gate: derive-spec drift ranking and confidence pre-classification."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from context.scripts.decisions.gates import (
    GateCallOutcome,
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

_DEFAULT_GATE_THRESHOLD = 0.85
_DRIFT_KINDS = frozenset({"drift", "doc-drift", "doc-vs-code", "spec-drift"})


@dataclass(frozen=True)
class DeriveDriftResult:
    """Structured doc-vs-code drift priority ranking and confidence band outcome."""

    action: str
    ranked_candidates: list[dict[str, Any]]
    degraded: bool
    confidence: float | None = None
    rationale: str = ""
    error_message: str | None = None


def _extract_candidates(
    repo_index: Mapping[str, Any] | None,
    candidates: Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Extract candidate records from explicit `candidates` or `repo_index['deltas']`."""
    if candidates is not None:
        return [dict(item) for item in candidates]
    raw_deltas = repo_index.get("deltas") if repo_index is not None else None
    return (
        [dict(item) for item in raw_deltas if isinstance(item, Mapping)]
        if isinstance(raw_deltas, list)
        else []
    )


def _normalize_kind(item: Mapping[str, Any], *, drift_ids: set[str]) -> str:
    """Normalize a candidate's kind to `'drift'` or `'code-fact'`."""
    cid = str(item.get("id") or "").strip()
    raw_kind = str(item.get("kind") or "").strip().lower()
    is_drift = (
        cid in drift_ids
        or raw_kind in _DRIFT_KINDS
        or (raw_kind != "code-fact" and bool(item.get("doc-citation")))
    )
    return "drift" if is_drift else "code-fact"


def _normalize_confidence_pct(raw_value: Any, *, fallback: float | None) -> int:
    """Convert a 0..1 score or 0..100 percentage into a clamped integer 0..100."""
    val = raw_value if raw_value is not None else fallback
    num = 0.0 if (isinstance(val, bool) or not isinstance(val, (int, float))) else float(val)
    pct = round(num) if num > 1.0 else round(num * 100.0)
    return max(0, min(100, pct))


def _band_for_pct(pct: int) -> str:
    """Map an integer 0..100 confidence percentage to the canonical derive-spec band."""
    return "Verified" if pct >= 85 else ("Needs Confirmation" if pct >= 50 else "Assumed")


def _str_id_set(raw_ids: Any) -> set[str]:
    """Extract a set of non-empty string IDs from a rubric output list."""
    return (
        {item.strip() for item in raw_ids if isinstance(item, str) and item.strip()}
        if isinstance(raw_ids, list)
        else set()
    )


def _compact_repo_summary(repo_index: Mapping[str, Any] | None) -> dict[str, Any]:
    """Build a bounded metadata summary of `repo_index` without raw file-path lists."""
    index = repo_index or {}
    raw_meta = index.get("meta")
    meta = raw_meta if isinstance(raw_meta, Mapping) else {}
    return {
        "repo": str(meta.get("repo") or ""),
        "mode": str(meta.get("mode") or ""),
        "docs-count": len(index["docs"]) if isinstance(index.get("docs"), list) else 0,
        "files-count": len(index["files"]) if isinstance(index.get("files"), list) else 0,
        "api-count": len(index["api"]) if isinstance(index.get("api"), list) else 0,
        "schema-count": len(index["schema"]) if isinstance(index.get("schema"), list) else 0,
        "tests-count": len(index["tests"]) if isinstance(index.get("tests"), list) else 0,
        "config-count": len(index["config"]) if isinstance(index.get("config"), list) else 0,
    }


def _compact_candidates_for_sys1(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Compact candidates with drift items ordered first so budget trimming drops facts first."""
    drift_entries: list[dict[str, Any]] = []
    fact_entries: list[dict[str, Any]] = []
    for item in items:
        kind = _normalize_kind(item, drift_ids=set())
        raw_citations = item.get("citations")
        citations = (
            [str(c) for c in raw_citations[:3] if isinstance(c, str)]
            if isinstance(raw_citations, list)
            else []
        )
        compacted = {
            "id": str(item.get("id") or "").strip(),
            "kind": kind,
            "subsection": truncate_to_token_budget(str(item.get("subsection") or ""), 12),
            "summary": truncate_to_token_budget(str(item.get("summary") or ""), 24),
            "citations": citations,
            "confidence": item.get("confidence"),
        }
        if kind == "drift":
            drift_entries.append(compacted)
        else:
            fact_entries.append(compacted)
    return drift_entries + fact_entries


def _resolve_action(outcome: GateCallOutcome) -> tuple[str, bool]:
    """Derive `(action, has_gate_verdict)` from a `GateCallOutcome`."""
    if outcome.mode == "off" or outcome.degraded or outcome.verdict is None:
        return "escalate-ide", False

    raw_verdict = str(outcome.verdict.get("verdict") or "").strip().lower()
    has_verdict = bool(raw_verdict)
    below_threshold = outcome.confidence is not None and outcome.confidence < _DEFAULT_GATE_THRESHOLD
    if not has_verdict or raw_verdict in {"escalate", "escalate-ide"} or below_threshold:
        return "escalate-ide", has_verdict
    return ("narrow" if raw_verdict == "narrow" else "pass"), True


def classify_derive_drift(
    *,
    repo_index: Mapping[str, Any] | None = None,
    candidates: Sequence[Mapping[str, Any]] | None = None,
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> DeriveDriftResult:
    """Rank doc-vs-code drift candidates ahead of code facts and assign confidence bands."""
    rubric = load_gate_rubric("derive-drift")
    raw_candidates = _extract_candidates(repo_index, candidates)

    raw_payload: dict[str, Any] = {
        "repo-summary": _compact_repo_summary(repo_index),
        "candidates": _compact_candidates_for_sys1(raw_candidates),
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        list_keys=("candidates",),
    )
    if rubric.questions:
        bounded_payload["questions"] = [dict(q) for q in rubric.questions]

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

    action, has_gate_verdict = _resolve_action(outcome)
    if has_gate_verdict and outcome.verdict is not None:
        drift_ids = _str_id_set(outcome.verdict.get("drift-candidates"))
        verified_ids = _str_id_set(outcome.verdict.get("verified-ids"))
        needs_conf_ids = _str_id_set(outcome.verdict.get("needs-confirmation-ids"))
        assumed_ids = _str_id_set(outcome.verdict.get("assumed-ids"))
        rationale = str(outcome.verdict.get("rationale") or "")
    else:
        drift_ids = set()
        verified_ids = set()
        needs_conf_ids = set()
        assumed_ids = set()
        rationale = (
            outcome.error_message
            or "Sys1 unavailable or off; drift candidates prioritized with Assumed confidence."
        )

    drift_items: list[dict[str, Any]] = []
    fact_items: list[dict[str, Any]] = []
    for item in raw_candidates:
        entry = dict(item)
        cid = str(entry.get("id") or "").strip()
        kind = _normalize_kind(entry, drift_ids=drift_ids)
        entry["kind"] = kind

        if not has_gate_verdict:
            pct = 0
            band = "Assumed"
        else:
            pct = _normalize_confidence_pct(entry.get("confidence"), fallback=outcome.confidence)
            if cid in assumed_ids:
                band = "Assumed"
            elif cid in needs_conf_ids:
                band = "Needs Confirmation"
            elif cid in verified_ids:
                band = (
                    "Verified"
                    if (entry.get("confidence") is None or pct >= 85)
                    else _band_for_pct(pct)
                )
            else:
                band = _band_for_pct(pct)

        entry["confidence-pct"] = pct
        entry["confidence-band"] = band
        if kind == "drift":
            drift_items.append(entry)
        else:
            fact_items.append(entry)

    ordered = drift_items + fact_items
    for rank, entry in enumerate(ordered, start=1):
        entry["priority-rank"] = rank

    return DeriveDriftResult(
        action=action,
        ranked_candidates=ordered,
        degraded=outcome.degraded,
        confidence=outcome.confidence,
        rationale=rationale,
        error_message=outcome.error_message,
    )


__all__ = ["DeriveDriftResult", "classify_derive_drift"]
