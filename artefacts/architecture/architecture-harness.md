# Architecture: Agentic Orchestration Harness

**Date**: 02/12/2026  
**Branch**: `feat/system-one`

**Canonical references**:
> - **Context Inventory and Guide**: `context/README.md`
> - **Product Requirements**: `artefacts/product/requirements-harness.md`
> - **Resolved Open Questions**: `artefacts/product/open-questions-harness.md`
> - **Architecture Decisions**: `artefacts/architecture/architecture-decision-harness.md`

---

## 1. System Purpose and Tri-System Execution Model

The Agentic Orchestration Harness is a Git-native, development-time multi-agent coordination framework that decouples engineering workflows, rules, standards, and specialist agent definitions from specific LLM runtimes (`claude`, `gemini`, `cline`, `github`, and `openai`). It compiles a vendor-agnostic canonical core (`context/`) into runtime-native projections while enforcing deterministic quality gates, cross-repo `git-subrepo` distribution, and git-embedded telemetry.

The harness separates responsibilities across three complementary execution systems based on the nature of the cognitive and verification work:

| System | Mechanism | Architectural Role | Token Budget |
| :--- | :--- | :--- | :--- |
| **System-Zero (`Sys0`) Deterministic Scripts** | Python AST, regex, schema, secret, path, formatting, and drift validators (`context/scripts/validators/`) | **Asserting invariants and testing those assertions.** Where a rule is binary and structural, deterministic code provides exact, repeatable, zero-ambiguity verification. | `0` tokens |
| **System-One (`Sys1`) Decision Engine** | Calibrated structured decision adapter (`context/scripts/decisions/decide.py`) via OpenRouter (TypeSafe Jev), direct TypeSafe API, local open-weights, or `noop` | **Pruning the context space.** Bounded, calibrated semantic classification narrows context windows, filters noise, and routes work before expensive generative synthesis begins. | `<= 1,000` input tokens (`max-input-tokens: 700` on Phase 1 rubrics; `max-output-tokens: 1000` headroom; `NFR-003`) |
| **System-Two (`Sys2`) Generative Agents** | Frontier and workhorse IDE/CLI LLMs (`small`, `medium`, `large`, `thinking` tiers) | **Generative problem-solving.** Open-ended synthesis, code and test authorship, architecture design, and nuanced judgement operate over the pruned context and handle all escalated reviews. | `80k` to `1M` tokens |

---

## 2. System Context and Lifecycle Phases

The harness operates across two primary lifecycle phases: **`init`** (subrepo synchronisation, runtime pruning, `Sys1` pre-flight verification, projection compilation, and hook installation) and **`run`** (live workflow execution, `Sys1` context pruning and routing, `Sys2` specialist execution, git-embedded telemetry extraction, and `Sys0` commit-time and CI gates).

```mermaid
flowchart TD
    Dev["Developer / Tech Lead"]
    Upstream["Upstream Subrepos (agents-framework, typst-engine)"]

    subgraph InitPhase["Phase 1: init"]
        Init["init.sh"]
        Targets[".agent-targets"]
        EnvCheck["decide.py preflight (.env and credits)"]
        Gen["generate_adapters.py"]
    end

    subgraph RunPhase["Phase 2: run"]
        Runtimes["Sys2 AI Coding Runtimes"]
        Sys1["Sys1 Decision Engine (decide.py)"]
        Provider["External Decision Provider (OpenRouter / TypeSafe / Local)"]
        Hook["prepare-commit-msg.py (Runtime + Sys1 Telemetry)"]
        Sys0["Sys0 Pre-Commit & Commit-Msg Validators"]
    end

    CI["CI Validation & Subrepo Pipeline"]

    Upstream <-->|"git subrepo pull / push"| Init
    Dev -->|"Configures runtimes, decision-engine, .env"| Init
    Init -->|"Writes runtimes, decision-engine, decision-mode"| Targets
    Init -->|"Verifies API key and live credits"| EnvCheck
    Init -->|"Compiles AGENTS.md and runtime projections"| Gen
    Gen -->|"Consumed at session start"| Runtimes
    Runtimes -->|"Invokes calibrated gate rubrics"| Sys1
    Sys1 -->|"Sub-1k-token SDK calls"| Provider
    Provider -->|"Typed JSON verdict and USD usage"| Sys1
    Runtimes -->|"Stages commits"| Hook
    Hook -->|"Appends Agent-Session trailer"| Sys0
    Sys0 -->|"Pushes verified commits with telemetry"| CI
```


| Actor / External System | Phase | Interaction | Protocol |
| :--- | :--- | :--- | :--- |
| Developer / Tech Lead | `init`, `run` | Runs `./init.sh`, manages local `.env`, approves `hitl` gates, tunes `context/models.yaml` | Local CLI, Markdown/YAML |
| Upstream Canonical Repositories (`agents-framework`, `typst-engine`) | `init`, `run` | Distribute canonical `context/` and `typst/` updates and receive reconciled upstream PRs | `git-subrepo` over HTTPS/SSH |
| `Sys2` Coding Runtimes (`claude`, `gemini`, `cline`, `github`, `openai`) | `run` | Consume generated projections, run `@orchestrator` and specialist subagents, invoke `decide.py` | Local filesystem, subprocess CLI |
| `Sys1` Decision Providers (OpenRouter wrapping TypeSafe Jev, direct TypeSafe API, local open-weights) | `init`, `run` | Receive compact structured rubric prompts; return typed JSON verdicts, confidence scores, and token/USD usage | Official Python SDKs over HTTPS (or localhost HTTP) |
| CI Validation Pipeline | `run` | Runs `pytest`, `adapter_drift.py`, `agent_definitions.py`, `secrets.py`, `workspace_conventions.py`, `framework_docs_staleness.py`, `subrepo_freshness.py` | GitHub Actions |

---

## 3. Canonical `context/` Layer Hierarchy and Projection Model

The harness enforces a strict **Source-of-Truth versus Derived Projection** split. Contributors and agents edit only canonical files inside `context/`. Runtime-specific files at the repository root and hidden dot-directories are generated outputs and are never edited directly.

```mermaid
flowchart TD
    subgraph Canonical["Canonical Core (context/ git-subrepo)"]
        Rules["context/rules/*.md (10 Invariant Rules)"]
        Standards["context/standards/*.md (13 Reference Standards)"]
        Skills["context/skills/*.md (26 JIT Skills)"]
        Agents["context/agents/*.md (15 Agents)"]
        Workflows["context/workflows/*.yaml (11 Workflows)"]
        Templates["context/templates/ (21 Templates)"]
        Personas["context/persona/*.md (5 Personas)"]
        Models["context/models.yaml (5 Tiers + Telemetry LUT)"]
        Docs["context/docs/*.md (Framework Docs)"]
    end

    subgraph Compilation["Compiler & Drift Guard"]
        Gen["generate_adapters.py"]
        Drift["adapter_drift.py"]
    end

    subgraph Derived["Derived Runtime Projections (Gitignored in Downstream Projects)"]
        CoreProj["AGENTS.md"]
        GeminiProj["GEMINI.md + .agents/skills/"]
        ClaudeProj["CLAUDE.md + .claude/prompts/"]
        ClineProj["CLINE.md + .clinerules/ + .cline/skills/"]
        CopilotProj[".github/copilot-instructions.md + prompts/ + instructions/ + workflows/"]
        OpenAIProj[".openai/prompts/ + tools.json + runner.py"]
    end

    Rules --> Gen
    Standards --> Gen
    Skills --> Gen
    Agents --> Gen
    Workflows --> Gen
    Templates --> Gen
    Models --> Gen

    Gen --> CoreProj
    Gen --> GeminiProj
    Gen --> ClaudeProj
    Gen --> ClineProj
    Gen --> CopilotProj
    Gen --> OpenAIProj

    CoreProj -.-> Drift
    GeminiProj -.-> Drift
    ClaudeProj -.-> Drift
    ClineProj -.-> Drift
    CopilotProj -.-> Drift
    OpenAIProj -.-> Drift
```


### 3.1. Canonical Context Layers

| Layer | Path | Count / Scope | Authoring Contract & Purpose |
| :--- | :--- | :--- | :--- |
| **Rules** | `context/rules/*.md` | `10` rules (`bash-environment`, `multi-agent-collaboration`, `python-environment`, `secrets`, `tech-writing`, `testing`, `typescript-environment`, `ui-dev`, `ui-testing`, `workspace-conventions`) | Non-negotiable, binary invariants (under 200 tokens target). YAML frontmatter declares `description`, `globs`, `alwaysApply`. Enforced deterministically by `Sys0` validators where static output exists. |
| **Standards** | `context/standards/*.md` | `13` standards (`12-factor-principles`, `LESS-Engineering-Principles`, `agent-standards`, `build-standards`, `coding-standards`, `context-framework`, `doc-standards`, `security-standards`, `tech-mobile-standards`, `tech-standards`, `testing-standards`, `visual-standards`, `workflow-standards`) | Detailed architectural rationale, patterns, and LLM-as-judge review benchmarks. YAML frontmatter carries `purpose`, `audience`, `read-when`, `not-for`, `related` for on-demand orchestrator matching (`not-for` overrides pool membership). |
| **Skills** | `context/skills/*.md` | `26` procedural skills (`agent-sandbox`, `agent-workflows`, `analyse-repo`, `architecture-fidelity`, `bootstrap-workflow`, `code-review`, `database-design`, `derive-spec`, `gcp-deployment`, `git-subrepo-operations`, `intent-fidelity`, `mermaid-authoring`, `multi-agent-workflows`, `openapi-authoring`, `python-scripting`, `requirements-elicitation`, `supabase-operations`, `system-one-decisions`, `tdd-workflow`, `technical-authoring`, `tokenomics-audit`, `typescript-development`, `typst-pipeline`, `ui-development`, `ui-testing`, `workflow-analysis`) | Technology-specific procedures and operational safeguards injected just-in-time (`JIT`). YAML frontmatter carries `name`, `description`, `globs`. |
| **Agents** | `context/agents/*.md` | `15` canonical agents (`orchestrator`, `product-owner`, `solution-architect`, `ui-designer`, `python-coder`, `typescript-coder`, `functional-tester`, `tech-lead`, `code-reviewer`, `principles-reviewer`, `security-tester`, `ui-tester`, `devops`, `documentation`, `harness-analyst`) plus `cursor-workflow-helper.mdc` | Specialist role contracts authored from `templates/agent-template.md`. Frontmatter declares `name`, `description`, `model`, `tools`, `standards`, `rules`, `skills`. Body requires `## Context Acquisition` and resolvable `file.md §section` citations (`agent_definitions.py`). |
| **Workflows** | `context/workflows/*.yaml` | `11` YAML workflows (`agents-md`, `bugfix`, `build`, `content`, `continuous-improvement`, `deploy`, `derive-spec`, `design`, `full-test`, `prototype`, `small-task`) plus `README.md` | Authoritative phase DAGs specifying phase ordering, `agents` assignments, input/output artefacts, validation gates, and `skills`. `agents-md.yaml` defines the structured sections compiled into `AGENTS.md`. |
| **Templates** | `context/templates/` | `21` files (artefact templates, `agent-template.md`, `logging-template.md`, `commit-message-template.md`, `domain-rules-template.yaml`, `settings-local-template.json`, `pr-subrepo-checks-template.yml`, `pr-subrepo-push-template.yml`, plus harness specs) | Canonical output formats selected explicitly by `@orchestrator` (`task-prompt-template.md`). Generated artefacts drop the `-template` suffix. |
| **Personas** | `context/persona/*.md` | `5` personas (`author`, `editor`, `expert-reviewer`, `opinionated-blogger`, `technical-writer`) | Voice and stylistic traits used by `@documentation` for human-facing prose (blogs, papers, marketing), never for technical handoffs or architecture specs. |
| **Model & Telemetry LUT** | `context/models.yaml` | `5` abstract tiers (`decision`, `small`, `medium`, `large`, `thinking`) and `telemetry_sources` | Decouples agents from vendor model versions via unversioned family aliases (`haiku`/`flash`/`mini`, `sonnet`/`hydrogen`/`standard`, `opus`/`neon`/`o-series`, `opus-thinking`/`pro-thinking`/`o-series-high`/`reasoner`) plus `tiers.decision` provider/gate configuration and runtime telemetry schemas. |
| **Framework Docs** | `context/docs/*.md` | `3` documents (`agentic-framework.md`, `agentic-framework-reference.md`, `rhythm-of-delivery.md` symlink) | Companion architectural paper, reference manual, and delivery cadence guide kept in sync with `context/` edits via `framework_docs_staleness.py`. |

### 3.2. Intentional Layer Separation (Rules vs Standards vs Skills)

1. **Rules tell agents *what* is forbidden or mandatory**: concise, binary, pre-commit verifiable where file output exists. An agent following rules alone should not break build or repo invariants.
2. **Standards explain *why* and *how***: comprehensive reference material loaded only when the task domain matches `read-when` and does not match `not-for`.
3. **Skills encode *procedural execution recipes***: step-by-step tool playbooks (such as `git-subrepo-operations.md`, `mermaid-authoring.md`, `derive-spec.md`, `system-one-decisions.md`) injected JIT so agents do not improvise fragile shell or framework patterns.

---

## 4. Runtime Adapter Compilation Architecture

The compiler in `context/scripts/generators/generate_adapters.py` translates canonical `context/` definitions into platform-native files for five supported AI coding runtimes while preserving a shared `AGENTS.md` core.

### 4.1. Core Loader and Projection Pipeline (`context/scripts/generators/adapters/core/`)

- **`loader.py` (`load_canonical_context`)**: Scans `context/agents/*.md`, `context/skills/*.md`, `context/rules/*.md`, and `context/workflows/*.yaml`, extracting YAML frontmatter into typed dataclasses defined in `models.py` (`CanonicalAgent`, `CanonicalRule`, `CanonicalSkill`, `Phase`, `WorkflowDAG`). `normalise_tools()` normalises string, dict, or annotated list `tools:`/`mcp_tools:` declarations into flat tool names, and workflow loading validates that every phase agent exists in `context/agents/`.
- **`agents_md.py` (`generate_agents_md`)**: Compiles `AGENTS.md` from `context/workflows/agents-md.yaml`. Dynamically prepends a `## Runtime Context` section containing conditional pointer bullets (`@CLINE.md`, `@GEMINI.md`, `@CLAUDE.md`, `.github/copilot-instructions.md`, `.openai/`) scoped strictly to active targets, eliminating runtime guessing.
- **Target Resolution (`.agent-targets`)**: `load_configured_targets(repo_root)` parses `runtimes=...` lines (comma-separated) alongside `kebab-case` keys (`decision-engine=`, `decision-mode=`), while remaining backwards-compatible with legacy bare runtime lines (e.g. `cline`). `TARGET_ALIASES` normalises short flags (`g` -> `gemini`, `c` -> `claude`, `l` -> `cline`, `gh`/`copilot`/`p` -> `github`, `codex`/`o` -> `openai`, `all` -> all 5 targets). When `gemini`, `claude`, or `cline` is active, `core` (`AGENTS.md`) is automatically included because those entry files reference `@AGENTS.md`.

### 4.2. Five Runtime Adapter Projections

| Runtime Target | Adapter Module | Generated Files | Projection Mechanics & Model/Tool Translation |
| :--- | :--- | :--- | :--- |
| **Antigravity / Gemini** (`gemini`) | `adapters/gemini/generator.py` | `GEMINI.md`, `.agents/skills/<name>/SKILL.md` | `GEMINI.md` points to `@AGENTS.md`, maps AGY/Gemini tools (`edit_file`, `write_file`, `read_file`, `run_command`, `call_mcp_tool`, `invoke_subagent`/`send_message`), and extracts `google` tier aliases from `models.yaml`. Emits one `SKILL.md` per canonical agent and per canonical skill under `.agents/skills/`. |
| **Claude Code** (`claude`) | `adapters/claude/generator.py` | `CLAUDE.md`, `.claude/prompts/<agent>.md` | `CLAUDE.md` points to `@AGENTS.md`, maps Claude Code tools (`Bash`/`Command`, `Replace`, `Glob`), and extracts `anthropic` tier aliases from `models.yaml`. Emits per-agent prompt files under `.claude/prompts/` linking `@context/standards/*.md` and `@context/rules/*.md`. |
| **Cline** (`cline`) | `adapters/cline/generator.py` | `CLINE.md`, `.clinerules/00-core.md`, `.clinerules/<rule>.md`, `.cline/skills/<skill>/SKILL.md` | `CLINE.md` maps Cline tools (`write_to_file`/`apply_diff`, `execute_command`, `read_file`, `search_files`/`list_files`, `browser_action`) and lists all-provider model aliases because Cline is provider-agnostic. `.clinerules/` emits `00-core.md` plus frontmatter-less mirrors of every `alwaysApply: true` rule (Cline activates frontmatter-less rules every session). `.cline/skills/` emits canonical skills only (description capped at 1,024 chars). |
| **GitHub Copilot** (`github`) | `adapters/github/generator.py` | `.github/copilot-instructions.md`, `.github/prompts/<agent>.prompt.md`, `.github/instructions/<std>-<section>.instructions.md`, `.github/workflows/pr-*.yml` | Emits repository instructions, per-agent `.prompt.md` files, scoped `.instructions.md` slices parsed from `<!-- applyTo: "..." -->` / `<!-- excludeAgent: "..." -->` markers in `context/standards/*.md`, and CI workflow projections from `context/templates/pr-*-template.yml`. |
| **OpenAI / Codex** (`openai`) | `adapters/openai/generator.py` | `.openai/prompts/<agent>.txt`, `.openai/tools.json`, `.openai/runner.py` | Emits plain-text system prompts per agent, OpenAI function-calling schema (`registry_lookup`), and a lightweight `httpx` runner script targeting Chat Completions. |

### 4.3. Incremental Compilation, `.gitignore` Hygiene, and Drift Guard (`adapter_drift.py`)

- **Smart Write Policy (`run_generation`)**: Compares in-memory generated content against disk before writing, leaving unchanged files untouched (`[SKIP]`) to prevent spurious file-watcher restarts and git mtime noise. Supports `-a`/`--all` (force overwrite), `-d`/`--dry-run` (preview only), `-v`/`--verbose`, `-q`/`--quiet`, and target filters (`-g`, `-c`, `-l`, `-p`, `-o`, `-t <target>`).
- **`.gitignore` Management (`ensure_root_gitignore`)**: Automatically ensures `IGNORED_BLOCK` entries (`.agents/skills/`, `.claude/prompts/`, `.clinerules/`, `.cline/skills/`, `.github/instructions/`, `.github/prompts/`, `.github/copilot-instructions.md`, `.openai/prompts/`, `AGENTS.md`, `CLAUDE.md`, `CLINE.md`, `GEMINI.md`) are present in repository-root `.gitignore`.
- **Drift Validation (`context/scripts/validators/adapter_drift.py`)**: Runs `check_adapter_drift()` in pre-commit and CI. Re-computes `get_adapter_projections()` in memory for configured targets and fails (exit `1`) on three drift classes:
  1. `MISSING`: expected projection absent on disk.
  2. `MODIFIED`: on-disk content differs from canonical projection (blocks manual edits to derived files).
  3. `ORPHANED`: file inside a managed projection directory contains the `"Auto-generated by context/scripts/generators/generate_adapters.py"` marker but no longer corresponds to any canonical source.

---

## 5. System-Zero (`Sys0`) Pre-Commit and Integrity Validator Suite

`Sys0` deterministic validators live in `context/scripts/validators/` and execute locally via `.pre-commit-config.yaml` (copied from `context/scripts/pre-commit-config-template.yaml`) and in CI. All validators return `0` on pass and `1` with diagnostics on `stderr` on failure.

### 5.1. Pre-Commit Pipeline Topology

`context/scripts/pre-commit-config-template.yaml` binds three tool layers:

1. **Upstream Ruff Hooks**: `ruff-check --fix` and `ruff-format` scoped to `services/**/*.py` and `context/scripts/**/*.py`.
2. **Local Biome Hook**: `yarn biome check --write` scoped to `(frontend|packages)/.*\.(ts|tsx|js|jsx)`.
3. **Local `Sys0` Python Validators**: `14` local hooks spanning `pre-commit` (file-scoped) and `commit-msg` stages.

### 5.2. Complete Validator Inventory

| Validator Script | Mapped Canonical Source | Stage / Trigger | Enforced Deterministic Invariants |
| :--- | :--- | :--- | :--- |
| `workspace_conventions.py` | `context/rules/workspace-conventions.md`, `context/templates/logging-template.md` | `commit-msg`, `pre-commit` (`metrics/*.jsonl`, `interruptions/*.jsonl`, `paths`) | **Commits**: `{type}({scope}): {desc}` (<= 72 chars), non-empty explanatory body, valid `Agent-Session:` trailer (including optional `tokens=` and `decisions=`), valid `Co-Authored-By:` (`^Co-Authored-By: .+ <.+@.+\..+>$`), plus runtime-corroboration check rejecting hand-fabricated `tool=`/`model=`. **Metrics**: validates `session-log.jsonl` (`ts`, `task`, `agent`, `event`, `tokens`, `to`) and dispatches `decision-log.jsonl` to `validate_decision_metrics_entry()` (14-field schema). **Interruptions**: one rolling log per task (`{task-id}.jsonl`), unique record `id`, valid `type` (`question`, `tool_approval`, `escalation`, `resolution`), resolvable `ref`. **Paths**: enforces `artefacts/`, `secrets/`, `services/{name}/tests/` and rejects root `metrics/`. |
| `tech_writing.py` | `context/rules/tech-writing.md` | `pre-commit` (`artefacts/`, `frontend/`, `services/`, `packages/` `.md`), CLI `spelling` / `ears` | **British English**: flags American spellings (`color`, `behavior`, `organize`/`realize`/`recognize`/`specialize`/`generalize`, `center`, `license` noun, `artifact`) outside code fences, inline backticks, and Markdown tables. **EARS**: enforces ubiquitous, event, state, optional, forbidden, and complex EARS patterns for lines containing `shall` in `requirements.md` and `user-stories.md`. |
| `ui_dev.py` | `context/rules/ui-dev.md` | `pre-commit` (`frontend/**/*.{tsx,jsx,css,scss}`) | Prohibits `!important` and raw hex colour codes, enforces a single `index.css` under `frontend/src`, requires DaisyUI semantic tokens, blocks direct `@heroicons/react` imports outside `HeroIcons.tsx` barrel, and enforces allowed spacing scale (`gap-1`, `gap-2`, `gap-4`, `p-2`, `p-4`, `px-4`). |
| `supabase.py` | `context/skills/supabase-operations.md` §1 | `pre-commit` (`*.py`, `*.ts`, `*.tsx`, `*.sql`) | Prohibits `import supabase`, `from supabase`, or `@supabase/supabase-js` outside `database_service`, `database/`, or `stores/`; verifies SQL migrations in `**/migrations/*.sql` insert an audit row into `schema_migrations`. |
| `testing.py` | `context/rules/testing.md` | `pre-commit` (`*.test.*`, `*.spec.*`, `**/tests/**`) | Enforces outcome-based assertions; flags interaction assertions (`mock.assert_called_once_with`, `assert_called_with`, `toHaveBeenCalledWith`) on internal collaborators unless annotated at an external boundary with `# io-boundary` or `// io-boundary`. |
| `typescript_environment.py` | `context/rules/typescript-environment.md` | `pre-commit` (`tsconfig*.json`, `package.json`, `package-lock.json`) | Prohibits `package-lock.json` (requires Yarn Berry `yarn.lock`), requires `strict: true`, `noImplicitAny: true`, and `strictNullChecks: true` in `tsconfig.json`, checks workspace registration in root `package.json`, and flags banned `npm`/`npx` scripts. |
| `ui_testing.py` | `context/rules/ui-testing.md` | `pre-commit` (`package.json`) | Prohibits full `puppeteer` (requires `puppeteer-core`) and blocks heavy browser frameworks (`playwright`, `@playwright/test`, `cypress`) in `package.json`. |
| `secrets.py` | `context/rules/secrets.md` | `pre-commit` (`*.py`, `*.ts`, `*.tsx`, `*.js`, `*.json`, `*.env*`) | Scans source files and staged changes for private key blocks and hardcoded API keys (`AIza...`, `ghp_...`, `github_pat_...`, `sk-...`, `AKIA...`, `api_key`/`password` literals). Uses `_is_git_tracked_or_staged()` so gitignored local `.env` files and clean `.env.template` files pass, while `git add -f .env` fails with exit `1`. |
| `agent_definitions.py` | `context/templates/agent-template.md`, `context/standards/agent-standards.md` | `pre-commit` (`context/agents/*.md`) | Validates YAML frontmatter (`name`, `model`), verifies all referenced `standards`, `rules`, and `skills` exist on disk, rejects hardcoded absolute paths and `./artefacts/` paths, requires `## Context Acquisition`, rejects legacy `Required Standards`/`Required Rules` headings, enforces `artefacts/build/interruptions/{task-id}.jsonl`, and resolves every `Source` table cell and inline `file.md §section` citation to real files and headings. |
| `adapter_drift.py` | `context/scripts/generators/generate_adapters.py` | `pre-commit` (`context/`, root projections), CI | Verifies zero `MISSING`, `MODIFIED`, or `ORPHANED` drift between canonical `context/` and active on-disk runtime projections. |
| `verify_typst_formatting.py` | `context/standards/doc-standards.md` §6.1, `context/skills/mermaid-authoring.md` | `pre-commit` (`*.md`), CLI (`--fix`, `--staged`) | Enforces at least `2` blank lines after closing `mermaid` fences, `---` horizontal rules before `## ` headings (excluding `## Table of Contents` and `typst-skip` blocks), and process-model hygiene (rejects 3+ inline numbered steps in prose inside Process/Flow/Workflow/Sequence sections, directing authors to Mermaid). |
| `framework_docs_staleness.py` | `context/README.md` | `pre-commit` (`context/**`) | When staged changes modify `context/**`, blocks (exit `1`) unless `context/docs/agentic-framework-reference.md` is staged (and warns if `agentic-framework.md` is not staged), or `[docs-ok]` appears in `.git/COMMIT_EDITMSG`. |
| `subrepo_freshness.py` | `context/skills/git-subrepo-operations.md` | CI (`pr-subrepo-checks.yml`), manual CLI | Parses `*/.gitrepo` configs, checks whether `context/` or `typst/` has branch/working-tree modifications, runs `git ls-remote` against upstream `branch`, and fails (exit `1`) if upstream HEAD has moved ahead of `.gitrepo` `commit` (supports `--all`, `--subrepo`, `--allow-offline`). |

*Excluded Runtime Rules*: `bash-environment.md`, `python-environment.md`, and `multi-agent-collaboration.md` govern runtime execution choices rather than static file outputs; they are enforced via agent prompts, sandbox boundaries, and `Sys1`/`Sys2` reviews rather than static `Sys0` validators.

---

## 6. System-One (`Sys1`) Decision Engine Architecture

`Sys1` adds a calibrated structured decision layer (`context/scripts/decisions/`) bounded to `<= 1,000` input tokens (`max-input-tokens: 700` on Phase 1 rubrics, with `max-output-tokens: 1000` headroom for routed reasoning models such as `typesafe/jev-router`) between `Sys0` deterministic scripts and `Sys2` generative agents.

### 6.1. Naming Convention

- **`snake_case`**: Python scripts, modules, functions, and Python variable identifiers only (for example `decide.py`, `env_loader.py`, `review_gate.py`).
- **`kebab-case`**: Everything outside Python identifiers, including YAML keys and filenames (`models.yaml` decision keys, `prune-rubric.yaml`), Markdown headings and metadata fields, CLI flags (`--decision-mode`, `--task-id`), `.agent-targets` keys (`decision-engine`, `decision-mode`), and verdict/action values (`short-circuit`, `escalate-ide`, `advisory-warn`).

### 6.2. `context/scripts/decisions/` Module Layout (1:1 Co-Located Gates and Rubrics)

Gate scripts and their YAML rubrics are co-located 1:1 inside `context/scripts/decisions/gates/` so prompt and schema edits stay paired:

```
context/scripts/decisions/
├── __init__.py
├── decide.py               # CLI entry point (evaluate, preflight, status)
├── config.py               # models.yaml loader + module-top fallback constant LUT
├── env_loader.py           # .env fallback parser + secret redactor (REQ-FIX-002)
├── mode.py                 # 4-level decision-mode resolver + .agent-targets parser
├── telemetry.py            # Append-only decision-log.jsonl writer (REQ-TEL-001)
├── rubric_loader.py        # YAML rubric loader and response schema validator
├── providers/
│   ├── __init__.py         # Provider registry factory
│   ├── base.py             # DecisionProvider ABC + DecisionRequest / DecisionResponse
│   ├── openrouter.py       # OpenRouter adapter via official OpenAI/OpenRouter Python SDK
│   ├── typesafe.py         # Direct TypeSafe API adapter via official TypeSafe Python SDK
│   ├── local.py            # Local OpenAI-compatible adapter (Laya / so1) via OpenAI SDK
│   └── noop.py             # Zero-cost passthrough (decision-mode=off / Sys2 escalation)
└── gates/
    ├── __init__.py
    ├── prune.py            # Phase 1: JIT standards/rules/skills pruner (REQ-UC1-001)
    ├── prune-rubric.yaml
    ├── fitness.py          # Phase 1: small-task H1-H8 + R1-R7 screener (REQ-UC1-002)
    ├── fitness-rubric.yaml
    ├── triage.py           # Phase 1: failure-loop & escalation triage (REQ-UC1-003)
    ├── triage-rubric.yaml
    ├── review_gate.py      # Phase 2: build.yaml confidence + protected-path gate (REQ-UC2-001..002)
    ├── review-gate-rubric.yaml
    ├── derive_drift.py     # Phase 2: derive-spec drift & confidence classifier (REQ-UC2-003)
    ├── derive-drift-rubric.yaml
    ├── compliance.py       # Phase 3: bugfix/test/commit/content compliance (REQ-UC3-001)
    ├── compliance-rubric.yaml
    ├── safety.py           # Phase 3: shell & diff safety guardrail (REQ-UC3-002..003)
    └── safety-rubric.yaml
```

### 6.3. Python Dependencies (`pyproject.toml`)

Provider adapters use official Python SDKs rather than hand-rolled HTTP wrappers (`ADR-001`). `pyproject.toml` declares:

- `openai>=1.0.0` (official OpenAI Python SDK configured with `base_url="https://openrouter.ai/api/v1"` for OpenRouter and configurable `base_url` for local OpenAI-compatible endpoints)
- `httpx>=0.27.0` (used for OpenRouter `/api/v1/auth/key` credit pre-flight probes and OpenAI runner harness)
- `pyyaml>=6.0` (canonical YAML parsing for `models.yaml`, `*-rubric.yaml`, `workflows/*.yaml`, and frontmatter)
- Official TypeSafe Python SDK (optional/pinned when direct TypeSafe API credentials are configured)

### 6.4. CLI Contract (`context/scripts/decisions/decide.py`)

Invoked via `uv run python context/scripts/decisions/decide.py <subcommand> [options]`. Always writes a single JSON object to `stdout` and human diagnostics (with redacted secrets) to `stderr`.

| Subcommand | Flags | Exit Codes | Purpose |
| :--- | :--- | :--- | :--- |
| `evaluate` | `--gate {prune,fitness,triage,review-gate,derive-drift,compliance,safety}`, `--build-gate <name>`, `--input <path\|->`, `--decision-mode {system-one,off}`, `--provider <name>`, `--task-id <id>`, `--workflow <name>` | `0` (verdict or `escalate-ide`), `2` (invalid CLI args or missing input file) | Executes a `Sys1` gate rubric with transient backoff or degrades cleanly to `escalate-ide` (`NFR-004`). |
| `preflight` | `--provider <name>`, `--timeout <sec>`, `--offline-ok` | `0` (ready), `1` (missing key, unreachable endpoint, or `HTTP 402` credit error) | Called during `init` by `init.sh` to validate `.env` keys, endpoint reachability, and live credit balance (`REQ-FIX-003`, `REQ-FIX-004`). |
| `status` | `--branch <name>` | `0` | Prints resolved `decision-mode`, precedence source, active `decision-engine`, and model slug. |

#### `evaluate` Stdout JSON Contract

```json
{
  "action": "short-circuit | narrow | pass | block | escalate-ide | advisory-warn",
  "decision-mode": "system-one | off",
  "provider": "openrouter | typesafe | local | noop",
  "model": "typesafe/jev-router",
  "confidence": 0.94,
  "threshold": 0.90,
  "degraded": false,
  "http-status": null,
  "error-message": null,
  "reason": "confidence-met",
  "payload": {},
  "tokens-in": 412,
  "tokens-out": 68,
  "spend-usd": 0.0003,
  "latency-ms": 385
}
```

Invariant: whenever `decision-mode == "off"`, `degraded == true`, `confidence < threshold`, or a `Sys0` protected path is matched, `action` is strictly `escalate-ide` (or `advisory-warn` for Phase 3 offline pre-commit checks per `REQ-UC3-003`) and never `short-circuit` or `pass` for a `gate: true` phase (`NFR-007`).

### 6.5. Provider Adapter ABC (`context/scripts/decisions/providers/base.py`)

```python
@dataclass(frozen=True)
class DecisionRequest:
    rubric_id: str
    system_prompt: str
    user_payload: dict[str, Any]
    response_schema: dict[str, Any]
    max_tokens: int = 256
    temperature: float = 0.0
    timeout_seconds: float = 10.0

@dataclass(frozen=True)
class DecisionResponse:
    verdict: dict[str, Any]
    confidence: float
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    spend_usd: float
    latency_ms: int
    http_status: int = 200

class ProviderFaultError(Exception):
    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        fault_code: str = "transport-error",
        transient: bool = False,
    ) -> None: ...

class DecisionProvider(ABC):
    name: str
    @abstractmethod
    def invoke(self, request: DecisionRequest) -> DecisionResponse: ...
    @abstractmethod
    def preflight(self, timeout_seconds: float = 5.0) -> tuple[bool, int | None, str]: ...
```

- **`OpenRouterProvider` (`openrouter`)**: Uses the official OpenAI Python SDK (`OpenAI(base_url="https://openrouter.ai/api/v1", api_key=...)`) with `default_headers={"X-Title": "agent-harness"}`, `response_format={"type": "json_object"}`, and `extra_body={"usage": {"include": True}}`. Extracts `usage.prompt_tokens`, `usage.completion_tokens`, and OpenRouter's `usage.cost` (USD). `preflight()` queries `GET https://openrouter.ai/api/v1/auth/key` to verify key validity and non-zero credit balance.
- **`TypeSafeProvider` (`typesafe`)**: Uses the official TypeSafe Python SDK (configured with `TYPESAFE_API_KEY` and endpoint from `context/models.yaml`) and translates the typed classification response into `DecisionResponse`.
- **`LocalProvider` (`local`)**: Uses the official OpenAI Python SDK against `LOCAL_DECISION_URL` (default `http://127.0.0.1:11434/v1`) for open-weights models (such as Laya / `so1`) with `spend_usd = 0.0`.
- **`NoopProvider` (`noop`)**: Performs zero network I/O and returns an immediate `escalate-ide` signal with `0` tokens and `$0.0` spend.

### 6.6. `context/models.yaml` Extension and Fallback LUT (`config.py`)

`tiers.decision` in `context/models.yaml` adds provider definitions, calibrated gate thresholds, and `Sys0` protected-path globs using `kebab-case` keys:

```yaml
tiers:
  decision:
    default-provider: "openrouter"
    max-total-tokens: 1000
    retry-max-attempts: 3
    providers:
      openrouter:
        family: "jev"
        runtime-alias: "~typesafe/jev-latest"
        model-slug: "typesafe/jev-router"
        base-url: "https://openrouter.ai/api/v1"
        preflight-endpoint: "https://openrouter.ai/api/v1/auth/key"
        api-key-env: "OPENROUTER_API_KEY"
        resolution: "OpenRouter-hosted TypeSafe Jev structured decision model"
      typesafe:
        family: "jev"
        runtime-alias: "~typesafe/jev-latest"
        model-slug: "jev-latest"
        base-url: "https://api.typesafe.ai/v1"
        api-key-env: "TYPESAFE_API_KEY"
        resolution: "Direct TypeSafe System-One API"
      local:
        family: "open-weights"
        runtime-alias: "local/so1"
        model-slug: "so1"
        base-url: "http://127.0.0.1:11434/v1"
        api-key-env: ""
        resolution: "Local OpenAI-compatible decision endpoint (e.g. Laya / so1)"
      noop:
        family: "none"
        runtime-alias: "noop"
        model-slug: "noop"
        base-url: ""
        api-key-env: ""
        resolution: "Zero-cost passthrough to Sys2 IDE agent"
    gates:
      tasks-review:
        threshold: 0.90
        allow-zero-reviewer: true
      test-plan-review:
        threshold: 0.85
        allow-zero-reviewer: false
        narrow-only: true
      sprint-review:
        threshold: 0.85
        allow-zero-reviewer: false
        narrow-only: true
      final-holistic-review:
        threshold: 0.90
        allow-zero-reviewer: false
        narrow-only: true
    protected-paths:
      - "**/migrations/**"
      - "**/*schema*.sql"
      - "**/auth/**"
      - "**/security/**"
      - "**/openapi.yaml"
      - "context/rules/secrets.md"
      - "context/scripts/validators/**"
```

`context/scripts/decisions/config.py` defines an identical module-top constant LUT (`DEFAULT_DECISION_LUT`) as a deterministic fallback if `context/models.yaml` is missing or omits optional subkeys (`REQ-DEC-001`, `OQ-001`).

### 6.7. Rubric YAML Schema (`context/scripts/decisions/gates/*-rubric.yaml`)

Each `<gate>.py` loads its co-located `<gate>-rubric.yaml` via `rubric_loader.py`:

```yaml
id: "review-gate"
version: "1.0.0"
gate: "review-gate"
max-input-tokens: 700
max-output-tokens: 1000
system-prompt: |
  You are a calibrated software engineering classifier. Return JSON only matching the schema.
required-output-fields:
  verdict: ["pass", "narrow", "escalate"]
  confidence: "float(0.0..1.0)"
  recommended-agents: "list[str]"
  rationale: "str(max-chars=240)"
```

Phase 1 rubrics (`prune-rubric.yaml`, `fitness-rubric.yaml`, `triage-rubric.yaml`) enforce `max-input-tokens: 700` (keeping `Sys1` input payloads `<= 1,000` tokens) and set `max-output-tokens: 1000` to give routed reasoning models (`typesafe/jev-router`) reasoning headroom (`decide.py` and `gates/__init__.py` pass `max_tokens=rubric.max_output_tokens`, overriding the `DecisionRequest` default of `256`).

`rubric_loader.py` validates every declared output field and confirms `0.0 <= confidence <= 1.0`. Any mismatch raises `ProviderFaultError(fault_code="invalid-schema", transient=False)`.

### 6.8. `.agent-targets`, `decision-mode` Precedence, and Projection Wiring

`.agent-targets` supports both legacy bare lines (`cline`) and `kebab-case` `key=value` entries:

```ini
# Target AI coding runtimes and decision engine configured by init.sh
runtimes=cline
decision-engine=openrouter
decision-mode=system-one
```

- **`generate_adapters.py`**: `load_configured_targets(repo_root)` parses `runtimes=...` lines into target names while ignoring `decision-engine=` and `decision-mode=`. Legacy bare lines without `=` continue to parse as comma-separated runtime targets (`REQ-DEC-005`).
- **`mode.py`**: Resolves `(decision_mode, provider, source)` in four levels (`REQ-DEC-004`):
  1. CLI `--decision-mode` / `--provider` or env `DECISION_MODE` / `DECISION_ENGINE`
  2. Branch override in `artefacts/build/tasks-{branch}.md` (`Decision-Mode: <system-one|off>`) or `artefacts/build/HANDOFF.md` (`**Decision-Mode**: <system-one|off>`)
  3. Repo default `decision-mode=` and `decision-engine=` in `.agent-targets` (absent or legacy bare file yields unset)
  4. Safe fallback: `decision-mode=off`, `provider=noop`
- **`context/workflows/agents-md.yaml`**: Adds a bullet under `Project Context` instructing agents to resolve `{decision-mode}` via the four-level precedence and load `context/skills/system-one-decisions.md` when `system-one` is active (`REQ-DEC-006`).

### 6.9. `init.sh` Pre-Flight Contract (`REQ-FIX-003`, `REQ-FIX-004`)

- **New CLI options**: `--decision-engine <openrouter|typesafe|local|off>`, `--decision-mode <system-one|off>`, and `--offline-ok`.
- **Step 2 (Configuration)**: Reads existing `runtimes=`, `decision-engine=`, and `decision-mode=` from `.agent-targets` (treating legacy bare lines as `runtimes=<line>` and `decision-mode=off`). Prompts interactively for Decision Engine selection (`1) OpenRouter (TypeSafe Jev) [recommended]`, `2) Direct TypeSafe API`, `3) Local endpoint`, `4) Off (Sys2 only)`), or defaults in `-y` mode to the existing `.agent-targets` value (or `off` if unset).
- **Step 4 (Persistence and Pre-Flight)**:
  1. Writes `runtimes=...`, `decision-engine=...`, and `decision-mode=...` to `.agent-targets`.
  2. When `decision-mode=system-one`, runs `uv run python context/scripts/decisions/decide.py preflight --provider "$SELECTED_DECISION_ENGINE"`.
  3. On non-zero pre-flight exit (missing `OPENROUTER_API_KEY`, unreachable endpoint, or `HTTP 402` exhausted credits):
     - **Interactive mode**: Prints the upstream error message and prompts `[r] Retry / [o] Switch to off / [c] Continue offline`. Selecting `o` updates `.agent-targets` cleanly to `decision-mode=off`.
     - **Non-interactive (`-y`) mode**: Logs the error, sets `decision-mode=off` in `.agent-targets` (unless `--offline-ok` is passed), and finishes without partial state.

### 6.10. `decision-log.jsonl` Schema and Validator Deltas

#### `artefacts/build/metrics/decision-log.jsonl` Schema (`REQ-TEL-001`)

One JSON object per line appended exclusively by `telemetry.py`:

```json
{
  "ts": "2026-12-02T12:05:12Z",
  "branch": "feat/system-one",
  "task-id": "BUILD-001",
  "workflow": "build",
  "gate": "tasks-review",
  "provider": "openrouter",
  "model": "typesafe/jev-router",
  "tokens-in": 412,
  "tokens-out": 68,
  "spend-usd": 0.0003,
  "latency-ms": 385,
  "confidence": 0.94,
  "http-status": 200,
  "outcome": "short-circuit"
}
```

Valid `outcome` values: `short-circuit`, `narrow`, `escalate`, `pass`, `block`, `degraded`.

#### `workspace_conventions.py` and `secrets.py` Deltas (`REQ-TEL-003`, `ADR-004`, `REQ-FIX-001`)

- `AGENT_SESSION_PATTERN` in `workspace_conventions.py` accepts optional `decisions=` capture:
  ```python
  r"(?:\s+decisions=\d+/\$\d+(?:\.\d{1,6})?(?:/degraded)?)?"
  ```
- `validate_metrics_file()` dispatches on filename: `decision-log.jsonl` invokes `validate_decision_metrics_entry()`, while other `metrics/*.jsonl` files retain `session-log.jsonl` validation.
- No pre-commit diff blocker on `.agent-targets` or `tasks-*.md` (`ADR-004`): `decision-mode` adherence is governed via the workflow/orchestrator Definition of Done and `HANDOFF.md` rationale.
- `secrets.py` uses `_is_git_tracked_or_staged()` so gitignored local `.env` files pass while `git add -f .env` fails with exit `1`.

---

## 7. Git-Embedded Runtime Telemetry Architecture (`prepare-commit-msg.py`)

The harness records per-commit token consumption and `Sys1` decision spend directly inside git commit trailers without requiring external APM infrastructure. At commit time, `.git/hooks/prepare-commit-msg` (wrapping `context/scripts/prepare-commit-msg.sh` and `context/scripts/prepare-commit-msg.py`) inspects local runtime session logs and `artefacts/build/metrics/decision-log.jsonl`, populates the `Agent-Session:` trailer, and injects `Co-Authored-By:` if absent.

### 7.1. Core Telemetry Design Principles

1. **Container (`tool=`) vs Model (`model=`) Separation**: `tool=` identifies the execution container (`antigravity`, `claude-code`, `copilot`, `codex`, `cline`), whereas `model=` identifies the LLM (`short_model()` strips any `provider/` prefix). Running Claude inside Antigravity resolves to `tool=antigravity` and queries Antigravity's SQLite session DB.
2. **$O(\Delta)$ Incremental Watermarking**: The hook never re-scans full session history. Per-runtime watermarks live in `.git/.tokens-watermark-{runtime}.json` (storing `last_idx`, `offset`, or `file_offsets`), and `Sys1` spend watermarks live in `.git/.decisions-watermark.json` (storing `byte_offset` and `file_size`).
3. **Corroboration Over Hand-Typed Trailers**: `update_commit_message()` overwrites `tool=` and `model=` with telemetry-verified values and strips stale `tokens=` or `decisions=` fields when zero delta occurred. `workspace_conventions.py commit-msg` later rejects commits whose `tool=`/`model=` contradict local session telemetry.
4. **Never Block Commits (`exit 0` Failsafe)**: Any extraction failure or schema drift logs a warning to `stderr` and writes `tokens=error(<reason>)` onto `Agent-Session:`, allowing `git commit` to succeed cleanly with transparent error surfacing.

### 7.2. Multi-Runtime Extractor Matrix (`BaseExtractor` and `EXTRACTORS`)

`select_extractor(declared_tool, repo_root)` uses the explicit `tool=` alias if present in `EXTRACTORS`, or selects the available runtime whose session matching `repo_root` has the freshest file `mtime`.

| Runtime & Extractor | Local Storage Path | Repo Mapping Key | Incremental Cursor | Extracted Token & Model Fields |
| :--- | :--- | :--- | :--- | :--- |
| **Google Antigravity** (`AntigravityExtractor`, `antigravity` / `gemini`) | `~/.gemini/antigravity-ide/conversations/*.db` and `~/.gemini/antigravity/conversations/*.db` | SQLite `trajectory_metadata_blob` (`id = 'main'`) containing `file://{repo_root}` | `last_idx` (`SELECT idx, data FROM gen_metadata WHERE idx > ? ORDER BY idx ASC`) | Pure-Python protobuf wire decoder (`parse_protobuf_fields`): Field `1.4.2` (prompt) + `1.4.5` (cached) -> `tokens_in`, `1.4.3` -> `tokens_out`, `1.4.9` -> `thinking_tokens`; Field `1.19` / `1.21` -> `model`. |
| **Anthropic Claude Code** (`ClaudeExtractor`, `claude-code` / `claude`) | `~/.claude/projects/{mangled}/` (`repo_root.replace('/', '-')`) | Mangled path directory; newest session dir | `file_offsets` per `.jsonl` (`subagents/*.jsonl`, `{session}.jsonl`, session dir `*.jsonl`) | `message.usage`: `input_tokens + cache_creation_input_tokens + cache_read_input_tokens` -> `tokens_in`, `output_tokens` -> `tokens_out`. |
| **GitHub Copilot Chat** (`CopilotExtractor`, `copilot` / `github`) | macOS `~/Library/Application Support/Code/User/workspaceStorage/`, Linux `~/.config/Code/User/workspaceStorage/`, Windows `%APPDATA%/Code/User/workspaceStorage/` | `*/workspace.json` (`"folder": "file://{repo_root}"`) -> `chatSessions/*.jsonl` | File byte `offset` (`f.seek(last_offset)`) | Recursive JSON scan: `promptTokens`, `outputTokens` / `completionTokens`, `thinking.tokens`, `resolvedModel` / `modelId`. |
| **Cline** (`ClineExtractor`, `cline`) | `CLINE_DATA_DIR/sessions`, `~/.cline/data/sessions/`, `~/.config/cline/sessions/`, `%USERPROFILE%\.cline\data\sessions\` | `{session-id}/{session-id}.json` (`cwd` or `workspace_root` matching `realpath(repo_root)`) | `last_idx` over `{session-id}.messages.json` (resets if `last_idx >= len(messages)` after session compaction) | Assistant messages `metrics`: `inputTokens + cacheReadTokens + cacheWriteTokens` -> `tokens_in`, `outputTokens` -> `tokens_out`, `thinkingTokens` / `reasoningTokens` -> `thinking_tokens`; model from `modelInfo.id` or meta `model`. |
| **OpenAI Codex** (`CodexExtractor`, `codex` / `openai`) | `~/.codex/` availability probe | Planned project directory or API run trace | Not yet configured (`codex_extractor_not_configured` error trailer) | Target fields declared in `models.yaml`: `prompt_tokens`, `completion_tokens`, `completion_tokens_details.reasoning_tokens`. |

### 7.3. Decision Telemetry Watermark Rollup (`extract_decision_delta`)

`extract_decision_delta(repo_root)` reads `.git/.decisions-watermark.json` (`{"byte_offset": 0, "file_size": 0}`) and scans bytes appended to `artefacts/build/metrics/decision-log.jsonl`:

- Resets `byte_offset = 0` automatically if `file_size < byte_offset` (truncation protection).
- Counts new JSONL records (`calls`), sums numeric `spend-usd`, and sets `any_degraded = True` if any new record has `outcome == "degraded"`.
- Returns `(None, new_watermark)` when `calls == 0` so `decisions=` is omitted (and stripped if stale).
- Formats `decisions={calls}/${usd_str}{'/degraded' if any_degraded else ''}` (`3` decimal places, or `4` when `0 < spend < 0.001`).
- Persists `.git/.decisions-watermark.json` via `_persist_decision_watermark()` whenever new decisions or log size changes occur.

---

## 8. `git-subrepo` Distribution and `init.sh` Bootstrap Architecture

The harness distributes canonical framework definitions across independent product repositories without Git submodule detached-`HEAD` friction using `git-subrepo` (`v0.4.9`).

```mermaid
flowchart LR
    subgraph CanonicalUpstreams["Canonical Upstream Repositories"]
        AF["Schmoiger/agents-framework (main)"]
        TE["Schmoiger/typst-engine (main)"]
    end

    subgraph DownstreamRepo["Downstream Host Repository"]
        CSub["context/ (git-subrepo + .gitrepo)"]
        TSub["typst/ (optional git-subrepo + .gitrepo)"]
        HostRoot["Host-Owned Root (init.sh, .agent-targets, pyproject.toml, .pre-commit-config.yaml)"]
        Proj["Compiled Projections (AGENTS.md, CLINE.md, .claude/, .github/, .agents/, .openai/)"]
        LocalState["Project-Local Only (artefacts/, services/, .env)"]
    end

    AF <==>|"git subrepo pull / push context"| CSub
    TE <==>|"git subrepo pull / push typst"| TSub
    CSub -->|"generate_adapters.py"| Proj
    HostRoot -->|"configures"| Proj
    HostRoot -.->|"strictly isolated from upstreams"| LocalState
```


### 8.1. Subrepo Boundaries and Host Isolation

- **`context/` subrepo**: Tracked by `context/.gitrepo` pointing to `https://github.com/Schmoiger/agents-framework.git` (`branch = main`, `method = merge`). Travels bi-directionally across host projects.
- **`typst/` subrepo (optional)**: Cloned from `https://github.com/Schmoiger/typst-engine.git` (`branch = main`) when enabled via `./init.sh -t` / `--typst`, or pruned when `--no-typst` is selected.
- **Host-Owned Root Files**: `init.sh`, `.agent-targets`, `.env.template`, `pyproject.toml`, `.pre-commit-config.yaml`, `README.md`, `artefacts/`, and `services/` remain owned by the downstream host repository and never leak into upstream `agents-framework` commits.
- **macOS Bash 5+ Requirement**: Because macOS ships `/bin/bash` v3.2 and `git-subrepo` requires Bash 4+/5+, both `init.sh` and agent commands prepend `PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"` before invoking `git subrepo`.

### 8.2. `init.sh` Seven-Step Bootstrap Sequence

`init.sh` bootstraps new repositories seeded from `start-here` and refreshes existing host checkouts across seven deterministic steps (supporting interactive prompts and `-y` / `--yes` non-interactive defaults):

```mermaid
flowchart TD
    S1["Step 1: Pre-flight (repo root, git, git-subrepo, uv, python, dirty-tree stash)"]
    S2["Step 2: Configuration (project metadata, runtimes, decision-engine/mode, Typst, git remote)"]
    S3["Step 3: Subrepo Sync (git subrepo pull context; clone/pull/prune typst)"]
    S4["Step 4: Write .agent-targets, decide.py preflight, prune unselected runtimes, generate_adapters.py -a"]
    S5["Step 5: Dependency Sync (uv lock --upgrade, uv sync, yarn install if package.json exists)"]
    S6["Step 6: Install .pre-commit-config.yaml + hooks (pre-commit, commit-msg), reset artefacts/ skeleton"]
    S7["Step 7: Update pyproject.toml metadata and sync README.md Agent Harness section"]

    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7
```


### 8.3. Upstream CI Governance and Automated Reconciliation

Downstream and template repositories ship two coordinated GitHub Actions workflows projected from `context/templates/`:

- **Shift-Left Checks (`pr-subrepo-checks-template.yml` -> `.github/workflows/pr-subrepo-checks.yml`)**: Triggers on PRs and pushes to `main`/`master` touching `context/**`, `typst/**`, `pyproject.toml`, or `uv.lock`. Runs `ruff check`, bootstraps system binaries (`ctags`, `ast-grep`) declared under `[tool.agent-harness.system-dependencies]` in `pyproject.toml` via `context/scripts/setup/install_system_deps.py`, compiles adapters, executes `uv run pytest -v`, runs `adapter_drift.py`, `agent_definitions.py`, `verify_typst_formatting.py`, and verifies upstream freshness via `subrepo_freshness.py --allow-offline`.
- **Automated Reconciliation & Push (`pr-subrepo-push-template.yml` -> `.github/workflows/pr-subrepo-push.yml`)**: Runs after PRs touching `context/**` or `typst/**` merge to `main`. Evaluates `UPSTREAM_PUSH_TOKEN`, performs a 3-way reconciliation (`git subrepo pull` if upstream advanced), runs `git subrepo push`, updates `.gitrepo` commits on `main`, and surfaces any semantic merge conflict in `$GITHUB_STEP_SUMMARY` for manual resolution. Direct pushes from in-flight feature branches to upstream `main` are prohibited (`git-subrepo-operations.md`).

---

## 9. Data Flow, Error Handling, and Sequence Diagrams

### 9.1. Full-Harness End-to-End Change Lifecycle

```mermaid
sequenceDiagram
    participant Author as "Contributor / @harness-analyst"
    participant Canon as "context/ (Canonical Source)"
    participant Gen as "generate_adapters.py"
    participant Orch as "@orchestrator (Sys2)"
    participant Sys1 as "decide.py (Sys1)"
    participant Hook as "prepare-commit-msg.py"
    participant Sys0 as "Sys0 Pre-Commit & Commit-Msg"
    participant CI as "GitHub Actions"

    Author->>Canon: Edit rule, agent, skill, or workflow YAML
    Author->>Gen: Run generate_adapters.py
    Gen-->>Author: Update only modified runtime projections
    Orch->>Sys1: Evaluate gate rubric (prune / fitness / review-gate)
    Sys1-->>Orch: JSON verdict + append decision-log.jsonl
    Orch->>Hook: git commit (Agent-Session trailer)
    Hook-->>Orch: Inject tool=, model=, tokens=, decisions=
    Orch->>Sys0: Run adapter_drift, agent_definitions, secrets, workspace_conventions
    Sys0-->>CI: Exit 0 -> verified commit pushed
    CI->>CI: Run pytest, subrepo_freshness, and post-merge subrepo push
```


### 9.2. `Sys1` Telemetry and Error-Handling Flow

```mermaid
flowchart TD
    Call["Orchestrator or Hook invokes decide.py"] --> Mode{"Resolve decision-mode"}
    Mode -->|"off"| Sys2["Route to Sys2 IDE Agent"]
    Mode -->|"system-one"| Protected{"Sys0 protected-paths matched?"}
    Protected -->|"Yes"| Sys2
    Protected -->|"No"| Invoke["Invoke DecisionProvider SDK"]
    Invoke -->|"HTTP 200 + Valid Schema"| LogOK["Append decision-log.jsonl"]
    LogOK --> Conf{"Confidence >= Gate Threshold?"}
    Conf -->|"Yes"| Verdict["Return short-circuit / narrow / pass"]
    Conf -->|"No"| Sys2
    Invoke -->|"Transient: 429 / 5xx / Timeout"| Retry{"Attempts < 3?"}
    Retry -->|"Yes"| Backoff["Exponential Backoff (0.5s, 1.5s, 3.5s)"]
    Backoff --> Invoke
    Retry -->|"No"| Degrade["Surface Error + Append degraded record"]
    Invoke -->|"Hard Fault: 401 / 402 / Invalid Schema"| Degrade
    Degrade --> Handoff["Orchestrator logs error in HANDOFF.md"]
    Handoff --> Repeat{"Repeated Failure?"}
    Repeat -->|"Yes"| Escalate["Raise Escalation to Human Operator"]
    Repeat -->|"No"| Sys2
    LogOK -.->|"On git commit"| Hook["prepare-commit-msg.py (.git/.decisions-watermark.json)"]
    Degrade -.->|"On git commit"| Hook
    Hook --> Trailer["Agent-Session: ... decisions=N/$X.XXX[/degraded]"]
```


### 9.3. `Sys1` Happy Path Sequence

```mermaid
sequenceDiagram
    participant Orch as "@orchestrator"
    participant CLI as "decide.py"
    participant Mode as "mode.py"
    participant LUT as "config.py (models.yaml)"
    participant Prov as "OpenRouterProvider (OpenAI SDK)"
    participant Log as "telemetry.py (decision-log.jsonl)"

    Orch->>CLI: decide.py evaluate --gate review-gate --build-gate tasks-review --input payload.json
    CLI->>Mode: resolve_mode(cli_args, branch, repo_root)
    Mode-->>CLI: ResolvedMode(decision_mode="system-one", provider="openrouter")
    CLI->>LUT: get_provider_config("openrouter") + get_gate_config("tasks-review")
    LUT-->>CLI: base-url, model-slug, threshold=0.90, protected-paths
    CLI->>CLI: Check Sys0 protected-paths against touched files
    CLI->>Prov: invoke(DecisionRequest, timeout=10s, max_tokens=1000)
    Prov-->>CLI: DecisionResponse(verdict="pass", confidence=0.94, spend_usd=0.0003)
    CLI->>Log: append_record(outcome="short-circuit", confidence=0.94, spend_usd=0.0003)
    CLI-->>Orch: stdout JSON {action: "short-circuit", confidence: 0.94, ...} (exit 0)
```


### 9.4. `Sys1` Fault Path Sequence (Transient Backoff and Hard 402 Surfacing)

```mermaid
sequenceDiagram
    participant Orch as "@orchestrator"
    participant CLI as "decide.py"
    participant Prov as "OpenRouterProvider (OpenAI SDK)"
    participant Log as "telemetry.py (decision-log.jsonl)"
    participant Handoff as "artefacts/build/HANDOFF.md"

    Note over CLI,Prov: Case A: Transient 429 / 5xx -> bounded exponential backoff (3 attempts)
    Orch->>CLI: decide.py evaluate --gate triage ...
    CLI->>Prov: invoke() attempt 1
    Prov-->>CLI: HTTP 429 Too Many Requests
    CLI->>Prov: backoff 0.5s -> invoke() attempt 2
    Prov-->>CLI: HTTP 200 OK
    CLI->>Log: append_record(outcome="pass", ...)
    CLI-->>Orch: stdout JSON {action: "pass", ...} (exit 0)

    Note over CLI,Prov: Case B: Hard 401 / 402 -> immediate surface, zero retries
    Orch->>CLI: decide.py evaluate --gate review-gate ...
    CLI->>Prov: invoke()
    Prov-->>CLI: HTTP 402 ("Insufficient credits on OpenRouter account")
    CLI->>Log: append_record(outcome="degraded", http_status=402, spend_usd=0.0)
    CLI-->>Orch: stderr + stdout JSON {action: "escalate-ide", degraded: true, http-status: 402, error-message: "..."} (exit 0)
    Orch->>Handoff: Record error + Sys2 fallback (escalate to human on repeated failure)
```


### 9.5. Commit-Time Watermark Rollup Sequence

```mermaid
sequenceDiagram
    participant Git as "git commit"
    participant Hook as "prepare-commit-msg.py"
    participant WM as ".git/.decisions-watermark.json"
    participant Log as "decision-log.jsonl"
    participant Val as "workspace_conventions.py"

    Git->>Hook: prepare-commit-msg COMMIT_EDITMSG
    Hook->>WM: read_watermark()
    WM-->>Hook: {byte_offset: 1024}
    Hook->>Log: seek(1024) and read new JSONL records
    Log-->>Hook: 3 records, sum(spend-usd)=0.001, any_degraded=True
    Hook->>Hook: Format "decisions=3/$0.001/degraded"
    Hook->>Git: Append decisions=3/$0.001/degraded to Agent-Session trailer
    Hook->>WM: write_watermark({byte_offset: new_offset})
    Git->>Val: commit-msg COMMIT_EDITMSG
    Val->>Val: Match AGENT_SESSION_PATTERN
    Val-->>Git: Exit 0 (valid) or Exit 1 (malformed trailer)
```


---

## 10. Data Architecture and Portability

### 10.1. Storage Split Rule

| Store | Location | Git Status | Owner | Data Characteristics |
| :--- | :--- | :--- | :--- | :--- |
| Canonical Framework Core | `context/` (`rules/`, `standards/`, `skills/`, `agents/`, `workflows/`, `templates/`, `persona/`, `models.yaml`, `scripts/`, `docs/`) | Tracked (`git-subrepo`) | Framework maintainers | Vendor-agnostic rules, standards, workflows, agents, `Sys0`/`Sys1` scripts, and co-located rubrics |
| Typesetting Engine (Optional) | `typst/` | Tracked (`git-subrepo`) | Typst maintainers | Document typesetting templates and build tooling cloned/pruned by `init.sh` |
| Project Default Config | `.agent-targets`, `.env.template`, `pyproject.toml`, `.pre-commit-config.yaml`, `init.sh` | Tracked (project root) | `init.sh` / Developer | Target runtimes, default `decision-engine` and `decision-mode`, blank key template, system-dependency manifest |
| Derived Runtime Projections | `AGENTS.md`, `GEMINI.md`, `CLAUDE.md`, `CLINE.md`, `.agents/skills/`, `.claude/prompts/`, `.clinerules/`, `.cline/skills/`, `.github/`, `.openai/` | Gitignored in downstream projects (`IGNORED_BLOCK`); verified by `adapter_drift.py` | `generate_adapters.py` | Deterministic compiled projections derived solely from `context/` |
| Local Credentials | `.env`, `secrets/*.json` | Gitignored | Developer workstation | Real API keys (`OPENROUTER_API_KEY`, etc.) and service accounts; never staged or committed |
| Durable Session and Telemetry | `artefacts/build/HANDOFF.md`, `tasks-{branch}.md`, `metrics/session-log.jsonl`, `metrics/decision-log.jsonl`, `interruptions/{task-id}.jsonl` | Tracked (project root) | `@orchestrator`, `decide.py`, specialist agents | Compaction-durable state, append-only JSONL audit logs |
| Ephemeral Hook Cursors | `.git/.decisions-watermark.json`, `.git/.tokens-watermark-*.json` | Untracked (inside `.git/`) | `prepare-commit-msg.py` | Local byte-offset and index watermarks for commit telemetry deltas |

### 10.2. `git-subrepo` Boundary and Cross-Repo Symlink (`OQ-006`)

Files inside `context/` travel bi-directionally to downstream projects via `git subrepo pull/push context`, while root files (`init.sh`, `.agent-targets`, `.env.template`, `pyproject.toml`, `README.md`) belong to each project repository. Everything under `context/scripts/decisions/` operates safely even in downstream repos that have not re-run `init.sh` (legacy bare `.agent-targets` or absent `.env`), defaulting cleanly to `decision-mode=off`.

`context/docs/rhythm-of-delivery.md` resolves via in-repo symlink (`../../../rhythm-of-delivery/docs/drafts/rhythm-of-delivery.md`) and is updated alongside `context/docs/agentic-framework.md` and `context/docs/agentic-framework-reference.md` for `REQ-DOC-002`.

---

## 11. Requirement-to-Component Traceability

| Requirement / Decision | Primary Component(s) | Verification Mechanism |
| :--- | :--- | :--- |
| `REQ-DEC-001`, `OQ-001` | `context/models.yaml`, `context/scripts/decisions/config.py`, `decide.py` | Unit tests verifying YAML LUT resolution and fallback constant LUT |
| `REQ-DEC-002` | `context/scripts/decisions/providers/{openrouter,typesafe,local,noop}.py` | Official SDK adapter unit tests against mock fixtures per provider |
| `REQ-DEC-003` | `context/workflows/*.yaml` | Zero `*-jev.yaml` check; `adapter_drift.py` |
| `REQ-DEC-004` | `context/scripts/decisions/mode.py` | 16-case precedence truth-table unit test suite |
| `REQ-DEC-005` | `.agent-targets`, `init.sh`, `generate_adapters.py`, `mode.py` | Parser unit tests for `key=value` and legacy bare lines |
| `REQ-DEC-006` | `context/workflows/agents-md.yaml`, `generate_adapters.py`, `agents_md.py` | `generate_adapters.py` determinism + `adapter_drift.py` exit `0` |
| `REQ-RES-001`..`003`, `OQ-002` | `context/scripts/decisions/decide.py`, `telemetry.py`, `@orchestrator` (`HANDOFF.md`) | Transient backoff tests (`429`/`5xx`/timeout) + hard-fault immediate surfacing (`401`/`402`/bad JSON) + `Sys2` escalation |
| `REQ-RES-004`, `OQ-005` | Workflow YAML DoD + `context/skills/system-one-decisions.md` + `HANDOFF.md` | Orchestrator DoD compliance check confirming `decision-mode=off` logs rationale and completes `Sys2` review |
| `REQ-TEL-001` | `context/scripts/decisions/telemetry.py`, `workspace_conventions.py` | JSONL schema validation across pass, escalate, short-circuit, block, degraded |
| `REQ-TEL-002`, `REQ-TEL-003`, `OQ-003` | `context/scripts/prepare-commit-msg.py`, `workspace_conventions.py` | Hook and `commit-msg` validator tests for omitted, healthy, degraded, and malformed `decisions=` tokens |
| `REQ-TEL-004` | `context/skills/tokenomics-audit.md`, `@harness-analyst` | Report schema and ROI calculation verification |
| `REQ-UC1-001`..`003` | `context/scripts/decisions/gates/{prune,fitness,triage}.py` + co-located `*-rubric.yaml` | Unit tests with fixture standards, heuristics `H1`–`H8`, and duplicate stack traces |
| `REQ-UC2-001`..`003`, `OQ-004` | `context/models.yaml` (`gates`, `protected-paths`), `gates/{review_gate,derive_drift}.py` | Threshold, `Sys0` protected-path glob, and `narrow-only` unit tests |
| `REQ-UC3-001`..`003`, `OQ-005` | `context/scripts/decisions/gates/{compliance,safety}.py`, `system-one-decisions.md` | Adversarial fixture tests + offline advisory fallback verification |
| `REQ-FIX-001`, `REQ-FIX-002` | `context/rules/secrets.md`, `context/scripts/validators/secrets.py`, `env_loader.py` | Gitignored `.env` pass, `git add -f .env` fail, `env -i` subshell load + redaction |
| `REQ-FIX-003`, `REQ-FIX-004` | `init.sh`, `decide.py preflight`, `.env.template` | `--help`, `-y`, missing key, and mock `HTTP 402` interactive/non-interactive tests |
| `REQ-DOC-001`, `REQ-DOC-002`, `OQ-006` | Operational READMEs + `context/docs/{agentic-framework,agentic-framework-reference,rhythm-of-delivery}.md` | `framework_docs_staleness.py`, `tech_writing.py`, `verify_typst_formatting.py` |

---

## 12. Troubleshooting

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `adapter_drift.py` fails with `MODIFIED` or `ORPHANED` | Derived projection (`CLAUDE.md`, `CLINE.md`, `.agents/skills/`, etc.) was edited directly or a canonical file was renamed/deleted | Revert manual edits to projections, apply changes inside `context/`, and run `uv run python context/scripts/generators/generate_adapters.py`. |
| `framework_docs_staleness.py` blocks commit touching `context/` | `context/docs/agentic-framework-reference.md` was not updated or staged alongside `context/` edits | Update `context/docs/agentic-framework-reference.md` (and `agentic-framework.md` if needed) or add `[docs-ok]` in the commit message when no doc change applies. |
| `git subrepo` fails with Bash version error on macOS | Non-login subshell invoked `/bin/bash` (v3.2) instead of Homebrew Bash 5+ | Prefix every subrepo command with `PATH="/opt/homebrew/bin:/usr/local/bin:$PATH" git subrepo ...`. |
| `verify_typst_formatting.py` fails on Markdown file | Missing `---` before `## `, fewer than 2 blank lines after `mermaid` fence, or 3+ inline numbered steps in a Process/Flow/Workflow/Sequence section | Run `uv run python context/scripts/validators/verify_typst_formatting.py --fix <file>` for spacing/rules, or convert inline numbered steps to a Mermaid diagram. |
| `prepare-commit-msg` writes `tokens=error(...)` on `Agent-Session:` | No active session matched `repo_root`, or runtime log schema drifted (`codex_extractor_not_configured`, `antigravity_schema_drift`, etc.) | Verify a session exists for the repository path and check `context/scripts/tests/test_runtime_telemetry.py` against local runtime logs. |
| `decide.py` returns `HTTP 402` (`Insufficient credits`) and routes to `Sys2` | OpenRouter or TypeSafe account balance is exhausted | Top up credits on the provider dashboard, or set `decision-mode=off` in `.agent-targets` (or `tasks-{branch}.md` with rationale in `HANDOFF.md`) until topped up. |
| `decide.py` returns `HTTP 401` (`Unauthorized`) in an agent subshell even though `.env` has `OPENROUTER_API_KEY` | Typo in key name, expired key, or `.env` located outside repository root | Run `uv run python context/scripts/decisions/decide.py preflight --provider openrouter` from the repo root; verify `OPENROUTER_API_KEY` in repo-root `.env` and regenerate the key if revoked. |
| `decide.py` retries 3 times on `HTTP 429` or `5xx` and escalates to `Sys2` | Upstream provider rate limit or transient outage | No immediate action required for a single turn (`Sys2` handles the gate). If failures repeat across consecutive turns, follow the orchestrator's escalation to switch `decision-mode=off` or select `provider=local`. |
| `secrets.py` fails on `.env` during `git commit` | `.env` was accidentally staged or tracked via `git add -f .env` | Run `git rm --cached .env`, confirm `.env` is listed in `.gitignore`, and re-run `uv run python context/scripts/validators/secrets.py`. |
| `prepare-commit-msg` omits `decisions=` from `Agent-Session:` | Either `0` `Sys1` calls occurred since the last commit, or `.git/.decisions-watermark.json` already passed the end of `decision-log.jsonl` | Confirm `artefacts/build/metrics/decision-log.jsonl` has new lines since the last commit; check `decide.py status` to confirm `decision-mode=system-one` is active. |
| `workspace_conventions.py commit-msg` rejects `decisions=` trailer | Manual edit broke the `decisions=<calls>/$<usd>[/degraded]` grammar | Remove the hand-typed `decisions=` token and let `prepare-commit-msg.py` populate it automatically from `decision-log.jsonl`. |
| Phase 2 `review-gate` always escalates to full `Sys2` panel despite high confidence | Modified files match a `Sys0` glob under `tiers.decision.protected-paths` in `context/models.yaml` | Expected behaviour for protected surfaces (migrations, auth, security, `openapi.yaml`, validators). Review via the full `Sys2` panel; do not weaken `protected-paths` to bypass review. |
| `generate_adapters.py` ignores or errors on `.agent-targets` | Outdated downstream `context/` checkout reading `key=value` `.agent-targets` | Run `git subrepo pull context` (or `./init.sh`) so `generate_adapters.py` includes the `runtimes=...` / `decision-engine=...` parser. |

---

## Related Documents

- **Canonical Context Guide**: `context/README.md`
- **Validator Reference**: `context/scripts/validators/README.md`
- **Framework Reference Manual**: `context/docs/agentic-framework-reference.md`
- **Product Requirements**: `artefacts/product/requirements-harness.md`
- **Resolved Open Questions**: `artefacts/product/open-questions-harness.md`
- **Discovery Notes**: `artefacts/product/discovery-notes-harness.md`
- **User Stories**: `artefacts/product/user-stories-harness.md`
- **Architecture Decisions**: `artefacts/architecture/architecture-decision-harness.md`
- **Model Lookup Table**: `context/models.yaml`
