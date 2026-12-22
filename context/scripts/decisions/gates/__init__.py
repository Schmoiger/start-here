"""Phase 1 System-One co-located decision gates and shared payload helpers."""

from __future__ import annotations

import copy
import fnmatch
import json
import math
import posixpath
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from context.scripts.decisions.config import load_decision_config
from context.scripts.decisions.providers.base import DecisionProvider
from context.scripts.decisions.rubric_loader import (
    MAX_SYS1_INPUT_TOKENS,
    MAX_SYS1_OUTPUT_TOKENS,
    Rubric,
    clamp_output_tokens,
    load_rubric,
)

MAX_COMPACT_INPUT_TOKENS = 2000
_GATES_DIR = Path(__file__).resolve().parent
PATH_PAYLOAD_KEYS: tuple[str, ...] = (
    "files",
    "paths",
    "changed-files",
    "changed_files",
    "touched-files",
    "touched_files",
    "file",
    "path",
)


def safe_unit_float(value: Any) -> float | None:
    """Return a finite float clamped to `[0.0, 1.0]`, or `None` for bool/non-numeric/non-finite."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    num = float(value)
    if not math.isfinite(num):
        return None
    return max(0.0, min(1.0, num))


def extract_payload_paths(payload: Mapping[str, Any]) -> list[str]:
    """Extract stripped non-empty file paths across all 8 canonical payload path keys."""
    extracted: list[str] = []
    for key in PATH_PAYLOAD_KEYS:
        raw = payload.get(key)
        if isinstance(raw, str) and raw.strip():
            extracted.append(raw.strip())
        elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    extracted.append(item.strip())
    return extracted


def matches_protected_glob(path: str, pattern: str) -> bool:
    """Return True if normalized `path` matches a `Sys0` `protected-paths` glob pattern."""
    raw_posix = path.replace("\\", "/")
    normalized = posixpath.normpath(raw_posix).lstrip("./").lower()
    norm_pattern = pattern.replace("\\", "/").lstrip("./").lower()
    posix_path = PurePosixPath(normalized)
    if hasattr(posix_path, "full_match"):
        return bool(posix_path.full_match(norm_pattern))
    if fnmatch.fnmatch(normalized, norm_pattern):
        return True
    if norm_pattern.startswith("**/"):
        return fnmatch.fnmatch(normalized, norm_pattern[3:])
    return False


def find_protected_matches(
    payload: Mapping[str, Any],
    patterns: Sequence[str],
) -> list[str]:
    """Return payload paths matching any `Sys0` protected-path glob across all 8 path keys."""
    return [
        path
        for path in extract_payload_paths(payload)
        if any(matches_protected_glob(path, pattern) for pattern in patterns)
    ]


def load_protected_patterns(
    *,
    repo_root: Path | None = None,
    models_path: Path | None = None,
) -> tuple[str, ...]:
    """Load configured `protected-paths` globs from `models_path` or `repo_root/context/models.yaml`."""
    resolved_models = models_path
    if resolved_models is None and repo_root is not None:
        candidate = repo_root / "context" / "models.yaml"
        if candidate.is_file():
            resolved_models = candidate
    cfg = load_decision_config(models_path=resolved_models)
    return tuple(str(p) for p in cfg.get("protected-paths", ()))


@dataclass(frozen=True)
class GateCallOutcome:
    """Normalized outcome of invoking a System-One gate rubric."""

    degraded: bool
    mode: str
    verdict: dict[str, Any] | None
    confidence: float | None
    error_message: str | None = None


def estimate_tokens(text: str) -> int:
    """Estimate token count conservatively from word and character lengths."""
    if not text.strip():
        return 0
    return max(len(text.split()), math.ceil(len(text) / 4))


def truncate_to_token_budget(text: str, max_tokens: int) -> str:
    """Truncate `text` so `estimate_tokens(result) <= max_tokens`."""
    cleaned = text.strip()
    if max_tokens <= 0:
        return ""
    if not cleaned or estimate_tokens(cleaned) <= max_tokens:
        return cleaned

    words = cleaned.split()
    suffix = "..."
    lo, hi = 0, len(words)
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = " ".join(words[:mid]).strip()
        if candidate:
            candidate = f"{candidate}{suffix}"
        if estimate_tokens(candidate) <= max_tokens:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1

    if best:
        return best

    max_chars = max(1, max_tokens * 4 - len(suffix))
    if max_tokens * 4 <= len(suffix):
        return cleaned[: max_tokens * 4]
    return f"{cleaned[:max_chars]}{suffix}"


def _payload_tokens(payload: dict[str, Any]) -> int:
    """Return conservative token estimate for JSON-serialized `payload`."""
    return estimate_tokens(json.dumps(payload))


def fit_payload_to_budget(
    payload: dict[str, Any],
    max_tokens: int,
    *,
    text_keys: Sequence[str] = (),
    list_keys: Sequence[str] = (),
) -> dict[str, Any]:
    """Compact `payload` deterministically so serialized JSON stays within `max_tokens`."""
    ceiling = max(1, min(max_tokens, MAX_SYS1_INPUT_TOKENS))
    compacted = copy.deepcopy(payload)
    if _payload_tokens(compacted) <= ceiling:
        return compacted

    for key in text_keys:
        val = compacted.get(key)
        if not isinstance(val, str) or not val:
            continue
        budget = max(16, estimate_tokens(val) // 2)
        while _payload_tokens(compacted) > ceiling and budget >= 8:
            compacted[key] = truncate_to_token_budget(val, budget)
            if budget == 8:
                break
            budget = max(8, budget // 2)
        if _payload_tokens(compacted) <= ceiling:
            return compacted

    for key in list_keys:
        items = compacted.get(key)
        if not isinstance(items, list):
            continue
        while items and _payload_tokens(compacted) > ceiling:
            items.pop()
        if _payload_tokens(compacted) <= ceiling:
            return compacted

    for key, val in list(compacted.items()):
        if _payload_tokens(compacted) <= ceiling:
            break
        if isinstance(val, str) and val:
            compacted[key] = truncate_to_token_budget(val, 16)
        elif isinstance(val, list):
            while val and _payload_tokens(compacted) > ceiling:
                val.pop()

    return compacted


def load_gate_rubric(gate_name: str) -> Rubric:
    """Load and validate the co-located `<gate>-rubric.yaml` file."""
    return load_rubric(_GATES_DIR / f"{gate_name}-rubric.yaml")


def invoke_gate_rubric(
    *,
    rubric: Rubric,
    user_payload: dict[str, Any],
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> GateCallOutcome:
    """Resolve mode/provider and execute one bounded System-One rubric call via `decide.evaluate`."""
    from context.scripts.decisions import decide

    result = decide.evaluate(
        gate=rubric.gate,
        rubric=rubric,
        user_payload=user_payload,
        decision_mode=decision_mode,
        provider=provider,
        task_id=task_id,
        workflow=workflow,
        branch=branch,
        repo_root=repo_root,
    )
    return GateCallOutcome(
        degraded=result.degraded,
        mode=result.decision_mode,
        verdict=result.verdict,
        confidence=result.confidence,
        error_message=result.error_message,
    )


from context.scripts.decisions.gates.intent_check import evaluate_intent_check
from context.scripts.decisions.gates.route_tier import evaluate_route_tier
from context.scripts.decisions.gates.surface_classify import evaluate_surface_classify
from context.scripts.decisions.gates.test_intent import evaluate_test_intent

__all__ = [
    "GateCallOutcome",
    "MAX_COMPACT_INPUT_TOKENS",
    "MAX_SYS1_INPUT_TOKENS",
    "MAX_SYS1_OUTPUT_TOKENS",
    "PATH_PAYLOAD_KEYS",
    "clamp_output_tokens",
    "estimate_tokens",
    "evaluate_intent_check",
    "evaluate_route_tier",
    "evaluate_surface_classify",
    "evaluate_test_intent",
    "extract_payload_paths",
    "find_protected_matches",
    "fit_payload_to_budget",
    "invoke_gate_rubric",
    "load_gate_rubric",
    "load_protected_patterns",
    "matches_protected_glob",
    "safe_unit_float",
    "truncate_to_token_budget",
]
