# Handoff: System-One Decision Engine Integration (`feat/system-one`)

**From**: @orchestrator
**To**: @solution-architect
**Date**: 2026-12-01
**Workflow**: design
**Phase**: discovery (complete — ready for design-architecture / build planning)
**Status**: ready

---

## Summary

`PRD-001` is approved by the human operator on branch `feat/system-one` with all six open questions (`OQ-001`–`OQ-006`) resolved. Seed example requirements were archived to `artefacts/product/archive/` and the System-One PRD suite (`discovery-notes.md`, `requirements.md`, `user-stories.md`, `open-questions.md`) is validated and ready to commit.

---

## Tasks Completed

| ID | Task | Status | Notes |
|----|------|--------|-------|
| DISC-001 | Brainstorm System-One architecture, mode precedence, telemetry, and unhappy paths | complete | Validated with human operator in session |
| PRD-001 | Author comprehensive System-One PRD (`discovery-notes.md`, `requirements.md`, `user-stories.md`, `open-questions.md`) | complete | Verified via `tech_writing.py`, `verify_typst_formatting.py`, `workspace_conventions.py` |
| REV-001 | Joint human review of `requirements.md` and `open-questions.md` (`OQ-001`–`OQ-006`) | complete | Approved; all six open questions resolved and folded into PRD |

---

## Next Tasks

| ID | Task | Priority | Depends On |
|----|------|----------|------------|
| ARCH-001 | Author System-One architecture / build plan (next phase per human direction) | critical | REV-001 |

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
