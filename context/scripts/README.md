# Context Scripts Inventory

Operational scripts, validators, generators, System-One (`Sys1`) decision gates, git hooks, and tests under `context/scripts/`.

---

## Subfolders

### `git/`

Git commit trailer extractors, PR metrics, and branch hygiene helpers.

| Script | Purpose |
| :--- | :--- |
| `prepare-commit-msg.py` / `.sh` | Git `prepare-commit-msg` hook — extracts incremental session token usage across Antigravity, Claude Code, Cline, Copilot, and Codex, plus `Sys1` `decision-log.jsonl` rollups (`decisions=`), and injects `tool=`, `model=`, `tokens=`, `decisions=`, and `Co-Authored-By:` trailers. |
| `pr_metrics.py` | Aggregates committed `Agent-Session:` trailers plus uncommitted / PR-creation runtime token and `Sys1` decision deltas to populate or update `### Models & Tokens` and `### Agents & Tokens`, and surfaces `## Test Results` (with `stderr` warnings for untested changed targets) in a PR description (`gh pr edit`). |
| `ship.py` | Pure `Sys0` + `Sys1` decision commit/PR runner (zero prose generation) — checks `file_scope.py`, `safety`, `compliance`, and `protected-paths`, then runs commit/push/PR creation and `pr_metrics.py` + `cleanup_tmp.sh`. |
| `archive_build_artefacts.sh` | Pre-PR helper — moves `HANDOFF.md`, `tasks-{branch-slug}.md`, `*-review.md`, and `subtask-plan.yaml` into `artefacts/build/archive/`, emitting `[WARN]` and exiting `0` if expected artefacts are missing. |
| `cleanup_tmp.sh` | Post-PR helper — deletes branch-scoped ephemeral scratch files under `.tmp/{branch}/` after `gh pr create` succeeds. |

---

### `validators/`

Deterministic `Sys0` pre-commit and CI validators. See [validators/README.md](validators/README.md) for usage and CLI flags.

- **Rule validators**: `workspace_conventions.py`, `tech_writing.py`, `ui_dev.py`, `supabase.py`, `testing.py`, `typescript_environment.py`, `ui_testing.py`, `secrets.py`.
- **Integrity & governance utilities**: `agent_definitions.py`, `adapter_drift.py`, `verify_typst_formatting.py`, `framework_docs_staleness.py`, `subrepo_freshness.py`, `file_scope.py`, `escape_hatch_audit.py`.

---

### `generators/`

Runtime adapter compiler projecting canonical `context/` into native runtime files (`AGENTS.md`, `CLAUDE.md`, `CLINE.md`, `GEMINI.md`, `.agents/skills/`, `.claude/`, `.clinerules/`, `.cline/skills/`, `.github/`, `.openai/`).

| Path | Purpose |
| :--- | :--- |
| `generate_adapters.py` | Unified CLI entry point (`-a`, `-d`, `-t <target>`) with smart change detection and `.gitignore` management. |
| `adapters/core/` | Canonical loader (`loader.py`), dataclasses (`models.py`), and `AGENTS.md` compiler (`agents_md.py`). |
| `adapters/{claude,cline,gemini,github,openai}/` | Per-runtime projection generators (including `alwaysApply: true` rule projection across all five runtimes). |

---

### `decisions/`

System-One (`Sys1`) calibrated decision engine, mode resolver, providers, telemetry writer, and 1:1 co-located gate/rubric pairs.

| Path | Purpose |
| :--- | :--- |
| `decide.py` | `Sys1` CLI (`evaluate`, `preflight`, `status`, `finalize`). |
| `run_hook_gates.py` | Push-based staged/PR hook runner (`safety`, `compliance`, and `test-intent` for test diffs) with deterministic `Sys0` path filtering and graceful `advisory-warn` fallback in headless CI without `agy`. |
| `run_checked.py` | Test/command wrapper that trims noisy failing output and invokes `triage` to break retry loops on repeated identical failures (`same_root_failure: true`). |
| `mode.py` | 4-level `decision-mode` precedence resolver (`CLI/env` → branch `tasks`/`HANDOFF` → `.agent-targets` → `off`), supporting `<runtime>[:<model>]` syntax. |
| `config.py` / `env_loader.py` | `context/models.yaml` `tiers.decision` LUT loader, `.env` loader, and secret redaction (including `GEMINI_API_KEY` via `providers.agy.api-key-env`). |
| `rubric_loader.py` / `telemetry.py` | Rubric schema validation and append-only `artefacts/build/metrics/decision-log.jsonl` writer. |
| `providers/` | Provider adapters: `base.py`, `openrouter.py` (native Decisions API `POST /api/alpha/decisions` for `jev`/`gemini` with explicit `endpoint-changed` error surfacing; explicit `openrouter:haiku` only for chat completions), `agy.py` (`agy --print`, `delegate-runtime`, or non-blocking headless CI skip), `typesafe.py`, `local.py`, `noop.py`. |
| `gates/` | 11 co-located 1:1 gate modules + `*-rubric.yaml` pairs: `prune`, `fitness`, `triage`, `review_gate`, `derive_drift`, `compliance`, `safety` (including deterministic `Sys0` `--no-verify` / `git commit -n` blocking), `intent_check`, `test_intent`, `route_tier`, and `surface_classify`. |

---

### `hooks/`

| Script | Purpose |
| :--- | :--- |
| `pre-commit` | Git `pre-commit` hook running `verify_typst_formatting.py --staged`. |
| `commit-msg` | Git `commit-msg` hook running `workspace_conventions.py commit-msg`. |
| `pre-commit-config-template.yaml` | Reference `.pre-commit-config.yaml` template for host repositories adopting `context/` via `git-subrepo`. |

---

### `code-specs/`

| Script | Purpose |
| :--- | :--- |
| `spec_indexer.py` | Repo indexer and citation verifier for `derive-spec` (`scan`, `verify`, `meta.history` git-history evidence, config extraction). |
| `ts_extract.mjs` | Node/TypeScript AST extractor invoked by `spec_indexer.py` and `secrets.py` support tooling. |

---

### `setup/`

| Script | Purpose |
| :--- | :--- |
| `init_repo.py` | Pure-Python repository initialiser, subrepo synchroniser, and refresh utility invoked by the 20-line root `init.sh` bootstrap shim (`exec uv run python context/scripts/setup/init_repo.py "$@"`). |
| `install_system_deps.py` | Probes and installs external binaries declared under `[tool.agent-harness.system-dependencies]` in `pyproject.toml` (e.g. `ctags`, `ast-grep`). |

**`init_repo.py` CLI and behaviour:**

- **Hierarchical flags**: `-p`/`--project` (`name|n <name>`, `desc|d <desc>`), `-d`/`--decision` (`engine|e <openrouter[:jev|gemini|haiku]|agy[:gemini]|typesafe|local|off>`, `mode|m <system-one|off>`), `-s`/`--subrepo` (`<name>`, `prune|p <name>`, `down|d [name]`, `up|u [name]`), `-r`/`--runtime` (`all` or comma-separated `gemini,claude,cline,github,openai`), `-u`/`--git-remote <url>`, `-y`/`--yolo` (defaults: subrepos `context,typst`; runtimes `cline,gemini`), `-n`/`--dry-run` (prints planned actions and runs read-only checks without mutating disk), and `-h`/`--help`.
- **Derived API pre-flight**: Discovers required credentials from `context/models.yaml`, selected runtimes, `.env.template`, and `context/mcp/mcp.json` (if present). When `system-one` is active, runs `decide.py preflight` and surfaces rich status metadata (such as OpenRouter remaining balance) or verbatim errors as warnings without mutating `.agent-targets`.
- **Subrepo sync & operational guards**: `-s d`/`-s u` require a clean working tree (`git status --porcelain`), pulling downstream + regenerating adapters (`-s d`) or verifying adapter drift + `context/scripts/tests` before pushing upstream (`-s u`). Interactive runs in an existing repo (`.agent-targets` / `.gitrepo`) prompt for refresh, push, or reconfigure. Fresh-init `artefacts/` skeleton reset is guarded against running on existing repo refreshes, and `install_system_deps.py` plus `.git/hooks/{pre-commit,prepare-commit-msg,commit-msg}` are verified.

---

### `tests/`

Unit and integration test suite for validators, generators, decision gates, `pr_metrics.py`, `spec_indexer.py`, and runtime telemetry. See [tests/README.md](tests/README.md) for test conventions.
