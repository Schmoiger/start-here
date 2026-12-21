#!/usr/bin/env python3
"""Validate database boundary invariants (context/skills/supabase-operations.md §1).

Platform-aware via `.agent-targets` (`db-platform=postgres|supabase|none`, default `postgres`):
1. In `supabase` mode:
   - Restricts `supabase` / `@supabase/supabase-js` imports to allowed persistence dirs.
   - Requires `INSERT INTO schema_migrations (migration_file, applied_at)` in `migrations/*.sql`.
2. In `postgres` mode:
   - Restricts `psycopg`, `psycopg2`, `asyncpg`, `sqlalchemy`, and `supabase` /
     `@supabase/supabase-js` imports to allowed persistence/migration dirs.
   - Skips the Supabase-only `schema_migrations` SQL audit check.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[3]

# Prohibited outside database-service or designated stores
PYTHON_IMPORT_PATTERN: re.Pattern[str] = re.compile(r"^\s*(import supabase\b|from supabase\b)", re.MULTILINE)
POSTGRES_PYTHON_IMPORT_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*(?:import|from)\s+(psycopg2?|asyncpg|sqlalchemy|supabase)\b",
    re.MULTILINE,
)
TS_IMPORT_PATTERN: re.Pattern[str] = re.compile(r"['\"]@supabase/supabase-js['\"]")

# Allowed directories for database client imports
ALLOWED_IMPORT_DIRS: set[str] = {
    "database-service",
    "database_service",
    "mq-service",
    "mq_service",
    "database",
    "stores",
    "migrations",
    "alembic",
}

# Migration audit insertion pattern
MIGRATION_AUDIT_PATTERN: re.Pattern[str] = re.compile(
    r"INSERT\s+INTO\s+schema_migrations\s*\(migration_file,\s*applied_at\)",
    re.IGNORECASE,
)

VALID_DB_PLATFORMS: set[str] = {"postgres", "supabase", "none"}
PYTHON_SUFFIXES: set[str] = {".py", ""}
JS_TS_SUFFIXES: set[str] = {".ts", ".tsx", ".js", ".jsx"}
IGNORED_SCAN_DIRS: set[str] = {".git", ".venv", "venv", "node_modules"}


def _read_text_safe(path: Path) -> str | None:
    """Read file text, returning None if unreadable or non-UTF-8."""
    try:
        return path.read_text()
    except (OSError, UnicodeDecodeError):
        return None


def get_db_platform(repo_root: Path | None = None) -> str:
    """Read `db-platform` from `.agent-targets` (defaults to `postgres`)."""
    targets_file = (repo_root or REPO_ROOT) / ".agent-targets"
    if not targets_file.is_file():
        return "postgres"
    try:
        lines = targets_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return "postgres"

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or not line.startswith("db-platform="):
            continue
        value = line.split("=", 1)[1].strip().lower()
        if value in VALID_DB_PLATFORMS:
            return value
        raise ValueError(
            f"Invalid db-platform '{value}' in {targets_file}; expected one of: {', '.join(sorted(VALID_DB_PLATFORMS))}"
        )
    return "postgres"


def is_allowed_supabase_location(path: Path) -> bool:
    """Check if file is in an allowed database or store directory."""
    return bool(set(path.parts) & ALLOWED_IMPORT_DIRS)


def check_supabase_imports(files: list[Path], db_platform: str = "supabase") -> list[str]:
    """Flag database client imports in unauthorised application code."""
    violations: list[str] = []
    python_pattern = POSTGRES_PYTHON_IMPORT_PATTERN if db_platform == "postgres" else PYTHON_IMPORT_PATTERN

    for path in files:
        if is_allowed_supabase_location(path):
            continue
        text = _read_text_safe(path)
        if text is None:
            continue

        if path.suffix in PYTHON_SUFFIXES:
            match = python_pattern.search(text)
            if match:
                pkg = match.group(1) if db_platform == "postgres" else "supabase"
                violations.append(f"{path}: '{pkg}' imported outside database service/stores")
        elif path.suffix in JS_TS_SUFFIXES and TS_IMPORT_PATTERN.search(text):
            violations.append(f"{path}: '@supabase/supabase-js' imported outside database service/stores")

    return violations


def check_migration_audit(files: list[Path]) -> list[str]:
    """Flag SQL migration files missing the schema_migrations audit insert."""
    violations: list[str] = []
    for path in files:
        if path.suffix != ".sql" or "migrations" not in path.parts:
            continue
        text = _read_text_safe(path)
        if text is not None and not MIGRATION_AUDIT_PATTERN.search(text):
            violations.append(
                f"{path}: missing required 'INSERT INTO schema_migrations (migration_file, applied_at)...' audit insert"
            )
    return violations


def main() -> int:
    """CLI entry point for database boundary validation."""
    parser = argparse.ArgumentParser(
        description="Validate database boundary invariants (context/skills/supabase-operations.md §1)"
    )
    parser.add_argument("files", nargs="*", help="Files to inspect")
    args = parser.parse_args()

    try:
        db_platform = get_db_platform()
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1
    if db_platform == "none":
        print("✅ Database boundary check skipped (db-platform=none)")
        return 0

    if args.files:
        files = [Path(f) for f in args.files if Path(f).is_file()]
        if not files:
            print("✅ Database invariants verified (no files to check)")
            return 0
    else:
        files = [
            p
            for ext in ("*.py", "*.ts", "*.tsx", "*.sql")
            for p in REPO_ROOT.rglob(ext)
            if not (set(p.parts) & IGNORED_SCAN_DIRS)
        ]

    import_violations = check_supabase_imports(files, db_platform=db_platform)
    migration_violations = check_migration_audit(files) if db_platform == "supabase" else []
    all_violations = import_violations + migration_violations

    if all_violations:
        print(
            "❌ Database invariant violations (context/skills/supabase-operations.md §1):",
            file=sys.stderr,
        )
        for v in all_violations:
            print(f"  {v}", file=sys.stderr)
        return 1

    print("✅ Database invariants verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
