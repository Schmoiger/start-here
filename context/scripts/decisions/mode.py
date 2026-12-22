"""Four-level decision-mode precedence resolver and `.agent-targets` parser."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from context.scripts.decisions.config import DEFAULT_DECISION_LUT

_VALID_MODES = frozenset({"system-one", "off"})
_DECISION_MODE_LINE_RE = re.compile(
    r"^\s*(?:\*\*)?Decision-Mode(?:\*\*)?\s*:\s*`?([A-Za-z0-9_-]+)`?",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True)
class ResolvedMode:
    """Resolved System-One execution mode, provider, and precedence source."""

    decision_mode: str
    provider: str
    source: str


def _normalize_mode(raw: str | None) -> str | None:
    """Normalize a mode token to `'system-one'`, `'off'`, or `None` if unset/invalid."""
    if raw is None:
        return None
    cleaned = raw.strip().lower()
    return cleaned if cleaned in _VALID_MODES else None


def _normalize_provider(raw: str | None) -> str | None:
    """Normalize a bare or `<runtime>:<model>` engine token.

    Treats empty values and `'off'` (including `'off:*'`) as unset while
    preserving explicit `<runtime>:<model>` specs and bare runtime names.
    """
    if not raw:
        return None
    cleaned = raw.strip().strip('"').strip("'").strip().lower()
    if not cleaned:
        return None
    if ":" in cleaned:
        runtime, _, raw_alias = cleaned.partition(":")
        runtime = runtime.strip()
        model_alias = raw_alias.strip()
        if not runtime or runtime == "off":
            return None
        return f"{runtime}:{model_alias}" if model_alias else runtime
    return cleaned if cleaned != "off" else None


def _parse_markdown_decision_mode(path: Path) -> str | None:
    """Extract `Decision-Mode:` from a build markdown artefact if present."""
    if not path.is_file():
        return None
    match = _DECISION_MODE_LINE_RE.search(path.read_text(encoding="utf-8"))
    return _normalize_mode(match.group(1)) if match is not None else None


def _parse_agent_targets(path: Path) -> tuple[str | None, str | None]:
    """Parse `decision-mode=` and `decision-engine=` from `.agent-targets`.

    Legacy bare runtime lines without `=` are ignored and yield `(None, None)`.
    """
    if not path.is_file():
        return (None, None)

    targets_mode: str | None = None
    targets_engine: str | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        normalized_key = key.strip().lower()
        if normalized_key == "decision-mode":
            targets_mode = _normalize_mode(value.strip().strip('"').strip("'"))
        elif normalized_key == "decision-engine":
            targets_engine = _normalize_provider(value)

    return (targets_mode, targets_engine)


def _resolve_branch(branch: str | None, repo_root: Path) -> str | None:
    """Return explicit branch name or read the active branch via git."""
    if branch is not None:
        return branch.strip() or None
    proc = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() or None if proc.returncode == 0 else None


def _resolve_mode_precedence(
    *,
    cli_mode: str | None,
    env: Mapping[str, str],
    branch: str | None,
    repo_root: Path,
    targets_mode: str | None,
) -> tuple[str, str]:
    """Evaluate the four precedence levels for `decision-mode`."""
    if (normalized := _normalize_mode(cli_mode)) is not None:
        return (normalized, "cli")

    if (normalized := _normalize_mode(env.get("DECISION_MODE"))) is not None:
        return (normalized, "env:DECISION_MODE")

    if active_branch := _resolve_branch(branch, repo_root):
        tasks_path = repo_root / "artefacts" / "build" / f"tasks-{active_branch.replace('/', '-')}.md"
        if (tasks_mode := _parse_markdown_decision_mode(tasks_path)) is not None:
            return (tasks_mode, f"tasks:{tasks_path.name}")

    handoff_path = repo_root / "artefacts" / "build" / "HANDOFF.md"
    if (handoff_mode := _parse_markdown_decision_mode(handoff_path)) is not None:
        return (handoff_mode, "handoff:HANDOFF.md")

    if targets_mode is not None:
        return (targets_mode, "agent-targets")

    return ("off", "fallback")


def resolve_mode(
    decision_mode: str | None = None,
    provider: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> ResolvedMode:
    """Resolve active `(decision_mode, provider, source)` across four precedence levels."""
    root = repo_root if repo_root is not None else Path(__file__).resolve().parents[3]
    env = os.environ if environ is None else environ
    targets_mode, targets_engine = _parse_agent_targets(root / ".agent-targets")

    resolved_mode, source = _resolve_mode_precedence(
        cli_mode=decision_mode,
        env=env,
        branch=branch,
        repo_root=root,
        targets_mode=targets_mode,
    )

    if resolved_mode == "off":
        return ResolvedMode(decision_mode="off", provider="noop", source=source)

    resolved_provider = (
        _normalize_provider(provider)
        or _normalize_provider(env.get("DECISION_ENGINE"))
        or targets_engine
        or str(DEFAULT_DECISION_LUT["default-provider"])
    )
    return ResolvedMode(decision_mode="system-one", provider=resolved_provider, source=source)
