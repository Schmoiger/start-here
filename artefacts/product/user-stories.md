# User Stories: System-One Decision Engine Integration

**Date**: 01/12/2026  
**Branch**: `feat/system-one`

---

## Legend

| Symbol | Meaning |
| :--- | :--- |
| **M** | MVP (P0) |
| **P** | Post-MVP (P1) |
| **F** | Future (P2) |
| **OP** | Framework Operator (running workflows in an AI IDE/CLI) |
| **HA** | Harness Analyst / Contributor (`@harness-analyst`) |
| **AD** | Downstream Repository Adopter (running `./init.sh`) |
| **AU** | Framework Author & Book Reader (`@documentation` / human author) |

---

## Epic 1: Core Adapter, Mode Precedence, and Resilient Fallback

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-001 | M | OP | As a Framework Operator, I want to configure TypeSafe Jev via OpenRouter using `OPENROUTER_API_KEY` in my local `.env` without modifying canonical workflow YAMLs, so that I can enable System-One routing across existing workflows with zero vendor lock-in. | `tiers.decision` resolves `openrouter`, `typesafe`, `local`, and `noop` backends across the single `context/workflows/*.yaml` set. |
| US-002 | M | OP | As a Framework Operator, I want execution mode (`system_one` vs `off`) to resolve cleanly from CLI/env overrides down to branch files (`tasks-{branch}.md` / `HANDOFF.md`) and `.agent-targets`, so that I can toggle System-One per invocation, per feature branch, or repository-wide without adding new root dotfiles. | Precedence resolution passes all 16 override combinations and preserves legacy bare `.agent-targets` compatibility. |
| US-003 | M | OP | As a Framework Operator, I want the harness to trip a session circuit-breaker and fall back to my IDE LLM if OpenRouter runs out of credits (`HTTP 402`) or times out, so that mid-sprint workflows never crash and quality gates are never auto-approved on error. | Fault injection on `401`, `402`, `429`, `5xx`, and timeout logs `outcome="degraded"`, warns in `HANDOFF.md` and `Agent-Session:`, and routes subsequent calls to the IDE agent in `< 5ms`. |

---

## Epic 2: Spend Attribution and Tokenomics Telemetry

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-004 | M | OP | As a Framework Operator, I want every System-One call logged to `artefacts/build/metrics/decision-log.jsonl` and rolled up into the `Agent-Session:` git commit trailer, so that USD spend, call volume, and circuit-breaker state remain auditable directly from `git log`. | `prepare-commit-msg.py` appends watermarked `decisions=...` deltas and `workspace_conventions.py` validates both log and commit trailer schemas. |
| US-005 | P | HA | As a Harness Analyst, I want `tokenomics-audit` to compare cumulative System-One USD spend against avoided Tier 2 subagent dispatches, so that I can verify net token savings and tune confidence thresholds empirically. | `artefacts/build/tokenomics-report.md` includes a dedicated Tier 1 ROI breakdown reconciling `decision-log.jsonl` against `Agent-Session:` token totals. |

---

## Epic 3: Phased Token-Saving, Gate Pre-Screening, and Safety Use Cases

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-006 | M | OP | As a Framework Operator, I want the orchestrator to prune irrelevant standard sections, optional rules, and raw failure stack traces via Tier 1 classification before compiling prompts or triaging retries, so that every turn consumes fewer input tokens while keeping implementer and reviewer rubrics aligned. | Spawn prompt overhead stays `< 2,500` tokens, reviewer standard citations match implementer citations, and `same_root_failure` loops return compact off-context summaries. |
| US-007 | M | OP | As a Framework Operator, I want `small-task.yaml` heuristics (`H1` to `H8`) and rubric items (`R1` to `R7`) pre-screened before human confirmation, so that sizing checks take seconds without skipping my final `hitl` approval gate. | Pre-screener emits structured `GREEN`/`AMBER`/`RED` assessments while preserving mandatory human `APPROVED` sign-off before commit. |
| US-008 | P | OP | As a Framework Operator, I want `build.yaml` multi-agent review gates and `derive-spec.yaml` drift bands pre-screened by calibrated confidence, so that routine low-risk diffs skip redundant parallel `medium`/`large` spawns while risky or ambiguous diffs escalate to the full specialist panel. | Above-threshold low-risk diffs log `short_circuit` verdicts; any protected surface edit or below-threshold score dispatches 100% of canonical reviewers. |
| US-009 | F | HA | As a Harness Analyst, I want sub-1k-token semantic checks on `bugfix.yaml` causal chains, Detroit-school test outcomes, `INSTEAD` bug descriptions, `content.yaml` anti-slop prose, and runtime command/diff safety, so that semantic violations are caught before expensive review cycles or unsafe execution. | Fixture suite of metadata-inferred root causes, tautological mocks, AI slop, prose PII leaks, and destructive shell patterns is deterministically flagged. |

---

## Epic 4: Initialisation Hardening, `.env` Reconciliation, and Dual Documentation

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-010 | M | AD | As a Downstream Adopter, I want local gitignored `.env` files (and `.env.template` with `OPENROUTER_API_KEY=""`) to pass `secrets.py` and work even when `direnv` is inactive in non-interactive agent subshells, so that local credential setup matches `README.md` without pre-commit false positives. | `secrets.py` exits `0` with local gitignored `.env` on disk, exits `1` if `.env` is staged/tracked, and subshells load `.env` without leaking values. |
| US-011 | M | AD | As a Downstream Adopter, I want `./init.sh` to configure my decision engine in `.agent-targets` and probe OpenRouter key validity and credit balance upfront, so that I discover missing keys or `HTTP 402` zero balances during setup with clear `retry`, `switch to off`, or `continue offline` choices. | Interactive and `-y` runs validate `.env` keys and endpoint status, offering clean fallback to `decision_engine=off` on failure. |
| US-012 | M | AU | As the Framework Author, I want both operational READMEs and the *Hive Mind* / *Rhythm of Delivery* book manuscripts (`agentic-framework.md`, `agentic-framework-reference.md`, and `rhythm-of-delivery.md`) updated with the Three-Tier Verification and Routing Hierarchy, so that repository operators and book readers share one accurate, publication-grade architectural model. | Operational docs and SemVer-versioned manuscript docs pass `framework_docs_staleness.py`, `tech_writing.py`, and `verify_typst_formatting.py` with zero errors. |

---

## Story Map

```mermaid
flowchart TD
    subgraph MVP["MVP (M): Foundation, Resilience, Fixes & Docs"]
        U1["US-001 Adapter & OpenRouter"]
        U2["US-002 Mode Precedence"]
        U3["US-003 Circuit-Breaker"]
        U4["US-004 Commit Telemetry"]
        U6["US-006 Phase 1 Pruning & Triage"]
        U7["US-007 Phase 1 Small-Task Screen"]
        U10["US-010 .env & secrets.py Fix"]
        U11["US-011 init.sh Pre-Flight"]
        U12["US-012 Operational & Book Docs"]
    end
    subgraph PostMVP["Post-MVP (P): Gate Pre-Screening & ROI"]
        U5["US-005 Tokenomics ROI Audit"]
        U8["US-008 Phase 2 Gate Pre-Screening"]
    end
    subgraph Future["Future (F): Semantic Compliance & Safety"]
        U9["US-009 Phase 3 Guardrails"]
    end
    MVP --> PostMVP --> Future
```


---

## Traceability

| Story | Requirements | Target Phase |
| :--- | :--- | :--- |
| US-001 | REQ-DEC-001, REQ-DEC-002, REQ-DEC-003 | MVP (Phase 1 Core) |
| US-002 | REQ-DEC-004, REQ-DEC-005, REQ-DEC-006 | MVP (Phase 1 Core) |
| US-003 | REQ-RES-001, REQ-RES-002, REQ-RES-003, REQ-RES-004 | MVP (Phase 1 Core) |
| US-004 | REQ-TEL-001, REQ-TEL-002, REQ-TEL-003 | MVP (Phase 1 Core) |
| US-005 | REQ-TEL-004 | Post-MVP (Phase 2) |
| US-006 | REQ-UC1-001, REQ-UC1-003 | MVP (Phase 1 Use Cases) |
| US-007 | REQ-UC1-002 | MVP (Phase 1 Use Cases) |
| US-008 | REQ-UC2-001, REQ-UC2-002, REQ-UC2-003 | Post-MVP (Phase 2 Use Cases) |
| US-009 | REQ-UC3-001, REQ-UC3-002, REQ-UC3-003 | Future (Phase 3 Use Cases) |
| US-010 | REQ-FIX-001, REQ-FIX-002 | MVP (Incidental Fixes) |
| US-011 | REQ-FIX-003, REQ-FIX-004 | MVP (Incidental Fixes) |
| US-012 | REQ-DOC-001, REQ-DOC-002 | MVP (Documentation) |
