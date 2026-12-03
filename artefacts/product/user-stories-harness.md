# User Stories: System-One Decision Engine Integration

**Date**: 02/12/2026  
**Branch**: `feat/system-one`

**Canonical references**:
- **Product Requirements**: `artefacts/product/requirements-harness.md`
- **Discovery Notes**: `artefacts/product/discovery-notes-harness.md`
- **Resolved Open Questions**: `artefacts/product/open-questions-harness.md`
- **Architecture**: `artefacts/architecture/architecture-harness.md` and `artefacts/architecture/architecture-decision-harness.md`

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

## Epic 1: Core Adapter, `decision-mode` Precedence, and Resilient Error Handling

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-001 | M | OP | As a Framework Operator, I want to configure TypeSafe Jev via OpenRouter using `OPENROUTER_API_KEY` in my local `.env` backed by official Python SDKs and 1:1 co-located gate scripts and `*-rubric.yaml` files without modifying canonical workflow YAMLs, so that I can enable `Sys1` context pruning across existing workflows with zero vendor lock-in. | `context/models.yaml` resolves `openrouter`, `typesafe`, `local`, and `noop` backends across the single `context/workflows/*.yaml` set with `snake_case` Python scripts and `kebab-case` rubrics. |
| US-002 | M | OP | As a Framework Operator, I want `decision-mode` (`system-one` vs `off`) to resolve cleanly from `--decision-mode` / `DECISION_MODE` overrides down to branch files (`tasks-{branch}.md` / `HANDOFF.md`) and `.agent-targets` (`decision-engine=...`), so that I can toggle `Sys1` per invocation, per feature branch, or repository-wide without adding new root dotfiles. | Precedence resolution passes all 16 override combinations, preserves legacy bare `.agent-targets` compatibility, and enforces legitimate `decision-mode=off` rationale recording via the workflow Definition of Done. |
| US-003 | M | OP | As a Framework Operator, I want transient `Sys1` provider errors (`HTTP 429`/`5xx`) retried with exponential backoff, hard billing/auth errors (`HTTP 401`/`402`) surfaced verbatim immediately, and repeated failures logged in `HANDOFF.md` and escalated, so that errors are never silently swallowed and quality gates are never auto-approved. | Fault injection on `429`/`5xx` retries cleanly without hidden `.git/` state files; `401`/`402` prints the exact OpenRouter error message, logs `outcome="degraded"` and `HANDOFF.md` state, and escalates on repeated failure. |

---

## Epic 2: Spend Attribution and Tokenomics Telemetry

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-004 | M | OP | As a Framework Operator, I want every `Sys1` call logged to `artefacts/build/metrics/decision-log.jsonl` and rolled up into the `Agent-Session:` git commit trailer as `decisions=<calls>/$<usd>[/degraded]`, so that USD spend, call volume, and degraded state remain auditable directly from `git log`. | `prepare-commit-msg.py` appends watermarked `decisions=...` deltas (omitted on `0` calls) and `workspace_conventions.py` validates both log and commit trailer schemas. |
| US-005 | P | HA | As a Harness Analyst, I want `tokenomics-audit` to compare cumulative `Sys1` USD spend against avoided `Sys2` subagent dispatches, so that I can verify net token savings and tune confidence thresholds empirically. | `artefacts/build/tokenomics-report.md` includes a dedicated `Sys1` ROI breakdown reconciling `decision-log.jsonl` against `Agent-Session:` token totals. |

---

## Epic 3: Phased Context Pruning, Gate Pre-Screening, and Safety Use Cases

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-006 | M | OP | As a Framework Operator, I want the orchestrator to prune irrelevant standard sections, optional rules, and raw failure stack traces via `Sys1` (`prune.py` + `prune-rubric.yaml`) before compiling prompts or triaging retries, so that every turn consumes fewer input tokens while keeping implementer and reviewer rubrics aligned. | Spawn prompt overhead stays `< 2,500` tokens, reviewer standard citations match implementer citations, and repeated root-cause failure loops return compact off-context summaries. |
| US-007 | M | OP | As a Framework Operator, I want `small-task.yaml` heuristics (`H1` to `H8`) and rubric items (`R1` to `R7`) pre-screened before human confirmation, so that sizing checks take seconds without skipping my final `hitl` approval gate. | Pre-screener emits structured `GREEN`/`AMBER`/`RED` assessments while preserving mandatory human `APPROVED` sign-off before commit. |
| US-008 | P | OP | As a Framework Operator, I want `build.yaml` multi-agent review gates and `derive-spec.yaml` drift bands pre-screened by calibrated `Sys1` confidence, so that routine low-risk diffs skip redundant parallel `medium`/`large` `Sys2` spawns while risky or ambiguous diffs run the full `Sys2` specialist panel. | Above-threshold low-risk diffs (`0.90` `tasks-review`, `0.85` `test-plan-review`/`sprint-review`, narrow-only `final-holistic-review`) log `short-circuit` verdicts; any `Sys0`-matched protected surface edit or below-threshold score dispatches 100% of canonical `Sys2` reviewers. |
| US-009 | F | HA | As a Harness Analyst, I want sub-1k-token `Sys1` checks on `bugfix.yaml` causal chains, Detroit-school test outcomes, `INSTEAD` bug descriptions, `content.yaml` anti-slop prose, and runtime command/diff safety, so that semantic violations are caught before expensive `Sys2` review cycles or unsafe execution. | Fixture suite of metadata-inferred root causes, tautological mocks, AI slop, prose PII leaks, and destructive shell patterns is deterministically flagged, routing to advisory `Sys2` review when `decision-mode=off` or unreachable. |

---

## Epic 4: Initialisation Hardening, `.env` Reconciliation, and Dual Documentation

| ID | Pri | Role | Story | Acceptance |
| :--- | :--- | :--- | :--- | :--- |
| US-010 | M | AD | As a Downstream Adopter, I want local gitignored `.env` files (and `.env.template` with `OPENROUTER_API_KEY=""`) to pass `secrets.py` and work even when `direnv` is inactive in non-interactive agent subshells, so that local credential setup matches `README.md` without pre-commit false positives. | `secrets.py` exits `0` with local gitignored `.env` on disk, exits `1` if `.env` is staged/tracked, and subshells load `.env` without leaking values. |
| US-011 | M | AD | As a Downstream Adopter, I want `./init.sh` to configure `decision-engine=...` in `.agent-targets` and probe OpenRouter key validity and credit balance upfront, so that I discover missing keys or `HTTP 402` zero balances during setup with exact error diagnostics and clear `retry`, `switch to off`, or `continue offline` choices. | Interactive and `-y` runs validate `.env` keys and endpoint status, offering clean fallback to `decision-engine=off` on failure. |
| US-012 | M | AU | As the Framework Author, I want both operational READMEs and the *Hive Mind* / *Rhythm of Delivery* book manuscripts (`agentic-framework.md`, `agentic-framework-reference.md`, and `rhythm-of-delivery.md`) updated with the `Sys0` / `Sys1` / `Sys2` architectural division of labour, so that repository operators and book readers share one accurate, publication-grade model. | Operational docs and SemVer-versioned manuscript docs pass `framework_docs_staleness.py`, `tech_writing.py`, and `verify_typst_formatting.py` with zero errors. |

---

## Story Map

```mermaid
flowchart TD
    subgraph MVP["MVP (M): Foundation, Resilience, Fixes & Docs"]
        U1["US-001 Official SDK Adapter & Rubrics"]
        U2["US-002 decision-mode Precedence"]
        U3["US-003 Backoff, Error Surfacing & Escalation"]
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
| US-002 | REQ-DEC-004, REQ-DEC-005, REQ-DEC-006, REQ-RES-003 | MVP (Phase 1 Core) |
| US-003 | REQ-RES-001, REQ-RES-002, REQ-RES-003 | MVP (Phase 1 Core) |
| US-004 | REQ-TEL-001, REQ-TEL-002, REQ-TEL-003 | MVP (Phase 1 Core) |
| US-005 | REQ-TEL-004 | Post-MVP (Phase 2) |
| US-006 | REQ-UC1-001, REQ-UC1-003 | MVP (Phase 1 Use Cases) |
| US-007 | REQ-UC1-002 | MVP (Phase 1 Use Cases) |
| US-008 | REQ-UC2-001, REQ-UC2-002, REQ-UC2-003 | Post-MVP (Phase 2 Use Cases) |
| US-009 | REQ-UC3-001, REQ-UC3-002, REQ-UC3-003 | Future (Phase 3 Use Cases) |
| US-010 | REQ-FIX-001, REQ-FIX-002 | MVP (Incidental Fixes) |
| US-011 | REQ-FIX-003, REQ-FIX-004 | MVP (Incidental Fixes) |
| US-012 | REQ-DOC-001, REQ-DOC-002 | MVP (Documentation) |
