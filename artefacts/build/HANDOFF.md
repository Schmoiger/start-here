# Handoff: System-One Decision Engine Integration (`feat/system-one`)

**From**: @orchestrator
**To**: @functional-tester
**Date**: 2026-12-02
**Workflow**: build
**Phase**: sprint-4 (Sprint 3 SYS1-008..SYS1-011 + S3-5 complete; ready for final MVP Sprint 4)
**Status**: ready

---

## Summary

Sprint 3 (`SYS1-008`, `SYS1-009`, `SYS1-010`, `SYS1-011`, `S3-5`) is complete on `feat/system-one`:
- `SYS1-008`: Updated `logging-template.md`, `tasks-doc-template.md`, `handoff-template.md`, and `commit-message-template.md` for `decision-log.jsonl`, `Decision-Mode:`, and `decisions=`.
- `SYS1-009`: Extended `prepare-commit-msg.py` with `.git/.decisions-watermark.json` incremental delta rollup and `decisions=<calls>/$<usd>[/degraded]` trailer injection (`21 passed`).
- `SYS1-010`: Extended `workspace_conventions.py` with `decisions=` trailer regex and 14-field `kebab-case` `decision-log.jsonl` validation (`120 passed`).
- `SYS1-011` + `S3-5`: Wired 4-level `decision-mode` precedence and `ADR-004` DoD governance into `agents-md.yaml`, added `Sys1 Decision Engine ROI` to `tokenomics-audit.md`, synced `workflow-standards.md`, and regenerated all 31 adapter projections.

---

## Tasks Completed

| ID | Task | Status | Notes |
|----|------|--------|-------|
| SYS1-000..007 | Sprints 0–2 + BUG-001 | complete | Committed `ae0c55b`..`1a1f8a3` |
| SYS1-008 | Sprint 3: Templates (`logging`, `tasks`, `handoff`, `commit-message`) | complete | All validators pass |
| SYS1-009 | Sprint 3: `prepare-commit-msg.py` `.decisions-watermark.json` + `decisions=` | complete | 21/21 `test_runtime_telemetry.py` |
| SYS1-010 | Sprint 3: `workspace_conventions.py` `decisions=` regex + `decision-log.jsonl` | complete | 120/120 `test_validators.py` |
| SYS1-011 + S3-5 | Sprint 3: `agents-md.yaml`, `tokenomics-audit.md`, `workflow-standards.md` | complete | 31 projections regenerated, `adapter_drift.py` clean |

---

## Next Tasks

| ID | Task | Priority | Depends On |
|----|------|----------|------------|
| SYS1-012 | Sprint 4: Phase 1 MVP 1:1 co-located gates (`prune`, `fitness`, `triage`) | critical | SYS1-007 |
| SYS1-013 | Sprint 4: `context/skills/system-one-decisions.md` + `orchestrator.md` wiring | high | SYS1-011, SYS1-012 |
| SYS1-014 | Sprint 4: Operational repo docs (`README.md`, `context/README.md`, etc.) | medium | SYS1-003, SYS1-013 |
| SYS1-015 | Sprint 4: Framework manuscript docs (`agentic-framework*.md`, `rhythm-of-delivery.md`) | medium | SYS1-013 |
| SYS1-016 | Sprint 4: Expand `architecture-harness.md` to full harness architecture | high | SYS1-013 |
| SYS1-017 | Sprint 4: Final MVP verification sweep | critical | SYS1-014..016 |

---

## Artefacts

- **Product**: `artefacts/product/requirements.md`, `artefacts/product/discovery-notes.md`, `artefacts/product/user-stories.md`, `artefacts/product/open-questions.md`
- **Archive**: `artefacts/build/archive/handoff-2026-11-11-b008.md`

---

## Context

**Architecture Reference**: `context/docs/agentic-framework.md`
**Model Registry Reference**: `context/models.yaml`

**Key Decisions**:
- Adapter-based architecture (no vendor hardcoding); primary initial provider is TypeSafe Jev accessed via OpenRouter's wrapper (`OPENROUTER_API_KEY` in gitignored `.env`).
- Single canonical workflow set (`context/workflows/*.yaml`) with execution-mode switching (`system_one` vs `off`/IDE) governed by precedence: per-invocation flag/env → per-branch (`tasks-{branch}.md` / `HANDOFF.md`) → repo init (`.agent-targets`, reused without adding new root dotfiles) → safe fallback (`off`).
- Graceful degradation with session circuit-breaker on API failure / HTTP 402 exhausted credits (falls back to IDE LLM evaluation; never crashes or auto-passes a quality gate).
- Spend & token telemetry logged per call (`artefacts/build/metrics/decision-log.jsonl`) and rolled up via watermark into `Agent-Session:` git trailers (`decisions=...`).
- Incidental bug fixes included: `secrets.md` / `secrets.py` false-positive on gitignored local `.env`, and `init.sh` missing unhappy-path credential/availability verification.
- Dual documentation scope: operational repo docs (`README.md`, `context/README.md`, etc.) plus book-manuscript framework docs (`context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`).
