# Discovery Notes: System-One Decision Engine Integration

**Date**: 01/12/2026
**Branch**: `feat/system-one`
**Status**: Validated with Human Operator (`DISC-001`)

---

## 1. Validated Problem Statement

The Agentic Orchestration Harness currently operates a binary verification and routing split: zero-token deterministic Python scripts (`context/scripts/validators/`) enforce syntactic rules, while generative frontier models (`medium`, `large`, and `thinking` tiers) absorb every semantic routing choice, context-pruning judgement, pre-flight heuristic screen, escalation triage, and multi-agent review gate. Relying on System-Two generative models for bounded classification and confidence-scored screening inflates token spend, expands orchestrator context pressure with raw logs and irrelevant standard sections, and spawns parallel multi-agent review teams even on routine changes. Without a calibrated System-One decision tier between deterministic scripts and generative specialists, operators pay frontier reasoning latency and token budgets for structured judgements that require under 1,000 tokens and return typed verdicts.

---

## 2. Target Users and Context

| User Role | Operating Context | Core Need |
| :--- | :--- | :--- |
| **Framework Operator** | Runs multi-agent workflows (`build`, `design`, `small-task`, `bugfix`, `derive-spec`, `content`) inside Claude Code, Gemini/Antigravity, Cline, Copilot, or Codex. | Lower token consumption per sprint, clean orchestrator context windows, transparent USD/token attribution in git commits, and zero workflow crashes if decision API credits run out. |
| **Harness Contributor (`@harness-analyst`)** | Maintains `context/` rules, workflows, validators, generators, and runs retrospective `tokenomics-audit` cycles. | Single canonical workflow YAML set (no vendor forks), pluggable decision adapters mapped via `context/models.yaml`, and auditable JSONL metrics proving net token savings against API spend. |
| **Downstream Adopter** | Bootstraps a new or refreshed repository from `start-here` via `./init.sh` with `.env` and `direnv`. | Frictionless setup that validates credentials and endpoint credit balances upfront without false-positive pre-commit blocks on local `.env` files. |
| **Framework Author & Reader** | Publishes and studies the *Hive Mind* companion architecture papers (`context/docs/agentic-framework.md` and `agentic-framework-reference.md`). | Rigorous architectural narrative explaining the evolution from a two-tier verification split to a Three-Tier Verification and Routing Hierarchy suitable for book publication. |

---

## 3. Architectural Context: Three-Tier Verification and Routing

`context/models.yaml` already reserves a `tiers.decision` entry (`~typesafe/jev-latest`, up to 1k tokens per decision), yet no harness runtime adapter, CLI dispatcher, telemetry hook, or workflow gate currently invokes it. Introducing an adapter-backed System-One decision engine establishes three distinct verification and routing tiers:

- **Tier 0: Deterministic Code (`0` tokens)**: AST checks, regex validators, file-scope checks, and schema linters in `context/scripts/validators/`. Binary pass/fail on structural invariants.
- **Tier 1: System-One Calibrated Decision Engine (`< 1k` tokens, sub-second)**: Structured, typed classification and confidence-scored verdicts via an adapter interface (primary initial provider: TypeSafe Jev via OpenRouter). Handles context pruning, pre-flight fitness screening, loop detection, confidence-gated review pre-screening, and semantic pre-commit guardrails.
- **Tier 2: System-Two Generative Specialists (`80k` to `1M` tokens)**: Deep reasoning, architectural synthesis, TDD test/code authorship, and nuanced human-escalated or low-confidence review gates (`small`, `medium`, `large`, and `thinking` tiers).

```mermaid
flowchart TD
    A["Workflow Event or Gate"] --> B{"Tier 0: Deterministic Check?"}
    B -->|"Structural Invariant"| C["Python Validator (0 Tokens)"]
    B -->|"Bounded Semantic Judgement"| D{"Decision Engine Mode Active?"}
    D -->|"off or Circuit Open"| E["Tier 2: IDE Generative Agent"]
    D -->|"system_one"| F["Tier 1: Decision Engine Adapter"]
    F -->|"Calibrated High Confidence"| G["Typed Verdict Applied"]
    F -->|"Low Confidence or Ambiguous"| E
    F -->|"HTTP 401/402/429/5xx/Timeout"| H["Trip Session Circuit-Breaker"]
    H --> E
```


---

## 4. Validated Scope Summary

### 4.1. Phased Use Cases

Rollout is sequenced by blast radius and token-saving frequency:

1. **Phase 1: Low-Risk, Every-Turn Token Saving**:
   - **Orchestrator JIT Context Pruning**: Classify which sections of `context/standards/*.md`, optional rules, and skills apply to a subtask (`orchestrator.md` §Standards Resolution and §Rule & Skill Resolution), cutting prompt overhead without losing required rubrics.
   - **Small-Task Fitness Pre-Screening**: Evaluate `small-task.yaml` numeric heuristics (`H1` to `H8`) and pre-score inference rubric items (`R1` to `R7`) before presenting concise recommendations to the human operator.
   - **Subtask Loop Detection and Escalation Triage**: Inspect consecutive subtask failures off-context to detect `same_root_failure` loops and classify escalations against the `multi-agent-workflows.md` §1 triage matrix (`resolve` vs `forward_to_human`), keeping multi-kilobyte stack traces out of the orchestrator context window.
2. **Phase 2: High-Yield Review Gate Pre-Screening**:
   - **Multi-Agent Review Gate Pre-Screening**: Run confidence-calibrated pre-screening ahead of `build.yaml` review gates using thresholds exposed in `context/models.yaml` (`0.90` for `tasks-review`, `0.85` for `test-plan-review` and `sprint-review` narrowing, and narrow-only never zero-reviewer for `final-holistic-review`). When calibrated confidence exceeds the configured threshold on routine, clean diffs, short-circuit redundant reviewer spawns or narrow dispatch to the relevant specialist; when confidence is below threshold or risk surfaces are touched, dispatch the full specialist review panel.
   - **Derive-Spec Confidence and Drift Pre-Filtering**: Pre-score doc-vs-code drift candidates and confidence bands (`Verified`, `Needs Confirmation`, `Assumed`) in `derive-spec.yaml` before launching generative synthesis passes.
3. **Phase 3: Compliance and Runtime Safety Guardrails**:
   - **Semantic Workflow and Commit Compliance**: Near-zero-token semantic checks running at orchestrator pre-gate and pre-commit boundaries (degrading to advisory warnings routed to Tier 2 IDE review when offline or circuit-broken), covering `bugfix.yaml` causal-chain verification (confirming `file:line` code evidence rather than filename/column-name inference), Detroit-school outcome assertions vs tautological mock-only tests, meaningful commit body and `bugs.md` `INSTEAD` pattern conformance, and `content.yaml` editorial anti-slop screening.
   - **Runtime Safety Guardrails and Anti-Bypass Controls**: Semantic detection of destructive shell/script patterns beyond static regexes, prose-embedded PII or secret leaks, and subtle file-scope or architectural boundary creep before commits land, paired with `workspace_conventions.py` anti-bypass validation blocking unapproved agent flips of `.agent-targets` or `tasks-{branch}.md` to `off`.

### 4.2. Core Harness, Mode Switching, Telemetry, and Unhappy Paths

- **Adapter Interface**: Vendor-neutral Python adapter (`decide.py`) mapped through the canonical LUT in `context/models.yaml` (`tiers.decision.providers` plus a readable module-top fallback constant LUT in Python, requiring no extra slug env vars), supporting OpenRouter's wrapper for TypeSafe Jev (`OPENROUTER_API_KEY` from `.env`) as the primary initial backend, alongside direct TypeSafe API, local/open-weights engines (such as Laya / `so1`), and a zero-cost `noop`/`ide` passthrough.
- **Canonical Workflows**: Maintain one authoritative set of YAML workflows in `context/workflows/*.yaml`. Never fork `*-jev.yaml` duplicates.
- **Mode Precedence**: Resolve active decision mode (`system_one` vs `off`) strictly in order: per-invocation CLI flag or environment variable override, then per-branch declaration in `artefacts/build/tasks-{branch}.md` or `artefacts/build/HANDOFF.md` (surfaced through `context/workflows/agents-md.yaml` into `AGENTS.md`), then repository default persisted in `.agent-targets` (`runtimes=...` and `decision_engine=...`, maintaining backwards compatibility with legacy bare runtime lines and adding zero new root dotfiles), and finally safe fallback to `off`.
- **Spend and Token Telemetry**: Append every decision call to `artefacts/build/metrics/decision-log.jsonl` (timestamp, branch, task, gate, provider, model, input tokens, USD spend from OpenRouter, latency, confidence, HTTP status on fault, outcome). Roll up incremental deltas via watermark in `context/scripts/prepare-commit-msg.py` into `Agent-Session:` commit trailers (`decisions=<calls>/$<usd>[/degraded]`, omitted when `0` calls occurred), update `workspace_conventions.py` validation, and extend `@harness-analyst` (`tokenomics-audit`) to compute USD spend against net generative tokens saved.
- **Graceful Degradation (Hybrid Session Circuit-Breaker)**: On OpenRouter credit exhaustion (`HTTP 402`), invalid credentials (`HTTP 401`), rate limiting (`HTTP 429`), network timeout, or `5xx` errors, `decide.py` writes an ephemeral session circuit-breaker tripwire to `.git/.decision-circuit.json` (gitignored, with TTL and `--reset-circuit` support) and logs a `degraded` event with the real HTTP status to `decision-log.jsonl`, while the orchestrator records `**Decision Engine**: degraded (...)` in `HANDOFF.md` for compaction durability without `decide.py` dirtying tracked files mid-commit. Subsequent calls bypass the dead endpoint immediately, `prepare-commit-msg.py` surfaces `/degraded` in the `Agent-Session:` trailer, and execution fails open to the IDE generative LLM while remaining fail-closed on quality gates (never crashing a run and never skipping or auto-approving a gate or guardrail).

### 4.3. Incidental Bug Fixes and Initialisation Hardening

- **Secrets Rule and Validator Contradiction**: `README.md` and `.env.template` establish local gitignored `.env` files loaded via `direnv` as the standard developer credential mechanism, whereas `context/rules/secrets.md` and `context/scripts/validators/secrets.py` currently forbid `.env` files on disk unconditionally and trigger false-positive failures during directory scans. Reconcile both artefacts so gitignored local `.env` files and `.env.template` (including `OPENROUTER_API_KEY=""`) are sanctioned, tracked or staged `.env` files remain blocked, and Python harness scripts load `.env` directly when `direnv` is inactive inside non-interactive agent subshells.
- **`init.sh` Unhappy-Path Verification**: Extend `init.sh` to configure the decision engine alongside target runtimes in `.agent-targets`, check for required `.env` keys/CLIs, and run a live pre-flight endpoint and credit-balance probe (such as verifying OpenRouter key validity and non-zero credits) with interactive recovery choices (`retry`, `switch to off/IDE`, `continue offline`) plus non-interactive CLI flags.

### 4.4. Dual-Track Documentation

- **Operational Repository Docs**: Update `README.md`, `context/README.md`, `context/workflows/README.md`, `context/scripts/validators/README.md`, and `.env.template`.
- **Book Manuscript / Framework Architecture Docs**: Update `context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md` (patched cleanly through its in-repo symlink) to articulate the Three-Tier Verification and Routing Hierarchy, tokenomics iron-triangle economics, confidence calibration, and why circuit-breaker fallback to System-Two degrades cost and latency without compromising safety or intent preservation.

---

## 5. Out of Scope

- Replacing System-Two generative specialists for code synthesis, architectural design, or open-ended discovery interviews.
- Forking duplicate workflow files per decision provider.
- Adding new hidden configuration dotfiles to the repository root beyond `.agent-targets` and `.env` / `.env.template`.
- Auto-approving quality gates when the System-One provider errors or returns low confidence.
- Training or hosting proprietary model weights inside this repository.

---

## 6. Measurable Success Criteria

- Zero workflow crashes or hangs during simulated `HTTP 401`, `402`, `429`, `5xx`, and network timeout faults; 100% fallback routing to IDE evaluation within one timeout window followed by instant circuit-breaker bypass on subsequent calls.
- Net reduction in total session input/output token spend across a standard `build.yaml` sprint when `system_one` mode is active, auditable via `decision-log.jsonl` and `Agent-Session:` trailers.
- Clean exit code `0` across pre-commit hooks (`secrets.py`, `workspace_conventions.py`, `tech_writing.py`, `adapter_drift.py`, `framework_docs_staleness.py`, and `verify_typst_formatting.py`) with a populated, gitignored local `.env` present on disk.

---

## 7. Open Questions Resolution

All six design and calibration questions surfaced during `PRD-001` (`OQ-001` through `OQ-006`) were reviewed and resolved with the human operator on 01/12/2026; the auditable decision log is recorded in `artefacts/product/open-questions.md`.
