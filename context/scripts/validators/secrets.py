#!/usr/bin/env python3
"""Validate secrets invariants (context/rules/secrets.md).

Enforces:
1. NEVER track or stage .env files (or *.env) in git, nor store credentials in
   non-gitignored .env files; gitignored local .env files seeded from
   .env.template are permitted.
2. NEVER populate .env.template (or .env.example) with real credentials.
3. NEVER hardcode secrets, private keys, or API tokens in source code.
4. Secrets live in environment variables (e.g. Cloud Secret Manager) or gitignored
   local .env; static /secrets/*.json key files are forbidden in new designs.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[3]

POSTGRES_DSN_PATTERN: re.Pattern[str] = re.compile(r"postgres(?:ql)?://[^:\s]+:[^@\s]+@")
SERVICE_ACCOUNT_TYPE_PATTERN: re.Pattern[str] = re.compile(r'"type"\s*:\s*"service_account"')
SERVICE_ACCOUNT_KEY_ID_PATTERN: re.Pattern[str] = re.compile(r'"private_key_id"\s*:')

RESTRICTED_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-----BEGIN (?:[A-Z0-9_-]+ )?PRIVATE KEY-----"), "Private key block"),
    (re.compile(r"\b(?:AIza[0-9A-Za-z-_]{35})\b"), "Google API Key"),
    (
        re.compile(r"\b(?:ghp_[0-9a-zA-Z]{36}|github_pat_[0-9a-zA-Z_]{82})\b"),
        "GitHub Personal Access Token",
    ),
    (re.compile(r"\bsk-or-v1-[0-9a-f]{40,}\b"), "OpenRouter API key"),
    (re.compile(r"\bsk-(?:proj-)?[a-zA-Z0-9_-]{32,}\b"), "OpenAI API signature"),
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
    (
        POSTGRES_DSN_PATTERN,
        "PostgreSQL connection URI with embedded credentials",
    ),
    (re.compile(r"\bsb_secret_[A-Za-z0-9_-]{20,}\b"), "Supabase secret key"),
    (re.compile(r"\bsbp_[0-9a-f]{40}\b"), "Supabase personal access token"),
    (
        re.compile(r"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
        "Hardcoded JWT token",
    ),
]

EXEMPT_DIRS: set[str] = {"tests", "fixtures", "__tests__", ".git", ".venv", "venv", "node_modules"}
PRUNE_DIRS: set[str] = EXEMPT_DIRS | {"__pycache__"}
EXEMPT_MARKERS: tuple[str, ...] = (
    "# test-secret",
    "// test-secret",
    "dummy",
    "placeholder",
    "test-token",
    "localhost",
    "user:pass",
    "example",
    "your_",
    "<pw>",
    "<password>",
)
SCAN_EXTENSIONS: tuple[str, ...] = (
    "*.py",
    "*.ts",
    "*.tsx",
    "*.js",
    "*.json",
    "*.env*",
    "*.yaml",
    "*.yml",
    "*.toml",
    "*.sh",
    "*.tf",
    "*.tfvars",
)


def is_exempt_path(path: Path) -> bool:
    """Check if file is in an exempt directory (tests/fixtures)."""
    return bool(set(path.parts) & EXEMPT_DIRS)


def _read_text_safe(file_path: Path) -> str | None:
    """Read file text, returning None if unreadable or non-UTF-8."""
    try:
        return file_path.read_text()
    except (OSError, UnicodeDecodeError):
        return None


def _run_git(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run a git command in ``directory`` without raising on non-zero exit."""
    return subprocess.run(
        ["git", "-C", str(directory), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _resolve_repo_relative(file_path: Path) -> tuple[Path, str] | None:
    """Return (git_root, posix_rel_path) if file_path resides in a git repository."""
    resolved = file_path.resolve()
    start_dir = resolved.parent
    if not start_dir.exists():
        return None
    result = _run_git(start_dir, "rev-parse", "--show-toplevel")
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

    if _run_git(git_root, "ls-files", "--error-unmatch", "--", rel_path).returncode == 0:
        return True

    diff_result = _run_git(
        git_root,
        "diff",
        "--cached",
        "--diff-filter=ACMR",
        "--name-only",
        "--",
        rel_path,
    )
    return bool(diff_result.returncode == 0 and diff_result.stdout.strip())


def _is_gitignored(file_path: Path) -> bool:
    """Return True if file_path is matched by .gitignore inside its git repository."""
    repo_rel = _resolve_repo_relative(file_path)
    if repo_rel is None:
        return False
    git_root, rel_path = repo_rel
    return _run_git(git_root, "check-ignore", "-q", "--", rel_path).returncode == 0


def _is_env_template(file_path: Path) -> bool:
    """Return True for committed .env template/example files."""
    name = file_path.name
    return name in {".env.template", ".env.example"} or name.endswith((".env.template", ".env.example"))


def _is_env_file(file_path: Path) -> bool:
    """Return True for active .env / *.env / .env.* files (excluding templates)."""
    if _is_env_template(file_path):
        return False
    name = file_path.name
    return name == ".env" or name.endswith(".env") or name.startswith(".env.")


def _check_env_file(file_path: Path) -> tuple[bool, list[str]]:
    """Validate an active .env file, returning (handled, violations)."""
    if _is_git_tracked_or_staged(file_path):
        return True, [
            f"{file_path}: Tracked or staged .env files are strictly forbidden — "
            ".env files with credentials are strictly forbidden (context/rules/secrets.md §2)"
        ]
    if _is_gitignored(file_path):
        return True, []

    content = _read_text_safe(file_path)
    if content is None:
        return False, []

    has_secret = any(pat.search(content) for pat, _ in RESTRICTED_PATTERNS) or bool(
        re.search(r"(?:KEY|SECRET|PASSWORD|PASSWD|TOKEN)\s*=", content, re.IGNORECASE)
    )
    if has_secret:
        return True, [
            f"{file_path}: .env files with credentials are strictly forbidden "
            "outside gitignored local paths (context/rules/secrets.md §2)"
        ]
    return False, []


def _scan_lines_for_violations(file_path: Path, content: str) -> list[str]:
    """Scan file content for restricted secret patterns."""
    violations: list[str] = []
    sa_type_match = SERVICE_ACCOUNT_TYPE_PATTERN.search(content)
    if sa_type_match and SERVICE_ACCOUNT_KEY_ID_PATTERN.search(content):
        sa_line = content[: sa_type_match.start()].count("\n") + 1
        violations.append(
            f"{file_path}:{sa_line}: Potential exposed secret detected (GCP service-account JSON) — context/rules/secrets.md"
        )

    for line_no, line in enumerate(content.splitlines(), 1):
        line_lower = line.strip().lower()
        for pattern, desc in RESTRICTED_PATTERNS:
            if pattern.search(line):
                if pattern is POSTGRES_DSN_PATTERN and any(marker in line_lower for marker in EXEMPT_MARKERS):
                    continue
                violations.append(
                    f"{file_path}:{line_no}: Potential exposed secret detected ({desc}) — context/rules/secrets.md"
                )
                break
    return violations


def _scan_file_violations(file_path: Path) -> list[str]:
    """Scan a single file and return formatted violation descriptions."""
    if _is_env_file(file_path):
        handled, env_violations = _check_env_file(file_path)
        if handled:
            return env_violations

    if is_exempt_path(file_path):
        return []

    content = _read_text_safe(file_path)
    if content is None:
        return []

    return _scan_lines_for_violations(file_path, content)


def scan_file_for_secrets(file_path: Path) -> list[str]:
    """Scan a single file for exposed secrets."""
    return _scan_file_violations(file_path)


def _iter_scannable_files(root: Path) -> list[Path]:
    """Walk root directory, pruning exempt directories before descending."""
    matched: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in PRUNE_DIRS]
        base = Path(dirpath)
        for name in filenames:
            if any(fnmatch.fnmatch(name, ext) for ext in SCAN_EXTENSIONS):
                matched.append(base / name)
    return matched


def main() -> int:
    """CLI entry point for secrets invariant validation."""
    parser = argparse.ArgumentParser(description="Validate secrets invariants (context/rules/secrets.md)")
    parser.add_argument("files", nargs="*", help="Files to scan for secrets")
    args = parser.parse_args()

    if args.files:
        files = [Path(f) for f in args.files if Path(f).is_file()]
    else:
        files = _iter_scannable_files(REPO_ROOT)

    all_violations: list[str] = []
    for f in files:
        all_violations.extend(_scan_file_violations(f))

    if all_violations:
        print("❌ Secrets invariant violations detected (context/rules/secrets.md):", file=sys.stderr)
        for v in all_violations:
            print(f"  {v}", file=sys.stderr)
        return 1

    print("✅ Secrets invariants verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
