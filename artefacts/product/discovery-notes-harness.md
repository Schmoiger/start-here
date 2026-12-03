# Discovery Notes: System-One Decision Engine Integration

**Date**: 02/12/2026  
**Branch**: `feat/system-one`  
**Status**: Validated with Human Operator (`DISC-001`)

**Canonical references**:
- **Product Requirements**: `artefacts/product/requirements-harness.md`
- **User Stories**: `artefacts/product/user-stories-harness.md`
- **Resolved Open Questions**: `artefacts/product/open-questions-harness.md`
- **Architecture**: `artefacts/architecture/architecture-harness.md` and `artefacts/architecture/architecture-decision-harness.md`

---

## 1. Validated Problem Statement

The Agentic Orchestration Harness currently divides execution between **System-Zero (`Sys0`) Deterministic Scripts** (`context/scripts/validators/`), which assert binary invariants and test those assertions at zero token cost, and **System-Two (`Sys2`) Generative Agents** (`medium`, `large`, and `thinking` models), which perform open-ended generative problem-solving. Because no intermediate layer exists to prune the context space, `Sys2` agents absorb bounded selection, screening, and triage judgements: pruning standards and skills for spawn prompts, pre-scoring `small-task.yaml` fitness heuristics, triaging repetitive failure loops from raw stack traces, and launching full multi-agent review panels on routine changes. Without a calibrated **System-One (`Sys1`) Decision Engine** dedicated to pruning the context space in under 1,000 tokens, operators pay `Sys2` latency and token budgets on work that requires structured judgement rather than generative synthesis.

---

## 2. Target Users and Context

| User Role | Operating Context | Core Need |
| :--- | :--- | :--- |
| **Framework Operator** | Runs multi-agent workflows (`build`, `design`, `small-task`, `bugfix`, `derive-spec`, `content`) inside Claude Code, Gemini/Antigravity, Cline, Copilot, or Codex. | Lower token consumption per sprint, lean orchestrator context windows, transparent USD/token attribution in git commits, and explicit error surfacing and escalation if decision API credits run out. |
| **Harness Contributor (`@harness-analyst`)** | Maintains `context/` rules, workflows, validators, generators, and runs retrospective `tokenomics-audit` cycles. | Single canonical workflow YAML set (no vendor forks), 1:1 co-located gate script and `kebab-case` rubric pairs, pluggable adapters mapped via `context/models.yaml`, and auditable JSONL metrics proving net token savings against API spend. |
| **Downstream Adopter** | Bootstraps a new or refreshed repository from `start-here` via `./init.sh` with `.env` and `direnv`. | Clean root `artefacts/product/` paths unpolluted by harness self-development files (`*-harness.md`), plus pre-flight setup checks that validate credentials and endpoint credit balances without false-positive pre-commit blocks on local `.env` files. |
| **Framework Author & Reader** | Publishes and studies the *Hive Mind* and *Rhythm of Delivery* companion manuscripts (`context/docs/agentic-framework.md`, `agentic-framework-reference.md`, and `rhythm-of-delivery.md`). | Clear architectural framing of the division of labour across `Sys0` (asserts invariants and tests those assertions), `Sys1` (prunes the context space), and `Sys2` (performs generative problem-solving). |

---

## 3. Architectural Context: `Sys0`, `Sys1`, and `Sys2` Division of Labour

`context/models.yaml` already reserves a `decision` entry (`~typesafe/jev-latest`, up to 1k tokens per decision), yet no harness adapter, gate runner, telemetry hook, or workflow currently invokes it. Integrating an adapter-backed `Sys1` engine establishes a clean division of labour across three distinct cognitive and mechanical layers:

- **System-Zero (`Sys0`) Deterministic Scripts (`0` tokens)**: AST checks, regex validators, file-scope checks, and test suites in `context/scripts/validators/`. `Sys0` asserts invariants and tests those assertions.
- **System-One (`Sys1`) Decision Engine (`< 1k` tokens, sub-second)**: Structured, calibrated decision calls via official provider Python SDKs (primary initial provider: TypeSafe Jev via OpenRouter) paired with 1:1 co-located gate scripts and `kebab-case` rubrics (for example `prune.py` + `prune-rubric.yaml`). `Sys1` prunes the context space before `Sys2` runs: selecting applicable standard sections and skills, pre-scoring fitness rubrics, triaging failure loops off-context, narrowing multi-agent review panels when confidence exceeds threshold, and screening semantic compliance.
- **System-Two (`Sys2`) Generative Agents (`80k` to `1M` tokens)**: Specialist IDE and CLI models (`small`, `medium`, `large`, and `thinking`). `Sys2` performs generative problem-solving: authoring code and tests, synthesising architecture, and conducting nuanced or escalated reviews.

```mermaid
flowchart TD
    A["Workflow Event or Gate"] --> B{"Sys0: Invariant Assertion?"}
    B -->|"Deterministic Check"| C["Sys0 Python Validator (0 Tokens)"]
    B -->|"Context-Pruning Judgement"| D{"decision-mode Active?"}
    D -->|"off"| E["Sys2: Generative Agent"]
    D -->|"system-one"| F["Sys1: Decision Engine Adapter"]
    F -->|"Calibrated High Confidence"| G["Pruned Context / Typed Verdict"]
    F -->|"Low Confidence or Ambiguous"| E
    F -->|"Transient 429 / 5xx"| H["Exponential Backoff Retry"]
    H -->|"Recovered"| G
    H -->|"Repeated Failure"| I["Log in HANDOFF.md + Escalate"]
    F -->|"Hard 401 / 402 Error"| J["Surface Provider Error + Log in HANDOFF.md + Escalate"]
```


---

## 4. Validated Scope Summary

### 4.1. Phased Use Cases

Rollout is sequenced by blast radius and token-saving frequency, with each gate implemented as a 1:1 co-located Python script (`snake_case`) and rubric (`kebab-case`, such as `prune.py` + `prune-rubric.yaml`):

1. **Phase 1: Low-Risk, Every-Turn Context Pruning**:
   - **Orchestrator JIT Context Pruning**: Select which sections of `context/standards/*.md`, optional rules, and skills apply to a subtask (`orchestrator.md` §Standards Resolution and §Rule & Skill Resolution), pruning prompt overhead while preserving identical rubrics between implementers and reviewers.
   - **Small-Task Fitness Pre-Screening**: Evaluate `small-task.yaml` numeric heuristics (`H1` to `H8`) and pre-score inference rubric items (`R1` to `R7`) before presenting concise recommendations to the human operator.
   - **Subtask Loop Detection and Escalation Triage**: Inspect consecutive subtask failures off-context to detect repeated root failures and classify escalations against the `multi-agent-workflows.md` §1 triage matrix (`resolve` vs `forward-to-human`), keeping multi-kilobyte stack traces out of the orchestrator context window.
2. **Phase 2: High-Yield Review Gate Pre-Screening**:
   - **Multi-Agent Review Gate Pre-Screening**: Run confidence-calibrated pre-screening ahead of `build.yaml` review gates using thresholds exposed in `context/models.yaml` (`0.90` for `tasks-review`, `0.85` for `test-plan-review` and `sprint-review` narrowing, and narrow-only never zero-reviewer for `final-holistic-review`). When calibrated confidence exceeds the configured threshold on routine, clean diffs, `Sys1` narrows the review space by skipping redundant spawns; when confidence is below threshold or protected surfaces are touched, the full `Sys2` specialist review panel runs.
   - **Derive-Spec Confidence and Drift Pre-Filtering**: Pre-score doc-vs-code drift candidates and confidence bands (`Verified`, `Needs Confirmation`, `Assumed`) in `derive-spec.yaml` before launching `Sys2` synthesis passes.
3. **Phase 3: Compliance and Runtime Safety Guardrails**:
   - **Semantic Workflow and Commit Compliance**: Near-zero-token semantic checks running at orchestrator pre-gate and pre-commit boundaries (degrading to advisory warnings routed to `Sys2` review when `decision-mode=off` or degraded, governed by the workflow Definition of Done), covering `bugfix.yaml` causal-chain verification (confirming `file:line` code evidence rather than filename/column-name inference), Detroit-school outcome assertions vs tautological mock-only tests, meaningful commit body and `bugs.md` `INSTEAD` pattern conformance, and `content.yaml` editorial anti-slop screening.
   - **Runtime Safety Guardrails**: Semantic detection of destructive shell/script patterns beyond static regexes, prose-embedded PII or secret leaks, and subtle file-scope or architectural boundary creep before commits land.

### 4.2. Core Harness, `decision-mode` Switching, Telemetry, and Error Handling

- **Adapter Interface and Official SDKs**: Vendor-neutral Python adapter (`decide.py`) mapped through the canonical LUT in `context/models.yaml` (backed by a readable module-top fallback constant LUT in Python, requiring no extra slug env vars). Provider adapters use official Python SDKs (for example the OpenRouter / OpenAI Python SDK) where functionally equivalent rather than raw hand-rolled HTTP plumbing, supporting OpenRouter's wrapper for TypeSafe Jev (`OPENROUTER_API_KEY` from `.env`) as the primary initial backend, alongside direct TypeSafe API, local/open-weights engines (such as Laya / `so1`), and a zero-cost `noop`/`ide` passthrough.
- **Nomenclature Convention**: `snake_case` is restricted strictly to Python module identifiers and filenames (`decide.py`, `prune.py`); `kebab-case` is used everywhere else across YAML keys, Markdown prose, CLI flags (`--decision-mode`, `--decision-engine`), rubric filenames (`prune-rubric.yaml`), and `.agent-targets` keys (`decision-engine=...`, `decision-mode=...`).
- **Canonical Workflows and Governance**: Maintain one authoritative set of YAML workflows in `context/workflows/*.yaml` (no `*-jev.yaml` forks). Adherence to `decision-mode` is governed through the agent's workflow **Definition of Done** rather than brittle pre-commit tamper regexes: switching `decision-mode=off` is legitimate when justified, provided the agent records the rationale in `artefacts/build/HANDOFF.md` and routes the underlying check to `Sys2` rather than skipping it.
- **`decision-mode` Precedence**: Resolve active `decision-mode` (`system-one` vs `off`) strictly in order: per-invocation CLI flag (`--decision-mode`) or environment variable (`DECISION_MODE`), then per-branch declaration in `artefacts/build/tasks-{branch}.md` or `artefacts/build/HANDOFF.md` (surfaced through `context/workflows/agents-md.yaml` into `AGENTS.md`), then repository default persisted in `.agent-targets` (`runtimes=...` and `decision-engine=...`, maintaining backwards compatibility with legacy bare runtime lines and adding zero new root dotfiles), and finally safe fallback to `off`.
- **Spend and Token Telemetry**: Append every decision call to `artefacts/build/metrics/decision-log.jsonl` (timestamp, branch, task, gate, provider, model, input tokens, USD spend from OpenRouter, latency, confidence, HTTP status on fault, outcome). Roll up incremental deltas via watermark in `context/scripts/prepare-commit-msg.py` into `Agent-Session:` commit trailers (`decisions=<calls>/$<usd>[/degraded]`, omitted when `0` calls occurred), update `workspace_conventions.py` validation, and extend `@harness-analyst` (`tokenomics-audit`) to compute USD spend against net `Sys2` tokens saved.
- **Simple, Transparent Error Handling**: Avoid hidden stateful `.git/` circuit-breaker files. Use simple exponential backoff on transient faults (`HTTP 429` and `5xx`), surface the exact returned OpenRouter/provider error message immediately on hard errors (`HTTP 401` invalid key, `HTTP 402` exhausted credits), log the failure or degraded state in `artefacts/build/HANDOFF.md` and `decision-log.jsonl`, and raise an explicit escalation on repeated failure (never silently swallowing errors and never auto-approving a quality gate).

### 4.3. Incidental Bug Fixes and Initialisation Hardening

- **Secrets Rule and Validator Contradiction**: `README.md` and `.env.template` establish local gitignored `.env` files loaded via `direnv` as the standard developer credential mechanism, whereas `context/rules/secrets.md` and `context/scripts/validators/secrets.py` currently forbid `.env` files on disk unconditionally and trigger false-positive failures during directory scans. Reconcile both artefacts so gitignored local `.env` files and `.env.template` (including `OPENROUTER_API_KEY=""`) are sanctioned, tracked or staged `.env` files remain blocked, and Python harness scripts load `.env` directly when `direnv` is inactive inside non-interactive agent subshells.
- **`init.sh` Unhappy-Path Verification**: Extend `init.sh` to configure `decision-engine` alongside `runtimes` in `.agent-targets`, check for required `.env` keys/CLIs, and run a live pre-flight endpoint and credit-balance probe (surfacing exact OpenRouter key/credit errors) with interactive recovery choices (`retry`, `switch to off`, `continue offline`) plus non-interactive CLI flags.

### 4.4. Dual-Track Documentation

- **Operational Repository Docs**: Update `README.md`, `context/README.md`, `context/workflows/README.md`, `context/scripts/validators/README.md`, and `.env.template`.
- **Book Manuscript / Framework Architecture Docs**: Update `context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md` (patched cleanly through its in-repo symlink) to articulate the `Sys0` / `Sys1` / `Sys2` division of labour (`Sys0` asserts invariants and tests those assertions; `Sys1` prunes the context space; `Sys2` performs generative problem-solving), tokenomics iron-triangle economics, confidence calibration, and transparent retry/escalation mechanics.

---

## 5. Out of Scope

- Replacing `Sys2` generative agents for code synthesis, architectural design, or open-ended discovery interviews.
- Forking duplicate workflow files per decision provider.
- Adding new hidden configuration dotfiles to the repository root or stateful circuit-breaker files under `.git/`.
- Auto-approving quality gates when the `Sys1` provider errors or returns low confidence.
- Training or hosting proprietary model weights inside this repository.

---

## 6. Measurable Success Criteria

- Zero silent failures or auto-approved gates during simulated `HTTP 401`, `402`, `429`, `5xx`, and timeout faults: transient `429`/`5xx` faults retry with exponential backoff, hard `401`/`402` faults surface exact provider messages immediately, and repeated failures log to `HANDOFF.md` and escalate cleanly.
- Net reduction in total session input/output token spend across a standard `build.yaml` sprint when `decision-mode=system-one` is active, auditable via `decision-log.jsonl` and `Agent-Session:` trailers.
- Clean exit code `0` across pre-commit hooks (`secrets.py`, `workspace_conventions.py`, `tech_writing.py`, `adapter_drift.py`, `framework_docs_staleness.py`, and `verify_typst_formatting.py`) with a populated, gitignored local `.env` present on disk.

---

## 7. Open Questions Resolution

All six design and calibration questions surfaced during `PRD-001` (`OQ-001` through `OQ-006`) were reviewed with the human operator on 01/12/2026 and refined during the 02/12/2026 architecture/product review; the auditable decision log is recorded in `artefacts/product/open-questions-harness.md`.
