# Handoff: System-One Decision Engine Integration (`feat/system-one`)

**From**: @orchestrator
**To**: @human-operator
**Date**: 2026-12-02
**Workflow**: build
**Phase**: sprint-6 (all Sprints 0–6 SYS1-000..SYS1-022 complete — ready for final review / PR)
**Decision-Mode**: off
**Status**: ready

---

## Summary

MVP Sprints 0–4 (`SYS1-000` through `SYS1-017`) are complete on `feat/system-one`. Sprint 4 delivered:
- `SYS1-012`: Phase 1 1:1 co-located gates and `kebab-case` rubrics under `context/scripts/decisions/gates/` (`prune`, `fitness`, `triage`; 17 passed).
- `SYS1-013`: `context/skills/system-one-decisions.md` and `context/agents/orchestrator.md` wiring (`ADR-002`/`003`/`004`).
- `SYS1-014`: Operational repo documentation (`README.md`, `context/README.md`, `context/workflows/README.md`, `context/scripts/validators/README.md`).
- `SYS1-015`: Book-manuscript framework docs (`agentic-framework.md`, `agentic-framework-reference.md`, `rhythm-of-delivery.md`) with `Sys0`/`Sys1`/`Sys2` division of labour and SemVer `MINOR` bumps.
- `SYS1-016`: Comprehensive full-harness expansion of `artefacts/architecture/architecture-harness.md`.
- `SYS1-017`: Full adapter regeneration, validator suite, and `pytest` verification.

---

## Tasks Completed

| ID | Task | Status | Notes |
|----|------|--------|-------|
| SYS1-000..011 | Sprints 0–3 + BUG-001 | complete | Committed `ae0c55b`..`ca87ae7` |
| SYS1-012 | Sprint 4: Phase 1 MVP 1:1 co-located gates (`prune`, `fitness`, `triage`) | complete | 17/17 `test_decision_gates_p1.py` |
| SYS1-013 | Sprint 4: `system-one-decisions.md` + `orchestrator.md` wiring | complete | `agent_definitions.py` & `adapter_drift.py` pass |
| SYS1-014 | Sprint 4: Operational repo docs (`README.md`, `context/README.md`, etc.) | complete | `tech_writing.py` & `verify_typst_formatting.py` pass |
| SYS1-015 | Sprint 4: Book-manuscript framework docs (`agentic-framework*.md`, `rhythm-of-delivery.md`) | complete | `tech_writing.py` & `verify_typst_formatting.py` pass |
| SYS1-016 | Sprint 4: Full-harness expansion of `architecture-harness.md` | complete | `tech_writing.py` & `verify_typst_formatting.py` pass |
| SYS1-017 | Sprint 4: Full MVP verification sweep | complete | `generate_adapters.py -a`, all validators, full `pytest` pass |

---

## Next Tasks

| ID | Task | Priority | Depends On |
|----|------|----------|------------|
| REV-MVP | Human review / `build` quality-review & PR (`feat/system-one` -> `main`), or proceed to Post-MVP Sprints 5–6 (`SYS1-018`–`SYS1-022`) | high | SYS1-017 |

---

## Artefacts

- **Product**: `artefacts/product/requirements-harness.md`, `artefacts/product/discovery-notes-harness.md`, `artefacts/product/user-stories-harness.md`, `artefacts/product/open-questions-harness.md`
- **Architecture**: `artefacts/architecture/architecture-harness.md`, `artefacts/architecture/architecture-decision-harness.md`
- **Archive**: `artefacts/build/archive/handoff-2026-11-11-b008.md`

---

## Context

**Architecture Reference**: `artefacts/architecture/architecture-harness.md`
**Model Registry Reference**: `context/models.yaml`
**Decision-Mode Status & Rationale**: `off` on branch `feat/system-one` during MVP build & quality-review (`tasks-feat-system-one.md` § Decisions); all underlying checks execute via `Sys0` validators and `Sys2` specialist reviews (`ADR-004`).

**Key Decisions**:
- Adapter-based `Sys1` architecture (no vendor hardcoding); primary initial provider is TypeSafe Jev accessed via OpenRouter (`typesafe/jev-router`, `OPENROUTER_API_KEY` in gitignored `.env`).
- Single canonical workflow set (`context/workflows/*.yaml`) with `decision-mode` switching (`system-one` vs `off`) governed by 4-level precedence (`ADR-002`): CLI/env → branch (`tasks-{branch}.md` / `HANDOFF.md`) → repo init (`.agent-targets`) → fallback (`off`).
- Bounded exponential backoff on transient faults (`429`/`5xx`/timeout), immediate verbatim error surfacing on hard faults (`401`/`402`/invalid-schema), `HANDOFF.md` logging, and human escalation on repeated failure (`ADR-003`).
- Spend & token telemetry logged per call (`artefacts/build/metrics/decision-log.jsonl`) and rolled up via `.git/.decisions-watermark.json` into `Agent-Session:` git trailers (`decisions=<calls>/$<usd>[/degraded]`).
- Incidental bug fixes included: `secrets.md` / `secrets.py` false-positive on gitignored local `.env`, and `init.sh` missing unhappy-path credential/availability verification.
- Dual documentation scope: operational repo docs (`README.md`, `context/README.md`, etc.) plus book-manuscript framework docs (`context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, `context/docs/rhythm-of-delivery.md`).
