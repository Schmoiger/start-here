# Agent Harness

A portable agentic orchestration harness designed to optimise each side of the Agentic Software Development Lifecycle (ADLC) Iron Triangle — **Autonomy**, **Tokenomics**, and **Intent** — across AI coding runtimes.

---

## For Agents

- **Bootstrap & Refresh**: `./init.sh` is a 20-line shim delegating verbatim to `context/scripts/setup/init_repo.py` (never edit projections by hand; edit canonical files in `context/` and regenerate).
- **Local Config**: `.agent-targets` stores active `runtimes=`, `decision-engine=`, and `decision-mode=`. Local workstation secrets live in gitignored `.env` (seeded from `.env.template`).

### Next Context Indexes

| Index | What It Covers |
| :--- | :--- |
| [AGENTS.md](AGENTS.md) | Session intake, workflow selection, and runtime entry point |
| [context/README.md](context/README.md) | Canonical agents, rules, standards, skills, workflows, templates, and model LUT |
| [context/scripts/README.md](context/scripts/README.md) | `init_repo.py`, `Sys0` validators, adapter generators, `Sys1` decision CLI, and git/PR scripts |
| [artefacts/README.md](artefacts/README.md) | Product specs, architecture docs, build tasks/handoffs, and test results |

---

## For Humans

### Why This Harness Exists

This repository is an engineering harness for choosing and optimising which side of the ADLC **Iron Triangle** matters most for a given task — **Autonomy** (how long agents run safely), **Tokenomics** (putting the right tokens and models on the right work), and **Intent** (preserving requirements through deterministic `Sys0`, calibrated `Sys1`, and semantic `Sys2` gates).

### Prerequisites

- `git`, `git-subrepo`, and `uv`
- Seed local secrets once from the template: `cp .env.template .env` (never committed; `.envrc` loads it automatically if you use `direnv`, and agent subshells load it directly via `env_loader.py`)

### Using `./init.sh`

`./init.sh` bootstraps a new project seeded from `start-here`, refreshes an existing repository, and wraps `git subrepo` sync workflows:

| Switch | Short | Description |
| :--- | :--- | :--- |
| `--project name <name>` | `-p n <name>` | Set project name in `pyproject.toml` and `README.md` |
| `--project desc <desc>` | `-p d <desc>` | Set project description |
| `--decision engine <eng>` | `-d e <eng>` | Set `Sys1` engine (`openrouter`, `typesafe`, `local`, `off`) |
| `--decision mode <mode>` | `-d m <mode>` | Set `decision-mode` (`system-one`, `off`) |
| `--subrepo <name>` | `-s <name>` | Enable/clone a subrepo (`context`, `typst`) |
| `--subrepo prune <name>` | `-s p <name>` | Remove a subrepo |
| `--subrepo down [name]` | `-s d [name]` | Pull configured subrepo(s) downstream and regenerate adapters |
| `--subrepo up [name]` | `-s u [name]` | Verify drift & tests, then push subrepo changes upstream |
| `--runtime <targets>` | `-r <targets>` | Target runtimes (`all` or comma-separated `gemini,claude,cline,github,openai`) |
| `--git-remote <url>` | `-u <url>` | Set `origin` git remote URL |
| `--yolo` | `-y` | Non-interactive defaults (subrepos: `context,typst`; runtimes: `cline,gemini`) |
| `--dry-run` | `-n` | Preview planned actions/paths and run read-only API pre-flight without writing to disk |
| `--help` | `-h` | Show full usage help |

**Common workflows:**

```bash
./init.sh                                     # Interactive setup (or refresh/push/reconfigure menu in existing repos)
./init.sh -y                                  # Non-interactive defaults (context + typst, cline + gemini)
./init.sh -s d                                # Pull latest subrepos downstream and regenerate runtime projections
./init.sh -s u                                # Verify drift & tests, then push local subrepo improvements upstream
./init.sh -n                                  # Dry-run inventory + derived API/balance pre-flight check
./init.sh -p n my-app -d e openrouter -d m system-one -y
```

#### Bootstrap Workflows

How you use `./init.sh` depends on the state of the repository:

1. **Fresh repository (no `context/` directory yet)**
   - Copy `init.sh` into the repository root (and commit it if you want a clean working tree afterwards).
   - Run `./init.sh` (or `./init.sh -y` for defaults).
   - Because `context/` does not exist, `init.sh` runs `git subrepo clone https://github.com/Schmoiger/agents-framework.git context -b main` and then executes `context/scripts/setup/init_repo.py` to project configs, hooks, and subrepos.

2. **Repository already has a valid `context/` subrepo (with `context/.gitrepo`)**
   - If `context/` already has `context/scripts/setup/init_repo.py`, pull the latest subrepo updates via:
     ```bash
     ./init.sh -s down context
     ```
     (or `./init.sh -s d`, which pulls configured subrepos down from upstream before running setup).
   - If `context/` is an older `git-subrepo` checkout without `init_repo.py`, commit `init.sh` first so `git status` is clean, then run `./init.sh` and answer `y` to `Pull latest context/ subrepo now?`.

3. **Repairing a repository with a legacy or broken `context/` (no `.gitrepo`, or a copied `.gitrepo`)**
   - `init.sh` cannot overwrite a non-subrepo `context/` directory in place. To repair it:
     1. Commit `init.sh` (if you copied or updated it) so your working tree is clean.
     2. Remove the old `context/` directory and commit the removal (if an old `commit-msg` hook fails because `context/` was just removed, use `--no-verify` for that intermediate commit):
        ```bash
        git rm -rf context && rm -rf context
        git commit --no-verify -m "chore(context): remove old context before subrepo clone"
        ```
     3. Run `./init.sh`. Since `context/` no longer exists, `init.sh` clones `agents-framework.git` into `context/` via `git subrepo clone` and runs `init_repo.py`.
   - **Note**: If the repository still has an old `.pre-commit-config.yaml` pointing to a deleted validator path, `git subrepo clone` may fail on its final `git commit` step. In that case, commit the staged `context/` with `git commit --no-verify`, then re-run `./init.sh` so `init_repo.py` updates `.pre-commit-config.yaml`.

### Further Reading

- [Context Directory Guide](context/README.md) — Complete inventory of agents, standards, rules, skills, and workflows
- [Hive Mind: Designing a Harness for the Agentic SDLC](context/docs/agentic-framework.md) — The Iron Triangle and architectural rationale
- [Hive Mind: Framework Reference](context/docs/agentic-framework-reference.md) — Phase-by-phase workflow, validator, and telemetry reference

## Agent Harness

### Quickstart

A portable agentic orchestration harness designed to optimise each side of the Agentic Software Development Lifecycle (ADLC) Iron Triangle — **Autonomy**, **Tokenomics**, and **Intent** — across AI coding runtimes.

#### For Agents

- **Bootstrap & Refresh**: `./init.sh` is a 20-line shim delegating verbatim to `context/scripts/setup/init_repo.py` (never edit projections by hand; edit canonical files in `context/` and regenerate).
- **Local Config**: `.agent-targets` stores active `runtimes=`, `decision-engine=`, and `decision-mode=`. Local workstation secrets live in gitignored `.env` (seeded from `.env.template`).

##### Next Context Indexes

| Index | What It Covers |
| :--- | :--- |
| [AGENTS.md](AGENTS.md) | Session intake, workflow selection, and runtime entry point |
| [context/README.md](context/README.md) | Canonical agents, rules, standards, skills, workflows, templates, and model LUT |
| [context/scripts/README.md](context/scripts/README.md) | `init_repo.py`, `Sys0` validators, adapter generators, `Sys1` decision CLI, and git/PR scripts |
| [artefacts/README.md](artefacts/README.md) | Product specs, architecture docs, build tasks/handoffs, and test results |

#### For Humans

##### Why This Harness Exists

This repository is an engineering harness for choosing and optimising which side of the ADLC **Iron Triangle** matters most for a given task — **Autonomy** (how long agents run safely), **Tokenomics** (putting the right tokens and models on the right work), and **Intent** (preserving requirements through deterministic `Sys0`, calibrated `Sys1`, and semantic `Sys2` gates).

##### Prerequisites

- `git`, `git-subrepo`, and `uv`
- Seed local secrets once from the template: `cp .env.template .env` (never committed; `.envrc` loads it automatically if you use `direnv`, and agent subshells load it directly via `env_loader.py`)

##### Using `./init.sh`

`./init.sh` bootstraps a new project seeded from `start-here`, refreshes an existing repository, and wraps `git subrepo` sync workflows:

| Switch | Short | Description |
| :--- | :--- | :--- |
| `--project name <name>` | `-p n <name>` | Set project name in `pyproject.toml` and `README.md` |
| `--project desc <desc>` | `-p d <desc>` | Set project description |
| `--decision engine <eng>` | `-d e <eng>` | Set `Sys1` engine (`openrouter[:jev|gemini|haiku]`, `agy[:gemini]`, `typesafe`, `local`, `off`) |
| `--decision mode <mode>` | `-d m <mode>` | Set `decision-mode` (`system-one`, `off`) |
| `--subrepo <name>` | `-s <name>` | Enable/clone a subrepo (`context`, `typst`) |
| `--subrepo prune <name>` | `-s p <name>` | Remove a subrepo |
| `--subrepo down [name]` | `-s d [name]` | Pull configured subrepo(s) downstream and regenerate adapters |
| `--subrepo up [name]` | `-s u [name]` | Verify drift & tests, then push subrepo changes upstream |
| `--runtime <targets>` | `-r <targets>` | Target runtimes (`all` or comma-separated `gemini,claude,cline,github,openai`) |
| `--git-remote <url>` | `-u <url>` | Set `origin` git remote URL |
| `--yolo` | `-y` | Non-interactive defaults (subrepos: `context,typst`; runtimes: `cline,gemini`) |
| `--dry-run` | `-n` | Preview planned actions/paths and run read-only API pre-flight without writing to disk |
| `--help` | `-h` | Show full usage help |

**Common workflows:**

```bash
./init.sh                                     # Interactive setup (or refresh/push/reconfigure menu in existing repos)
./init.sh -y                                  # Non-interactive defaults (context + typst, cline + gemini)
./init.sh -s d                                # Pull latest subrepos downstream and regenerate runtime projections
./init.sh -s u                                # Verify drift & tests, then push local subrepo improvements upstream
./init.sh -n                                  # Dry-run inventory + derived API/balance pre-flight check
./init.sh -p n my-app -d e openrouter -d m system-one -y
```

##### Bootstrap Workflows

How you use `./init.sh` depends on the state of the repository:

1. **Fresh repository (no `context/` directory yet)**
   - Copy `init.sh` into the repository root (and commit it if you want a clean working tree afterwards).
   - Run `./init.sh` (or `./init.sh -y` for defaults).
   - Because `context/` does not exist, `init.sh` runs `git subrepo clone https://github.com/Schmoiger/agents-framework.git context -b main` and then executes `context/scripts/setup/init_repo.py` to project configs, hooks, and subrepos.

2. **Repository already has a valid `context/` subrepo (with `context/.gitrepo`)**
   - If `context/` already has `context/scripts/setup/init_repo.py`, pull the latest subrepo updates via:
     ```bash
     ./init.sh -s down context
     ```
     (or `./init.sh -s d`, which pulls configured subrepos down from upstream before running setup).
   - If `context/` is an older `git-subrepo` checkout without `init_repo.py`, commit `init.sh` first so `git status` is clean, then run `./init.sh` and answer `y` to `Pull latest context/ subrepo now?`.

3. **Repairing a repository with a legacy or broken `context/` (no `.gitrepo`, or a copied `.gitrepo`)**
   - `init.sh` cannot overwrite a non-subrepo `context/` directory in place. To repair it:
     1. Commit `init.sh` (if you copied or updated it) so your working tree is clean.
     2. Remove the old `context/` directory and commit the removal (if an old `commit-msg` hook fails because `context/` was just removed, use `--no-verify` for that intermediate commit):
        ```bash
        git rm -rf context && rm -rf context
        git commit --no-verify -m "chore(context): remove old context before subrepo clone"
        ```
     3. Run `./init.sh`. Since `context/` no longer exists, `init.sh` clones `agents-framework.git` into `context/` via `git subrepo clone` and runs `init_repo.py`.
   - **Note**: If the repository still has an old `.pre-commit-config.yaml` pointing to a deleted validator path, `git subrepo clone` may fail on its final `git commit` step. In that case, commit the staged `context/` with `git commit --no-verify`, then re-run `./init.sh` so `init_repo.py` updates `.pre-commit-config.yaml`.

##### Further Reading

- [Context Directory Guide](context/README.md) — Complete inventory of agents, standards, rules, skills, and workflows
- [Hive Mind: Designing a Harness for the Agentic SDLC](context/docs/agentic-framework.md) — The Iron Triangle and architectural rationale
- [Hive Mind: Framework Reference](context/docs/agentic-framework-reference.md) — Phase-by-phase workflow, validator, and telemetry reference