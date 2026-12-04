#!/usr/bin/env python3
"""Audit Sys0 validator escape hatches (`[docs-ok]`, `# io-boundary`, etc.).

Surfaces escape-hatch usage in git commit messages and test files so
@orchestrator, HANDOFF.md, and review gates can verify justifications rather
than allowing silent bypasses under context pressure.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from context.scripts.validators.testing import EXEMPT_MARKERS, IGNORED_DIRS, is_test_file

DOCS_OK_MARKER = "[docs-ok]"


@dataclass(frozen=True)
class EscapeHatchReport:
    """Collected escape-hatch occurrences across commits and test files."""

    docs_ok_commits: list[str]
    io_boundary_hits: list[str]

    @property
    def total_hits(self) -> int:
        return len(self.docs_ok_commits) + len(self.io_boundary_hits)


def scan_docs_ok_commits(commit_range: str = "HEAD~10..HEAD") -> list[str]:
    """Return `<sha> <subject>` lines for commits whose message contains `[docs-ok]`."""
    proc = subprocess.run(
        ["git", "log", commit_range, "--grep", DOCS_OK_MARKER, "--fixed-strings", "--oneline"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        proc = subprocess.run(
            ["git", "log", "-n", "10", "--grep", DOCS_OK_MARKER, "--fixed-strings", "--oneline"],
            capture_output=True,
            text=True,
            check=False,
        )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def scan_io_boundary_markers(files: Sequence[Path]) -> list[str]:
    """Return `path:line: content` entries for test lines using boundary mock exemptions."""
    hits: list[str] = []
    for file_path in files:
        if not file_path.is_file() or not is_test_file(file_path):
            continue
        try:
            lines = file_path.read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for idx, line in enumerate(lines, start=1):
            lowered = line.lower()
            if any(marker in lowered for marker in EXEMPT_MARKERS):
                hits.append(f"{file_path}:{idx}: {line.strip()}")
    return hits


def _collect_repo_test_files(repo_root: Path) -> list[Path]:
    """Collect candidate source/test files in `repo_root` excluding ignored dirs."""
    files: list[Path] = []
    for ext in ("*.py", "*.ts", "*.tsx", "*.js", "*.jsx"):
        for path in repo_root.rglob(ext):
            if not (set(path.parts) & IGNORED_DIRS):
                files.append(path)
    return sorted(files)


def run_audit(
    *,
    repo_root: Path | None = None,
    files: Sequence[Path] | None = None,
    commit_range: str = "HEAD~10..HEAD",
    skip_git: bool = False,
) -> EscapeHatchReport:
    """Run the escape-hatch audit across git history and test files."""
    active_root = repo_root or Path(__file__).resolve().parents[3]
    target_files = list(files) if files is not None else _collect_repo_test_files(active_root)
    docs_ok = [] if skip_git else scan_docs_ok_commits(commit_range)
    io_hits = scan_io_boundary_markers(target_files)
    return EscapeHatchReport(docs_ok_commits=docs_ok, io_boundary_hits=io_hits)


def format_markdown_report(report: EscapeHatchReport) -> str:
    """Render an EscapeHatchReport as concise Markdown for HANDOFF.md / review gates."""
    lines = ["## Escape Hatch Audit", ""]
    if report.total_hits == 0:
        lines.append("No `[docs-ok]` or `# io-boundary` escape hatches detected.")
        return "\n".join(lines)

    if report.docs_ok_commits:
        lines.append(f"### `[docs-ok]` Commits ({len(report.docs_ok_commits)})")
        lines.extend(f"- `{item}`" for item in report.docs_ok_commits)
        lines.append("")

    if report.io_boundary_hits:
        lines.append(f"### `# io-boundary` Exemptions ({len(report.io_boundary_hits)})")
        lines.extend(f"- `{item}`" for item in report.io_boundary_hits)
        lines.append("")

    lines.append("Action: Verify justification in `artefacts/build/HANDOFF.md` and review gates.")
    return "\n".join(lines).rstrip()


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for auditing Sys0 validator escape hatches."""
    parser = argparse.ArgumentParser(
        prog="escape-hatch-audit",
        description="Surface [docs-ok] and # io-boundary escape hatches for HANDOFF.md / review gates.",
    )
    parser.add_argument("files", nargs="*", type=Path, help="Optional test files to scan.")
    parser.add_argument(
        "--commit-range",
        default="HEAD~10..HEAD",
        help="Git commit range to scan for [docs-ok] (default: HEAD~10..HEAD).",
    )
    parser.add_argument(
        "--skip-git",
        action="store_true",
        help="Skip scanning git commit messages for [docs-ok].",
    )
    parser.add_argument(
        "--fail-on-hits",
        action="store_true",
        help="Exit with code 1 if any escape hatches are found.",
    )
    args = parser.parse_args(argv)

    report = run_audit(
        files=args.files if args.files else None,
        commit_range=args.commit_range,
        skip_git=args.skip_git,
    )
    print(format_markdown_report(report))

    if args.fail_on_hits and report.total_hits > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
