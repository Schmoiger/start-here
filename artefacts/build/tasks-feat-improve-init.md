# Tasks: Thin `init.sh` Shim & Pure-Python `init_repo.py` (`feat/improve-init`)

**Branch**: `feat/improve-init`
**Workflow**: `build`
**Decision-Mode**: `off`
**Status**: Planning

---

## Project Context

- `artefacts/build/tasks-feat-improve-init.md` — Task breakdown and acceptance criteria for this branch
- `artefacts/build/todo-harness.md` — Harness backlog tracking the `init.sh` refactor
- `init.sh` — Existing 859-line Bash + inline-Python repository initialiser (to be replaced by a ~20-line shim)
- `context/scripts/setup/init_repo.py` — New canonical pure-Python initialiser distributed via `git-subrepo`
- `context/scripts/tests/test_init_preflight.py` — Existing 9 integration tests exercising `./init.sh` end-to-end
- `context/scripts/tests/test_init_repo.py` — New unit test suite for `init_repo.py`

---

## Decisions

| D | Decision | Rationale |
| :--- | :--- | :--- |
| D1 | Root `init.sh` is a ~20-line dumb shim that checks `uv` / `context/` and runs `exec uv run python context/scripts/setup/init_repo.py "$@"` | Eliminates Bash argument parsing and inline Python-in-Bash; child repos inherit all future init improvements via `git subrepo pull context` without copying `init.sh`. |
| D2 | Clean break to hierarchical CLI switches (`--project name/desc` / `-p n/d`, `--decision engine/mode` / `-d e/m`, `--subrepo [prune\|down\|up] [name]` / `-s [p\|d\|u] [name]`, plus `-r/--runtime`, `-u/--git-remote`, `-y/--yolo`, `-n/--dry-run`, `-h/--help`) | Drops legacy flat flags (`--project-name`, `--project-desc`, `--decision-engine`, `--decision-mode`, `--typst`, `--no-typst`, `--yes`, `--offline-ok`) cleanly; `--yolo`/`-y` defaults to subrepos `context,typst` and runtimes `cline,gemini`. `test_init_preflight.py` is updated in `INIT-004` to use the new CLI. |
| D3 | `Decision-Mode: off` on `feat/improve-init` | All quality gates and reviews completed via `Sys0` validators and `Sys2` specialist review. |
| D4 | Derived API pre-flight with rich status & non-mutating error surfacing | Derive required APIs/credentials dynamically from `context/models.yaml`, selected runtimes, `.env.template`, and `context/mcp/mcp.json` (if present) rather than hard-wiring only the decision engine. Surface verbatim API errors as warnings without silently overwriting `.agent-targets` (making `--offline-ok` superfluous), and display rich status metadata when returned (e.g. OpenRouter `limit_remaining` / `usage` / `limit` balance in `openrouter.py`). |
| D5 | Subsume `git subrepo` sync (`-s d` / `-s u`) and interactive existing-repo mode | `--subrepo down [name]` / `-s d [name]` pulls configured subrepos downstream (`git subrepo pull`) and regenerates adapter projections; `--subrepo up [name]` / `-s u [name]` runs drift/test verification and pushes upstream (`git subrepo push`). Running `./init.sh` interactively in an existing repo (detected via `.agent-targets` / `.gitrepo`) prompts the user to choose: refresh downstream, push upstream, or reconfigure settings. |
| D6 | Operational safety & bootstrap completeness | Add `-n`/`--dry-run` (prints inventory of planned actions/paths and runs `generate_adapters.py --dry-run` + read-only API pre-flight without touching disk); guard `artefacts/` skeleton reset so it only runs on fresh template repos (never on existing repo refreshes); require a clean working tree (`git status --porcelain`) before `-s d`/`-s u`; invoke `install_system_deps.py` and verify `.git/hooks/{pre-commit,prepare-commit-msg,commit-msg}` are installed and executable. |

---

## Task Index

| ID | Priority | Status | Blocked By | Task |
| :--- | :--- | :--- | :--- | :--- |
| INIT-001 | critical | completed | - | TDD RED: Author unit tests in `context/scripts/tests/test_init_repo.py` covering CLI parsing, config resolution, `.agent-targets`, `Sys1` pre-flight, subrepo sync, pruning, hooks, and metadata updates |
| INIT-002 | critical | completed | INIT-001 | Implement `context/scripts/setup/init_repo.py` migrating all 7 steps from `init.sh` to typed, modular Python |
| INIT-003 | high | completed | INIT-002 | Replace root `init.sh` with the ~20-line thin bootstrap shim delegating `"$@"` to `context/scripts/setup/init_repo.py` |
| INIT-004 | high | completed | INIT-003 | Verify end-to-end parity (`test_init_repo.py`, `test_init_preflight.py`, `ruff`, full `context/scripts/tests/` suite) |
| INIT-005 | medium | in_progress | INIT-004 | Update `context/scripts/README.md`, `context/README.md`, `context/docs/agentic-framework-reference.md`, and mark task complete in `artefacts/build/todo-harness.md` |

---

## Task

INIT-001: TDD RED — Author unit tests for `context/scripts/setup/init_repo.py`

### Workflow

`build` (`tdd-red`)

### File Scope

- `context/scripts/tests/test_init_repo.py`

### Acceptance Criteria

- Tests follow `test_<subject>_should_<behaviour>_when_<condition>` naming and Given-When-Then structure (`testing-standards.md`).
- Covers hierarchical CLI argument parsing:
  - `--project name <name>` / `-p n <name>` and `--project desc <desc>` / `-p d <desc>` (repeatable)
  - `--decision engine <engine>` / `-d e <engine>` and `--decision mode <mode>` / `-d m <mode>` (repeatable)
  - `--subrepo <name>` / `-s <name>`, `--subrepo prune <name>` / `-s p <name>`, `--subrepo down [name]` / `-s d [name]`, and `--subrepo up [name]` / `-s u [name]` (repeatable)
  - `-r/--runtime`, `-u/--git-remote`, `-y/--yolo` (non-interactive defaults: subrepos `context,typst`; runtimes `cline,gemini`), `-n/--dry-run`, `-h/--help`
  - Rejects invalid sub-keys (e.g. `-p foo bar`, `-s a b c`) with a clear usage error (exit 2).
- Covers `.agent-targets` persistence (kebab-case `decision-mode=` / `decision-engine=` + selected runtimes), unselected runtime pruning, metadata updates (`pyproject.toml`, `README.md`), existing-repo interactive guidance (pull downstream / push upstream / reconfigure), `-s d` downstream pull + adapter regeneration, `-s u` upstream push gated on drift/test checks, `-n`/`--dry-run` non-mutating inventory, fresh-init vs. refresh `artefacts/` reset guard, dirty working-tree rejection before `-s d`/`-s u`, `install_system_deps.py` + hook verification, and derived API pre-flight (verifying dynamically derived credentials/endpoints from `models.yaml` / `.env.template` / `mcp.json`, surfacing verbatim API errors without mutating `.agent-targets`, and displaying rich status metadata such as OpenRouter remaining credit balance).
- All tests fail initially (RED observed) because `init_repo.py` does not exist yet.

### Primary Output Path

`context/scripts/tests/test_init_repo.py`

---

## Task

INIT-002: Implement `context/scripts/setup/init_repo.py`

### Workflow

`build` (`tdd-green`)

### File Scope

- `context/scripts/setup/init_repo.py`
- `context/scripts/decisions/providers/openrouter.py`

### Acceptance Criteria

- Migrates all 7 steps of `init.sh` (Pre-flight verification, Configuration & option selection, Subrepo synchronisation, Runtime projections & Option C pruning, Lockfiles & dependencies, Workflows/pre-commit hooks & artefacts reset, Project metadata & git remote) into clean, typed Python (`from __future__ import annotations`, PEP 723 metadata, `argparse`).
- Supports `--subrepo down [name]` / `-s d [name]` (pull configured subrepos downstream + regenerate adapter projections), `--subrepo up [name]` / `-s u [name]` (verify adapter drift & `context/scripts/tests` before `git subrepo push`), clean working-tree pre-check before `-s d`/`-s u`, interactive existing-repo guidance when `.agent-targets` / `*/.gitrepo` already exist, `-n`/`--dry-run` action inventory, fresh-init-only `artefacts/` skeleton reset guard, and `install_system_deps.py` + git hook verification.
- Derives required API/credential pre-flight checks dynamically from `context/models.yaml`, selected runtimes, `.env.template`, and `context/mcp/mcp.json` (if present); surfaces verbatim API errors cleanly without mutating `.agent-targets`; updates `openrouter.py` (`_evaluate_openrouter_auth_body`) to include remaining balance / usage / limit details in `PreflightResult.message`.
- Contains zero embedded bash-heredoc Python hacks; uses `subprocess.run` cleanly for `git`, `git-subrepo`, `uv`, and `yarn`.
- All unit tests in `context/scripts/tests/test_init_repo.py` pass (`uv run pytest context/scripts/tests/test_init_repo.py`) and `uv run ruff check context/scripts/setup/init_repo.py context/scripts/decisions/providers/openrouter.py` passes with zero warnings.

### Primary Output Path

`context/scripts/setup/init_repo.py`

---

## Task

INIT-003: Replace root `init.sh` with thin bootstrap shim

### Workflow

`build` (`tdd-green`)

### File Scope

- `init.sh`

### Acceptance Criteria

- Root `init.sh` is ≤30 lines, executable (`chmod +x`), passes `bash -n init.sh`, prepends Homebrew PATH on macOS, verifies `uv` is available, clones `context/` via `git-subrepo` only if missing, and delegates verbatim via `exec uv run python context/scripts/setup/init_repo.py "$@"`.
- Performs zero flag parsing or inline Python execution in Bash.

### Primary Output Path

`init.sh`

---

## Task

INIT-004: End-to-end verification and regression sweep

### Workflow

`build` (`coverage-gate` / `sprint-review`)

### File Scope

- `init.sh`
- `context/scripts/setup/init_repo.py`
- `context/scripts/tests/test_init_repo.py`
- `context/scripts/tests/test_init_preflight.py`

### Acceptance Criteria

- `context/scripts/tests/test_init_preflight.py` is updated to the new hierarchical CLI (`--decision mode ...`, `--decision engine ...`, `--subrepo prune typst`, `-y`/`--yolo`, without `--offline-ok`) and asserts derived API pre-flight error surfacing and rich status info (e.g. OpenRouter balance); all tests pass against the new `./init.sh` shim.
- `uv run pytest context/scripts/tests/test_init_repo.py --cov=context/scripts/setup/init_repo` meets ≥95% changed-file coverage.
- Full `uv run pytest context/scripts/tests/` suite, `ruff check`, `adapter_drift.py`, and `agent_definitions.py` are green.

### Primary Output Path

`artefacts/test-results/DASHBOARD.md`

---

## Task

INIT-005: Documentation alignment and backlog closure

### Workflow

`build` (`documentation`)

### File Scope

- `context/scripts/README.md`
- `context/README.md`
- `context/docs/agentic-framework-reference.md`
- `artefacts/build/todo-harness.md`

### Acceptance Criteria

- `context/scripts/README.md` (`setup/` section) documents `init_repo.py` and its hierarchical CLI (`-p`, `-d`, `-s [p|d|u]`, `-y/--yolo`), derived API pre-flight, and thin `init.sh` shim.
- `context/docs/agentic-framework-reference.md` and `context/README.md` are updated to reflect the thin `init.sh` shim → `context/scripts/setup/init_repo.py` architecture, `-s d`/`-s u` subrepo sync workflows, and derived API pre-flight with rich status output.
- `artefacts/build/todo-harness.md` moves the `init.sh` refactor task to `## Done`.
- `verify_typst_formatting.py`, `tech_writing.py spelling`, and `framework_docs_staleness.py` pass.

### Primary Output Path

`context/scripts/README.md`
