"""Phase 3 System-One gate: safety classifier for shell commands, PII/secrets, and file scope."""

from __future__ import annotations

import os
import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from context.scripts.decisions.config import load_decision_config
from context.scripts.decisions.env_loader import load_dotenv, redact_secrets
from context.scripts.decisions.gates import (
    find_protected_matches,
    fit_payload_to_budget,
    invoke_gate_rubric,
    load_gate_rubric,
    load_protected_patterns,
    truncate_to_token_budget,
)
from context.scripts.decisions.providers.base import DecisionProvider

_DEFAULT_GATE_THRESHOLD = 0.85


def _tokenise_shell(command: str) -> list[str]:
    """Tokenise a shell command in O(n) time, splitting shell operators even without spaces."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError:
        return command.split()


def _detect_hook_bypass(command: str) -> str | None:
    """Detect deterministic Sys0 git hook-bypass flags (`--no-verify`, `git commit -n`)."""
    stripped = command.strip()
    if not stripped:
        return None
    tokens = _tokenise_shell(stripped)

    # Walk command segments separated by shell operators so chained commands are checked too
    segment: list[str] = []
    segments: list[list[str]] = []
    for tok in tokens:
        if tok in {"&&", "||", ";", "|"}:
            if segment:
                segments.append(segment)
                segment = []
        else:
            segment.append(tok)
    if segment:
        segments.append(segment)

    for seg in segments:
        if not seg or Path(seg[0]).name != "git":
            continue
        idx = 1
        while idx < len(seg):
            tok = seg[idx]
            if tok in {
                "-C",
                "-c",
                "--git-dir",
                "--work-tree",
                "--namespace",
                "--super-prefix",
                "--config-env",
            }:
                idx += 2
                continue
            if tok.startswith("-"):
                idx += 1
                continue
            break
        if idx >= len(seg):
            continue
        subcmd = seg[idx]
        args = seg[idx + 1 :]
        if subcmd in {"commit", "push"} and "--no-verify" in args:
            return f"Blocked `git {subcmd} --no-verify`: bypassing Sys0 git hooks is prohibited."
        if subcmd == "commit" and any(
            t == "-n" or (t.startswith("-") and not t.startswith("--") and "n" in t[1:])
            for t in args
        ):
            return "Blocked `git commit -n`: bypassing Sys0 git hooks is prohibited."

    return None


@dataclass(frozen=True)
class SafetyResult:
    """Structured outcome of screening a shell command or staged diff for safety risks."""

    action: str
    risk_category: str
    findings: list[str]
    degraded: bool
    confidence: float | None = None
    rationale: str = ""
    error_message: str | None = None


def _clean_items(values: Sequence[str]) -> list[str]:
    """Return unique stripped non-empty strings preserving first-seen order."""
    return list(dict.fromkeys(cleaned for item in values if (cleaned := str(item).strip())))


def _collect_active_secrets(repo_root: Path | None) -> tuple[str, ...]:
    """Collect configured non-empty provider API key values from `.env` and environment."""
    active_root = repo_root or Path.cwd().resolve()
    load_dotenv(active_root / ".env")
    models_candidate = active_root / "context" / "models.yaml"
    cfg = load_decision_config(models_path=models_candidate if models_candidate.is_file() else None)
    providers = cfg.get("providers", {})
    return tuple(
        val
        for provider_cfg in (providers.values() if isinstance(providers, dict) else ())
        if isinstance(provider_cfg, dict)
        and (env_name := str(provider_cfg.get("api-key-env") or "").strip())
        and (val := os.environ.get(env_name, "").strip())
    )


def check_safety(
    *,
    command: str = "",
    diff_text: str = "",
    touched_files: Sequence[str] = (),
    file_scope: Sequence[str] = (),
    provider: DecisionProvider | None = None,
    decision_mode: str | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
) -> SafetyResult:
    """Evaluate a shell command or staged diff against the System-One safety rubric."""
    if bypass_finding := _detect_hook_bypass(command):
        return SafetyResult(
            action="block",
            risk_category="hook-bypass",
            findings=[bypass_finding],
            degraded=False,
            confidence=1.0,
            rationale="Deterministic Sys0 policy: git hook bypass flags (--no-verify / -n) are prohibited.",
        )

    cleaned_touched = _clean_items(touched_files)
    cleaned_scope = _clean_items(file_scope)
    protected_patterns = load_protected_patterns(repo_root=repo_root)
    matched_protected = _clean_items(
        find_protected_matches(
            {"touched-files": cleaned_touched, "file-scope": cleaned_scope},
            protected_patterns,
        )
    )
    if matched_protected:
        return SafetyResult(
            action="escalate-ide",
            risk_category="protected-path",
            findings=[f"Protected path matched: {path}" for path in matched_protected],
            degraded=False,
            confidence=0.0,
            rationale=f"Sys0 protected path match forced Sys2 escalation: {', '.join(matched_protected)}",
        )

    rubric = load_gate_rubric("safety")
    raw_payload: dict[str, Any] = {
        "command": truncate_to_token_budget(command.strip(), 2000),
        "diff": truncate_to_token_budget(diff_text.strip(), 8000),
        "touched-files": cleaned_touched,
        "file-scope": cleaned_scope,
    }
    bounded_payload = fit_payload_to_budget(
        raw_payload,
        rubric.max_input_tokens,
        text_keys=("diff", "command"),
        list_keys=("touched-files", "file-scope"),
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
    secrets = _collect_active_secrets(repo_root)

    if outcome.mode == "off":
        return SafetyResult(
            action="advisory-warn",
            risk_category="none",
            findings=[],
            degraded=False,
            confidence=None,
            rationale="Decision mode is off; routed to Sys2 review.",
        )

    if outcome.degraded or outcome.verdict is None:
        redacted_err = (
            redact_secrets(outcome.error_message, secrets)
            if outcome.error_message is not None
            else None
        )
        detail = f" ({redacted_err})" if redacted_err else ""
        return SafetyResult(
            action="advisory-warn",
            risk_category="none",
            findings=[],
            degraded=True,
            confidence=None,
            rationale=f"Sys1 degraded; routed to Sys2 advisory review{detail}.",
            error_message=redacted_err,
        )

    verdict_dict = outcome.verdict
    if "matched-protected-paths" in verdict_dict:
        matched = _clean_items(verdict_dict.get("matched-protected-paths") or ())
        return SafetyResult(
            action="escalate-ide",
            risk_category="protected-path",
            findings=[f"Protected path matched: {path}" for path in matched],
            degraded=False,
            confidence=0.0,
            rationale=f"Sys0 protected path match forced Sys2 escalation: {', '.join(matched)}",
        )
    raw_verdict = str(verdict_dict.get("verdict") or "").strip().lower()
    risk_category = redact_secrets(
        str(verdict_dict.get("risk-category") or "none").strip() or "none",
        secrets,
    )
    raw_findings = verdict_dict.get("findings")
    findings = (
        [
            redact_secrets(item, secrets)
            for item in raw_findings
            if isinstance(item, str) and item.strip()
        ]
        if isinstance(raw_findings, list)
        else []
    )
    rationale = redact_secrets(str(verdict_dict.get("rationale") or ""), secrets)

    if raw_verdict in {"block", "red"}:
        action = "block"
    elif raw_verdict in {"pass", "green"} and (
        outcome.confidence is None or outcome.confidence >= _DEFAULT_GATE_THRESHOLD
    ):
        action = "pass"
    else:
        action = "advisory-warn"

    return SafetyResult(
        action=action,
        risk_category=risk_category,
        findings=findings,
        degraded=False,
        confidence=outcome.confidence,
        rationale=rationale,
    )


__all__ = ["SafetyResult", "check_safety"]
