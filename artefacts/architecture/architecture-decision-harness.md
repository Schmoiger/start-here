# Architecture Decisions: System-One Decision Engine Integration

Running log of significant technical decisions for the System-One (`Sys1`) Decision Engine Integration into the Agentic Orchestration Harness (branch `feat/system-one`). Format follows `context/standards/doc-standards.md` §4.2: numbered ADR with Date, Status, Context, Decision, and Consequences.

---

## ADR-001: Canonical `context/models.yaml` LUT, Official SDK Adapters, and 1:1 Co-Located Gates

- **Date**: 02/12/2026
- **Status**: Accepted
- **Context**: Integrating TypeSafe Jev (hosted initially behind OpenRouter) into the harness introduces a `Sys1` decision execution path (`REQ-DEC-001`, `REQ-DEC-002`, `REQ-DEC-003`, `OQ-001`). Hardcoding vendor URLs or model slugs across `context/workflows/*.yaml` or `context/agents/*.md`, or duplicating workflows into `*-jev.yaml` forks, would couple the canonical framework to one vendor and violate portability (`NFR-006`). Hand-rolling raw HTTP request/response wrappers adds boilerplate and drifts from provider client conventions, while separating gate scripts from their YAML rubrics in distant folders invites schema drift.
- **Decision**: Route all `Sys1` calls through a single Python package (`context/scripts/decisions/`) with an abstract `DecisionProvider` interface and four concrete adapters (`openrouter`, `typesafe`, `local`, `noop`). Use official Python SDKs (`openai` SDK targeting OpenRouter's OpenAI-compatible base URL and local endpoints, plus the official TypeSafe SDK where functionally equivalent) declared explicitly in `pyproject.toml`. Resolve provider model slugs, endpoints, and confidence thresholds from `tiers.decision` in `context/models.yaml`, backed by a readable fallback constant LUT at the top of `context/scripts/decisions/config.py`. Co-locate each gate script and its rubric 1:1 inside `context/scripts/decisions/gates/` (for example `prune.py` alongside `prune-rubric.yaml`). Maintain one canonical workflow set in `context/workflows/*.yaml` with zero provider-forked workflow files.
- **Consequences**: Workflows and agents remain 100% vendor-agnostic. Official SDKs handle retries, typed response parsing, and auth headers cleanly at the cost of explicit SDK dependencies in `pyproject.toml`. Co-locating `<gate>.py` and `<gate>-rubric.yaml` makes prompt/schema drift immediately visible in code review.

---

## ADR-002: Backwards-Compatible `.agent-targets` Extension, `decision-mode` Precedence, and Naming Convention

- **Date**: 02/12/2026
- **Status**: Accepted
- **Context**: Operators need a repository-level default for `decision-engine` and `decision-mode` (`system-one` vs `off`) alongside per-branch and per-invocation overrides (`REQ-DEC-004`, `REQ-DEC-005`, `REQ-DEC-006`). Existing repositories already store runtime targets in `.agent-targets` as bare lines (for example `cline`), and `artefacts/product/requirements-harness.md` §7 prohibits adding new hidden dotfiles at the repository root. Mixing `snake_case` and `kebab-case` across CLI flags, YAML keys, and Markdown fields causes avoidable syntax errors for both humans and agents.
- **Decision**: Extend `.agent-targets` to support `kebab-case` `key=value` entries (`runtimes=cline`, `decision-engine=openrouter`, `decision-mode=system-one`) while preserving backwards compatibility with legacy bare runtime lines (which default to `decision-mode=off`). Enforce a strict naming split: `snake_case` for Python scripts, modules, and Python identifiers only; `kebab-case` everywhere else (YAML keys/filenames, Markdown fields, CLI flags such as `--decision-mode`, and `.agent-targets` keys). Resolve `decision-mode` deterministically in four levels: (1) CLI flag (`--decision-mode` / `--provider`) or environment variable (`DECISION_MODE` / `DECISION_ENGINE`), (2) branch setting in `artefacts/build/tasks-{branch}.md` or `artefacts/build/HANDOFF.md`, (3) repository default in `.agent-targets`, and (4) safe fallback to `off`. Wire branch-level resolution instructions from `context/workflows/agents-md.yaml` into `AGENTS.md` via `generate_adapters.py`.
- **Consequences**: Zero new root dotfiles are introduced. Downstream repositories upgrading `context/` via `git-subrepo` continue working unchanged until an operator opts into `system-one` via `init.sh` or `.agent-targets`. Both `init.sh` and `generate_adapters.py` (`load_configured_targets()`) parse legacy bare lines and `key=value` lines cleanly.

---

## ADR-003: Transient Exponential Backoff, Hard-Failure Surfacing, and Human Escalation

- **Date**: 02/12/2026
- **Status**: Accepted
- **Context**: `decide.py` executes as a stateless CLI invoked across turns during a sprint. Provider calls can encounter either transient faults (`HTTP 429` rate limit, `HTTP 5xx`, or network timeout) or hard failures (`HTTP 401` invalid key, `HTTP 402` exhausted credits, or malformed schema output). Maintaining a hidden stateful circuit-breaker file in `.git/` adds state management complexity, obscures live provider error messages on subsequent turns, and requires manual reset rituals (`REQ-RES-001`, `REQ-RES-002`, `REQ-RES-003`).
- **Decision**: Drop persistent `.git/` circuit-breaker state entirely. Handle provider faults with three direct mechanisms:
  1. **Transient errors (`HTTP 429`, `HTTP 5xx`, timeout)**: Apply simple bounded exponential backoff (up to 3 attempts, e.g. `0.5s`, `1.5s`, `3.5s` with jitter) before failing over cleanly to `Sys2`.
  2. **Hard failures (`HTTP 401`, `HTTP 402`, invalid schema)**: Do not retry; immediately surface the provider's returned error message (such as OpenRouter's credit-exhaustion or auth message) to `stderr` and the JSON response payload, append a `degraded` record with `http_status` to `artefacts/build/metrics/decision-log.jsonl`, and return `action="escalate-ide"` (exit `0`).
  3. **Durable logging and escalation**: When `@orchestrator` observes a degraded result, it logs the error and `Sys2` fallback in `artefacts/build/HANDOFF.md`; on repeated failure across consecutive turns, `@orchestrator` raises an escalation to the human operator rather than silently looping.
- **Consequences**: Zero hidden `.git/` circuit files to corrupt or reset. Operators immediately see actionable upstream error messages from OpenRouter or TypeSafe, transient blips self-heal automatically, and repeated hard failures surface promptly to the human while workflows continue safely via `Sys2`.

---

## ADR-004: Definition-of-Done Governance for `decision-mode`

- **Date**: 02/12/2026
- **Status**: Accepted
- **Context**: Allowing `decision-mode=off` and failing over to `Sys2` on provider errors raises the question of how to prevent agents from casually disabling `Sys1` without introducing heavy pre-commit bureaucracy that blocks legitimate offline or degraded work (`REQ-RES-002`, `REQ-UC3-003`, `OQ-005`). Enforcing a rigid pre-commit diff validator over `.agent-targets` and `tasks-{branch}.md` coupled to interruption-log parsing creates brittle false positives whenever a developer switches modes locally.
- **Decision**: Omit pre-commit anti-bypass diff blocking from `workspace_conventions.py`. Instead, govern `decision-mode` adherence through the agent's **Definition of Done (DoD)** derived from the active workflow YAML and orchestrator DoD:
  1. **Fail-open to `Sys2`, fail-closed on quality**: `decision-mode=off` or any `Sys1` fault always routes evaluation to `Sys2` and never returns `APPROVED`, `short-circuit`, or a skipped review gate.
  2. **DoD rationale requirement**: Legitimately setting `decision-mode=off` requires recording the rationale in `artefacts/build/HANDOFF.md` and completing the underlying review via `Sys2` to satisfy the phase DoD.
  3. **Transparent telemetry**: Only `decide.py` appends `degraded` records (with real `http_status` codes) to `artefacts/build/metrics/decision-log.jsonl`, surfaced visibly as `/degraded` by `prepare-commit-msg.py`.
- **Consequences**: Developers and agents can switch to `decision-mode=off` cleanly during outages or offline work without fighting pre-commit hooks, while quality gates remain strictly protected by `Sys2` review and transparent commit telemetry.

---

## ADR-005: Local `.env` and `secrets.py` Reconciliation

- **Date**: 02/12/2026
- **Status**: Accepted
- **Context**: `README.md` and `.env.template` instruct developers to create a local gitignored `.env` file loaded by `direnv` (now also storing `OPENROUTER_API_KEY`), yet `context/rules/secrets.md` §2 states `NEVER create .env files with credentials` and `context/scripts/validators/secrets.py` flags untracked `.env` files on disk (`REQ-FIX-001`, `REQ-FIX-002`). Non-interactive agent subshells also frequently execute without `direnv` hooks active, leaving `.env` keys absent from `os.environ`.
- **Decision**: Update `context/rules/secrets.md` and `context/scripts/validators/secrets.py` to distinguish gitignored local `.env` files (permitted for developer workstation credentials alongside committed `.env.template`) from git-tracked or staged `.env` files (strictly forbidden). Check `git ls-files --error-unmatch` and `git diff --cached --name-only` in `secrets.py` so a local gitignored `.env` passes while `git add -f .env` and hardcoded secrets in source code exit `1`. Provide a lightweight `.env` loader in `context/scripts/decisions/env_loader.py` (used by `decide.py` and mirrored in `init.sh`) that reads repo-root `.env` key-value pairs only for keys absent from `os.environ` and redacts loaded secret values from logs and tracebacks.
- **Consequences**: Resolves the contradiction between onboarding documentation and pre-commit validation without weakening leak protection (`NFR-005`). Agent subshells resolve credentials reliably whether or not `direnv` is active.

---

## ADR-006: Watermarked `decision-log.jsonl` and `Agent-Session:` Telemetry Rollup

- **Date**: 02/12/2026
- **Status**: Accepted
- **Context**: Measuring `Sys1` ROI requires correlating per-call decision spend and latency with the commits they governed (`REQ-TEL-001`, `REQ-TEL-002`, `REQ-TEL-003`, `OQ-003`). Writing individual calls into commit messages bloats trailers, while omitting commit-level rollups breaks the harness's git-embedded telemetry model.
- **Decision**: Append one JSONL record per `Sys1` invocation (healthy or degraded) to `artefacts/build/metrics/decision-log.jsonl`. Extend `context/scripts/prepare-commit-msg.py` with a file-offset watermark at `.git/.decisions-watermark.json` that scans new records since the prior commit, aggregates call count, USD spend (formatted to 3 decimal places, or 4 when `< $0.001` and `> 0`), and whether any record has `outcome == "degraded"`, and appends `decisions=<calls>/$<usd>[/degraded]` to the `Agent-Session:` trailer (omitted completely when `0` calls occurred). Update `AGENT_SESSION_PATTERN` in `context/scripts/validators/workspace_conventions.py` to accept this optional field and validate `decision-log.jsonl` under `workspace_conventions.py metrics`.
- **Consequences**: Every commit carries a compact, machine-parseable audit trail of `Sys1` cost and degradation status alongside `Sys2` `tokens=`. `@harness-analyst` can compute net ROI across git history and `decision-log.jsonl` without external APM infrastructure.

---

## ADR-007: Calibrated Phase 2 Gate Thresholds and `Sys0` Protected-Path Globs

- **Date**: 02/12/2026
- **Status**: Accepted
- **Context**: Phase 2 (`REQ-UC2-001`, `REQ-UC2-002`, `OQ-004`) uses `Sys1` confidence scores to narrow or short-circuit parallel `Sys2` review panels in `build.yaml`. Hardcoding thresholds in Python prevents calibration as empirical telemetry accrues, and allowing zero-reviewer short-circuits on security-sensitive changes creates unacceptable defect risk.
- **Decision**: Store calibrated per-gate confidence thresholds and deterministic `Sys0` protected-path globs under `tiers.decision.gates` and `tiers.decision.protected-paths` in `context/models.yaml`. Set initial thresholds to `0.90` for `tasks-review`, `0.85` for `test-plan-review` and `sprint-review` narrowing, and restrict `final-holistic-review` to `narrow-only: true` (retaining at least one `Sys2` specialist reviewer, never zero-reviewer). Evaluate `protected-paths` deterministically at `Sys0` before any short-circuit is permitted; any match forces 100% `Sys2` panel escalation regardless of confidence.
- **Consequences**: Operators can tune thresholds in one canonical YAML file based on `@harness-analyst` audit reports, while high-risk surfaces remain unconditionally protected by full `Sys2` specialist review (`NFR-007`).
