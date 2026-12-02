# Handoff: System-One Decision Engine Integration (`feat/system-one`)

**From**: @orchestrator
**To**: @functional-tester
**Date**: 2026-12-02
**Workflow**: build
**Phase**: sprint-3 (Sprint 2 SYS1-004..SYS1-007 + S2-5 complete; ready for Sprint 3)
**Status**: ready

---

## Summary

Sprint 2 (`SYS1-004`, `SYS1-005`, `SYS1-006`, `SYS1-007`, `S2-5`) is complete on `feat/system-one`:
- `SYS1-004`: Extended `context/models.yaml` `tiers.decision` with `kebab-case` `providers` (`openrouter`, `typesafe`, `local`, `noop`), `retry-max-attempts`, `gates` thresholds (`0.90`/`0.85`/`narrow-only`), and `protected-paths`.
- `SYS1-005`: Implemented `context/scripts/decisions/{__init__.py,config.py,env_loader.py,mode.py,rubric_loader.py}` (49 passed, 96.6% coverage).
- `SYS1-006`: Added `openai>=1.0.0` to `pyproject.toml` and implemented `context/scripts/decisions/providers/{base.py,openrouter.py,typesafe.py,local.py,noop.py}` (37 passed).
- `SYS1-007`: Implemented `telemetry.py` and `decide.py` CLI (`evaluate`, `preflight`, `status`) with bounded exponential backoff on transient faults and immediate verbatim error surfacing on hard faults (19 passed).
- `S2-5`: Synced `context/standards/tech-standards.md`. Logged `BUG-001` (`cline/generator.py` `runtime-alias` fallback) in `artefacts/build/bugs.md`.

---

## Tasks Completed

| ID | Task | Status | Notes |
|----|------|--------|-------|
| SYS1-000 | Sprint 0: AGY projection review & Flash/Hydrogen/Neon `models.yaml` | complete | Committed `ae0c55b` |
| SYS1-001..003c | Sprint 1: Secrets, `.agent-targets`, `init.sh`, `.tmp/` migration, Standards Sync | complete | Committed `a2faa2b`, `35e49e8` |
| SYS1-004 | Sprint 2: Canonical `context/models.yaml` Decision LUT | complete | 10/10 `test_decision_config.py` |
| SYS1-005 | Sprint 2: `config.py`, `env_loader.py`, `mode.py`, `rubric_loader.py` | complete | 49/49 `test_decision_core.py` (96.6% cov) |
| SYS1-006 | Sprint 2: Official SDK (`openai>=1.0.0`) & provider adapters | complete | 37/37 `test_decision_providers.py` |
| SYS1-007 | Sprint 2: `telemetry.py` & `decide.py` CLI + backoff/error surfacing | complete | 19/19 `test_decision_cli.py` |
| S2-5 | Sprint 2 Standards Sync (`tech-standards.md`) | complete | All validators pass |

---

## Next Tasks

| ID | Task | Priority | Depends On |
|----|------|----------|------------|
| SYS1-008 | Sprint 3: Update logging, tasks, handoff, and commit-message templates | high | SYS1-007 |
| SYS1-009 | Sprint 3: Extend `prepare-commit-msg.py` with `.git/.decisions-watermark.json` & `decisions=` rollup | critical | SYS1-007 |
| SYS1-010 | Sprint 3: Extend `workspace_conventions.py` with `decisions=` regex & `decision-log.jsonl` validation | critical | SYS1-007 |
| SYS1-011 | Sprint 3: Wire `decision-mode` precedence & DoD into `agents-md.yaml` + `Sys1` ROI in `tokenomics-audit.md` | high | SYS1-002, SYS1-008 |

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
