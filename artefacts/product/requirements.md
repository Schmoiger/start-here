# Product Requirements Document: System-One Decision Engine Integration

**Date**: 01/12/2026  
**Branch**: `feat/system-one`  
**Author**: Product Owner (`@product-owner`)  
**Status**: Approved (Human Review Complete)

---

## 1. Executive Context and Problem Statement

The Agentic Orchestration Harness coordinates fifteen specialised AI agents across five developer runtimes (`claude`, `gemini`, `cline`, `github`, and `openai`). Historically, verification and routing inside the harness split into two extremes: Tier 0 deterministic Python scripts (`0` tokens, rigid regex/AST rules) and Tier 2 System-Two generative LLMs (`80k` to `1M` tokens per task, high latency, conversational prose). Because no intermediate tier existed in execution, frontier generative models absorbed routine semantic work: pruning standards and skills for spawn prompts, scoring `small-task.yaml` pre-flight rubrics, detecting repetitive failure loops in raw stack traces, and running full three- or four-agent review panels on low-risk changes.

`context/models.yaml` already defines an abstract `decision` tier (`~typesafe/jev-latest`, up to `1k` tokens per decision), designed to return typed, calibrated classifications rather than open-ended prose. Integrating an adapter-backed System-One decision engine operationalises a **Three-Tier Verification and Routing Hierarchy** across the canonical harness without vendor lock-in, forked workflows, or fragile runtime dependencies.

| Tier | Mechanism | Token Budget | Role in the Harness |
| :--- | :--- | :--- | :--- |
| **Tier 0: Deterministic Code** | Python AST, regex, schema, and path validators (`context/scripts/validators/`) | `0` tokens | Enforces strict binary structural invariants at pre-commit and CI time. |
| **Tier 1: System-One Decision Engine** | Calibrated structured decision adapter (TypeSafe Jev via OpenRouter, direct TypeSafe API, local open-weights, or `noop`) | `< 1,000` tokens | Executes sub-second context pruning, fitness screening, loop triage, confidence-gated review pre-screening, and semantic compliance guardrails. |
| **Tier 2: System-Two Generative Specialists** | Frontier and workhorse LLMs (`small`, `medium`, `large`, `thinking` tiers) | `80k` to `1M` tokens | Authors production code, tests, architecture specs, and handles ambiguous or escalated multi-agent quality reviews. |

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

### 3.1. Phase 1: Low-Risk, Every-Turn Token Saving (MVP)

Phase 1 targets high-frequency orchestration decisions where false positives carry low risk because human or deterministic safeguards remain intact:

- **Orchestrator JIT Context, Standards, and Skills Pruning**: Resolves applicable standard sections (`path` + `§Section`), optional rules, and procedural skills for subagent spawn prompts (`context/agents/orchestrator.md` §Standards Resolution and §Rule & Skill Resolution), preventing full-file context bloat while preserving parity between implementer and reviewer rubrics.
- **Small-Task Fitness Pre-Screening**: Evaluates `context/workflows/small-task.yaml` numeric heuristics (`H1` through `H8`) and pre-scores inference rubric items (`R1` through `R7`) into a concise, structured readiness brief for human arbitration.
- **Subtask Failure Loop Detection and Escalation Triage**: Classifies consecutive subtask failures off-context to identify `same_root_failure` retry loops and maps subagent escalations against the `context/skills/multi-agent-workflows.md` §1 triage matrix (`resolve_dispatch`, `resolve_document`, or `forward_to_human`), keeping raw failure logs out of the orchestrator's context window.

### 3.2. Phase 2: High-Yield Review Gate Pre-Screening (Post-MVP)

Phase 2 reduces expensive parallel multi-agent spawns (`medium` and `large` tiers) using calibrated confidence thresholds exposed in `context/models.yaml`:

- **Multi-Agent Build Gate Pre-Screening**: Pre-screens inputs and diffs at `context/workflows/build.yaml` review gates (`tasks-review` at `>= 0.90`, `test-plan-review` and `sprint-review` narrowing at `>= 0.85`, and `final-holistic-review` restricted initially to narrow-only rather than zero-reviewer). When the calibrated confidence score meets or exceeds the gate threshold and zero high-risk surfaces (schema migrations, authentication, security boundaries, public API contracts) are touched, the harness short-circuits redundant specialist spawns or narrows review to the single pertinent role. Below-threshold or ambiguous diffs escalate automatically to the full IDE specialist panel.
- **Derive-Spec Confidence and Drift Pre-Filtering**: Pre-classifies documentation-versus-code drift candidates and initial subsection confidence bands (`Verified 85-100`, `Needs Confirmation 50-85`, `Assumed <50`) in `context/workflows/derive-spec.yaml` before dispatching generative synthesis agents.

### 3.3. Phase 3: Compliance and Runtime Safety Guardrails (Future)

Phase 3 extends sub-1k-token semantic judgement to invariants that defeat static regexes, running as orchestrator pre-gate and pre-commit checks when `system_one` is active and degrading to advisory warnings (routed to Tier 2 IDE review) if offline or circuit-broken:

- **Semantic Workflow and Pre-Commit Compliance**: Verifies `context/workflows/bugfix.yaml` causal chains (ensuring `file:line` code citations prove mechanism rather than inferring behaviour from filenames or column names), screens tests for Detroit-school outcome assertions versus mock-tautology anti-patterns, checks commit bodies and `bugs.md` `INSTEAD` descriptions for substantive meaning, and screens `context/workflows/content.yaml` drafts for editorial AI-slop patterns.
- **Runtime Safety Guardrails and Anti-Bypass Controls**: Evaluates shell invocations and staged diffs for semantic destructive operations, prose-embedded PII or credential leakage, and subtle file-scope or architectural boundary creep, backed by deterministic anti-bypass checks preventing agents from silently flipping `.agent-targets` or `tasks-{branch}.md` to `off` without a logged human approval.

---

## 4. Core Harness, Mode Precedence, and Resilience Flow

### 4.1. Pluggable Adapter and Canonical Workflow Architecture

- **Vendor-Neutral Adapter Interface**: Decision calls route through a unified Python interface (`decide.py`) backed by the canonical lookup table in `context/models.yaml` (`tiers.decision.providers` and Phase 2 gate thresholds, paired with a readable fallback constant LUT at the top of the Python adapter so no extra slug environment variables are required). Supported provider adapters include **OpenRouter** wrapping TypeSafe Jev (`OPENROUTER_API_KEY` from `.env`, primary initial provider), **direct TypeSafe API**, **local or open-weights endpoints** (such as Laya / `so1`), and a zero-cost **`noop` / `ide` passthrough** adapter.
- **Single Canonical Workflow Set**: Workflow topologies remain authoritative in `context/workflows/*.yaml` with zero provider-forked `*-jev.yaml` duplicates.

### 4.2. Execution-Mode Precedence and Circuit-Breaker Flow

Active execution mode (`system_one` vs `off`) resolves deterministically across four precedence levels without introducing extra root dotfiles, reusing `.agent-targets` for repository-level defaults alongside target runtimes. When an external provider encounters runtime faults (`HTTP 401`, `HTTP 402` exhausted credits, `HTTP 429` rate limit, `HTTP 5xx`, or network timeout), a hybrid session circuit-breaker trips immediately: `decide.py` writes an ephemeral tripwire to `.git/.decision-circuit.json` (gitignored, invisible to `git status`, with TTL and `--reset-circuit` support) while the orchestrator records `**Decision Engine**: degraded (...)` in `artefacts/build/HANDOFF.md` for post-compaction durability without dirtying the working tree mid-commit. The harness fails open to the IDE generative LLM for routing and evaluation while remaining strictly fail-closed on quality gate approvals.

```mermaid
flowchart TD
    A["Decision Point Invoked"] --> B{"1. CLI Flag or Env Override?"}
    B -->|"Set"| G{"Resolved Mode?"}
    B -->|"Unset"| C{"2. Branch Override in tasks or HANDOFF?"}
    C -->|"Set"| G
    C -->|"Unset"| D{"3. Repo Default in .agent-targets?"}
    D -->|"decision_engine=..."| G
    D -->|"Legacy Bare File or Missing"| F["4. Fallback Mode: off"]
    F --> H["Route to Tier 2 IDE Agent"]
    G -->|"off"| H
    G -->|"system_one"| I{"Session Circuit-Breaker Open?"}
    I -->|"Yes"| H
    I -->|"No"| J["Invoke Tier 1 Provider Adapter"]
    J -->|"HTTP 200 + Valid Schema"| K["Log JSONL Telemetry"]
    K --> L{"Confidence >= Gate Threshold?"}
    L -->|"Yes"| M["Return Typed System-One Verdict"]
    L -->|"No"| H
    J -->|"HTTP 401 / 402 / 429 / 5xx / Timeout"| N["Trip Session Circuit-Breaker"]
    N --> O["Log Degraded Event + Warn in HANDOFF"]
    O --> H
```


### 4.3. End-to-End Spend and Token Telemetry

- **Per-Call Decision Log**: Appends structured records to `artefacts/build/metrics/decision-log.jsonl` capturing `timestamp`, `branch`, `task_id`, `workflow`, `gate`, `provider`, `model`, `tokens_in`, `tokens_out`, `spend_usd` (reported by OpenRouter usage metadata), `latency_ms`, `confidence`, `http_status` (on transport faults), and `outcome` (`short_circuit`, `escalate`, `pass`, `block`, or `degraded`).
- **Commit Trailer Rollup**: `context/scripts/prepare-commit-msg.py` tracks a per-repo decision watermark under `.git/`, computes incremental call counts, USD spend, and circuit-breaker state since the prior commit, and appends `decisions=<calls>/$<usd>[/degraded]` (for example `decisions=14/$0.004` or `decisions=3/$0.001/degraded`, omitted when `0` calls occurred) to the `Agent-Session:` git trailer validated by `context/scripts/validators/workspace_conventions.py`.
- **Retrospective Tokenomics Audit**: `@harness-analyst` (`context/skills/tokenomics-audit.md`) reconciles `decision-log.jsonl` USD spend against avoided System-Two subagent spawns to report net token and cost ROI in `artefacts/build/tokenomics-report.md`.

### 4.4. Incidental Bug Fixes and Initialisation Hardening

- **`.env` vs `secrets.md` / `secrets.py` Reconciliation**: Resolves the contradiction where `README.md` and `.env.template` mandate a local gitignored `.env` loaded via `direnv`, while `context/rules/secrets.md` and `context/scripts/validators/secrets.py` flag local `.env` files on disk. Local gitignored `.env` files and `.env.template` (updated with `OPENROUTER_API_KEY=""`) become sanctioned; staged or tracked `.env` files and hardcoded source secrets remain blocked. Harness Python scripts load `.env` directly when `direnv` is absent in non-interactive subshells.
- **`init.sh` Pre-Flight Hardening**: Prompts for the decision engine mode/provider alongside target runtimes, writes backwards-compatible `runtimes=...` and `decision_engine=...` entries to `.agent-targets`, verifies `.env` credentials/CLIs, and probes live endpoint connectivity and credit balance (catching missing keys or `HTTP 402` zero-credit balances upfront) with interactive remediation (`retry`, `switch to off`, or `continue offline`) and non-interactive flags.

### 4.5. Dual-Track Documentation Scope

- **Operational Repository Documentation**: Updates `README.md`, `context/README.md`, `context/workflows/README.md`, `context/scripts/validators/README.md`, and `.env.template` with configuration, `.agent-targets` syntax, telemetry fields, and troubleshooting steps.
- **Framework and Book Manuscript Documentation**: Updates `context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md` (which resolves cleanly in-repo via symlink) to formalise the **Three-Tier Verification and Routing Hierarchy**, the tokenomics iron-triangle trade-offs, calibration thresholds, and graceful circuit-breaker degradation to System-Two without sacrificing safety or intent preservation, adhering to `doc-standards.md` §8.2 SemVer metadata and satisfying `framework_docs_staleness.py`.

---

## 5. Functional Requirements

### 5.1. Core Decision Adapter and Mode Switching (`REQ-DEC`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-DEC-001 | M | THE decision-adapter (`decide.py`) SHALL expose a provider-agnostic interface resolved via `tiers.decision.providers` in `context/models.yaml` (backed by a readable fallback constant LUT in Python and requiring zero extra slug environment variables) without hardcoding vendor endpoints in workflow or agent definitions. | Unit tests confirm workflow callers invoke a single abstract decision interface and resolve provider model slugs and thresholds from `context/models.yaml` (with clean fallback to the module-top constant LUT). |
| REQ-DEC-002 | M | THE decision-adapter SHALL support OpenRouter wrapping TypeSafe Jev (`OPENROUTER_API_KEY`) as the primary provider, alongside adapters for direct TypeSafe API, local or open-weights endpoints (including Laya / `so1`), and a zero-cost `noop` (`off`/IDE) passthrough. | Provider registry resolves `openrouter`, `typesafe`, `local`, and `noop` backends; integration tests verify request/response schema translation against mock fixtures for each backend. |
| REQ-DEC-003 | M | THE core-harness SHALL maintain a single canonical set of workflow definitions in `context/workflows/*.yaml` across both `system_one` and `off` modes. | Zero provider-specific `*-jev.yaml` workflow files exist in `context/workflows/`; `adapter_drift.py` and workflow schema tests pass with one canonical YAML per workflow. |
| REQ-DEC-004 | M | WHEN resolving the active decision execution mode, THE core-harness SHALL apply strict precedence: (1) per-invocation CLI flag or environment override, (2) per-branch setting in `artefacts/build/tasks-{branch}.md` or `artefacts/build/HANDOFF.md`, (3) repository default in `.agent-targets`, and (4) safe fallback to `off`. | Unit tests covering all 16 combinations of present/absent precedence inputs verify exact resolution order and confirm `off` is selected when none are configured. |
| REQ-DEC-005 | M | THE core-harness SHALL persist repository-level runtime targets and decision engine defaults together inside `.agent-targets` using `runtimes=...` and `decision_engine=...` keys while preserving backwards compatibility with legacy bare runtime lines. | Parser tests confirm both `runtimes=cline` + `decision_engine=openrouter` and legacy single-line `cline` parse cleanly without creating any new root dotfile. |
| REQ-DEC-006 | M | WHEN regenerating runtime projections, THE adapter-generator SHALL wire decision-mode resolution instructions from `context/workflows/agents-md.yaml` into `AGENTS.md` and active runtime projections. | `uv run python context/scripts/generators/generate_adapters.py` updates `AGENTS.md` deterministically and `adapter_drift.py` exits `0`. |

### 5.2. Resilience, Hybrid Circuit-Breaker, and Anti-Bypass (`REQ-RES`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-RES-001 | M | WHEN a decision provider returns `HTTP 401`, `HTTP 402` (exhausted credits), `HTTP 429`, `HTTP 5xx`, invalid schema output, or exceeds the request timeout, THE decision-adapter SHALL write an ephemeral session circuit-breaker tripwire to `.git/.decision-circuit.json` (gitignored, with configurable TTL and `--reset-circuit` CLI support) and route the current and subsequent calls in that session to the Tier 2 IDE agent. | Fault-injection tests simulating `401`, `402`, `429`, `503`, malformed JSON, and timeout confirm `.git/.decision-circuit.json` opens on first fault, remains invisible to `git status`, supports `--reset-circuit`, and bypasses network I/O on subsequent calls in `< 5ms`. |
| REQ-RES-002 | M | IF a decision call fails, `decide.py` is set to `off`, or the session circuit-breaker is open, THE core-harness SHALL NOT crash the workflow, skip any guardrail, or auto-approve any quality gate, and SHALL route evaluation to Tier 2 IDE review. | Fault-injection and `mode=off` tests on `gate: true` and guardrail phases confirm calls route to the Tier 2 IDE specialist agent rather than skipping checks or returning `APPROVED`. |
| REQ-RES-003 | M | WHEN a decision call degrades due to a transport or provider fault, THE decision-adapter (`decide.py`) alone SHALL append a `degraded` event containing the real HTTP status or fault code to `artefacts/build/metrics/decision-log.jsonl`, and WHEN the orchestrator observes a degraded result, THE orchestrator SHALL record `**Decision Engine**: degraded (...)` in `artefacts/build/HANDOFF.md` without `decide.py` modifying tracked working-tree files mid-commit. | Simulated `HTTP 402` fault confirms `decide.py` writes `outcome="degraded"` + `http_status=402` to `decision-log.jsonl` while leaving `git status` clean of `HANDOFF.md` edits until the orchestrator records the compaction-durable `**Decision Engine**: degraded (...)` banner. |
| REQ-RES-004 | M | WHEN an agent-authored commit modifies `.agent-targets` or sets `Decision Engine: off` in `artefacts/build/tasks-{branch}.md`, IF no matching human approval or interruption record exists in `artefacts/build/interruptions/`, THE `workspace_conventions.py` validator SHALL reject the change as an unauthorised guardrail bypass. | Validator unit tests confirm agent-staged flips to `decision_engine=off` or `Decision Engine: off` fail pre-commit without a corroborating human approval record and pass when human sign-off is logged. |

### 5.3. Spend and Token Telemetry (`REQ-TEL`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-TEL-001 | M | WHEN a decision call completes or degrades, THE decision-adapter SHALL append one JSON object line to `artefacts/build/metrics/decision-log.jsonl` recording timestamp, branch, task ID, gate, provider, model, input tokens, output tokens, USD spend, latency, confidence, HTTP status (when applicable), and outcome. | `workspace_conventions.py` validates `artefacts/build/metrics/decision-log.jsonl` schema compliance with zero errors across sample pass, escalate, and degraded records. |
| REQ-TEL-002 | M | WHEN `context/scripts/prepare-commit-msg.py` executes and one or more decision calls occurred since the last watermark, THE telemetry-hook SHALL compute incremental call counts, USD spend, and degradation state from `decision-log.jsonl` via a `.git/` watermark file and append `decisions=<calls>/$<usd>[/degraded]` to the `Agent-Session:` trailer (omitting `decisions=` when `0` calls occurred). | Running `prepare-commit-msg.sh` produces `decisions=14/$0.004` on healthy calls, `decisions=3/$0.001/degraded` when any delta record has `outcome="degraded"`, and omits `decisions=` when `0` calls occurred since the prior commit. |
| REQ-TEL-003 | M | THE verification-system SHALL validate the `decisions=<calls>/$<usd>[/degraded]` grammar inside the `Agent-Session:` trailer in `context/scripts/validators/workspace_conventions.py`. | `uv run python context/scripts/validators/workspace_conventions.py commit-msg` exits `0` for omitted `decisions=`, `decisions=14/$0.004`, and `decisions=3/$0.001/degraded`, and exits `1` on malformed `decisions=` tokens. |
| REQ-TEL-004 | P | WHEN running in `tokenomics-audit` mode, THE `@harness-analyst` agent SHALL aggregate `decision-log.jsonl` USD spend and avoided subagent dispatches into `artefacts/build/tokenomics-report.md`. | `context/skills/tokenomics-audit.md` and report template include a Tier 1 Decision Engine ROI table comparing API spend against estimated Tier 2 tokens saved. |

### 5.4. Phase 1 Use Cases: Every-Turn Token Saving (`REQ-UC1`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-UC1-001 | M | WHILE `system_one` mode is active, WHEN compiling a subagent prompt, THE orchestrator-helper SHALL invoke the decision engine to select applicable standard sections, optional rules, and skills for the task scope, while preserving identical rubric sections between implementers and reviewers. | Prompt-compilation tests verify irrelevant standard sections are pruned, injected overhead stays `< 2,500` tokens, and paired reviewer prompts receive matching standard citations. |
| REQ-UC1-002 | M | WHILE `system_one` mode is active, WHEN entering `context/workflows/small-task.yaml`, THE fitness-screener SHALL evaluate numeric heuristics (`H1` to `H8`) and pre-score rubric items (`R1` to `R7`) into a structured summary for human confirmation. | Pre-flight screening outputs typed `GREEN`, `AMBER`, or `RED` verdicts per heuristic and rubric leanings without mutating the requirement for explicit human `APPROVED` sign-off on `hitl`. |
| REQ-UC1-003 | M | WHILE `system_one` mode is active, WHEN a subagent reports a failure or escalation, THE triage-helper SHALL classify `same_root_failure` loops and `multi-agent-workflows.md` §1 escalation actions off-context without injecting raw failure logs into the orchestrator prompt. | Given two consecutive stack traces sharing the same root exception, the helper returns `same_root_failure=true` and a compact summary (`< 300` tokens) to the orchestrator. |

### 5.5. Phase 2 Use Cases: Review Gate Pre-Screening (`REQ-UC2`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-UC2-001 | P | WHILE `system_one` mode is active, WHEN reaching `tasks-review`, `test-plan-review`, `sprint-review`, or `final-holistic-review` in `build.yaml`, IF calibrated decision confidence meets the gate threshold configured in `context/models.yaml` (`0.90` for `tasks-review`, `0.85` for `test-plan-review` and `sprint-review` narrowing, and narrow-only never zero-reviewer for `final-holistic-review`) and no protected risk surface is modified, THE gate-screener SHALL narrow or short-circuit redundant parallel reviewer spawns. | Gate routing tests confirm thresholds load from `context/models.yaml`, clean diffs above `0.90`/`0.85` narrow or skip redundant `medium`/`large` spawns while `final-holistic-review` retains at least one specialist reviewer, and `decision-log.jsonl` records an auditable `short_circuit` verdict. |
| REQ-UC2-002 | P | WHEN decision confidence falls below the gate threshold or changes touch schema migrations, authentication, security rules, or public API contracts, THE gate-screener SHALL escalate immediately to the full Tier 2 specialist review panel defined in `build.yaml`. | Touching any protected path or returning confidence below threshold forces 100% dispatch of the canonical specialist agents (`@tech-lead`, `@solution-architect`, `@security-tester`, etc.). |
| REQ-UC2-003 | P | WHILE `system_one` mode is active, WHEN executing `derive-spec.yaml` drift and confidence phases, THE derive-screener SHALL pre-classify doc-versus-code deltas and initial confidence bands (`Verified`, `Needs Confirmation`, `Assumed`) from `repo-index.json`. | Pre-screening ranks drift candidates ahead of pure code facts for the Phase 7 human confirmation batch while keeping canonical docs untouched. |

### 5.6. Phase 3 Use Cases: Compliance and Runtime Safety (`REQ-UC3`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-UC3-001 | F | WHILE `system_one` mode is active, WHEN running orchestrator pre-gate or pre-commit checks on `bugfix.yaml` reproduction artefacts, test suites, commit messages, or `content.yaml` drafts, THE compliance-screener SHALL check causal-chain code citations (rejecting filename/column-name inference), Detroit-school outcome assertions, `INSTEAD` bug formatting, and editorial anti-slop compliance. | Fixture suite containing metadata-inferred root causes, mock-only tautological tests, boilerplate commit bodies, and AI-slop prose triggers structured compliance rejections with specific remediation hints. |
| REQ-UC3-002 | F | WHILE `system_one` mode is active, WHEN running orchestrator pre-gate or pre-commit checks on shell commands or staged diffs, THE safety-screener SHALL flag semantic destructive operations, prose-embedded PII or secret leaks, and file-scope or architectural boundary creep. | Adversarial fixtures containing obfuscated destructive shell pipelines, prose-embedded credentials, and out-of-scope edits are flagged before execution or commit completion. |
| REQ-UC3-003 | F | WHEN Phase 3 semantic compliance or safety guardrails encounter an offline endpoint, open circuit-breaker, or `off` mode, THE guardrail-runner SHALL degrade to an advisory warning routed to Tier 2 IDE review without blocking local `git commit` or auto-approving the underlying check. | Offline and circuit-open test runs confirm `git commit` never hangs on network timeouts, emits an explicit advisory notice, and requires Tier 2 IDE review disposition rather than silent bypass. |

### 5.7. Incidental Bug Fixes and Initialisation Hardening (`REQ-FIX`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-FIX-001 | M | THE secrets-policy (`context/rules/secrets.md` and `context/scripts/validators/secrets.py`) SHALL permit gitignored local `.env` files and committed `.env.template` files (including `OPENROUTER_API_KEY=""`) while blocking any git-tracked or staged `.env` file or hardcoded source secret. | `uv run python context/scripts/validators/secrets.py` exits `0` when a gitignored `.env` with real-shaped keys exists on disk, and exits `1` if `.env` is `git add -f` staged or if a secret appears in source code. |
| REQ-FIX-002 | M | WHEN invoked inside a non-interactive shell where `direnv` has not exported `.env`, THE decision-adapter and `init.sh` SHALL parse key-value pairs directly from the repository-root `.env` file without echoing secret values to stdout, logs, or commit trailers. | Subshell test running `env -i PATH="$PATH" uv run python ...` loads `OPENROUTER_API_KEY` from local `.env` and masks the secret across all logs and error traces. |
| REQ-FIX-003 | M | WHEN `init.sh` executes interactively or via CLI flags, THE bootstrap-script SHALL configure both target runtimes and the decision engine default in `.agent-targets` and verify required `.env` keys, CLIs, live endpoint reachability, and credit availability. | `./init.sh --help` documents `--decision-engine`; interactive and `-y` runs write valid `.agent-targets` and run pre-flight credential/credit checks when `system_one` is selected. |
| REQ-FIX-004 | M | IF `init.sh` pre-flight verification detects a missing API key, unreachable endpoint, or exhausted credit balance (`HTTP 402`), THE bootstrap-script SHALL offer graceful interactive recovery (`retry`, `switch to off`, or `continue offline`) and deterministic non-interactive exit/fallback behaviour. | Simulated missing `OPENROUTER_API_KEY` and `HTTP 402` responses during `init.sh` trigger clear actionable diagnostics and allow switching cleanly to `decision_engine=off` without leaving partial state. |

### 5.8. Dual-Track Documentation (`REQ-DOC`)

| ID | Pri | Requirement (EARS) | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| REQ-DOC-001 | M | THE documentation-suite SHALL document System-One setup, `.env.template` keys, `.agent-targets` configuration, mode precedence, telemetry fields, and circuit-breaker behaviour across `README.md`, `context/README.md`, `context/workflows/README.md`, and `context/scripts/validators/README.md`. | All operational READMEs and `.env.template` reflect the as-built CLI flags, `.agent-targets` keys, and `decision-log.jsonl` / `Agent-Session:` schemas; `init.sh` Quickstart sync remains intact. |
| REQ-DOC-002 | M | THE framework-manuscript (`context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md`, patched cleanly through its in-repo symlink) SHALL document the architectural evolution to the Three-Tier Verification and Routing Hierarchy, tokenomics iron-triangle trade-offs, calibration thresholds, and fail-open-to-IDE / fail-closed-on-quality resilience. | All three manuscript files bump SemVer `MINOR` version and revision tables per `doc-standards.md` §8.2, pass `framework_docs_staleness.py`, `tech_writing.py`, and `verify_typst_formatting.py` with exit code `0`, and contain zero AI-slop patterns. |

---

## 6. Non-Functional Requirements

| ID | Category | Requirement | Target |
| :--- | :--- | :--- | :--- |
| NFR-001 | Performance | End-to-end latency of a healthy Tier 1 decision call (including adapter overhead and JSONL append) | `< 1,500ms` p95 |
| NFR-002 | Resilience | Overhead per decision point once the session circuit-breaker is open | `< 5ms` local bypass |
| NFR-003 | Token Efficiency | Input + output token budget per individual Tier 1 System-One invocation | `<= 1,000` tokens (default cap per `context/models.yaml`) |
| NFR-004 | Reliability | Workflow completion rate when external System-One provider suffers 100% outage or `HTTP 402` credit exhaustion | `100%` (zero unhandled exceptions; transparent IDE fallback) |
| NFR-005 | Security | Secret exposure in `decision-log.jsonl`, `HANDOFF.md`, stdout, or `Agent-Session:` git trailers | `0` leaked credential characters |
| NFR-006 | Portability | Vendor-specific hardcoding inside `context/workflows/*.yaml` and `context/agents/*.md` | `0` hardcoded vendor URLs or API keys |
| NFR-007 | Quality | Preservation of deterministic validator and human gate integrity under degraded or low-confidence conditions | `0` auto-approved `gate: true` transitions on error or below-threshold confidence |

---

## 7. Out of Scope

- Replacing Tier 2 generative coding, architecture, or discovery agents (`@python-coder`, `@typescript-coder`, `@solution-architect`, `@product-owner`) with System-One models.
- Maintaining separate provider-specific workflow files (such as `build-jev.yaml` or `small-task-openrouter.yaml`).
- Introducing new hidden configuration files at the repository root beyond `.agent-targets`, `.env`, and `.env.template`.
- Hosting, fine-tuning, or serving proprietary decision model weights within this repository.
- Automatic credit top-up or billing mutation against OpenRouter or TypeSafe accounts.

---

## 8. Revision History

| Date | Author | Changes |
| :--- | :--- | :--- |
| 01/12/2026 | Product Owner (`@product-owner`) | Archived seed harness example to `artefacts/product/archive/example-harness-requirements.md`; authored comprehensive System-One Decision Engine Integration PRD (`PRD-001`) covering Phases 1–3 use cases, adapter/mode/telemetry/circuit-breaker architecture, `.env` and `init.sh` bug fixes, and dual operational + book-manuscript documentation scope. |
| 01/12/2026 | Product Owner (`@product-owner`) | Resolved `OQ-001`–`OQ-006` following human review and promoted status to `Approved (Human Review Complete)`: locked `context/models.yaml` LUT + Python fallback constants and Phase 2 thresholds (`0.90` `tasks-review`, `0.85` `test-plan-review`/`sprint-review`, narrow-only `final-holistic-review`); adopted hybrid circuit-breaker persistence (`.git/.decision-circuit.json` + orchestrator `HANDOFF.md` banner); locked `decisions=<calls>/$<usd>[/degraded]` trailer grammar; added Phase 3 pre-gate/advisory fallback and anti-bypass safeguards (`REQ-RES-004`, `REQ-UC3-003`); included `context/docs/rhythm-of-delivery.md` explicitly in `REQ-DOC-002`. |
