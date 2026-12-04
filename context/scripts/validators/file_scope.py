#!/usr/bin/env python3
# /// script
# dependencies = [
#   "pyyaml",
# ]
# ///
"""Pre-commit / post-subagent validator: enforces declared subagent file_scope (Sys0).

Compares modified, staged, or explicitly listed paths against a declared
file_scope (explicit --scope globs, workflow phase scope:, or subtask-plan
file_scope) and exits non-zero if any path falls outside the allowed scope.
"""

from __future__ import annotations

import argparse
import fnmatch
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

_SYMBOLIC_ALL_SCOPES = frozenset(
    {"all", "*", "changed-modules", "changed-interfaces", "changed-workflows"}
)
_READ_ONLY_SCOPES = frozenset({"read-only", "readonly", "none"})


def _normalise_path(raw: str) -> str:
    """Normalise a repository-relative POSIX path without leading `./`."""
    cleaned = raw.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _matches_pattern(path: str, pattern: str) -> bool:
    """Return True if a normalised repo-relative path matches a scope pattern."""
    norm_path = _normalise_path(path)
    norm_pat = _normalise_path(pattern)
    if not norm_pat:
        return False
    if norm_pat.lower() in _SYMBOLIC_ALL_SCOPES:
        return True
    if norm_pat.lower() in _READ_ONLY_SCOPES:
        return False
    if norm_pat.endswith("/"):
        return norm_path.startswith(norm_pat)
    if any(ch in norm_pat for ch in "*?["):
        pure = PurePosixPath(norm_path)
        if hasattr(pure, "full_match"):
            return pure.full_match(norm_pat)
        return fnmatch.fnmatchcase(norm_path, norm_pat)
    return norm_path == norm_pat or norm_path.startswith(f"{norm_pat}/")


def check_file_scope(paths: Sequence[str], scopes: Sequence[str]) -> list[str]:
    """Return out-of-scope paths from `paths` that do not match any pattern in `scopes`."""
    cleaned_scopes = [_normalise_path(s) for s in scopes if str(s).strip()]
    if not cleaned_scopes:
        return [_normalise_path(p) for p in paths if _normalise_path(p)]

    if any(s.lower() in _SYMBOLIC_ALL_SCOPES for s in cleaned_scopes):
        return []

    violations: list[str] = []
    for raw_path in paths:
        norm_path = _normalise_path(raw_path)
        if not norm_path:
            continue
        if not any(_matches_pattern(norm_path, pat) for pat in cleaned_scopes):
            violations.append(norm_path)
    return violations


def resolve_workflow_phase_scope(workflow_path: Path, phase_id: str) -> list[str]:
    """Extract the declared `scope:` for `phase_id` from a workflow YAML file."""
    data = yaml.safe_load(workflow_path.read_text()) or {}
    phases = data.get("phases") or []
    for phase in phases:
        if isinstance(phase, dict) and phase.get("id") == phase_id:
            raw_scope = phase.get("scope", "all")
            if isinstance(raw_scope, str):
                return [raw_scope]
            if isinstance(raw_scope, list):
                return [str(item) for item in raw_scope]
            return ["all"]
    raise ValueError(f"Phase '{phase_id}' not found in {workflow_path}")


def _iter_subtasks(node: Any) -> list[dict[str, Any]]:
    """Collect subtask dicts from common subtask-plan.yaml structures."""
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if "id" in node and ("file_scope" in node or "scope" in node):
            found.append(node)
        for val in node.values():
            found.extend(_iter_subtasks(val))
    elif isinstance(node, list):
        for item in node:
            found.extend(_iter_subtasks(item))
    return found


def resolve_subtask_scope(subtask_plan_path: Path, subtask_id: str) -> list[str]:
    """Extract `file_scope` for `subtask_id` from a subtask-plan YAML file."""
    data = yaml.safe_load(subtask_plan_path.read_text()) or {}
    for subtask in _iter_subtasks(data):
        if subtask.get("id") == subtask_id:
            raw_scope = subtask.get("file_scope", subtask.get("scope", []))
            if isinstance(raw_scope, str):
                return [raw_scope]
            if isinstance(raw_scope, list):
                return [str(item) for item in raw_scope]
            return []
    raise ValueError(f"Subtask '{subtask_id}' not found in {subtask_plan_path}")


def _git_modified_paths(staged_only: bool = False) -> list[str]:
    """Return modified/untracked (or staged-only) repo-relative paths from git."""
    if staged_only:
        proc = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            check=True,
            capture_output=True,
            text=True,
        )
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    proc = subprocess.run(
        ["git", "status", "--porcelain"],
        check=True,
        capture_output=True,
        text=True,
    )
    paths: list[str] = []
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        entry = line[3:].strip()
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1].strip()
        if entry:
            paths.append(entry)
    return paths


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for deterministic Sys0 file-scope enforcement."""
    parser = argparse.ArgumentParser(
        prog="file-scope",
        description="Verify modified/staged paths stay within declared subagent or phase scope.",
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--paths", nargs="+", help="Explicit repo-relative paths to check.")
    source_group.add_argument(
        "--git-diff", action="store_true", help="Check all modified/untracked files in git status."
    )
    source_group.add_argument(
        "--staged", action="store_true", help="Check staged files in git index."
    )

    parser.add_argument(
        "--scope",
        action="append",
        default=[],
        help="Allowed path, directory prefix, glob pattern, 'all', or 'read-only'. Repeatable.",
    )
    parser.add_argument("--workflow", type=Path, help="Workflow YAML file path.")
    parser.add_argument("--phase", help="Phase ID within --workflow.")
    parser.add_argument("--subtask-plan", type=Path, help="Subtask plan YAML file path.")
    parser.add_argument("--subtask-id", help="Subtask ID within --subtask-plan.")

    args = parser.parse_args(argv)

    scopes = list(args.scope)
    try:
        if args.workflow or args.phase:
            if not (args.workflow and args.phase):
                parser.error("--workflow and --phase must be provided together.")
            scopes.extend(resolve_workflow_phase_scope(args.workflow, args.phase))
        if args.subtask_plan or args.subtask_id:
            if not (args.subtask_plan and args.subtask_id):
                parser.error("--subtask-plan and --subtask-id must be provided together.")
            scopes.extend(resolve_subtask_scope(args.subtask_plan, args.subtask_id))
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    if not scopes:
        parser.error(
            "At least one of --scope, --workflow/--phase, or --subtask-plan/--subtask-id is required."
        )

    paths = list(args.paths) if args.paths else _git_modified_paths(staged_only=args.staged)
    violations = check_file_scope(paths, scopes)

    if violations:
        print("❌ Out-of-scope file modifications detected:")
        for path in violations:
            print(f"  - {path}")
        print(f"Allowed scope: {', '.join(scopes)}")
        return 1

    print(f"✅ All {len(paths)} checked path(s) are within declared scope.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
