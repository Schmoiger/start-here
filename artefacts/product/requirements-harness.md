# Product Requirements Document: System-One Decision Engine Integration

**Date**: 02/12/2026  
**Branch**: `feat/system-one`  
**Author**: Product Owner (`@product-owner`)  
**Status**: Approved (Human Review Complete)

**Canonical references**:
- **Discovery Notes**: `artefacts/product/discovery-notes-harness.md`
- **User Stories**: `artefacts/product/user-stories-harness.md`
- **Resolved Open Questions**: `artefacts/product/open-questions-harness.md`
- **Architecture**: `artefacts/architecture/architecture-harness.md` and `artefacts/architecture/architecture-decision-harness.md`

---

## 1. Executive Context and Problem Statement

The Agentic Orchestration Harness coordinates fifteen specialised AI agents across five developer runtimes (`claude`, `gemini`, `cline`, `github`, and `openai`). Historically, harness operations relied exclusively on **System-Zero (`Sys0`) Deterministic Scripts** (`0` tokens, enforcing structural invariants and testing those assertions) and **System-Two (`Sys2`) Generative Agents** (`80k` to `1M` tokens per task, open-ended generative problem-solving). Because no intermediate mechanism existed to prune the context space, `Sys2` models absorbed bounded selection, screening, and triage work: selecting applicable standard sections and skills for spawn prompts, pre-scoring `small-task.yaml` fitness rubrics, isolating repeated root failures inside raw stack traces, and running full three- or four-agent review panels on low-risk changes.

`context/models.yaml` already defines an abstract `decision` model class (`~typesafe/jev-latest`, up to `1k` tokens per decision), designed to return typed, calibrated judgements rather than prose. Integrating an adapter-backed **System-One (`Sys1`) Decision Engine** establishes an explicit division of labour across `Sys0`, `Sys1`, and `Sys2` throughout the canonical harness without vendor lock-in or forked workflows: `Sys0` asserts invariants and tests those assertions; `Sys1` prunes the context space; `Sys2` performs generative problem-solving.

| System | Mechanism | Token Budget | Architectural Role |
| :--- | :--- | :--- | :--- |
| **System-Zero (`Sys0`): Deterministic Scripts** | Python AST, regex, schema, path validators, and test suites (`context/scripts/validators/`) | `0` tokens | Asserts structural invariants and tests those assertions deterministically at pre-commit and CI time. |
| **System-One (`Sys1`): Decision Engine** | Official-SDK decision adapter (`decide.py`) + 1:1 co-located gate scripts and `kebab-case` rubrics (TypeSafe Jev via OpenRouter, direct TypeSafe API, local open-weights, or `noop`) | `<= 1,000` input tokens (`max-output-tokens: 1000` headroom) | Prunes the context space: selects relevant context slices, pre-scores fitness rubrics, triages failure loops off-context, narrows review panels when calibrated confidence meets threshold, and screens semantic guardrails. |
| **System-Two (`Sys2`): Generative Agents** | Specialist IDE and CLI models (`small`, `medium`, `large`, `thinking` classes) | `80k` to `1M` tokens | Performs generative problem-solving: authors production code, tests, architecture specs, and executes ambiguous, protected-surface, or escalated quality reviews. |

---

## 2. Legend

| Symbol | Meaning |
| :--- | :--- |
| **M** | MVP (P0): Required for baseline `feat/system-one` architecture and governance release |
| **P** | Post-MVP (P1): High-yield review gate pre-screening and expanded telemetry analytics |
| **F** | Future (P2): Advanced semantic compliance and runtime safety guardrails |
| ✓ | Complete |
| ○ | In progress |
| · | Pending |

---

## 3. Phased Use-Case Scope

Each `Sys1` decision gate is structured as a 1:1 co-located Python gate script (`snake_case`) paired with a `kebab-case` declarative rubric file (for example `prune.py` + `prune-rubric.yaml`). Across the harness, `snake_case` is used exclusively for Python scripts and identifiers, whereas `kebab-case` governs YAML keys, Markdown fields, CLI flags (`--decision-mode`, `--decision-engine`), and configuration values (`system-one`, `decision-mode`, `decision-engine`).

### 3.1. Phase 1: Low-Risk, Every-Turn Context Pruning (MVP)

Phase 1 targets high-frequency orchestration decisions where `Sys1` prunes the context space before `Sys2` runs, while deterministic `Sys0` validators and human gates remain intact:

- **Orchestrator JIT Context, Standards, and Skills Pruning**: Selects applicable standard sections (`path` + `§Section`), optional rules, and procedural skills for subagent spawn prompts (`context/agents/orchestrator.md` §Standards Resolution and §Rule & Skill Resolution), preventing full-file context bloat while preserving parity between implementer and reviewer rubrics.
- **Small-Task Fitness Pre-Screening**: Evaluates `context/workflows/small-task.yaml` numeric heuristics (`H1` through `H8`) and pre-scores inference rubric items (`R1` through `R7`) into a concise, structured readiness brief for human arbitration.
- **Subtask Failure Loop Detection and Escalation Triage**: Classifies consecutive subtask failures off-context to identify repeated root-cause retry loops and maps subagent escalations against the `context/skills/multi-agent-workflows.md` §1 triage matrix (`resolve-dispatch`, `resolve-document`, or `forward-to-human`), keeping raw failure logs out of the orchestrator's context window.

### 3.2. Phase 2: High-Yield Review Gate Pre-Screening (Post-MVP)

Phase 2 narrows expensive parallel `Sys2` spawns (`medium` and `large` classes) using calibrated confidence thresholds exposed in `context/models.yaml`:

- **Multi-Agent Build Gate Pre-Screening**: Pre-screens inputs and diffs at `context/workflows/build.yaml` review gates (`tasks-review` at `>= 0.90`, `test-plan-review` and `sprint-review` narrowing at `>= 0.85`, and `final-holistic-review` restricted initially to narrow-only rather than zero-reviewer). When the calibrated confidence score meets or exceeds the gate threshold and zero protected risk surfaces (schema migrations, authentication, security boundaries, public API contracts) are touched, `Sys1` prunes redundant specialist spawns or narrows review to the single pertinent role. Below-threshold or ambiguous diffs dispatch the full `Sys2` specialist panel.
- **Derive-Spec Confidence and Drift Pre-Filtering**: Pre-classifies documentation-versus-code drift candidates and initial subsection confidence bands (`Verified 85-100`, `Needs Confirmation 50-85`, `Assumed <50`) in `context/workflows/derive-spec.yaml` before dispatching `Sys2` synthesis agents.

### 3.3. Phase 3: Compliance and Runtime Safety Guardrails (Future)

Phase 3 applies sub-1k-token `Sys1` screening to semantic invariants beyond static `Sys0` regexes, running as orchestrator pre-gate and pre-commit checks when `decision-mode=system-one` is active and routing to advisory `Sys2` review when `decision-mode=off` or degraded:

- **Semantic Workflow and Pre-Commit Compliance**: Verifies `context/workflows/bugfix.yaml` causal chains (ensuring `file:line` code citations prove mechanism rather than inferring behaviour from filenames or column names), screens tests for Detroit-school outcome assertions versus mock-tautology anti-patterns, checks commit bodies and `bugs.md` `INSTEAD` descriptions for substantive meaning, and screens `context/workflows/content.yaml` drafts for editorial AI-slop patterns.
- **Runtime Safety Guardrails**: Evaluates shell invocations and staged diffs for semantic destructive operations, prose-embedded PII or credential leakage, and subtle file-scope or architectural boundary creep.

---

## 4. Core Harness, `decision-mode` Precedence, and Error Handling Flow

### 4.1. Pluggable Adapter, Official SDKs, and Co-Located Gate Rubrics

- **Vendor-Neutral Adapter and Official SDKs**: Decision calls route through a unified Python interface (`decide.py`) backed by the canonical lookup table in `context/models.yaml` (`tiers.decision.providers` and Phase 2 gate thresholds, paired with a readable fallback constant LUT at the top of the Python adapter so no extra slug environment variables are required). Provider adapters use official Python SDKs (such as the OpenRouter / OpenAI Python SDK) where functionally equivalent rather than custom HTTP client plumbing. Supported backends include **OpenRouter** wrapping TypeSafe Jev (`OPENROUTER_API_KEY` from `.env`, primary initial provider), **direct TypeSafe API**, **local or open-weights endpoints** (such as Laya / `so1`), and a zero-cost **`noop` / `ide` passthrough** adapter.
- **1:1 Co-Located Gate Scripts and Rubrics**: Every `Sys1` gate pairs a focused Python entry module (`snake_case`, e.g. `prune.py`) with a co-located `kebab-case` YAML rubric (`prune-rubric.yaml`) in the same directory so logic and evaluation criteria stay synchronised.
- **Single Canonical Workflow Set and Definition-of-Done Governance**: Workflow topologies remain authoritative in `context/workflows/*.yaml` with zero provider-forked `*-jev.yaml` duplicates. Adherence to `decision-mode` is enforced through the workflow **Definition of Done** rather than pre-commit file-diff blockers: switching `decision-mode=off` is legitimate when appropriate, provided the agent records the rationale in `artefacts/build/HANDOFF.md` and executes the underlying check via `Sys2` rather than skipping it.

### 4.2. `decision-mode` Precedence and Resilient Error-Handling Flow

Active `decision-mode` (`system-one` vs `off`) resolves deterministically across four precedence levels without introducing extra root dotfiles, reusing `.agent-targets` for repository-level defaults alongside target runtimes. Error handling avoids hidden `.git/` circuit-breaker state files: transient provider errors (`HTTP 429` rate limits and `5xx` responses) retry with simple exponential backoff; hard authentication or billing faults (`HTTP 401`, `HTTP 402` exhausted credits) surface the exact returned OpenRouter error message immediately; and persistent failures log the degraded state in `artefacts/build/HANDOFF.md` and `decision-log.jsonl` before raising an escalation (never silently swallowing errors or auto-approving a quality gate).

```mermaid
flowchart TD
    A["Decision Gate Invoked"] --> B{"1. --decision-mode or DECISION_MODE?"}
    B -->|"Set"| G{"Resolved decision-mode?"}
    B -->|"Unset"| C{"2. Branch decision-mode in tasks or HANDOFF?"}
    C -->|"Set"| G
    C -->|"Unset"| D{"3. Repo Default in .agent-targets?"}
    D -->|"decision-engine=..."| G
    D -->|"Legacy Bare File or Missing"| F["4. Fallback: decision-mode=off"]
    F --> H["Route to Sys2 Generative Agent"]
    G -->|"off (Rationale in HANDOFF.md)"| H
    G -->|"system-one"| J["Invoke Sys1 Adapter + Gate Rubric"]
    J -->|"HTTP 200 + Valid Schema"| K["Append decision-log.jsonl"]
    K --> L{"Confidence >= Gate Threshold?"}
    L -->|"Yes"| M["Apply Pruned Context / Typed Verdict"]
    L -->|"No"| H
    J -->|"Transient HTTP 429 / 5xx"| N["Exponential Backoff Retry"]
    N -->|"Recovered"| K
    N -->|"Retries Exhausted"| O["Log Degraded State in HANDOFF.md + Escalate"]
    J -->|"Hard HTTP 401 / 402"| P["Surface Exact Provider Error Message"]
    P --> O
```


### 4.3. End-to-End Spend and Token Telemetry

- **Per-Call Decision Log**: Appends structured records to `artefacts/build/metrics/decision-log.jsonl` capturing `timestamp`, `branch`, `task_id`, `workflow`, `gate`, `provider`, `model`, `tokens_in`, `tokens_out`, `spend_usd` (reported by OpenRouter usage metadata), `latency_ms`, `confidence`, `http_status` (on transport faults), and `outcome` (`short-circuit`, `escalate`, `pass`, `block`, or `degraded`).
- **Commit Trailer Rollup**: `context/scripts/prepare-commit-msg.py` tracks a per-repo decision watermark under `.git/`, computes incremental call counts, USD spend, and degraded state since the prior commit, and appends `decisions=<calls>/$<usd>[/degraded]` (for example `decisions=14/$0.004` or `decisions=3/$0.001/degraded`, omitted when `0` calls occurred) to the `Agent-Session:` git trailer validated by `context/scripts/validators/workspace_conventions.py`.
- **Retrospective Tokenomics Audit**: `@harness-analyst` (`context/skills/tokenomics-audit.md`) reconciles `decision-log.jsonl` USD spend against avoided `Sys2` subagent spawns to report net token and cost ROI in `artefacts/build/tokenomics-report.md`.

### 4.4. Incidental Bug Fixes and Initialisation Hardening

- **`.env` vs `secrets.md` / `secrets.py` Reconciliation**: Resolves the contradiction where `README.md` and `.env.template` mandate a local gitignored `.env` loaded via `direnv`, while `context/rules/secrets.md` and `context/scripts/validators/secrets.py` flag local `.env` files on disk. Local gitignored `.env` files and `.env.template` (updated with `OPENROUTER_API_KEY=""`) become sanctioned; staged or tracked `.env` files and hardcoded source secrets remain blocked. Harness Python scripts load `.env` directly when `direnv` is absent in non-interactive subshells.
- **`init.sh` Pre-Flight Hardening**: Prompts for the decision engine alongside target runtimes, writes backwards-compatible `runtimes=...` and `decision-engine=...` entries to `.agent-targets`, verifies `.env` credentials/CLIs, and probes live endpoint connectivity and credit balance (surfacing exact OpenRouter error messages on missing keys or `HTTP 402` zero-credit balances) with interactive remediation (`retry`, `switch to off`, or `continue offline`) and non-interactive flags.

### 4.5. Dual-Track Documentation Scope

- **Operational Repository Documentation**: Updates `README.md`, `context/README.md`, `context/workflows/README.md`, `context/scripts/validators/README.md`, and `.env.template` with configuration, `.agent-targets` syntax, `decision-mode` precedence, telemetry fields, and error recovery steps.
- **Framework and Book Manuscript Documentation**: Updates `context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md` (which resolves cleanly in-repo via symlink) to formalise the `Sys0` / `Sys1` / `Sys2` division of labour (`Sys0` asserts invariants and tests those assertions; `Sys1` prunes the context space; `Sys2` performs generative problem-solving), tokenomics iron-triangle trade-offs, calibration thresholds, and explicit backoff/escalation resilience, adhering to `doc-standards.md` §8.2 SemVer metadata and satisfying `framework_docs_staleness.py`.

---

## 5. Functional Requirements

### 5.1. Core Decision Adapter, Gate Pairing, and `decision-mode` Switching (`REQ-DEC`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-DEC-001 | M | THE decision-adapter (`decide.py`) SHALL expose a provider-agnostic interface resolved via `tiers.decision.providers` in `context/models.yaml` (backed by a readable fallback constant LUT in Python and requiring zero extra slug environment variables) without hardcoding vendor endpoints in workflow or agent definitions. | Unit tests confirm workflow callers invoke a single abstract decision interface and resolve provider model slugs and thresholds from `context/models.yaml` (with clean fallback to the module-top constant LUT). |
| REQ-DEC-002 | M | THE decision-adapter SHALL use official Python SDKs (such as the OpenRouter / OpenAI Python SDK) where functionally equivalent to support OpenRouter wrapping TypeSafe Jev (`OPENROUTER_API_KEY`) as the primary provider, alongside adapters for direct TypeSafe API, local or open-weights endpoints (including Laya / `so1`), and a zero-cost `noop` (`off`/IDE) passthrough. | Provider registry resolves `openrouter`, `typesafe`, `local`, and `noop` backends via official SDK bindings where applicable; integration tests verify request/response schema translation against mock fixtures for each backend. |
| REQ-DEC-003 | M | THE core-harness SHALL maintain a single canonical set of workflow definitions in `context/workflows/*.yaml` across both `system-one` and `off` `decision-mode` states, and SHALL structure each `Sys1` gate as a 1:1 co-located `snake_case` Python script and `kebab-case` YAML rubric pair (for example `prune.py` + `prune-rubric.yaml`). | Zero provider-specific `*-jev.yaml` workflow files exist in `context/workflows/`; directory validation confirms every `Sys1` gate script has its co-located `*-rubric.yaml` file and consistent `snake_case` (Python) vs `kebab-case` (YAML/CLI/Markdown) naming. |
| REQ-DEC-004 | M | WHEN resolving the active `decision-mode`, THE core-harness SHALL apply strict precedence: (1) per-invocation CLI flag (`--decision-mode`) or environment override (`DECISION_MODE`), (2) per-branch `decision-mode` setting in `artefacts/build/tasks-{branch}.md` or `artefacts/build/HANDOFF.md`, (3) repository default `decision-engine` in `.agent-targets`, and (4) safe fallback to `off`. | Unit tests covering all 16 combinations of present/absent precedence inputs verify exact resolution order and confirm `off` is selected when none are configured. |
| REQ-DEC-005 | M | THE core-harness SHALL persist repository-level runtime targets and decision engine defaults together inside `.agent-targets` using `runtimes=...` and `decision-engine=...` keys while preserving backwards compatibility with legacy bare runtime lines. | Parser tests confirm both `runtimes=cline` + `decision-engine=openrouter` and legacy single-line `cline` parse cleanly without creating any new root dotfile. |
| REQ-DEC-006 | M | WHEN regenerating runtime projections, THE adapter-generator SHALL wire `decision-mode` resolution and Definition-of-Done governance instructions from `context/workflows/agents-md.yaml` into `AGENTS.md` and active runtime projections. | `uv run python context/scripts/generators/generate_adapters.py` updates `AGENTS.md` deterministically and `adapter_drift.py` exits `0`. |

### 5.2. Resilience, Error Surfacing, and Definition-of-Done Governance (`REQ-RES`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-RES-001 | M | WHEN a `Sys1` decision provider returns transient errors (`HTTP 429` or `HTTP 5xx`) or network timeouts, THE decision-adapter SHALL retry using bounded exponential backoff without maintaining hidden `.git/` circuit-breaker state files. | Fault-injection tests simulating `429`, `503`, and timeout verify bounded exponential backoff retries occur and zero `.git/.decision-circuit.json` files are created. |
| REQ-RES-002 | M | WHEN a `Sys1` decision provider returns hard authentication or billing errors (`HTTP 401` or `HTTP 402` exhausted credits) or exhausts transient retries, THE decision-adapter SHALL surface the exact returned OpenRouter/provider error message immediately, append a `degraded` record to `artefacts/build/metrics/decision-log.jsonl`, and trigger an escalation after the orchestrator logs the degraded state in `artefacts/build/HANDOFF.md`. | Simulated `HTTP 401` and `HTTP 402` responses output the verbatim provider error text, log `outcome="degraded"` with `http_status` in `decision-log.jsonl`, record the degraded state in `HANDOFF.md`, and raise an escalation on repeated failure. |
| REQ-RES-003 | M | IF a `Sys1` decision call fails or `decision-mode` is set to `off`, THE core-harness SHALL NOT silently swallow errors, skip any check, or auto-approve any quality gate, and SHALL enforce `decision-mode` adherence via the workflow Definition of Done (requiring rationale in `artefacts/build/HANDOFF.md` and `Sys2` execution whenever `decision-mode=off` is used). | Workflow and gate tests confirm failed `Sys1` calls never emit `APPROVED`, and legitimate `decision-mode=off` runs record rationale in `HANDOFF.md` while executing full `Sys2` evaluation without pre-commit diff-blocker false positives. |

### 5.3. Spend and Token Telemetry (`REQ-TEL`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-TEL-001 | M | WHEN a decision call completes or degrades, THE decision-adapter SHALL append one JSON object line to `artefacts/build/metrics/decision-log.jsonl` recording timestamp, branch, task ID, gate, provider, model, input tokens, output tokens, USD spend, latency, confidence, HTTP status (when applicable), and outcome. | `workspace_conventions.py` validates `artefacts/build/metrics/decision-log.jsonl` schema compliance with zero errors across sample pass, escalate, and degraded records. |
| REQ-TEL-002 | M | WHEN `context/scripts/prepare-commit-msg.py` executes and one or more decision calls occurred since the last watermark, THE telemetry-hook SHALL compute incremental call counts, USD spend, and degradation state from `decision-log.jsonl` via a `.git/` watermark file and append `decisions=<calls>/$<usd>[/degraded]` to the `Agent-Session:` trailer (omitting `decisions=` when `0` calls occurred). | Running `prepare-commit-msg.sh` produces `decisions=14/$0.004` on healthy calls, `decisions=3/$0.001/degraded` when any delta record has `outcome="degraded"`, and omits `decisions=` when `0` calls occurred since the prior commit. |
| REQ-TEL-003 | M | THE verification-system SHALL validate the `decisions=<calls>/$<usd>[/degraded]` grammar inside the `Agent-Session:` trailer in `context/scripts/validators/workspace_conventions.py`. | `uv run python context/scripts/validators/workspace_conventions.py commit-msg` exits `0` for omitted `decisions=`, `decisions=14/$0.004`, and `decisions=3/$0.001/degraded`, and exits `1` on malformed `decisions=` tokens. |
| REQ-TEL-004 | P | WHEN running in `tokenomics-audit` lens, THE `@harness-analyst` agent SHALL aggregate `decision-log.jsonl` USD spend and avoided `Sys2` subagent dispatches into `artefacts/build/tokenomics-report.md`. | `context/skills/tokenomics-audit.md` and report template include a `Sys1` Decision Engine ROI table comparing API spend against estimated `Sys2` tokens saved. |

### 5.4. Phase 1 Use Cases: Every-Turn Context Pruning (`REQ-UC1`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-UC1-001 | M | WHILE `decision-mode=system-one` is active, WHEN compiling a subagent prompt, THE orchestrator-helper (`prune.py` + `prune-rubric.yaml`) SHALL invoke the `Sys1` decision engine to prune irrelevant standard sections, optional rules, and skills for the task scope, while preserving identical rubric sections between implementers and reviewers. | Prompt-compilation tests verify irrelevant standard sections are pruned, injected overhead stays `< 2,500` tokens, and paired reviewer prompts receive matching standard citations. |
| REQ-UC1-002 | M | WHILE `decision-mode=system-one` is active, WHEN entering `context/workflows/small-task.yaml`, THE fitness-screener SHALL evaluate numeric heuristics (`H1` to `H8`) and pre-score rubric items (`R1` to `R7`) into a structured summary for human confirmation. | Pre-flight screening outputs typed `GREEN`, `AMBER`, or `RED` verdicts per heuristic and rubric leanings without mutating the requirement for explicit human `APPROVED` sign-off on `hitl`. |
| REQ-UC1-003 | M | WHILE `decision-mode=system-one` is active, WHEN a subagent reports a failure or escalation, THE triage-helper SHALL classify repeated root-cause failure loops and `multi-agent-workflows.md` §1 escalation actions off-context without injecting raw failure logs into the orchestrator prompt. | Given two consecutive stack traces sharing the same root exception, the helper identifies the repeated root failure and returns a compact summary (`< 300` tokens) to the orchestrator. |

### 5.5. Phase 2 Use Cases: Review Gate Pre-Screening (`REQ-UC2`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-UC2-001 | P | WHILE `decision-mode=system-one` is active, WHEN reaching `tasks-review`, `test-plan-review`, `sprint-review`, or `final-holistic-review` in `build.yaml`, IF calibrated `Sys1` confidence meets the gate threshold configured in `context/models.yaml` (`0.90` for `tasks-review`, `0.85` for `test-plan-review` and `sprint-review` narrowing, and narrow-only never zero-reviewer for `final-holistic-review`) and no protected risk surface is modified, THE gate-screener SHALL narrow or short-circuit redundant parallel `Sys2` reviewer spawns. | Gate routing tests confirm thresholds load from `context/models.yaml`, clean diffs above `0.90`/`0.85` narrow or skip redundant `medium`/`large` spawns while `final-holistic-review` retains at least one `Sys2` specialist reviewer, and `decision-log.jsonl` records an auditable `short-circuit` verdict. |
| REQ-UC2-002 | P | WHEN `Sys1` confidence falls below the gate threshold or changes touch `Sys0`-matched protected paths (schema migrations, authentication, security rules, or public API contracts), THE gate-screener SHALL dispatch the full `Sys2` specialist review panel defined in `build.yaml`. | Touching any protected path or returning confidence below threshold forces 100% dispatch of the canonical `Sys2` specialist agents (`@tech-lead`, `@solution-architect`, `@security-tester`, etc.). |
| REQ-UC2-003 | P | WHILE `decision-mode=system-one` is active, WHEN executing `derive-spec.yaml` drift and confidence phases, THE derive-screener SHALL pre-classify doc-versus-code deltas and initial confidence bands (`Verified`, `Needs Confirmation`, `Assumed`) from `repo-index.json`. | Pre-screening ranks drift candidates ahead of pure code facts for the Phase 7 human confirmation batch while keeping canonical docs untouched. |

### 5.6. Phase 3 Use Cases: Compliance and Runtime Safety (`REQ-UC3`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-UC3-001 | F | WHILE `decision-mode=system-one` is active, WHEN running orchestrator pre-gate or pre-commit checks on `bugfix.yaml` reproduction artefacts, test suites, commit messages, or `content.yaml` drafts, THE compliance-screener SHALL check causal-chain code citations (rejecting filename/column-name inference), Detroit-school outcome assertions, `INSTEAD` bug formatting, and editorial anti-slop compliance. | Fixture suite containing metadata-inferred root causes, mock-only tautological tests, boilerplate commit bodies, and AI-slop prose triggers structured compliance rejections with specific remediation hints. |
| REQ-UC3-002 | F | WHILE `decision-mode=system-one` is active, WHEN running orchestrator pre-gate or pre-commit checks on shell commands or staged diffs, THE safety-screener SHALL flag semantic destructive operations, prose-embedded PII or secret leaks, and file-scope or architectural boundary creep. | Adversarial fixtures containing obfuscated destructive shell pipelines, prose-embedded credentials, and out-of-scope edits are flagged before execution or commit completion. |
| REQ-UC3-003 | F | WHEN Phase 3 semantic compliance or safety guardrails run with `decision-mode=off` or encounter an unreachable `Sys1` endpoint after backoff retries, THE guardrail-runner SHALL emit an explicit advisory warning, log the state in `artefacts/build/HANDOFF.md`, and route verification to `Sys2` review per the workflow Definition of Done without auto-approving the underlying check. | Offline and `decision-mode=off` test runs confirm local `git commit` never hangs indefinitely, emits an advisory warning, records rationale/state in `HANDOFF.md`, and requires `Sys2` review disposition rather than silent bypass. |

### 5.7. Incidental Bug Fixes and Initialisation Hardening (`REQ-FIX`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-FIX-001 | M | THE secrets-policy (`context/rules/secrets.md` and `context/scripts/validators/secrets.py`) SHALL permit gitignored local `.env` files and committed `.env.template` files (including `OPENROUTER_API_KEY=""`) while blocking any git-tracked or staged `.env` file or hardcoded source secret. | `uv run python context/scripts/validators/secrets.py` exits `0` when a gitignored `.env` with real-shaped keys exists on disk, and exits `1` if `.env` is `git add -f` staged or if a secret appears in source code. |
| REQ-FIX-002 | M | WHEN invoked inside a non-interactive shell where `direnv` has not exported `.env`, THE decision-adapter and `init.sh` SHALL parse key-value pairs directly from the repository-root `.env` file without echoing secret values to stdout, logs, or commit trailers. | Subshell test running `env -i PATH="$PATH" uv run python ...` loads `OPENROUTER_API_KEY` from local `.env` and masks the secret across all logs and error traces. |
| REQ-FIX-003 | M | WHEN `init.sh` executes interactively or via CLI flags, THE bootstrap-script SHALL configure both target runtimes (`runtimes=...`) and the decision engine default (`decision-engine=...`) in `.agent-targets` and verify required `.env` keys, CLIs, live endpoint reachability, and credit availability. | `./init.sh --help` documents `--decision-engine`; interactive and `-y` runs write valid `.agent-targets` and run pre-flight credential/credit checks when `system-one` is selected. |
| REQ-FIX-004 | M | IF `init.sh` pre-flight verification detects a missing API key, unreachable endpoint, or exhausted credit balance (`HTTP 402`), THE bootstrap-script SHALL surface the exact provider error message and offer graceful interactive recovery (`retry`, `switch to off`, or `continue offline`) alongside deterministic non-interactive exit/fallback behaviour. | Simulated missing `OPENROUTER_API_KEY` and `HTTP 402` responses during `init.sh` print exact actionable diagnostics and allow switching cleanly to `decision-engine=off` without leaving partial state. |

### 5.8. Dual-Track Documentation (`REQ-DOC`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-DOC-001 | M | THE documentation-suite SHALL document `Sys1` setup, `.env.template` keys, `.agent-targets` configuration, `decision-mode` precedence, 1:1 gate-and-rubric conventions, telemetry fields, and backoff/escalation behaviour across `README.md`, `context/README.md`, `context/workflows/README.md`, and `context/scripts/validators/README.md`. | All operational READMEs and `.env.template` reflect the as-built CLI flags, `.agent-targets` keys, and `decision-log.jsonl` / `Agent-Session:` schemas; `init.sh` Quickstart sync remains intact. |
| REQ-DOC-002 | M | THE framework-manuscript (`context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md`, patched cleanly through its in-repo symlink) SHALL document the architectural division of labour across `Sys0` (asserts invariants and tests those assertions), `Sys1` (prunes the context space), and `Sys2` (performs generative problem-solving), including tokenomics iron-triangle trade-offs, calibration thresholds, and transparent backoff/escalation resilience. | All three manuscript files bump SemVer `MINOR` version and revision tables per `doc-standards.md` §8.2, pass `framework_docs_staleness.py`, `tech_writing.py`, and `verify_typst_formatting.py` with exit code `0`, and contain zero AI-slop patterns. |

---

## 6. Non-Functional Requirements

| ID | Category | Requirement | Target |
| :--- | :--- | :--- | :--- |
| NFR-001 | Performance | End-to-end latency of a healthy `Sys1` decision call (including SDK adapter overhead and JSONL append) | `< 1,500ms` p95 |
| NFR-002 | Resilience | Transient retry policy on `HTTP 429` / `5xx` faults and immediate diagnostic surfacing on hard `HTTP 401` / `402` faults | Bounded exponential backoff on transient faults; verbatim provider error surfaced immediately on `401`/`402`; repeated failure logged in `HANDOFF.md` and escalated |
| NFR-003 | Token Efficiency | Input payload budget and output headroom per individual `Sys1` invocation | `<= 1,000` input tokens (`max-input-tokens: 700` on Phase 1 rubrics) with `max-output-tokens: 1000` headroom for routed reasoning models (`typesafe/jev-router`, per `context/models.yaml`) |
| NFR-004 | Reliability | Quality gate and check integrity when external `Sys1` provider errors or `decision-mode=off` is active | `0` silent error swallows and `0` auto-approved `gate: true` transitions |
| NFR-005 | Security | Secret exposure in `decision-log.jsonl`, `HANDOFF.md`, stdout, or `Agent-Session:` git trailers | `0` leaked credential characters |
| NFR-006 | Portability | Vendor-specific hardcoding inside `context/workflows/*.yaml` and `context/agents/*.md` | `0` hardcoded vendor URLs or API keys |
| NFR-007 | Consistency | Nomenclature alignment across harness scripts, configs, rubrics, and docs | `100%` `snake_case` in Python scripts; `100%` `kebab-case` across YAML, CLI flags, `.agent-targets`, and Markdown |

---

## 7. Out of Scope

- Replacing `Sys2` generative coding, architecture, or discovery agents (`@python-coder`, `@typescript-coder`, `@solution-architect`, `@product-owner`) with `Sys1` models.
- Maintaining separate provider-specific workflow files (such as `build-jev.yaml` or `small-task-openrouter.yaml`).
- Introducing new hidden configuration files at the repository root or stateful circuit-breaker files in `.git/`.
- Hosting, fine-tuning, or serving proprietary decision model weights within this repository.
- Automatic credit top-up or billing mutation against OpenRouter or TypeSafe accounts.

---

## 8. Revision History

| Date | Author | Changes |
| :--- | :--- | :--- |
| 01/12/2026 | Product Owner (`@product-owner`) | Archived seed harness example to `artefacts/product/archive/example-harness-requirements.md`; authored System-One Decision Engine Integration PRD (`PRD-001`) covering Phases 1–3 use cases, adapter/precedence/telemetry/resilience scope, `.env` and `init.sh` bug fixes, and dual operational + book-manuscript documentation scope. |
| 01/12/2026 | Product Owner (`@product-owner`) | Resolved `OQ-001`–`OQ-006` following initial human review and promoted status to `Approved (Human Review Complete)`: locked `context/models.yaml` LUT + Python fallback constants and Phase 2 thresholds (`0.90` `tasks-review`, `0.85` `test-plan-review`/`sprint-review`, narrow-only `final-holistic-review`); locked `decisions=<calls>/$<usd>[/degraded]` trailer grammar; included `context/docs/rhythm-of-delivery.md` explicitly in `REQ-DOC-002`. |
| 02/12/2026 | Product Owner (`@product-owner`) | Applied post-architecture review revisions: updated internal links to `*-harness.md` bootstrap artefact naming; adopted `Sys0` (asserts invariants and tests those assertions), `Sys1` (prunes the context space), and `Sys2` (performs generative problem-solving) nomenclature throughout; standardised `decision-mode` and `kebab-case` everywhere outside Python scripts; simplified error handling (`REQ-RES-001`..`002`, `OQ-002`) to exponential backoff on transient errors, verbatim OpenRouter error surfacing on `401`/`402`, `HANDOFF.md` logging, and escalation on repeated failure (dropping stateful `.git/` tripwires); simplified governance (`REQ-RES-003`, `OQ-005`) to workflow Definition of Done with `HANDOFF.md` rationale (dropping `workspace_conventions.py` diff-blocking); specified official Python SDKs and 1:1 co-located gate script + `*-rubric.yaml` pairs (`REQ-DEC-002`..`003`). |
