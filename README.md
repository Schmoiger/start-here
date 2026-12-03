# Agent Harness

Agentic Orchestration Harness runtime adapter generator and drift validator

---

## Quick Deployment

### 0. Environment Variables (`.env` + `direnv`)

`.env` is **not committed to Git**: `.gitignore` ignores `.env` and `.env.*`, and only re-admits `.env.template`. A fresh clone therefore has no environment configuration at all. Copy it across from a local `start-here` checkout:

```bash
cp /path/to/local/start-here/.env .env
```

If you do not have a local checkout to copy from, seed it from the committed template and populate the values (including `OPENROUTER_API_KEY` if you enable `System-One` (`Sys1`) decision gates with OpenRouter):

```bash
cp .env.template .env
```

`direnv` loads `.env` into your shell automatically whenever you `cd` into the repository (see [Environment Variables (`direnv`)](#environment-variables-direnv) for the one-time `direnv allow` setup). Non-interactive agent subshells where `direnv` has not run load missing keys directly from the repository-root `.env` via `context/scripts/decisions/env_loader.py` and `init.sh`. `secrets.py` permits gitignored local `.env` files and committed `.env.template` placeholders while rejecting any git-tracked or staged `.env` file.

### 1. One-Step Initialisation & Refresh (`init.sh`)

When seeding a new project from `start-here` or freshening the current repository:

```bash
./init.sh
```

`init.sh` interactively:
- Prompts for project metadata (`pyproject.toml` name/description)
- Configures target AI coding runtimes (Gemini/Antigravity, Claude Code, Cline, GitHub Copilot, OpenAI/Codex) and prunes unselected projections
- Configures the `Sys1` decision engine (`openrouter`, `typesafe`, `local`, or `off`) and `decision-mode` (`system-one` or `off`) in `.agent-targets`
- Runs `decide.py preflight` when `decision-mode=system-one` is active (verifying `.env` keys, endpoint reachability, and credits, with interactive recovery or `-y` fallback)
- Syncs or clones standard subrepositories (`context/`, and optionally `typst/` for PDF typesetting)
- Regenerates adapter projections and updates lockfiles (`uv.lock`)
- Sets up `.pre-commit-config.yaml` and activates git hooks

You can also run non-interactively with CLI flags:

```bash
# Non-interactive with all defaults
./init.sh -y

# Configure specific runtimes with Typst
./init.sh -r claude,gemini -t -y

# Enable System-One decision gates with OpenRouter
./init.sh --decision-engine openrouter --decision-mode system-one -y

# Keep decision-mode=system-one in .agent-targets even if pre-flight fails offline
./init.sh --decision-engine openrouter --decision-mode system-one --offline-ok -y

# View all options
./init.sh -h
```

### 1a. Target & Decision Configuration (`.agent-targets` & `Sys1`)

`init.sh` writes `kebab-case` `key=value` entries to `.agent-targets`:

```ini
# Target AI coding runtimes and decision engine configured by init.sh
runtimes=cline
decision-engine=openrouter
decision-mode=system-one
```

Legacy bare runtime lines (such as `cline`) continue to parse as `runtimes=cline` with `decision-mode=off`. At runtime, `context/scripts/decisions/mode.py` (or `uv run python context/scripts/decisions/decide.py status`) resolves `{decision-mode}` across four precedence levels:

1. CLI flags (`--decision-mode` / `--provider`) or environment variables (`DECISION_MODE` / `DECISION_ENGINE`)
2. Branch override in `artefacts/build/tasks-{branch}.md` (`Decision-Mode: <system-one|off>`) or `artefacts/build/HANDOFF.md` (`**Decision-Mode**: <system-one|off>`)
3. Repository default `decision-mode=` and `decision-engine=` in `.agent-targets`
4. Safe fallback (`decision-mode=off`, `provider=noop`)

Verify configuration or troubleshoot `Sys1` faults with:

```bash
uv run python context/scripts/decisions/decide.py status
uv run python context/scripts/decisions/decide.py preflight --provider openrouter
```

- **Missing key / `HTTP 401` / `HTTP 402`**: `decide.py` surfaces the redacted upstream error immediately without retrying and routes evaluation to `Sys2`. Populate `OPENROUTER_API_KEY` in `.env`, top up provider credits, or switch to `decision-mode=off` (`init.sh --decision-engine off -y`).
- **Transient `HTTP 429` / `5xx` / timeouts**: `decide.py` retries up to 3 attempts with bounded exponential backoff (`0.5s`, `1.5s`, capped at `10.0s`) before failing over cleanly to `Sys2`. Repeated consecutive failures are logged in `artefacts/build/HANDOFF.md` and escalated to the human.
- **Tracked `.env` failure in `secrets.py`**: Run `git rm --cached .env`, confirm `.env` is listed in `.gitignore`, and re-run `uv run python context/scripts/validators/secrets.py`.

### 2. Manual Setup (Alternative)

If you prefer manual file copying instead of using `init.sh`:

```bash
# Copy context directory and orchestration guide
cp -r context/ /path/to/your-project/context/
cp CLAUDE.md /path/to/your-project/CLAUDE.md
cp AGENTS.md /path/to/your-project/AGENTS.md
```

### 2a. Configure MCP (Optional)

```bash
# Claude Code CLI
cp context/mcp/mcp.json ~/.claude/mcp.json

# Claude Desktop
# macOS: ~/Library/Application Support/Claude/claude_desktop_config.json
# Windows: %APPDATA%\Claude\claude_desktop_config.json
# Linux: ~/.config/Claude/claude_desktop_config.json

# Cursor IDE
cp context/mcp/mcp.json /path/to/your-project/.mcp.json
```

### 3. Generate Runtime Adapters

```bash
cd /path/to/your-project
# Smart update all projections (Gemini, Claude Code, Copilot, Codex)
uv run python context/scripts/generators/generate_adapters.py

# Or generate for a specific runtime
uv run python context/scripts/generators/generate_adapters.py -t claude
```

### 4. Create Artefacts Structure

```bash
mkdir -p artefacts/{product,architecture,design,build,test-results,shared}
mkdir -p artefacts/shared/{handoffs,fixtures,mocks}
```

---

## Environment Variables (`direnv`)

Environment variables are loaded into any interactive terminal with [`direnv`](https://direnv.net/). The committed `.envrc` contains only two directives:

```bash
layout uv   # ensure .venv exists and is on PATH (runs uv sync --frozen)
dotenv      # load ./.env into the shell environment
```

On entering the repository, `direnv` evaluates `.envrc`, exports every key in `.env` (`UPSTREAM_PUSH_TOKEN`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_PASSWORD`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, …) and puts the project virtualenv on `PATH`. On leaving, it unloads them again, so neighbouring projects and global shells are unaffected:

```
direnv: loading ~/Repos/start-here/.envrc
direnv: export +ANTHROPIC_API_KEY +GEMINI_API_KEY +OPENAI_API_KEY +OPENROUTER_API_KEY +SUPABASE_URL ...
```

Because `.env` is git-ignored, this file is the only thing that ever lands in version control (secrets stay local). `.env.template` documents the expected keys; see step 0 of [Quick Deployment](#0-environment-variables-envdiren). Non-interactive agent subshells where `direnv` is inactive fall back to reading missing keys directly from the repository-root `.env` via `context/scripts/decisions/env_loader.py` and `init.sh`.

### One-time setup

```bash
# Install direnv (macOS)
brew install direnv

# Wire up the shell hook — zsh shown; bash/fish hooks: https://direnv.net/docs/hook.html
echo 'eval "$(direnv hook zsh)"' >> ~/.zshrc
exec zsh
```

```bash
# From the repository root: trust .envrc once (repeat whenever .envrc changes)
direnv allow
```

Without the hook, `.envrc` is never evaluated and no variables are exported. Without `direnv allow`, direnv refuses to run the file and prints a blocked-status warning.

### Verifying and troubleshooting

```bash
direnv status            # shows allow status, loaded .envrc, and .env location
echo "$SUPABASE_URL"     # should print your local value, not an empty string
direnv reload            # re-apply after editing .env or .envrc
direnv deny              # revoke trust if you need to inspect .envrc changes
```

If variables are missing, check that you are in a **new** shell (the `eval` hook only applies to shells started after it was added) and that `.env` actually exists. With `.env` absent, `dotenv` fails the load with `.env at /path/to/.env not found`, so no keys are exported.

`direnv` watches `.env`, `.envrc`, `pyproject.toml`, `uv.lock`, and `.python-version`, so editing any of them reloads the environment on your next prompt (`direnv reload` forces it immediately).

---

## Agent Harness

### Quickstart 

This agent harness contains everything you need to build quality software in any of three DevX modes: dev as collaborator, dev as reviewer, dev as orchestrator.

The harness is sourced into a ```context/``` folder and must be copied into the repo root to allow the LLM runtime to find and use the harness. This is taken care of in the initialisation script.

```bash
./init.sh
```


#### Quick commands

1. Update harness: pull latest version of harness into your repo

```bash
git subrepo pull context
```

2. Smart update: updated local harness with only changed or new files (default)

```bash
uv run python context/scripts/generators/generate_adapters.py
```

3. Push local updates to the harness back upstream

```bash
git subrepo push context
```


#### What's included

- **15 specialised agents** - Product discovery, architecture, coding, ui, review, testing, deployment, harness analysis and (multi-agent) orchestration
- **13 standards** - Coding, testing, architecture, tech stack, documentation, security
- **10 rules** - Enforceable constraints with automated validators
- **10 workflows** - Including build (Detroit TDD), design, derive-spec, prototype, content, deploy, bugfix, full-test, small tasks, and continuous-improvement (incident + retrospective modes)
- **5 runtime adapters** - Antigravity/Gemini, Claude Code, Cline, GitHub Copilot, OpenAI/Codex
- **1 unified generator CLI** - Deterministic compilation with smart change detection and drift prevention
- **System-One (`Sys1`) decision CLI** - Calibrated triage and gating (`context/scripts/decisions/decide.py`) with 1:1 co-located rubrics (`gates/`)


#### Runtime Telemetry & Session Token Tracking

The framework tracks cumulative token consumption directly from the underlying AI development runtimes and appends `Sys1` decision telemetry (`artefacts/build/metrics/decision-log.jsonl`) into `decisions=<calls>/<in>/<out>/$<usd>[/degraded]` on the `Agent-Session:` git trailer. Runtime extraction relies on internal storage patterns because no vendor provides a public, frozen API for local telemetry, so extraction warns rather than blocking commits.


#### Further reading

- **Getting started**: See `context/README.md` - Complete guide for agents and humans
- **Workflow guide**: See `AGENTS.md` / `CLAUDE.md` - Auto-generated orchestration guides
- **Agent reference**: See `context/agents/` - Individual agent definitions
- **Standards**: See `context/standards/` - Coding, testing, tech stack guidance
- **Workflows**: See `context/workflows/` - Structured delivery pipelines (TDD, design, derive-spec, prototype, content, deploy, bugfix, full-test, small-task)
- **System-One decisions**: See `context/skills/system-one-decisions.md` - `Sys1` gate procedure, `decision-mode` precedence, and fault handling
- **Validators**: See `context/scripts/validators/README.md` - Pre-commit consistency validators