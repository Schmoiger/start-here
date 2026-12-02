# Handoff: System-One Decision Engine Integration (`feat/system-one`)

**From**: @orchestrator
**To**: @functional-tester
**Date**: 2026-12-02
**Workflow**: build
**Phase**: sprint-2 (Sprint 1 SYS1-001..SYS1-003b complete; ready for Sprint 2)
**Status**: ready

---

## Summary

Sprint 1 (`SYS1-001`, `SYS1-002`, `SYS1-003`, `SYS1-003b`) is complete on `feat/system-one`:
- `SYS1-001`: Reconciled `context/rules/secrets.md` and `context/scripts/validators/secrets.py` so gitignored local `.env` passes while tracked/staged `.env` and hardcoded source secrets are blocked.
- `SYS1-002`: Updated `load_configured_targets()` in `generate_adapters.py` to parse `kebab-case` `runtimes=...`, `decision-engine=...`, `decision-mode=...` alongside legacy bare `.agent-targets` lines.
- `SYS1-003`: Added `OPENROUTER_API_KEY=""` to `.env.template` and hardened `init.sh` with `--decision-engine`, `--decision-mode`, `--offline-ok`, `kebab-case` `.agent-targets` persistence, and pre-flight recovery.
- `SYS1-003b`: Migrated `/tmp/` scratch references across 21 canonical `context/` files to workspace-local gitignored `.tmp/` and regenerated all 31 adapter projections.

---

## Tasks Completed

| ID | Task | Status | Notes |
|----|------|--------|-------|
| SYS1-000 | Sprint 0: AGY projection review & Flash/Hydrogen/Neon `models.yaml` | complete | Committed `ae0c55b` |
| SYS1-001 | Sprint 1: Reconcile `secrets.md` / `secrets.py` with gitignored `.env` | complete | 7/7 secrets tests + `secrets.py` clean on repo |
| SYS1-002 | Sprint 1: Backwards-compatible `.agent-targets` parser | complete | 25/25 adapter tests + `adapter_drift.py` clean |
| SYS1-003 | Sprint 1: `.env.template` + `init.sh` pre-flight hardening | complete | 9/9 `test_init_preflight.py` + `bash -n init.sh` clean |
| SYS1-003b | Sprint 1: Migrate `/tmp/` scratch references in `context/` to `.tmp/` | complete | 21 files updated, 31 projections regenerated |

---

## Next Tasks

| ID | Task | Priority | Depends On |
|----|------|----------|------------|
| SYS1-004 | Sprint 2: Canonical `context/models.yaml` Decision LUT (`openrouter`, `typesafe`, `local`, `noop`, thresholds) | critical | SYS1-001..SYS1-003 |
| SYS1-005 | Sprint 2: Config, `.env` loader, `decision-mode` precedence, and rubric loader | critical | SYS1-004 |
| SYS1-006 | Sprint 2: Official SDK dependencies (`openai>=1.0.0`) & provider adapters | critical | SYS1-005 |
| SYS1-007 | Sprint 2: Exponential backoff, verbatim error surfacing, telemetry, and `decide.py` CLI | critical | SYS1-006 |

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
