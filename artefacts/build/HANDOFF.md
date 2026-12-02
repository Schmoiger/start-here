# Handoff: System-One Decision Engine Integration (`feat/system-one`)

**From**: @orchestrator
**To**: @functional-tester
**Date**: 2026-12-02
**Workflow**: build
**Phase**: sprint-1 (Sprint 0 SYS1-000 complete; ready for Sprint 1)
**Status**: ready

---

## Summary

Sprint 0 (`SYS1-000`) is complete on `feat/system-one`: `context/models.yaml` now maps Google/Gemini tiers to `flash` (`small`), `hydrogen` (`medium`), and `neon` (`large`); `context/scripts/generators/adapters/gemini/generator.py` was reviewed and updated for current AGY 2.0 tool mappings (`edit_file`, `write_file`, `read_file`, `invoke_subagent`, `send_message`); all 318 script tests, `agent_definitions.py`, and `adapter_drift.py` pass. Ready for Sprint 1 (`SYS1-001`–`SYS1-004`).

---

## Tasks Completed

| ID | Task | Status | Notes |
|----|------|--------|-------|
| DISC-001 | Brainstorm System-One architecture, mode precedence, telemetry, and unhappy paths | complete | Validated with human operator in session |
| PRD-001 | Author & revise System-One PRD (`*-harness.md`) | complete | Committed `0cf3448`, `6ae9d36` |
| ARCH-001 | Author & revise System-One architecture (`architecture-harness.md`, `architecture-decision-harness.md`) | complete | Committed `6ae9d36` |
| PLAN-001 | Author & revise build plan (`tasks-feat-system-one.md`, `subtask-plan.yaml`) | complete | Committed `6ae9d36` |
| SYS1-000 | Sprint 0: Review Antigravity/Gemini projection and update `context/models.yaml` (Flash / Hydrogen / Neon) | complete | 5/5 `test_gemini_adapter.py`, 318/318 full suite, `adapter_drift.py` & `agent_definitions.py` pass |

---

## Next Tasks

| ID | Task | Priority | Depends On |
|----|------|----------|------------|
| SYS1-001 | Sprint 1: Reconcile `secrets.md` / `secrets.py` with gitignored `.env` | critical | SYS1-000 |
| SYS1-002 | Sprint 1: Extend `.agent-targets` parser for `runtimes=`, `decision-engine=`, `decision-mode=` | critical | SYS1-000 |
| SYS1-003 | Sprint 1: Update `.env.template` with `OPENROUTER_API_KEY` | high | SYS1-000 |
| SYS1-004 | Sprint 1: Harden `init.sh` with decision-engine prompt and live credential/credit pre-flight | critical | SYS1-001, SYS1-002, SYS1-003 |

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
