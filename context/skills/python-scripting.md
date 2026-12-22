---
name: python-scripting
description: Procedural guidance and craft for authoring, running, and testing Python scripts with uv, PEP 723 inline metadata, and the --with pattern.
globs: ["**/*.py", "**/pyproject.toml", "context/scripts/**/*", "scripts/**/*"]
---

# Python Scripting Skill

---

## Overview
Procedural guidance for authoring reliable standalone scripts and internal tools. All commands executed under this skill are subject to the invariants defined in `context/rules/python-environment.md`.

---

## 1. Standalone Utility Scripts (PEP 723)
For self-contained automation scripts that require external libraries without modifying project dependencies, declare inline metadata:

```python
# /// script
# dependencies = [
#     "pyyaml>=6.0",
#     "rich>=13.0.0",
# ]
# ///
#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

def main() -> int:
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Execute via:
```bash
uv run python script.py
```

---

## 2. The Ephemeral `--with` Pattern
Use `uv run --with <pkg>` for temporary or ad-hoc tasks where declaring inline metadata or updating `pyproject.toml` is unnecessary:

- Ad-hoc single test run: `uv run --with pytest pytest <path>`
- Ad-hoc script execution: `uv run --with pyyaml python script.py`
- Ad-hoc formatting: `uv run --with ruff ruff format script.py`

*Note*: Ephemeral `--with` checks the local cache first, but requires network access on initial run to resolve from PyPI.

---

## 3. Verification Workflow
Verify authored scripts before handoff:
1. Syntax check: `uv run python -m py_compile <file>`
2. Lint check: `uv run --with ruff ruff check --fix <file>`
3. Test execution: `uv run --with pytest pytest <path> -v`

---

## 4. Script Authoring Standards

### Structure and Signatures
1. **Future annotations**: Always put `from __future__ import annotations` as the first import.
2. **Type hints**: Add explicit type annotations on all function signatures.
3. **Self-documenting names**: Use descriptive variable and function names (`total_cost`, `generate_invoice`) rather than single-letter placeholders (`x`, `z`, `do`).
4. **CLI conventions**: Use `argparse` with standard operational flags (`--dry-run`, `--verbose`, `--quiet`).
5. **Deterministic exit**: Return exit code `0` on success and non-zero on failure.
6. **Execution boundaries**: Protect entry points with `if __name__ == "__main__": sys.exit(main())`.
7. **No multiline bash strings**: Write Python code to temporary files instead of passing complex scripts via `python -c "..."`.

### Idiomatic Python Patterns
8. **Comprehensions over accumulator loops**: Prefer list, dict, or set comprehensions (`[process(f) for f in files]`) instead of initialising an empty collection and calling `.append()` inside a `for` loop. Prefer comprehensions over `map(lambda ...)` for readability and static type inference.
9. **Idiomatic `pathlib` usage**: Resolve paths relative to `__file__` and use `Path` methods instead of `os` or `os.path`:
   - Directory creation: `output_dir.mkdir(parents=True, exist_ok=True)`
   - File discovery: `source_dir.glob("*.md")`
   - Extension swapping: `input_path.with_suffix(".pdf")`
10. **Safe subprocess wrapping**: When orchestrating CLI tools (such as `pandoc` or `ruff`), pass an explicit argument list to `subprocess.run(..., check=True, capture_output=True, text=True)` rather than `shell=True`.
11. **Concise, guarded HTTP calls**: Keep API calls direct without over-engineering wrapper classes, but always set an explicit `timeout`, call `response.raise_for_status()`, and read secrets from `os.environ` rather than hardcoding keys.

---

## 5. Validator Error Messages

Validator diagnostics must be actionable for the agent that has to fix a failure:
- State the violation concisely and cite the file/line.
- Name the rule or standard the failure violates (e.g. `doc-standards.md` §6.1).
- Where a doc or skill will help the agent fix it, point to it by path — for
  example, "See `context/skills/mermaid-authoring.md` for syntax and layout".

A bare "check failed" message forces the fixing agent to guess; naming the rule
and a fix reference makes the failure self-serve and the fix verifiable.

---

## 6. Procedural Execution Commands

### Setup and Environment
```bash
# Sync project dependencies from lockfile
uv sync

# Add project dependencies
uv add package-name
uv add --dev package-name
```

### Database Migrations (Alembic)
```bash
# Initialize alembic
alembic init alembic

# Generate and run migrations
alembic revision --autogenerate -m "description"
alembic upgrade head
alembic downgrade -1
```

### Testing and Coverage
```bash
# Run pytest (always use uv run)
uv run pytest

# Run with coverage
uv run pytest --cov
```

---

## 7. Rationale
- **Why Fail-Fast on `uv`:** When `uv` fails (due to missing virtualenvs, path mismatches, or sandbox permissions), the failure is an environment defect to diagnose or escalate rather than an invitation to bypass `uv`. Silent tool substitution (e.g. falling back to `pip`) masks defects, violates determinism, and produces untracked environment drift.
- **Why `--project`:** Without `--project` when running from the repo root, `uv` attempts to resolve `pyproject.toml` from the current working directory. If there is no `pyproject.toml`, it fails to resolve dependencies.
- **Why isolated dev dependencies:** Declaring `pytest`, plugins, and linters under `[dependency-groups] dev` guarantees that `uv sync` populates the local `.venv/` and `uv run pytest` runs deterministically and fully offline without sandbox/network friction.
