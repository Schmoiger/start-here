#!/usr/bin/env python3
from __future__ import annotations

"""Validate secrets invariants (context/rules/secrets.md).

Enforces:
1. NEVER track or stage .env files (or *.env) in git, nor store credentials in
   non-gitignored .env files; gitignored local .env files seeded from
   .env.template are permitted.
2. NEVER populate .env.template (or .env.example) with real credentials.
3. NEVER hardcode secrets, private keys, or API tokens in source code.
4. Secrets live in /secrets/*.json, environment variables, or gitignored local .env.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

RESTRICTED_PATTERNS = [
    (re.compile(r"-----BEGIN (?:[A-Z0-9_-]+ )?PRIVATE KEY-----"), "Private key block"),
    (re.compile(r"\b(?:AIza[0-9A-Za-z-_]{35})\b"), "Google API Key"),
    (
        re.compile(r"\b(?:ghp_[0-9a-zA-Z]{36}|github_pat_[0-9a-zA-Z_]{82})\b"),
        "GitHub Personal Access Token",
    ),
    (re.compile(r"\b(?:sk-[a-zA-Z0-9]{32,})\b"), "OpenAI API signature"),
    (re.compile(r"\b(?:AKIA[0-9A-Z]{16})\b"), "AWS Access Key ID"),
    (
        re.compile(
            r"(?:api_key|secret_key|client_secret)\s*[:=]\s*['\"][0-9a-zA-Z_\-]{20,}['\"]",
            re.IGNORECASE,
        ),
        "Hardcoded API key assignment",
    ),
    (
        re.compile(r"(?:password|passwd)\s*[:=]\s*['\"][^'\"]{8,}['\"]", re.IGNORECASE),
        "Hardcoded password assignment",
    ),
]

EXEMPT_DIRS = {"tests", "fixtures", "__tests__", ".git", ".venv", "venv", "node_modules"}
EXEMPT_MARKERS = ["# test-secret", "// test-secret", "dummy", "placeholder", "test-token"]


def is_exempt_path(path: Path) -> bool:
    """Check if file is in an exempt directory (tests/fixtures)."""
    parts = set(path.parts)
    return bool(parts & EXEMPT_DIRS)


def _resolve_repo_relative(file_path: Path) -> tuple[Path, str] | None:
    """Return (git_root, posix_rel_path) if file_path resides in a git repository."""
    resolved = file_path.resolve()
    start_dir = resolved.parent
    if not start_dir.exists():
        return None
    result = subprocess.run(
        ["git", "-C", str(start_dir), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    toplevel = result.stdout.strip()
    if not toplevel:
        return None
    git_root = Path(toplevel).resolve()
    try:
        return git_root, resolved.relative_to(git_root).as_posix()
    except ValueError:
        return None


def _is_git_tracked_or_staged(file_path: Path) -> bool:
    """Return True if file_path is tracked in git or staged in the index."""
    repo_rel = _resolve_repo_relative(file_path)
    if repo_rel is None:
        return False
    git_root, rel_path = repo_rel

    ls_result = subprocess.run(
        ["git", "-C", str(git_root), "ls-files", "--error-unmatch", "--", rel_path],
        capture_output=True,
        text=True,
        check=False,
    )
    if ls_result.returncode == 0:
        return True

    diff_result = subprocess.run(
        [
            "git",
            "-C",
            str(git_root),
            "diff",
            "--cached",
            "--diff-filter=ACMR",
            "--name-only",
            "--",
            rel_path,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return bool(diff_result.returncode == 0 and diff_result.stdout.strip())


def _is_gitignored(file_path: Path) -> bool:
    """Return True if file_path is matched by .gitignore inside its git repository."""
    repo_rel = _resolve_repo_relative(file_path)
    if repo_rel is None:
        return False
    git_root, rel_path = repo_rel
    ignore_result = subprocess.run(
        ["git", "-C", str(git_root), "check-ignore", "-q", "--", rel_path],
        capture_output=True,
        text=True,
        check=False,
    )
    return ignore_result.returncode == 0


def _is_env_template(file_path: Path) -> bool:
    """Return True for committed .env template/example files."""
    name = file_path.name
    return name in {".env.template", ".env.example"} or name.endswith(
        (".env.template", ".env.example")
    )


def _is_env_file(file_path: Path) -> bool:
    """Return True for active .env / *.env / .env.* files (excluding templates)."""
    if _is_env_template(file_path):
        return False
    name = file_path.name
    return name == ".env" or name.endswith(".env") or name.startswith(".env.")


def scan_file_for_secrets(file_path: Path) -> list[str]:
    """Scan a single file for exposed secrets."""
    violations: list[str] = []

    if _is_env_file(file_path):
        if _is_git_tracked_or_staged(file_path):
            violations.append(
                f"{file_path}: Tracked or staged .env files are strictly forbidden — "
                ".env files with credentials are strictly forbidden (context/rules/secrets.md §2)"
            )
            return violations
        if _is_gitignored(file_path):
            return []
        try:
            content = file_path.read_text()
            if (
                any(pat.search(content) for pat, _ in RESTRICTED_PATTERNS)
                or "KEY=" in content
                or "SECRET=" in content
            ):
                violations.append(
                    f"{file_path}: .env files with credentials are strictly forbidden "
                    "outside gitignored local paths (context/rules/secrets.md §2)"
                )
                return violations
        except (OSError, UnicodeDecodeError):
            pass

    if is_exempt_path(file_path):
        return []

    try:
        content = file_path.read_text()
    except (OSError, UnicodeDecodeError):
        return []

    for i, line in enumerate(content.splitlines(), 1):
        line_clean = line.strip()
        if any(marker in line_clean.lower() for marker in EXEMPT_MARKERS):
            continue

        for pattern, desc in RESTRICTED_PATTERNS:
            if pattern.search(line):
                violations.append(
                    f"{file_path}:{i}: Potential exposed secret detected ({desc}) — context/rules/secrets.md"
                )
                break

    return violations


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate secrets invariants (context/rules/secrets.md)"
    )
    parser.add_argument("files", nargs="*", help="Files to scan for secrets")
    args = parser.parse_args()

    if args.files:
        files = [Path(f) for f in args.files if Path(f).is_file()]
    else:
        files = []
        for ext in ("*.py", "*.ts", "*.tsx", "*.js", "*.json", "*.env*"):
            for p in REPO_ROOT.rglob(ext):
                if not is_exempt_path(p) and "node_modules" not in p.parts:
                    files.append(p)

    all_violations: list[str] = []
    for f in files:
        all_violations.extend(scan_file_for_secrets(f))

    if all_violations:
        print(
            "❌ Secrets invariant violations detected (context/rules/secrets.md):", file=sys.stderr
        )
        for v in all_violations:
            print(f"  {v}", file=sys.stderr)
        return 1

    print("✅ Secrets invariants verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
