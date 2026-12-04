# Context Scripts Inventory

Operational scripts, validators, generators, System-One (`Sys1`) decision gates, git hooks, and tests under `context/scripts/`.

---

## Root Scripts

| Script | Purpose |
| :--- | :--- |
| `prepare-commit-msg.py` / `.sh` | Git `prepare-commit-msg` hook — extracts incremental session token usage across Antigravity, Claude Code, Cline, Copilot, and Codex, plus `Sys1` `decision-log.jsonl` rollups (`decisions=`), and injects `tool=`, `model=`, `tokens=`, `decisions=`, and `Co-Authored-By:` trailers. |
| `pr_metrics.py` | Aggregates committed `Agent-Session:` trailers plus uncommitted / PR-creation runtime token and `Sys1` decision deltas to populate or update `### Models & Tokens` in a PR description (`gh pr edit`). |
| `archive_build_artefacts.sh` | Pre-PR helper — moves `HANDOFF.md`, `tasks-{branch-slug}.md`, and `*-review.md` into `artefacts/build/archive/`, emitting `[WARN]` and exiting `0` if expected artefacts are missing. |
| `cleanup_tmp.sh` | Post-PR helper — deletes branch-scoped ephemeral scratch files under `.tmp/{branch}/` after `gh pr create` succeeds. |
| `pre-commit-config-template.yaml` | Reference `.pre-commit-config.yaml` template for host repositories adopting `context/` via `git-subrepo`. |

---

## Subfolders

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
| `decide.py` | `Sys1` CLI (`evaluate`, `preflight`, `status`). |
| `mode.py` | 4-level `decision-mode` precedence resolver (`CLI/env` → branch `tasks`/`HANDOFF` → `.agent-targets` → `off`). |
| `config.py` / `env_loader.py` | `context/models.yaml` `tiers.decision` LUT loader, `.env` loader, and secret redaction. |
| `rubric_loader.py` / `telemetry.py` | Rubric schema validation and append-only `artefacts/build/metrics/decision-log.jsonl` writer. |
| `providers/` | Provider adapters: `base.py`, `openrouter.py`, `typesafe.py`, `local.py`, `noop.py`. |
| `gates/` | 7 co-located 1:1 gate modules + `*-rubric.yaml` pairs: `prune`, `fitness`, `triage`, `review_gate`, `derive_drift`, `compliance`, and `safety` (including deterministic `Sys0` `--no-verify` / `git commit -n` blocking). |

---

### `hooks/`

| Script | Purpose |
| :--- | :--- |
| `pre-commit` | Git `pre-commit` hook running `verify_typst_formatting.py --staged`. |
| `commit-msg` | Git `commit-msg` hook running `workspace_conventions.py commit-msg`. |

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
| `install_system_deps.py` | Probes and installs external binaries declared under `[tool.agent-harness.system-dependencies]` in `pyproject.toml` (e.g. `ctags`, `ast-grep`). |

---

### `tests/`

Unit and integration test suite for validators, generators, decision gates, `pr_metrics.py`, `spec_indexer.py`, and runtime telemetry. See [tests/README.md](tests/README.md) for test conventions.
