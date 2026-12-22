#!/usr/bin/env python3
# /// script
# dependencies = [
#   "pyyaml",
# ]
# ///
"""Pure Sys0 + Sys1 commit and PR shipping runner with zero prose generation.

Validates caller-provided commit and PR message files, enforces protected-path
and `file_scope.py` checks, runs `safety` and `compliance` gates via `decide.py`,
and then executes `git add` -> `git commit -F` -> `git push` -> optional
`gh pr create --body-file` -> `pr_metrics.py --pr <num>` -> `cleanup_tmp.sh`.

Any missing message file, protected-path match, scope failure, gate block,
degraded verdict, low confidence, or hook failure escalates cleanly to
`@orchestrator` without pushing.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import posixpath
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

_REPO_ROOT = Path(__file__).resolve().parents[3]
_MODELS_PATH = _REPO_ROOT / "context" / "models.yaml"
_FILE_SCOPE_SCRIPT = _REPO_ROOT / "context" / "scripts" / "validators" / "file_scope.py"
_DECIDE_SCRIPT = _REPO_ROOT / "context" / "scripts" / "decisions" / "decide.py"
_PR_METRICS_SCRIPT = _REPO_ROOT / "context" / "scripts" / "git" / "pr_metrics.py"
_CLEANUP_TMP_SCRIPT = _REPO_ROOT / "context" / "scripts" / "git" / "cleanup_tmp.sh"

_DEFAULT_PROTECTED_PATHS: tuple[str, ...] = (
    "**/migrations/**",
    "**/*schema*.sql",
    "**/auth/**",
    "**/security/**",
    "**/openapi.yaml",
    ".github/workflows/**",
    "context/models.yaml",
    "context/rules/secrets.md",
    "context/scripts/decisions/**",
    "context/scripts/git/ship.py",
    "context/scripts/validators/**",
)
_SHIP_GATES: tuple[str, ...] = ("safety", "compliance")
_DEFAULT_GATE_THRESHOLD = 0.90
_PR_URL_RE = re.compile(r"/pull/(\d+)\b")


def _escalate(reason: str, details: str = "") -> int:
    """Emit a structured escalation notice for `@orchestrator` and return exit 1."""
    message = f"ESCALATE @orchestrator: {reason}"
    if details.strip():
        message = f"{message}\n{details.strip()}"
    print(message, file=sys.stderr)
    return 1


def _normalise_path(raw: str) -> str:
    """Normalise a repo-relative POSIX path, collapsing `.` and `..` segments."""
    cleaned = raw.strip().replace("\\", "/")
    if not cleaned:
        return ""
    normalised = posixpath.normpath(cleaned)
    while normalised.startswith("./"):
        normalised = normalised[2:]
    return "" if normalised == "." else normalised


def _load_decision_yaml(models_path: Path = _MODELS_PATH) -> dict[str, Any]:
    """Load `tiers.decision` from `models_path`, failing closed on read/parse errors."""
    if not models_path.is_file():
        return {}
    try:
        loaded = yaml.safe_load(models_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise RuntimeError(f"Failed to load {models_path}: {exc}") from exc
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise RuntimeError(f"Invalid YAML root in {models_path}: expected mapping.")
    tiers = loaded.get("tiers")
    decision = tiers.get("decision") if isinstance(tiers, dict) else None
    return decision if isinstance(decision, dict) else {}


def _load_protected_paths(models_path: Path = _MODELS_PATH) -> list[str]:
    """Return merged protected-path globs from defaults and `context/models.yaml`."""
    patterns: list[str] = list(_DEFAULT_PROTECTED_PATHS)
    decision = _load_decision_yaml(models_path=models_path)
    configured = decision.get("protected-paths")
    if isinstance(configured, list):
        for entry in configured:
            pat = _normalise_path(str(entry))
            if pat and pat not in patterns:
                patterns.append(pat)
    return patterns


def _load_gate_threshold(gate: str, models_path: Path = _MODELS_PATH) -> float:
    """Return configured confidence threshold for `gate`, defaulting to 0.90."""
    decision = _load_decision_yaml(models_path=models_path)
    gates = decision.get("gates")
    entry = gates.get(gate) if isinstance(gates, dict) else None
    if isinstance(entry, dict):
        raw = entry.get("threshold")
        if not isinstance(raw, bool) and isinstance(raw, (int, float)):
            return float(raw)
    return _DEFAULT_GATE_THRESHOLD


def _matches_protected_pattern(path: str, pattern: str) -> bool:
    """Return True if normalised `path` matches protected glob `pattern`."""
    norm_path = _normalise_path(path)
    norm_pat = _normalise_path(pattern)
    if not norm_path or not norm_pat:
        return False
    if any(ch in norm_pat for ch in "*?["):
        pure = PurePosixPath(norm_path)
        if hasattr(pure, "full_match"):
            return pure.full_match(norm_pat)
        if fnmatch.fnmatchcase(norm_path, norm_pat):
            return True
        if norm_pat.startswith("**/"):
            return fnmatch.fnmatchcase(norm_path, norm_pat[3:])
        return False
    return norm_path == norm_pat or norm_path.startswith(f"{norm_pat}/")


def find_protected_paths(
    files: Sequence[str],
    models_path: Path = _MODELS_PATH,
) -> list[str]:
    """Return all paths in `files` matching configured `protected-paths` globs."""
    patterns = _load_protected_paths(models_path=models_path)
    matched: list[str] = []
    for raw_file in files:
        norm_file = _normalise_path(raw_file)
        if norm_file and any(_matches_protected_pattern(norm_file, pat) for pat in patterns):
            matched.append(norm_file)
    return matched


def _validate_message_file(path: Path, label: str) -> tuple[str | None, str | None]:
    """Validate that `path` exists and contains non-empty text.

    Returns `(content, error)`. On failure, `content` is `None`.
    """
    if not path.is_file():
        return (None, f"Missing {label} file: {path}")
    content = path.read_text(encoding="utf-8")
    if not content.strip():
        return (None, f"Empty {label} file: {path}")
    return (content, None)


def _run_subprocess(
    cmd: list[str],
    *,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess command without raising on non-zero exit."""
    kwargs: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "check": False,
    }
    if input_text is not None:
        kwargs["input"] = input_text
    if cmd and cmd[0] == "git":
        env = dict(os.environ)
        env.setdefault("GIT_PAGER", "cat")
        kwargs["env"] = env
    return subprocess.run(cmd, **kwargs)


def _run_file_scope(files: Sequence[str], args: argparse.Namespace) -> str | None:
    """Run `file_scope.py` against `files`; return error string on failure."""
    cmd = [
        "uv",
        "run",
        "python",
        str(_FILE_SCOPE_SCRIPT),
        "--paths",
        *files,
    ]
    has_explicit_scope = bool(
        args.scope or (args.workflow and args.phase) or (args.subtask_plan and args.subtask_id)
    )
    if args.scope:
        for pat in args.scope:
            cmd.extend(["--scope", pat])
    if args.workflow:
        cmd.extend(["--workflow", str(args.workflow)])
    if args.phase:
        cmd.extend(["--phase", args.phase])
    if args.subtask_plan:
        cmd.extend(["--subtask-plan", str(args.subtask_plan)])
    if args.subtask_id:
        cmd.extend(["--subtask-id", args.subtask_id])
    if not has_explicit_scope:
        return (
            "Explicit scope required: pass --scope, "
            "--workflow with --phase, or --subtask-plan with --subtask-id."
        )

    proc = _run_subprocess(cmd)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return f"file_scope.py failed (exit {proc.returncode})" + (f": {detail}" if detail else "")
    return None


def _run_gate(
    gate: str,
    files: Sequence[str],
    commit_msg_text: str,
    decision_mode: str | None,
) -> str | None:
    """Run a single Sys1 gate via `decide.py`; return error string on failure."""
    threshold = _load_gate_threshold(gate)
    cmd = [
        "uv",
        "run",
        "python",
        str(_DECIDE_SCRIPT),
        "evaluate",
        "--gate",
        gate,
        "--input",
        "-",
    ]
    if decision_mode:
        cmd.extend(["--decision-mode", decision_mode])

    payload = json.dumps(
        {
            "files": list(files),
            "commit-message": commit_msg_text,
        }
    )
    proc = _run_subprocess(cmd, input_text=payload)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return f"Gate '{gate}' failed (exit {proc.returncode})" + (f": {detail}" if detail else "")

    raw_stdout = (proc.stdout or "").strip()
    try:
        verdict = json.loads(raw_stdout)
    except json.JSONDecodeError as exc:
        return f"Gate '{gate}' returned invalid JSON: {exc}"
    if not isinstance(verdict, dict):
        return f"Gate '{gate}' returned non-object JSON verdict."

    if verdict.get("degraded") is True:
        reason = str(verdict.get("reason") or "degraded-verdict")
        return f"Gate '{gate}' returned degraded verdict ({reason})."

    action = str(verdict.get("action") or "").strip().lower()
    if action != "pass":
        reason = str(verdict.get("reason") or action or "non-pass")
        return f"Gate '{gate}' blocked ship ({reason})."

    confidence = verdict.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return f"Gate '{gate}' missing numeric confidence."
    if float(confidence) < threshold:
        return (
            f"Gate '{gate}' confidence {float(confidence):.2f} below threshold {threshold:.2f}."
        )
    return None


def _parse_pr_number(stdout: str) -> str | None:
    """Extract the numeric GitHub PR ID from `gh pr create` stdout."""
    text = stdout.strip()
    match = _PR_URL_RE.search(text)
    if match:
        return match.group(1)
    if text.isdigit():
        return text
    return None


def _build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for `ship.py`."""
    parser = argparse.ArgumentParser(
        prog="ship.py",
        description="Deterministic Sys0 + Sys1 commit/PR runner (zero prose generation).",
    )
    parser.add_argument(
        "--commit-msg",
        required=True,
        type=Path,
        help="Path to a pre-authored commit message file.",
    )
    parser.add_argument(
        "--files",
        required=True,
        nargs="+",
        help="Repo-relative files to validate, stage, and commit.",
    )
    parser.add_argument(
        "--scope",
        action="append",
        default=[],
        help="Optional allowed scope glob passed to file_scope.py. Repeatable.",
    )
    parser.add_argument("--workflow", type=Path, help="Workflow YAML path for file_scope.py.")
    parser.add_argument("--phase", help="Phase ID within --workflow for file_scope.py.")
    parser.add_argument(
        "--subtask-plan",
        type=Path,
        help="Subtask plan YAML path for file_scope.py.",
    )
    parser.add_argument(
        "--subtask-id",
        help="Subtask ID within --subtask-plan for file_scope.py.",
    )
    parser.add_argument(
        "--decision-mode",
        choices=("system-one", "off"),
        default=None,
        help="Optional DECISION_MODE override forwarded to decide.py.",
    )
    parser.add_argument(
        "--create-pr",
        action="store_true",
        help="Create a GitHub PR after pushing.",
    )
    parser.add_argument("--pr-title", default=None, help="PR title (required with --create-pr).")
    parser.add_argument(
        "--pr-body",
        type=Path,
        default=None,
        help="Path to a pre-authored PR body markdown file (required with --create-pr).",
    )
    parser.add_argument("--pr-base", default=None, help="Optional base branch for `gh pr create`.")
    parser.add_argument("--draft", action="store_true", help="Create PR as a draft.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for `ship.py`."""
    args = _build_parser().parse_args(argv)
    files = [_normalise_path(p) for p in args.files if _normalise_path(p)]
    if not files:
        return _escalate("No files specified for ship.")

    commit_msg_text, commit_err = _validate_message_file(args.commit_msg, "commit message")
    if commit_err is not None or commit_msg_text is None:
        return _escalate(commit_err or "Invalid commit message file.")

    if args.create_pr:
        if args.pr_body is None:
            return _escalate("Missing --pr-body file path for --create-pr.")
        _, pr_body_err = _validate_message_file(args.pr_body, "PR body")
        if pr_body_err is not None:
            return _escalate(pr_body_err)
        if not args.pr_title or not args.pr_title.strip():
            return _escalate("Missing --pr-title for --create-pr.")

    try:
        protected = find_protected_paths(files)
    except RuntimeError as exc:
        return _escalate(str(exc))
    if protected:
        return _escalate(
            "Protected path(s) require @orchestrator approval before committing/pushing.",
            ", ".join(protected),
        )

    scope_err = _run_file_scope(files, args)
    if scope_err is not None:
        return _escalate(scope_err)

    for gate in _SHIP_GATES:
        try:
            gate_err = _run_gate(gate, files, commit_msg_text, args.decision_mode)
        except RuntimeError as exc:
            return _escalate(str(exc))
        if gate_err is not None:
            return _escalate(gate_err)

    add_proc = _run_subprocess(["git", "add", "--", *files])
    if add_proc.returncode != 0:
        detail = (add_proc.stderr or add_proc.stdout or "").strip()
        return _escalate(f"git add failed (exit {add_proc.returncode})", detail)

    commit_proc = _run_subprocess(
        ["git", "commit", "--only", "-F", str(args.commit_msg), "--", *files]
    )
    if commit_proc.returncode != 0:
        detail = (commit_proc.stderr or commit_proc.stdout or "").strip()
        return _escalate(f"git commit failed (exit {commit_proc.returncode})", detail)

    push_proc = _run_subprocess(["git", "push"])
    if push_proc.returncode != 0:
        detail = (push_proc.stderr or push_proc.stdout or "").strip()
        return _escalate(f"git push failed (exit {push_proc.returncode})", detail)

    if args.create_pr:
        pr_cmd = [
            "gh",
            "pr",
            "create",
            "--title",
            args.pr_title.strip(),
            "--body-file",
            str(args.pr_body),
        ]
        if args.pr_base:
            pr_cmd.extend(["--base", args.pr_base])
        if args.draft:
            pr_cmd.append("--draft")

        pr_proc = _run_subprocess(pr_cmd)
        if pr_proc.returncode != 0:
            detail = (pr_proc.stderr or pr_proc.stdout or "").strip()
            return _escalate(f"gh pr create failed (exit {pr_proc.returncode})", detail)

        pr_number = _parse_pr_number(pr_proc.stdout or "")
        if not pr_number:
            return _escalate(
                "Could not parse PR number from gh pr create output.",
                pr_proc.stdout or "",
            )

        metrics_proc = _run_subprocess(
            ["uv", "run", "python", str(_PR_METRICS_SCRIPT), "--pr", pr_number]
        )
        if metrics_proc.returncode != 0:
            detail = (metrics_proc.stderr or metrics_proc.stdout or "").strip()
            return _escalate(f"pr_metrics.py failed (exit {metrics_proc.returncode})", detail)

        cleanup_proc = _run_subprocess(["bash", str(_CLEANUP_TMP_SCRIPT)])
        if cleanup_proc.returncode != 0:
            detail = (cleanup_proc.stderr or cleanup_proc.stdout or "").strip()
            return _escalate(f"cleanup_tmp.sh failed (exit {cleanup_proc.returncode})", detail)

    return 0


if __name__ == "__main__":
    sys.exit(main())
