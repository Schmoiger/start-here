# Rule Validators

Automated validators mapping to canonical rules in `context/rules/*.md`.

---

## Overview

Validators in this directory enforce invariants defined in `context/rules/` wherever there is concrete, verifiable file output to test (e.g. committed files, schemas, dependencies, format syntax). Rules governing runtime tool usage (e.g. executing with `uv` instead of `pip`) are enforced via prompt instructions and agent sandboxes rather than static output validators.

Additionally, this directory hosts standalone utility validators for repository integrity, formatting, and projection synchronisation.

### Rule-Mapped Validators

| Rule File | Validator Script | Enforced Invariants |
|---|---|---|
| [`workspace-conventions.md`](../../rules/workspace-conventions.md) | `workspace_conventions.py` | Conventional commit message format (`{type}({scope}): {desc}`), `Agent-Session` trailer (including `decisions=`), metrics JSONL schemas (`session-log.jsonl`, `decision-log.jsonl`), interruption log schema and one-log-per-task naming, output directory structure and file naming |
| [`tech-writing.md`](../../rules/tech-writing.md) | `tech_writing.py` | British English spelling (`-ise`, `-our`, `-re`, `licence`, `artefact`), date format DD/MM/YYYY, EARS requirement syntax (`requirements.md`, `user-stories.md`) |
| [`ui-dev.md`](../../rules/ui-dev.md) | `ui_dev.py` | Prohibit `!important`, prohibit raw hex colour codes, single `index.css`, DaisyUI semantic tokens, Heroicons barrel, spacing scale |
| [`supabase-operations.md`](../../skills/supabase-operations.md) §1 (skill) | `supabase.py` | Prohibit Supabase client imports outside database service / stores, require `schema_migrations` audit insert in SQL migrations |
| [`testing.md`](../../rules/testing.md) | `testing.py` | Assert on outcomes, not interactions; prohibit interaction-based assertions (`mock.assert_called_once_with`) on internal collaborators |
| [`typescript-environment.md`](../../rules/typescript-environment.md) | `typescript_environment.py` | Prohibit `package-lock.json` (enforce `yarn.lock`), require strict compiler options in `tsconfig.json`, check root `package.json` workspaces |
| [`ui-testing.md`](../../rules/ui-testing.md) | `ui_testing.py` | Prohibit full `puppeteer` (require `puppeteer-core`), prohibit `playwright` and `cypress` in `package.json` dependencies |
| [`secrets.md`](../../rules/secrets.md) | `secrets.py` | Scan for hardcoded credentials, API keys, private key blocks, git-tracked or staged `.env` files (gitignored local `.env` and `.env.template` permitted), secrets outside `/secrets/` |

### Excluded Rules (Tool Execution & Runtime Behaviour)

The following rules govern real-time agent execution choices or runtime protocols and do not have static output validators:
- `bash-environment.md`: Tool substitutions, sandbox flags, bash pipe syntax, safe command invocation.
- `python-environment.md`: Runtime command invocations (`uv run` vs `pip`, `--project`).
- `multi-agent-collaboration.md`: Runtime handoff protocols and escalation triage matrices.

### Additional Purpose Validators (Non-Rule Utilities)

- **`agent_definitions.py`**: Validates agent definition frontmatter, references to rules/standards/skills, and structural integrity in `context/agents/*.md` — including the canonical `Context Acquisition` body section, the one-log-per-task interruption log path (`artefacts/build/interruptions/{task-id}.jsonl`), and body attributions: every `Source` cell in a body rule table and every inline `file.md §section` citation must resolve to a file (and, when named, a heading) that exists.
- **`adapter_drift.py`**: Validates synchronisation between canonical `context/` definitions and on-disk runtime adapter projections (`AGENTS.md`, `GEMINI.md`, `CLAUDE.md`, `CLINE.md`, `.claude/`, `.clinerules/`, `.cline/skills/`, `.github/`, `.openai/`, `.agents/skills/`).
- **`verify_typst_formatting.py`**: Enforces Typst-friendly Markdown formatting (at least 2 blank lines after mermaid code fences, horizontal rule `---` before `##` section headings) and process-model hygiene — a non-table prose line inside a Process/Flow/Workflow/Sequence section carrying three or more inline numbered steps (e.g. the B-009 architecture Process Model) must be rendered as a Mermaid diagram (`doc-standards.md` §6.1); the violation message points the fixing agent at the `mermaid-authoring` skill (`context/skills/mermaid-authoring.md`).
- **`framework_docs_staleness.py`**: Ensures architectural documentation (`agentic-framework-reference.md`, `agentic-framework.md`) is updated alongside changes to `context/`.
- **`file_scope.py`**: Enforces subagent and workflow phase `file_scope` deterministically (`Sys0`) by diffing modified, staged, or explicit paths against declared globs, workflow phases, or `subtask-plan.yaml` entries before committing.
- **`escape_hatch_audit.py`**: Audits `Sys0` validator escape hatches (`[docs-ok]` in git history and `# io-boundary` / `mock-allowed` / `boundary-mock` in test files) so they are surfaced in `HANDOFF.md` and review gates.

---

## Installation

Install pre-commit hooks:

```bash
uv add --dev pre-commit
uv run pre-commit install
uv run pre-commit install --hook-type commit-msg
```

---

## Usage

### Manual Validation

Run individual rule validators:

```bash
# Validate commit message
uv run python context/scripts/validators/workspace_conventions.py commit-msg .git/COMMIT_EDITMSG

# Validate session metrics log
uv run python context/scripts/validators/workspace_conventions.py metrics artefacts/build/metrics/session-log.jsonl

# Validate System-One decision metrics log
uv run python context/scripts/validators/workspace_conventions.py metrics artefacts/build/metrics/decision-log.jsonl

# Validate interruption log (schema: context/templates/logging-template.md § Interruption Log)
uv run python context/scripts/validators/workspace_conventions.py interruptions artefacts/build/interruptions/TASK-004.jsonl

# Validate output paths
uv run python context/scripts/validators/workspace_conventions.py paths artefacts/build/tasks.md

# Validate requirements file (EARS notation + British English)
uv run python context/scripts/validators/tech_writing.py ears artefacts/product/requirements.md

# Validate British English spelling
uv run python context/scripts/validators/tech_writing.py spelling README.md

# Validate UI styling invariants
uv run python context/scripts/validators/ui_dev.py

# Validate Supabase import boundaries and migrations
uv run python context/scripts/validators/supabase.py

# Validate testing mock constraints
uv run python context/scripts/validators/testing.py

# Validate TypeScript environment & tsconfig strictness
uv run python context/scripts/validators/typescript_environment.py

# Validate UI testing dependencies in package.json
uv run python context/scripts/validators/ui_testing.py

# Scan for committed secrets
uv run python context/scripts/validators/secrets.py

# Check runtime adapter projections for drift
uv run python context/scripts/validators/adapter_drift.py

# Validate agent definition schemas
uv run python context/scripts/validators/agent_definitions.py

# Verify and fix Typst markdown formatting
uv run python context/scripts/validators/verify_typst_formatting.py --staged
```

### Pre-Commit Hooks

Hooks run automatically on commit:

```bash
git commit -m "feat(validation): refactor rule validators"
```

Run manually across all files:

```bash
uv run pre-commit run --all-files
```

---

## Validator Details

### 1. Workspace Conventions (`workspace_conventions.py`)

Validates invariants from `context/rules/workspace-conventions.md`.

- **Commit Messages**: `{type}({scope}): {description}` subject, max 72 chars, imperative mood, lowercase alphanumeric scope; explanatory body required (trailers only are rejected).
- **Agent Trailers**: Validates `Agent-Session: tool=... model=... agents=...` (plus optional hook-owned `tokens=...` and `decisions=<calls>/<in>/<out>/$<usd>[/degraded]`) and ensures `Co-Authored-By:` is present. `decisions=` is injected by `prepare-commit-msg.py` from `artefacts/build/metrics/decision-log.jsonl` via `.git/.decisions-watermark.json` when `calls > 0` (omitted when 0 calls occurred); remove any hand-typed `decisions=` token if `commit-msg` rejects it.
- **Metrics Logging**: Dispatches by filename in `artefacts/build/metrics/`:
  - `session-log.jsonl`: validates `ts`, `task`, `agent`, `event` (`start`, `handoff`, `escalate`, `complete`, `blocked`), `tokens`, and `to` for handoffs.
  - `decision-log.jsonl`: validates the 14-field `kebab-case` schema (`ts` ISO 8601 UTC, `branch`, `task-id`, `workflow`, `gate`, `provider`, `model`, `tokens-in`, `tokens-out`, `spend-usd`, `latency-ms`, `confidence` in `[0.0, 1.0]` or `null` when `outcome == "degraded"`, `http-status` int or `null`, `outcome` in `short-circuit`, `narrow`, `escalate`, `pass`, `block`, `degraded`).
  - Metrics logs are build records, so a repository-root `metrics/` path is rejected. There is no pre-commit diff blocker on `.agent-targets` or `tasks-*.md` (`decision-mode` adherence is governed by workflow DoD and `HANDOFF.md`).
- **Interruption Logging**: Ensures logs in `artefacts/build/interruptions/` follow the schema in `context/templates/logging-template.md` § Interruption Log: `id`, `ts` (ISO 8601 UTC), `agent` (no `@`), `task_id`, and `type` (`question`, `tool_approval`, `escalation`, `resolution`), plus the per-type fields. Outcome fields may be `null` when a record is written at the moment of blocking, provided a `resolution` record later references it via `ref`. Record ids must be unique, `ref` must resolve within the same log, and the filename stem must equal the `task_id` — one rolling log per task, so legacy `{agent-name}-{task-id}-{timestamp}.jsonl` names fail.
- **Output Locations**: Verifies outputs land in designated directories (`artefacts/`, `secrets/`, `services/{name}/tests/`) with standard naming (`v2-{task-id}-results.txt`).

### 2. Technical Writing (`tech_writing.py`)

Validates invariants from `context/rules/tech-writing.md`.

- **British English**: Flags American spelling (`color` -> `colour`, `behavior` -> `behaviour`, `-ize` -> `-ise`, `center` -> `centre`, `license` (noun) -> `licence`, `artifact` -> `artefact`).
- **EARS Notation**: Enforces Easy Approach to Requirements Syntax for lines containing "shall" in requirement documents (`requirements.md`, `user-stories.md`):
  * Ubiquitous: `THE {system} SHALL {action}`
  * Event: `WHEN {trigger}, THE {system} SHALL {action}`
  * State: `WHILE {state}, THE {system} SHALL {action}`
  * Optional: `IF {condition}, THE {system} SHALL {action}`
  * Forbidden: `THE {system} SHALL NOT {action}`
  * Complex: `WHEN {trigger}, IF {condition}, THE {system} SHALL {action}`

### 3. UI Development (`ui_dev.py`)

Validates invariants from `context/rules/ui-dev.md`.

- Prohibits `!important` in `.tsx`, `.css`, `.scss`.
- Prohibits raw hex colour codes (requires DaisyUI semantic tokens).
- Enforces single `index.css` under `frontend/src` (no component-scoped CSS/SCSS).
- Prohibits concrete Tailwind colour classes for data-meaningful UI.
- Prohibits direct `@heroicons/react` imports outside `HeroIcons.tsx` barrel.
- Enforces allowed spacing scale (`gap-1`, `gap-2`, `gap-4`, `p-2`, `p-4`, `px-4`).

### 4. Supabase (`supabase.py`)

Validates invariants from `context/skills/supabase-operations.md` §1.

- Prohibits `import supabase`, `from supabase`, or `@supabase/supabase-js` outside `database_service`, `database/`, or `stores/`.
- Verifies SQL migration files in `**/migrations/*.sql` insert an audit row into `schema_migrations`.

### 5. Testing Invariants (`testing.py`)

Validates invariants from `context/rules/testing.md`.

- Enforces outcome-based assertions instead of interaction-based assertions.
- Flags interaction assertions (`mock.assert_called_once_with`, `assert_called_with`, `toHaveBeenCalledWith`) on internal collaborators.
- Mocks at external I/O boundaries are permitted when marked with `# io-boundary` or `// io-boundary`.

### 6. TypeScript Environment (`typescript_environment.py`)

Validates invariants from `context/rules/typescript-environment.md`.

- Prohibits `package-lock.json` across the repository (project strictly uses Yarn Berry and `yarn.lock`).
- Enforces `strict: true`, `noImplicitAny: true`, and `strictNullChecks: true` in `tsconfig.json` files.
- Ensures all subprojects containing `package.json` are declared in root `package.json` `workspaces`.
- Flags banned `npm`/`npx` scripts in `package.json`.

### 7. UI Testing (`ui_testing.py`)

Validates invariants from `context/rules/ui-testing.md`.

- Prohibits full `puppeteer` package in `package.json` (requires lightweight `puppeteer-core`).
- Prohibits heavy testing frameworks: `playwright`, `@playwright/test`, and `cypress`.

### 8. Secrets Invariants (`secrets.py`)

Validates invariants from `context/rules/secrets.md`.

- Scans source files and staged changes for committed secrets, API keys, and private key blocks (`BEGIN PRIVATE KEY`).
- Permits gitignored, untracked local `.env` files (seeded from `.env.template` for `direnv` and `env_loader.py`) and committed `.env.template` / `.env.example` placeholder files containing no real credentials.
- Rejects any git-tracked or staged `.env` / `*.env` / `.env.*` file (for example via `git add -f .env`) with exit code `1`, as well as unignored `.env` files matching restricted credential patterns.
- Enforces that service account JSON credentials live in `/secrets/*.json` (gitignored).
- **Troubleshooting**: If `secrets.py` fails on `.env` during commit, run `git rm --cached .env`, confirm `.env` is listed in `.gitignore`, and re-run `uv run python context/scripts/validators/secrets.py`.

---

## Exit Codes

All validators follow standard exit code conventions:

- `0` - Validation passed
- `1` - Validation failed (with diagnostic error messages on stderr)

---

## References

- Rule definitions: `context/rules/*.md`
- Logging schemas: `context/templates/logging-template.md`
- System-One decisions procedure: `context/skills/system-one-decisions.md`
- Python scripting standards: `context/skills/python-scripting.md`
- Pre-commit documentation: <https://pre-commit.com/>
- Conventional Commits: <https://www.conventionalcommits.org/>
- EARS notation: <https://www.researchgate.net/publication/224079253_Easy_Approach_to_Requirements_Syntax_EARS>
