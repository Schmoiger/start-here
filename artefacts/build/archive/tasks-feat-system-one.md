# Tasks: System-One Decision Engine Integration

**Branch**: `feat/system-one`  
**Status**: In Progress (MVP Build Complete — Quality Review)  
**Decision-Mode**: off (remains `off` on this branch until Sprint 4 MVP verification completes)  
**Date**: 02/12/2026  
**Amended**: 02/12/2026

---

## Project Context

Every agent executing tasks on `feat/system-one` requires these baseline project artefacts:

- `artefacts/build/tasks-feat-system-one.md`: task index, sprint checklists, and per-task acceptance criteria
- `artefacts/build/subtask-plan.yaml`: machine-readable TDD subtask graph, context bundles, and disjoint file scopes
- `artefacts/product/requirements-harness.md`: approved System-One (`Sys1`) PRD (`REQ-DEC`, `REQ-RES`, `REQ-TEL`, `REQ-UC1` to `REQ-UC3`, `REQ-FIX`, `REQ-DOC`, `NFR-001` to `NFR-007`)
- `artefacts/product/open-questions-harness.md`: resolved calibration and governance decisions (`OQ-001` to `OQ-006`)
- `artefacts/architecture/architecture-harness.md`: `Sys0` / `Sys1` / `Sys2` systems architecture, `init` / `run` lifecycle phases, component contracts, 1:1 co-located gate-and-rubric layout, and troubleshooting
- `artefacts/architecture/architecture-decision-harness.md`: numbered ADRs (`ADR-001` to `ADR-007`)

---

## Decisions

| D | Decision | Rationale |
| :--- | :--- | :--- |
| D1 | Keep `Decision-Mode: off` on `feat/system-one` until Sprint 4 (`SYS1-017`) completes | Prevents circular dependency on unbuilt `Sys1` adapter during MVP implementation; flipping to `system-one` occurs only after Sprint 4 verification passes |
| D2 | Complete Sprint 0 (`SYS1-000`) AGY/Gemini projection review and cost-conscious model tiering before Sprint 1 | Ensures `.agents/skills/`, `GEMINI.md`, and `context/models.yaml` align with current Antigravity/Gemini models (`small` -> Flash, `medium` -> Hydrogen, `large` -> Neon) before bulk implementation begins |
| D3 | Use `context/models.yaml` (`tiers.decision`) as canonical LUT with fallback constants in `config.py`, official Python SDKs (`openai>=1.0.0` / TypeSafe SDK), and 1:1 co-located gates + rubrics in `context/scripts/decisions/gates/` (`OQ-001`, `ADR-001`) | Eliminates extra slug environment variables, avoids hand-rolled HTTP client wrappers, keeps prompts paired with gate code, and preserves vendor-agnostic workflows (`REQ-DEC-001` to `REQ-DEC-003`) |
| D4 | Extend `.agent-targets` with `kebab-case` `runtimes=`, `decision-engine=`, and `decision-mode=` keys, keeping legacy bare-line compatibility and strict `snake_case` (Python) vs `kebab-case` (YAML/CLI/Markdown) naming (`ADR-002`) | Zero new root dotfiles; existing downstream repositories upgrade cleanly via `git-subrepo`; prevents casing mismatches across agents (`REQ-DEC-004`, `REQ-DEC-005`, `NFR-007`) |
| D5 | Use bounded exponential backoff on transient errors (`429` / `5xx` / timeout), immediate verbatim provider error surfacing on hard faults (`401` / `402` / invalid schema), `HANDOFF.md` logging, and human escalation on repeated failure (`OQ-002`, `ADR-003`) | Drops hidden `.git/` circuit-breaker state files while surfacing actionable upstream OpenRouter errors and failing over safely to `Sys2` (`REQ-RES-001`, `REQ-RES-002`) |
| D6 | Govern `decision-mode` adherence via workflow/orchestrator Definition of Done rather than pre-commit diff blockers (`OQ-005`, `ADR-004`) | Allows legitimate `decision-mode=off` switches (rationale logged in `HANDOFF.md` + full `Sys2` execution) without brittle pre-commit false positives, while never auto-approving quality gates (`REQ-RES-003`) |
| D7 | Reconcile `secrets.md` and `secrets.py` to permit gitignored local `.env` while blocking tracked/staged `.env` (`ADR-005`) | Resolves onboarding contradiction with `README.md` and `.env.template` without weakening leak protection (`REQ-FIX-001`, `REQ-FIX-002`) |
| D8 | Lock commit trailer format to `decisions=<calls>/$<usd>[/degraded]` via `.git/.decisions-watermark.json` (`OQ-003`, `ADR-006`) | Compact, machine-parseable audit trail omitted when `0` calls occurred (`REQ-TEL-002`, `REQ-TEL-003`) |
| D9 | Store Phase 2 thresholds (`0.90` `tasks-review`, `0.85` `test-plan-review` and `sprint-review`, `narrow-only` on `final-holistic-review`) and `Sys0` `protected-paths` globs in `context/models.yaml` (`OQ-004`, `ADR-007`) | Enables empirical tuning without code edits while protecting high-risk surfaces at `Sys0` (`REQ-UC2-001`, `REQ-UC2-002`) |
| D10 | Patch `context/docs/rhythm-of-delivery.md` directly through its in-repo symlink alongside `agentic-framework.md` and `agentic-framework-reference.md` (`OQ-006`) | Keeps manuscript documentation synchronised and satisfies `framework_docs_staleness.py` (`REQ-DOC-002`) |
| D11 | Enforce strict `context/` subrepo push gate (`git-subrepo-operations.md` §5) | Never run `git subrepo push context` to upstream `main` from `feat/system-one`; commit locally in parent repo and push upstream only post-merge or to a feature branch |
| D12 | Enforce `@harness-analyst` ownership boundary (`context/agents/harness-analyst.md` §Boundaries) | `@harness-analyst` owns `context/agents/`, `context/rules/`, `context/skills/`, `context/templates/`, `context/workflows/`, `context/scripts/validators/`, `context/scripts/generators/`, `context/scripts/prepare-commit-msg.py`, and `context/models.yaml`; `@python-coder` owns `context/scripts/decisions/` and `pyproject.toml` SDK deps; `@devops` owns root `init.sh` and `.env.template`; `@documentation` owns READMEs and `context/docs/` prose; `@solution-architect` owns `artefacts/architecture/architecture-harness.md`; `@functional-tester` owns RED test authorship |
| D13 | Preserve two-commit TDD history (separate RED and GREEN commits) | Maintains auditable Detroit-school TDD discipline across all code and validator tasks |

---

## Task Index

### Planning & Architecture (Pre-Build)

| ID | Priority | Status | Blocked By | Task |
| :--- | :--- | :--- | :--- | :--- |
| PRD-001 | critical | completed | - | Author and approve `Sys1` PRD (`requirements-harness.md`) and resolve `OQ-001` to `OQ-006` |
| ARCH-001 | critical | completed | PRD-001 | Author `Sys0`/`Sys1`/`Sys2` architecture (`architecture-harness.md`) and ADRs (`ADR-001` to `ADR-007`) |
| PLAN-001 | critical | completed | ARCH-001 | Decompose `Sys1` integration into TDD build plan (`tasks-feat-system-one.md`) and `subtask-plan.yaml` |

### Sprint 0: Pre-Task (AGY/Gemini Projection & Cost-Conscious Model Tiering)

| ID | Priority | Status | Blocked By | Task |
| :--- | :--- | :--- | :--- | :--- |
| SYS1-000 | critical | completed | PLAN-001 | Review and update Antigravity/Gemini projection (`.agents/skills/`, `GEMINI.md`, `adapters/gemini/`) and update Google/Gemini tier mapping in `context/models.yaml` (`small` -> Flash, `medium` -> Hydrogen, `large` -> Neon) |

### MVP Phase 1 Build (Sprints 1 to 4: Recommended for Immediate Approval)

| ID | Priority | Status | Blocked By | Task |
| :--- | :--- | :--- | :--- | :--- |
| SYS1-001 | critical | completed | SYS1-000 | Reconcile local `.env` policy in `context/rules/secrets.md` and `context/scripts/validators/secrets.py` |
| SYS1-002 | critical | completed | SYS1-000 | Extend `.agent-targets` parser in `generate_adapters.py` and `adapter_drift.py` for `kebab-case` `key=value` and legacy formats |
| SYS1-003 | high | completed | SYS1-001 | Update `.env.template` and harden `init.sh` with `--decision-engine`, `--decision-mode`, and pre-flight error surfacing + recovery |
| SYS1-003b | high | completed | SYS1-000 | Migrate `/tmp/` scratch references across `context/` to workspace-local gitignored `.tmp/` and regenerate adapters |
| SYS1-003c | medium | completed | SYS1-001, SYS1-003b | Sprint 1 Standards Sync: update `context/standards/security-standards.md` (gitignored `.env` + `OPENROUTER_API_KEY`) and `context/standards/agent-standards.md` (`.tmp/` scratch) |
| SYS1-004 | critical | completed | SYS1-000 | Extend `context/models.yaml` with `kebab-case` `tiers.decision.providers`, `gates` thresholds, and `protected-paths` |
| SYS1-005 | critical | completed | SYS1-004 | Implement `config.py`, `env_loader.py`, `mode.py`, and `rubric_loader.py` in `context/scripts/decisions/` |
| SYS1-006 | critical | completed | SYS1-005 | Add official Python SDKs (`openai>=1.0.0` via `uv add`) to `pyproject.toml` and implement `base.py`, `openrouter.py`, `typesafe.py`, `local.py`, and `noop.py` adapters |
| SYS1-007 | critical | completed | SYS1-006 | Implement `telemetry.py` and `decide.py` CLI (`evaluate`, `preflight`, `status`) with transient exponential backoff and immediate hard-fault surfacing |
| SYS1-008 | high | completed | SYS1-007 | Update logging, tasks, handoff, and commit-message templates for `decision-log.jsonl`, `Decision-Mode`, and `decisions=` fields |
| SYS1-009 | critical | completed | SYS1-007 | Extend `prepare-commit-msg.py` with `.git/.decisions-watermark.json` and `decisions=` trailer rollup |
| SYS1-010 | critical | completed | SYS1-007 | Extend `workspace_conventions.py` with `decisions=` trailer regex and `decision-log.jsonl` metrics validation |
| SYS1-011 | high | completed | SYS1-002, SYS1-008 | Wire `decision-mode` precedence and DoD governance into `agents-md.yaml` and add `Sys1` ROI section to `tokenomics-audit.md` |
| SYS1-012 | critical | completed | SYS1-007 | Implement Phase 1 MVP 1:1 co-located gates and rubrics (`prune.py` + `prune-rubric.yaml`, `fitness.py` + `fitness-rubric.yaml`, `triage.py` + `triage-rubric.yaml`) |
| SYS1-013 | high | completed | SYS1-011, SYS1-012 | Author `context/skills/system-one-decisions.md` and wire Phase 1 invocation, `HANDOFF.md` error/rationale logging, and repeated-failure escalation into `orchestrator.md` |
| SYS1-014 | medium | completed | SYS1-003, SYS1-013 | Update operational repo documentation (`README.md`, `context/README.md`, `context/workflows/README.md`, `context/scripts/validators/README.md`) |
| SYS1-015 | medium | completed | SYS1-013 | Update framework manuscript docs (`agentic-framework.md`, `agentic-framework-reference.md`, `rhythm-of-delivery.md`) with `Sys0`/`Sys1`/`Sys2` framing and SemVer `MINOR` bumps |
| SYS1-016 | high | completed | SYS1-013 | Expand `artefacts/architecture/architecture-harness.md` into a comprehensive full-harness architecture document covering all layers, adapters, telemetry, subrepo distribution, validators, and `Sys0`/`Sys1`/`Sys2` |
| SYS1-017 | critical | completed | SYS1-009, SYS1-010, SYS1-014, SYS1-015, SYS1-016 | Run full adapter regeneration, validator suite, and `pytest` verification across all MVP modules |

### Post-MVP Roadmap (Sprints 5 to 6: Deferred Pending Human Green-Light)

| ID | Priority | Status | Blocked By | Task |
| :--- | :--- | :--- | :--- | :--- |
| SYS1-018 | medium | completed | SYS1-017 | Implement Phase 2 `gates/review_gate.py` + `gates/review-gate-rubric.yaml` for calibrated `build.yaml` gate pre-screening and `Sys0` protected-path escalation |
| SYS1-019 | medium | completed | SYS1-017 | Implement Phase 2 `gates/derive_drift.py` + `gates/derive-drift-rubric.yaml` for `derive-spec.yaml` drift and confidence pre-classification |
| SYS1-020 | medium | completed | SYS1-018, SYS1-019 | Wire Phase 2 gate pre-screening and `derive-spec` pre-classification into `system-one-decisions.md` and `orchestrator.md` |
| SYS1-021 | low | completed | SYS1-020 | Implement Phase 3 `gates/compliance.py` + `gates/compliance-rubric.yaml` for `bugfix`, Detroit-school test, commit, and anti-slop checks |
| SYS1-022 | low | completed | SYS1-021 | Implement Phase 3 `gates/safety.py` + `gates/safety-rubric.yaml` with offline `advisory-warn` fallback and pre-gate skill wiring |

---

## Sprint Checklists

### Sprint 0: Pre-Task (AGY/Gemini Projection & Cost-Conscious Model Tiering)

#### - [x] S0-1. Antigravity/Gemini Projection Review & Model Tiering (`SYS1-000`)

- [x] RED: `@functional-tester` writes failing assertions in `context/scripts/tests/test_gemini_adapter.py` verifying current Antigravity/Gemini projection output (`.agents/skills/`, `GEMINI.md`) and `context/models.yaml` Google/Gemini tier mapping (`small` -> Flash, `medium` -> Hydrogen, `large` -> Neon)
- [x] GREEN: `@harness-analyst` reviews and updates `context/scripts/generators/adapters/gemini/` and `context/models.yaml` Google/Gemini tier mappings, regenerates projections (`generate_adapters.py`), and validates `agent_definitions.py`, `adapter_drift.py`, and `test_gemini_adapter.py`
- [x] Confirmed cost-conscious model tier mapping active before Sprint 1 dispatches (`ae0c55b`)

---

### Sprint 1: Incidental Fixes & Config Foundation (MVP)

#### - [x] S1-1. Local `.env` & Secrets Validator Reconciliation (`SYS1-001`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_validators.py` for gitignored `.env` pass, `git add -f .env` fail, `.env.template` pass, and hardcoded source secret fail
- [x] GREEN: `@harness-analyst` updates `context/rules/secrets.md` and `context/scripts/validators/secrets.py`
- [x] Coverage >= 95% on modified validator paths (`a2faa2b`)

#### - [x] S1-2. Backwards-Compatible `.agent-targets` Parser (`SYS1-002`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_adapters_core.py` and `test_adapter_drift.py` for `runtimes=` + `decision-engine=` + `decision-mode=` and legacy bare lines
- [x] GREEN: `@harness-analyst` updates `context/scripts/generators/generate_adapters.py` and `context/scripts/validators/adapter_drift.py`
- [x] Coverage >= 95% on modified parser logic (`a2faa2b`)

#### - [x] S1-3. `.env.template` & `init.sh` Pre-Flight Hardening (`SYS1-003`)

- [x] RED: `@functional-tester` writes failing CLI tests in `context/scripts/tests/test_init_preflight.py` covering `--help`, `--decision-engine`, `--decision-mode`, `-y` fallback, missing key, and mock `HTTP 402` verbatim error surfacing + recovery
- [x] GREEN: `@devops` updates `.env.template` (`OPENROUTER_API_KEY=""`) and `init.sh` Step 2 + Step 4 pre-flight flow
- [x] All `init.sh` tests green (`a2faa2b`)

#### - [x] S1-4. Workspace Scratch Migration: `/tmp/` to `.tmp/` (`SYS1-003b`)

- [x] Migrated `/tmp/` scratch references across 21 canonical `context/` files to workspace-local gitignored `.tmp/`; regenerated all 31 adapter projections and verified `adapter_drift.py` (`a2faa2b`)

#### - [x] S1-5. Sprint 1 Standards Sync (`SYS1-003c`)

- [x] Updated `context/standards/security-standards.md` (gitignored `.env` + `OPENROUTER_API_KEY` policy) and `context/standards/agent-standards.md` (workspace `.tmp/` scratch convention)

#### S1 Sprint Review

- [ ] `@code-reviewer` approved
- [ ] `@security-tester` approved (confirm zero secret leakage and `.env` staging block)

---

### Sprint 2: Core `Sys1` Decision Adapter, Official SDKs & Backoff/Error Surfacing (MVP)

#### - [x] S2-1. Canonical `context/models.yaml` Decision LUT (`SYS1-004`)

- [x] RED: `@functional-tester` writes failing schema tests in `context/scripts/tests/test_decision_config.py` verifying `kebab-case` `tiers.decision.providers` (`openrouter`, `typesafe`, `local`, `noop`), `retry-max-attempts`, `gates`, and `protected-paths`
- [x] GREEN: `@harness-analyst` updates `context/models.yaml` and runs `agent_definitions.py` + `adapter_drift.py` (10/10 pass)

#### - [x] S2-2. Config, `.env` Loader, `decision-mode` Precedence & Rubric Loader (`SYS1-005`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_decision_core.py` (16-case `decision-mode` precedence truth table, `env -i` `.env` parsing + redaction, fallback constant LUT, `kebab-case` rubric schema validation)
- [x] GREEN: `@python-coder` implements `context/scripts/decisions/{__init__.py,config.py,env_loader.py,mode.py,rubric_loader.py}` (49 passed, 96.6% coverage)
- [x] Coverage >= 95% on changed files

#### - [x] S2-3. Official SDK Dependencies & Provider Adapters (`SYS1-006`)

- [x] RED: `@functional-tester` writes failing mock-SDK tests in `context/scripts/tests/test_decision_providers.py` for `openrouter` (OpenAI SDK + `usage.cost` extraction + `/api/v1/auth/key` preflight), `typesafe`, `local`, and `noop`
- [x] GREEN: `@python-coder` adds `openai>=1.0.0` (and TypeSafe SDK where applicable) to `pyproject.toml` via `uv add` and implements `context/scripts/decisions/providers/{__init__.py,base.py,openrouter.py,typesafe.py,local.py,noop.py}` (37 passed)
- [x] Coverage >= 95% on changed files

#### - [x] S2-4. Exponential Backoff, Hard-Fault Surfacing, Telemetry & `decide.py` CLI (`SYS1-007`)

- [x] RED: `@functional-tester` writes failing fault-injection tests in `context/scripts/tests/test_decision_cli.py` (bounded exponential backoff on `429`/`503`/timeout, immediate verbatim error surfacing with zero retries on `401`/`402`/invalid schema, zero `.git/.decision-circuit.json` creation, `decision-log.jsonl` append, clean `git status`)
- [x] GREEN: `@python-coder` implements `context/scripts/decisions/{telemetry.py,decide.py}` (19 passed)
- [x] Coverage >= 95% on all `context/scripts/decisions/` files

#### - [x] S2-5. Sprint 2 Standards Sync

- [x] Updated `context/standards/tech-standards.md` with official SDK dependencies (`openai>=1.0.0` / TypeSafe SDK) and `Sys1` decision engine adapter conventions upon Sprint 2 completion

#### S2 Sprint Review

- [ ] `@code-reviewer` approved
- [ ] `@security-tester` approved (confirm secret redaction and fail-closed gate behaviour)

---

### Sprint 3: Spend Telemetry, Validators & `decision-mode` Wiring (MVP)

#### - [x] S3-1. Harness Templates Update (`SYS1-008`)

- [x] `@harness-analyst` updates `context/templates/logging-template.md`, `tasks-doc-template.md`, `handoff-template.md`, and `commit-message-template.md`
- [x] `verify_typst_formatting.py` and `tech_writing.py spelling` exit `0`

#### - [x] S3-2. Watermarked `prepare-commit-msg.py` Rollup (`SYS1-009`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_runtime_telemetry.py` covering `0` calls (omitted), healthy delta (`decisions=14/$0.004`), degraded delta (`decisions=3/$0.001/degraded`), and truncated log watermark reset
- [x] GREEN: `@harness-analyst` updates `context/scripts/prepare-commit-msg.py`
- [x] Coverage >= 95% on added functions

#### - [x] S3-3. `workspace_conventions.py` Trailer Regex & Metrics Validation (`SYS1-010`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_validators.py` for `decisions=` trailer grammar and `decision-log.jsonl` `kebab-case` schema validation
- [x] GREEN: `@harness-analyst` updates `context/scripts/validators/workspace_conventions.py`
- [x] Coverage >= 95% on added functions

#### - [x] S3-4. `decision-mode` Projection & Tokenomics Audit Skill (`SYS1-011`)

- [x] RED: `@functional-tester` writes failing test in `context/scripts/tests/test_e2e_compilation.py` confirming `AGENTS.md` includes `decision-mode` precedence and DoD governance instructions from `agents-md.yaml`
- [x] GREEN: `@harness-analyst` updates `context/workflows/agents-md.yaml` and `context/skills/tokenomics-audit.md`, then runs `generate_adapters.py` and `adapter_drift.py`

#### - [x] S3-5. Sprint 3 Standards Sync

- [x] Update `context/standards/workflow-standards.md` (`decision-mode` precedence, DoD governance, and `decisions=<calls>/$<usd>[/degraded]` commit trailer telemetry) upon Sprint 3 completion

#### S3 Sprint Review

- [ ] `@code-reviewer` approved
- [ ] `@security-tester` approved

---

### Sprint 4: Phase 1 MVP Gates, Dual Documentation & Full-Harness Architecture Expansion (MVP)

#### - [x] S4-1. Phase 1 1:1 Co-Located Gate Scripts & Rubrics (`SYS1-012`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_decision_gates_p1.py` covering `prune.py` + `prune-rubric.yaml` (`< 2,500` tokens, implementer/reviewer parity), `fitness.py` + `fitness-rubric.yaml` (`H1`-`H8` + `R1`-`R7` verdicts), and `triage.py` + `triage-rubric.yaml` (repeated root-cause detection + `< 300` token summary)
- [x] GREEN: `@python-coder` implements `context/scripts/decisions/gates/{__init__.py,prune.py,prune-rubric.yaml,fitness.py,fitness-rubric.yaml,triage.py,triage-rubric.yaml}`
- [x] BLUE: `@python-coder` refactors prompt payload builders for token budget discipline (`<= 1,000` tokens per call)
- [x] Coverage >= 95% on Phase 1 gate modules

#### - [x] S4-2. Operational Skill & Orchestrator Wiring (`SYS1-013`)

- [x] `@harness-analyst` creates `context/skills/system-one-decisions.md` and updates `context/agents/orchestrator.md` (Phase 1 gate invocation, `HANDOFF.md` error/rationale logging, repeated-failure human escalation, workflow DoD governance, zero `*-jev.yaml` invariant)
- [x] `agent_definitions.py`, `generate_adapters.py`, and `adapter_drift.py` exit `0`

#### - [x] S4-3. Operational Repository Documentation (`SYS1-014`)

- [x] `@documentation` updates `README.md`, `context/README.md`, `context/workflows/README.md`, and `context/scripts/validators/README.md`
- [x] `tech_writing.py spelling` and `verify_typst_formatting.py` exit `0`

#### - [x] S4-4. Book-Manuscript Documentation (`SYS1-015`)

- [x] `@documentation` updates `context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md` (via symlink) with `Sys0`/`Sys1`/`Sys2` framing and SemVer `MINOR` bumps per `doc-standards.md` §8.2
- [x] `framework_docs_staleness.py`, `tech_writing.py spelling`, and `verify_typst_formatting.py` exit `0`

#### - [x] S4-5. Full-Harness Architecture Expansion (`SYS1-016`)

- [x] `@solution-architect` expands `artefacts/architecture/architecture-harness.md` into a comprehensive architecture document covering the entire Agentic Orchestration Harness (canonical core, runtime adapter generators, git-embedded telemetry, `git-subrepo` distribution, `Sys0` validator suite, and `Sys0`/`Sys1`/`Sys2` integration)
- [x] `tech_writing.py spelling` and `verify_typst_formatting.py` exit `0`

#### - [x] S4-6. Full MVP Verification Sweep (`SYS1-017`)

- [x] `@harness-analyst` runs `generate_adapters.py`, `agent_definitions.py`, `adapter_drift.py`, `framework_docs_staleness.py`, `secrets.py`, and full `uv run pytest context/scripts/tests/ -v`
- [x] Zero `*-jev.yaml` files exist in `context/workflows/`
- [ ] Human operator reviews MVP and decides whether to enable `Decision-Mode: system-one` and proceed to Sprints 5 to 6

#### S4 Quality & Holistic Review Gates

- [ ] `@tech-lead` `quality-review` approved (aggregate >= 95% coverage on new/changed files, docs accurate)
- [ ] Final holistic review (`@solution-architect`, `@tech-lead`, `@principles-reviewer`) approved

---

### Sprint 5: Post-MVP Phase 2 Review Gate Pre-Screening & `derive-spec` Drift

#### - [x] S5-1. `build.yaml` Review Gate Pre-Screener (`SYS1-018`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_decision_gates_p2.py` for `0.90` / `0.85` thresholds, `narrow-only` on `final-holistic-review`, and `Sys0` `protected-paths` escalation
- [x] GREEN: `@python-coder` implements `context/scripts/decisions/gates/review_gate.py` and `context/scripts/decisions/gates/review-gate-rubric.yaml` (28 passed, 98% coverage)

#### - [x] S5-2. `derive-spec.yaml` Drift & Confidence Pre-Classifier (`SYS1-019`)

- [x] RED: `@functional-tester` writes failing tests in `context/scripts/tests/test_decision_derive.py` for `repo-index.json` drift ranking and confidence bands (`Verified`, `Needs Confirmation`, `Assumed`)
- [x] GREEN: `@python-coder` implements `context/scripts/decisions/gates/derive_drift.py` and `context/scripts/decisions/gates/derive-drift-rubric.yaml` (17 passed, 100% coverage)

#### - [x] S5-3. Phase 2 Orchestrator & Skill Wiring (`SYS1-020`)

- [x] `@harness-analyst` updates `context/skills/system-one-decisions.md` and `context/agents/orchestrator.md`, regenerates adapters (`32 updated`), and verifies `adapter_drift.py` and `agent_definitions.py`

---

### Sprint 6: Future Phase 3 Semantic Compliance & Runtime Safety Guardrails

#### - [x] S6-1. Semantic Workflow & Pre-Commit Compliance (`SYS1-021`)

- [x] RED: `@functional-tester` writes failing adversarial fixture tests in `context/scripts/tests/test_decision_gates_p3.py` (`bugfix` causal chains, mock-tautology tests, `INSTEAD` formatting, AI-slop drafts)
- [x] GREEN: `@python-coder` implements `context/scripts/decisions/gates/compliance.py` and `context/scripts/decisions/gates/compliance-rubric.yaml` (16 passed, 100% coverage)

#### - [x] S6-2. Runtime Safety Guardrails & Offline Advisory Fallback (`SYS1-022`)

- [x] RED: `@functional-tester` writes failing adversarial tests in `context/scripts/tests/test_decision_safety.py` (obfuscated destructive shell commands, prose-embedded credentials, scope creep, offline `advisory-warn` fallback)
- [x] GREEN: `@python-coder` implements `context/scripts/decisions/gates/safety.py` and `context/scripts/decisions/gates/safety-rubric.yaml` (11 passed, 98% coverage); `@harness-analyst` wires Phase 3 pre-gate invocation in `context/skills/system-one-decisions.md`

---

## Task Specifications

---

## Task

SYS1-000: Review and update the Antigravity/Gemini projection (`.agents/skills/`, `GEMINI.md`, `context/scripts/generators/adapters/gemini/`) for current AGY models and update Google/Gemini tier mappings in `context/models.yaml` (`small` -> Flash, `medium` -> Hydrogen, `large` -> Neon) for cost-conscious execution. Owner: `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `context/models.yaml` maps Google/Gemini `small` to Flash, `medium` to Hydrogen, and `large` to Neon.
- `context/scripts/generators/adapters/gemini/` generates clean, current Antigravity/Gemini projections (`.agents/skills/`, `GEMINI.md`) verified by `generate_adapters.py` and `adapter_drift.py`.
- `uv run pytest context/scripts/tests/test_gemini_adapter.py -v` and `uv run python context/scripts/validators/agent_definitions.py` exit `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/context/models.yaml`

---

## Task

SYS1-001: Reconcile local `.env` policy in `context/rules/secrets.md` and `context/scripts/validators/secrets.py` (`REQ-FIX-001`, `ADR-005`). Owner: `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `context/rules/secrets.md` permits gitignored local `.env` files and committed `.env.template` files while forbidding tracked/staged `.env` files and hardcoded secrets in source files.
- `uv run python context/scripts/validators/secrets.py` exits `0` when an untracked gitignored `.env` containing realistic API keys exists on disk.
- `uv run python context/scripts/validators/secrets.py` exits `1` when `.env` is force-staged (`git add -f .env`) or when a hardcoded secret appears in a tracked source file.
- `uv run pytest context/scripts/tests/test_validators.py -k secrets -v` exits `0` with >= 95% coverage on modified lines of `secrets.py`.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/validators/secrets.py`

---

## Task

SYS1-002: Extend `.agent-targets` parser in `context/scripts/generators/generate_adapters.py` and `context/scripts/validators/adapter_drift.py` to support `kebab-case` `runtimes=...`, `decision-engine=...`, and `decision-mode=...` key-value lines alongside legacy bare lines (`REQ-DEC-005`, `ADR-002`). Owner: `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `load_configured_targets()` parses `runtimes=cline,claude`, `decision-engine=openrouter`, and `decision-mode=system-one` into `["cline", "claude"]` while ignoring `decision-engine=` and `decision-mode=`.
- Legacy single-line bare `.agent-targets` (for example `cline`) continues to parse identically with zero breaking changes.
- `uv run pytest context/scripts/tests/test_adapters_core.py context/scripts/tests/test_adapter_drift.py -v` exits `0` with >= 95% coverage on modified lines.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/generators/generate_adapters.py`

---

## Task

SYS1-003: Update `.env.template` with `OPENROUTER_API_KEY=""` and harden `init.sh` to configure `runtimes=`, `decision-engine=`, and `decision-mode=` in `.agent-targets` and execute live pre-flight credential/credit verification with verbatim error surfacing and interactive/non-interactive recovery (`REQ-FIX-003`, `REQ-FIX-004`, `REQ-DEC-005`, `ADR-002`, `ADR-005`). Owner: `@devops` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `.env.template` includes `OPENROUTER_API_KEY=""` with usage comment and passes `secrets.py`.
- `./init.sh --help` documents `--decision-engine` (`openrouter`, `typesafe`, `local`, `off`), `--decision-mode` (`system-one`, `off`), and `--offline-ok`.
- Interactive and `-y` executions write `runtimes=...`, `decision-engine=...`, and `decision-mode=...` to `.agent-targets` and invoke `decide.py preflight` when `decision-mode=system-one`.
- Missing `OPENROUTER_API_KEY` or simulated `HTTP 402` prints the upstream error message and offers interactive `[r] Retry / [o] Switch to off / [c] Continue offline` or deterministic `-y` fallback to `decision-mode=off` without leaving partial state.
- `uv run pytest context/scripts/tests/test_init_preflight.py -v` exits `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/init.sh`

---

## Task

SYS1-004: Extend `tiers.decision` in `context/models.yaml` with `kebab-case` keys (`default-provider`, `max-total-tokens`, `retry-max-attempts`, `providers` for `openrouter`, `typesafe`, `local`, `noop`, Phase 2 `gates` thresholds, and `Sys0` `protected-paths` globs) (`REQ-DEC-001`, `REQ-DEC-002`, `REQ-UC2-001`, `OQ-001`, `OQ-004`, `ADR-001`, `ADR-007`). Owner: `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `context/models.yaml` parses cleanly via `yaml.safe_load` and defines `openrouter`, `typesafe`, `local`, and `noop` under `tiers.decision.providers` using `kebab-case` keys (`model-slug`, `base-url`, `api-key-env`, `runtime-alias`).
- `tiers.decision.gates` declares `0.90` for `tasks-review`, `0.85` for `test-plan-review` and `sprint-review`, and `narrow-only: true` for `final-holistic-review`.
- `uv run pytest context/scripts/tests/test_decision_config.py -v` and `uv run python context/scripts/validators/agent_definitions.py` exit `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/context/models.yaml`

---

## Task

SYS1-005: Implement `config.py`, `env_loader.py`, `mode.py`, and `rubric_loader.py` inside `context/scripts/decisions/` covering YAML LUT + fallback constants, non-interactive `.env` parsing with secret redaction, four-level `decision-mode` precedence, and `kebab-case` rubric schema validation (`REQ-DEC-001`, `REQ-DEC-004`, `REQ-DEC-005`, `REQ-FIX-002`, `NFR-005`, `NFR-007`, `ADR-001`, `ADR-002`, `ADR-005`). Owner: `@python-coder` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `config.py` resolves provider slugs, base URLs, retry limits, and thresholds from `context/models.yaml` and falls back cleanly to `DEFAULT_DECISION_LUT` when YAML is absent.
- `env_loader.py` loads unset keys from repo-root `.env` under `env -i` and redacts all loaded secret values from stderr, logs, and exceptions (`0` leaked credential characters).
- `mode.py` passes all 16 combinations of the four-level `decision-mode` precedence truth table (`--decision-mode`/`DECISION_MODE` -> branch `Decision-Mode` -> `.agent-targets` -> `off`) and defaults safely to `("off", "noop")`.
- `rubric_loader.py` validates `kebab-case` rubric output fields and confidence bounds (`0.0 <= confidence <= 1.0`), raising `ProviderFaultError(fault_code="invalid-schema", transient=False)` on mismatch.
- `uv run pytest context/scripts/tests/test_decision_core.py --cov=context/scripts/decisions --cov-report=term-missing -v` exits `0` with >= 95% coverage.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/config.py`

---

## Task

SYS1-006: Add official Python SDK dependencies (`openai>=1.0.0`, plus official TypeSafe SDK where applicable) to `pyproject.toml` via `uv add` and implement `DecisionProvider` ABC and concrete adapters (`openrouter.py`, `typesafe.py`, `local.py`, `noop.py`) with registry factory in `context/scripts/decisions/providers/` (`REQ-DEC-001`, `REQ-DEC-002`, `NFR-003`, `NFR-006`, `ADR-001`). Owner: `@python-coder` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `pyproject.toml` declares `openai>=1.0.0` (added cleanly via `uv add`) alongside existing `httpx>=0.27.0` and `pyyaml>=6.0`.
- Provider registry resolves `openrouter`, `typesafe`, `local`, and `noop` without hardcoding vendor URLs outside `context/models.yaml` and `config.py`.
- `OpenRouterProvider` uses the official OpenAI Python SDK targeting `https://openrouter.ai/api/v1`, sends `extra_body={"usage": {"include": True}}` and `response_format={"type": "json_object"}`, extracts `usage.cost` into `spend_usd`, enforces `max_tokens` ceilings, and implements `preflight()` against `/api/v1/auth/key`.
- `NoopProvider` performs zero network I/O and returns immediate `escalate-ide` metadata with `0` tokens and `$0.0` spend.
- `uv run pytest context/scripts/tests/test_decision_providers.py --cov=context/scripts/decisions/providers --cov-report=term-missing -v` exits `0` with >= 95% coverage.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/providers/base.py`

---

## Task

SYS1-007: Implement append-only JSONL telemetry writer (`telemetry.py`) and `decide.py` CLI (`evaluate`, `preflight`, `status`) with bounded exponential backoff on transient faults (`429`/`5xx`/timeout) and immediate verbatim error surfacing on hard faults (`401`/`402`/invalid schema) (`REQ-RES-001` to `REQ-RES-003`, `REQ-TEL-001`, `NFR-001`, `NFR-002`, `NFR-004`, `OQ-002`, `ADR-003`, `ADR-006`). Owner: `@python-coder` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- Simulated transient `HTTP 429`, `503`, and timeout faults retry with bounded exponential backoff (up to `retry-max-attempts`, default `3`) and create zero `.git/.decision-circuit.json` files.
- Simulated hard `HTTP 401`, `402`, and malformed schema faults perform zero retries, surface the verbatim provider error message in `stderr` and JSON `error-message`, append one `outcome="degraded"` record with `http-status` to `artefacts/build/metrics/decision-log.jsonl`, return `action="escalate-ide"` with exit `0`, and leave `git status` clean of `HANDOFF.md` edits.
- `decision-mode=off` and faulted calls never return `short-circuit` or `pass` on a `gate: true` phase.
- `uv run pytest context/scripts/tests/test_decision_cli.py --cov=context/scripts/decisions --cov-report=term-missing -v` exits `0` with >= 95% coverage.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/decide.py`

---

## Task

SYS1-008: Update canonical harness templates (`logging-template.md`, `tasks-doc-template.md`, `handoff-template.md`, `commit-message-template.md`) to document `decision-log.jsonl` `kebab-case` schema, `Decision-Mode` branch/handoff state + rationale logging, and hook-owned `decisions=` commit trailer field (`REQ-TEL-001`, `REQ-TEL-002`, `REQ-RES-002`, `REQ-RES-003`, `ADR-003`, `ADR-004`, `ADR-006`). Owner: `@harness-analyst`.

### Workflow

build

### Acceptance Criteria

- `context/templates/logging-template.md` defines the 14-field `kebab-case` `decision-log.jsonl` schema and valid `outcome` enum values (`short-circuit`, `narrow`, `escalate`, `pass`, `block`, `degraded`).
- `context/templates/tasks-doc-template.md` and `context/templates/handoff-template.md` include `Decision-Mode` status, error logging, and `decision-mode=off` rationale requirements.
- `context/templates/commit-message-template.md` documents the hook-owned `decisions=<calls>/$<usd>[/degraded]` trailer field.
- `uv run python context/scripts/validators/tech_writing.py spelling` and `verify_typst_formatting.py` exit `0` on all four templates.

### Primary Output Path

`/Users/avi/Repos/start-here/context/templates/logging-template.md`

---

## Task

SYS1-009: Extend `context/scripts/prepare-commit-msg.py` with `.git/.decisions-watermark.json` delta aggregation and `decisions=<calls>/$<usd>[/degraded]` trailer injection (`REQ-TEL-002`, `OQ-003`, `ADR-006`). Owner: `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `extract_decision_delta()` reads new lines from `artefacts/build/metrics/decision-log.jsonl` starting at the `.git/.decisions-watermark.json` byte offset, resetting to `0` if the log was truncated.
- Zero delta calls omit `decisions=` completely; healthy calls emit `decisions=14/$0.004`; any degraded call in the delta emits `decisions=3/$0.001/degraded`.
- Hook remains fail-safe (never exits non-zero on missing/corrupt log files).
- `uv run pytest context/scripts/tests/test_runtime_telemetry.py -v` exits `0` with >= 95% coverage on added functions.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/prepare-commit-msg.py`

---

## Task

SYS1-010: Extend `context/scripts/validators/workspace_conventions.py` to validate `decisions=<calls>/$<usd>[/degraded]` in `Agent-Session:` and validate `decision-log.jsonl` `kebab-case` schema under `metrics` (`REQ-TEL-001`, `REQ-TEL-003`, `OQ-003`, `ADR-004`, `ADR-006`). Owner: `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `workspace_conventions.py commit-msg` exits `0` for omitted `decisions=`, `decisions=14/$0.004`, and `decisions=3/$0.001/degraded`, and exits `1` on malformed `decisions=` tokens.
- `workspace_conventions.py metrics` validates `artefacts/build/metrics/decision-log.jsonl` across `pass`, `escalate`, `short-circuit`, `narrow`, `block`, and `degraded` records while preserving `session-log.jsonl` validation.
- No pre-commit diff blocker rejects `.agent-targets` or `tasks-*.md` `decision-mode=off` changes (`ADR-004`).
- `uv run pytest context/scripts/tests/test_validators.py -v` exits `0` with >= 95% coverage on added functions.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/validators/workspace_conventions.py`

---

## Task

SYS1-011: Wire four-level `decision-mode` resolution and Definition-of-Done governance into `context/workflows/agents-md.yaml` (projected into `AGENTS.md` via `generate_adapters.py`) and extend `context/skills/tokenomics-audit.md` with `Sys1` Decision Engine ROI accounting (`REQ-DEC-006`, `REQ-TEL-004`, `ADR-002`, `ADR-004`, `ADR-006`). Owner: `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `context/workflows/agents-md.yaml` instructs agents to resolve `{decision-mode}` via the four-level precedence, load `context/skills/system-one-decisions.md` when `system-one` is active, and record rationale in `HANDOFF.md` when `decision-mode=off` is used.
- `context/skills/tokenomics-audit.md` adds `artefacts/build/metrics/decision-log.jsonl` as a data source and defines the `Sys1` Decision Engine ROI table comparing API USD spend against avoided `Sys2` subagent tokens.
- `uv run python context/scripts/generators/generate_adapters.py`, `adapter_drift.py`, and `uv run pytest context/scripts/tests/test_e2e_compilation.py -v` exit `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/context/workflows/agents-md.yaml`

---

## Task

SYS1-012: Implement Phase 1 MVP 1:1 co-located gate scripts and `kebab-case` YAML rubrics (`prune.py` + `prune-rubric.yaml`, `fitness.py` + `fitness-rubric.yaml`, `triage.py` + `triage-rubric.yaml`) inside `context/scripts/decisions/gates/` (`REQ-DEC-003`, `REQ-UC1-001` to `REQ-UC1-003`, `NFR-003`, `NFR-007`, `ADR-001`). Owner: `@python-coder` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- `prune.py` (`prune-rubric.yaml`) selects applicable standard sections (`path` + `§Section`), optional rules, and skills with injected overhead `< 2,500` tokens while enforcing identical rubric citations between implementers and reviewers.
- `fitness.py` (`fitness-rubric.yaml`) evaluates `H1` to `H8` numeric heuristics and pre-scores `R1` to `R7` into typed `GREEN`, `AMBER`, or `RED` verdicts without bypassing human `APPROVED` sign-off on `hitl`.
- `triage.py` (`triage-rubric.yaml`) classifies consecutive stack traces into repeated root-cause loops and `multi-agent-workflows.md` §1 escalation actions (`resolve-dispatch`, `resolve-document`, `forward-to-human`) with compact summary `< 300` tokens.
- `uv run pytest context/scripts/tests/test_decision_gates_p1.py --cov=context/scripts/decisions/gates --cov-report=term-missing -v` exits `0` with >= 95% coverage.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/gates/prune.py`

---

## Task

SYS1-013: Author `context/skills/system-one-decisions.md` and wire Phase 1 gate invocation, `HANDOFF.md` error/rationale logging, workflow DoD governance, and repeated-failure human escalation into `context/agents/orchestrator.md` (`REQ-UC1-001` to `REQ-UC1-003`, `REQ-DEC-003`, `REQ-RES-002`, `REQ-RES-003`, `ADR-003`, `ADR-004`). Owner: `@harness-analyst`.

### Workflow

build

### Acceptance Criteria

- `context/skills/system-one-decisions.md` documents `decide.py` CLI usage, `decision-mode` precedence, 1:1 co-located Phase 1 gates, bounded transient backoff, immediate hard-fault surfacing, and DoD governance.
- `context/agents/orchestrator.md` references `system-one-decisions.md` in frontmatter skills and instructs `@orchestrator` to log degraded responses or `decision-mode=off` rationale in `artefacts/build/HANDOFF.md` and raise a human escalation on repeated failure.
- Zero `*-jev.yaml` workflow files exist in `context/workflows/`.
- `agent_definitions.py`, `generate_adapters.py`, and `adapter_drift.py` exit `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/context/skills/system-one-decisions.md`

---

## Task

SYS1-014: Update operational repository documentation (`README.md`, `context/README.md`, `context/workflows/README.md`, `context/scripts/validators/README.md`) to cover `Sys1` setup, `.agent-targets` `kebab-case` syntax, `decision-mode` precedence, 1:1 gate-and-rubric conventions, telemetry fields, and backoff/escalation troubleshooting (`REQ-DOC-001`). Owner: `@documentation`.

### Workflow

build

### Acceptance Criteria

- All four operational READMEs reflect as-built `init.sh` flags (`--decision-engine`, `--decision-mode`), `.env.template`, `.agent-targets` `key=value` format, `decision-log.jsonl`, `decisions=` commit trailer, and `secrets.py` / `workspace_conventions.py` checks.
- `uv run python context/scripts/validators/tech_writing.py spelling` and `verify_typst_formatting.py` exit `0` on all four files.
- Zero em-dashes or AI-slop patterns appear in modified sections.

### Primary Output Path

`/Users/avi/Repos/start-here/README.md`

---

## Task

SYS1-015: Update book-manuscript framework documentation (`context/docs/agentic-framework.md`, `context/docs/agentic-framework-reference.md`, and `context/docs/rhythm-of-delivery.md` via symlink) to formalise the `Sys0` / `Sys1` / `Sys2` division of labour, tokenomics iron-triangle trade-offs, calibration thresholds, and transparent backoff/escalation resilience (`REQ-DOC-002`, `OQ-006`). Owner: `@documentation`.

### Workflow

build

### Acceptance Criteria

- All three manuscript documents bump SemVer `MINOR` version and append ISO-dated revision table entries per `doc-standards.md` §8.2.
- `uv run python context/scripts/validators/framework_docs_staleness.py` exits `0`.
- `tech_writing.py spelling` and `verify_typst_formatting.py` exit `0` on all three files with zero AI-slop patterns.

### Primary Output Path

`/Users/avi/Repos/start-here/context/docs/agentic-framework.md`

---

## Task

SYS1-016: Expand `artefacts/architecture/architecture-harness.md` into a comprehensive architecture document describing the entire Agentic Orchestration Harness (canonical core, all runtime adapter generators, git-embedded telemetry, `git-subrepo` distribution, `Sys0` validator suite, and `Sys0` / `Sys1` / `Sys2` systems integration), rather than scoping only to the new `Sys1` feature. Owner: `@solution-architect`.

### Workflow

build

### Acceptance Criteria

- `artefacts/architecture/architecture-harness.md` documents the full harness architecture end to end: canonical `context/` layout, multi-runtime adapter compilation (`claude`, `gemini`, `cline`, `github`, `openai`), git-embedded telemetry (`prepare-commit-msg.py` + `Agent-Session:`), `git-subrepo` distribution model, `Sys0` validator suite, and `Sys0`/`Sys1`/`Sys2` integration.
- All diagrams use valid Mermaid syntax and align with as-built MVP modules.
- `uv run python context/scripts/validators/tech_writing.py spelling artefacts/architecture/architecture-harness.md` and `verify_typst_formatting.py artefacts/architecture/architecture-harness.md` exit `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/artefacts/architecture/architecture-harness.md`

---

## Task

SYS1-017: Execute full MVP projection regeneration, validator suite, and `pytest` verification across all changed and existing harness modules (`REQ-DEC-003`, `REQ-DEC-006`, `REQ-DOC-002`). Owner: `@harness-analyst`.

### Workflow

build

### Acceptance Criteria

- `uv run python context/scripts/generators/generate_adapters.py` runs cleanly with zero drift (`adapter_drift.py` exits `0`).
- `agent_definitions.py`, `framework_docs_staleness.py`, and `secrets.py` all exit `0`.
- `uv run pytest context/scripts/tests/ -v` passes 100% with >= 95% aggregate coverage on new and modified Python modules.

### Primary Output Path

`/Users/avi/Repos/start-here/AGENTS.md`

---

## Task

SYS1-018: [Post-MVP Phase 2] Implement `context/scripts/decisions/gates/review_gate.py` and `review-gate-rubric.yaml` for calibrated `build.yaml` review gate pre-screening and `Sys0` protected-path escalation (`REQ-UC2-001`, `REQ-UC2-002`, `OQ-004`, `ADR-007`). Owner: `@python-coder` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- Loads thresholds (`0.90` `tasks-review`, `0.85` `test-plan-review`/`sprint-review`, `narrow-only` on `final-holistic-review`) and `protected-paths` globs from `context/models.yaml`.
- Any touched file matching `protected-paths` or confidence below threshold forces `action="escalate-ide"` (100% `Sys2` panel).
- `final-holistic-review` never returns zero-reviewer `short-circuit`.
- `uv run pytest context/scripts/tests/test_decision_gates_p2.py -v` exits `0` with >= 95% coverage.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/gates/review_gate.py`

---

## Task

SYS1-019: [Post-MVP Phase 2] Implement `context/scripts/decisions/gates/derive_drift.py` and `derive-drift-rubric.yaml` for `derive-spec.yaml` drift and confidence band pre-classification (`REQ-UC2-003`). Owner: `@python-coder` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- Consumes `repo-index.json` deltas and ranks doc-versus-code drift candidates ahead of pure code facts into `Verified`, `Needs Confirmation`, and `Assumed` bands without mutating canonical docs.
- `uv run pytest context/scripts/tests/test_decision_derive.py -v` exits `0` with >= 95% coverage.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/gates/derive_drift.py`

---

## Task

SYS1-020: [Post-MVP Phase 2] Wire Phase 2 gate pre-screening and `derive-spec` pre-classification into `context/skills/system-one-decisions.md` and `context/agents/orchestrator.md`, and regenerate adapters (`REQ-UC2-001` to `REQ-UC2-003`, `ADR-007`). Owner: `@harness-analyst`.

### Workflow

build

### Acceptance Criteria

- `system-one-decisions.md` and `orchestrator.md` document Phase 2 `review-gate` and `derive-drift` call sites, `Sys0` protected-path escalation rules, and audit logging.
- `agent_definitions.py`, `generate_adapters.py`, and `adapter_drift.py` exit `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/context/skills/system-one-decisions.md`

---

## Task

SYS1-021: [Future Phase 3] Implement `context/scripts/decisions/gates/compliance.py` and `compliance-rubric.yaml` for `bugfix` causal-chain citations, Detroit-school outcome assertions, `INSTEAD` bug formatting, and editorial anti-slop screening (`REQ-UC3-001`, `REQ-UC3-003`, `OQ-005`). Owner: `@python-coder` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- Adversarial fixtures containing metadata-inferred root causes, mock-only tests, boilerplate commit bodies, and AI-slop prose return structured `block` verdicts with remediation hints when `decision-mode=system-one` is active.
- Offline or `decision-mode=off` invocations return `advisory-warn` with exit `0` rather than blocking commits or auto-approving.
- `uv run pytest context/scripts/tests/test_decision_gates_p3.py -v` exits `0` with >= 95% coverage.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/gates/compliance.py`

---

## Task

SYS1-022: [Future Phase 3] Implement `context/scripts/decisions/gates/safety.py` and `safety-rubric.yaml` for semantic destructive shell detection, prose PII/secret leakage, and scope creep with offline advisory fallback and pre-gate skill wiring (`REQ-UC3-002`, `REQ-UC3-003`, `OQ-005`, `ADR-004`). Owner: `@python-coder` + `@harness-analyst` (RED: `@functional-tester`).

### Workflow

build

### Acceptance Criteria

- Adversarial fixtures containing obfuscated destructive shell pipelines, prose-embedded credentials, and out-of-scope edits trigger structured `block` verdicts when `decision-mode=system-one` is active.
- Offline or `decision-mode=off` invocations degrade to `advisory-warn` with exit `0`, routed to `Sys2` review per workflow DoD without hanging `git commit`.
- `uv run pytest context/scripts/tests/test_decision_safety.py -v`, `agent_definitions.py`, and `adapter_drift.py` exit `0`.

### Primary Output Path

`/Users/avi/Repos/start-here/context/scripts/decisions/gates/safety.py`

---

## Orchestrator Notes

### Cost-Conscious Model Tiering (Google / Antigravity)

Configured in Sprint 0 (`SYS1-000`) inside `context/models.yaml` and applied to all subsequent sprint dispatches:

| Abstract Tier | Google / AGY Model | Workload Profile | Assigned Agents |
| :--- | :--- | :--- | :--- |
| `small` | **Flash** | Low-complexity mechanical work, light refactors, smoke checks | `@ui-tester` |
| `medium` | **Hydrogen** | Bulk implementation, TDD test authorship, standard reviews, docs | `@python-coder`, `@functional-tester`, `@devops`, `@documentation`, `@code-reviewer`, `@security-tester`, `@tech-lead` |
| `large` | **Neon** | Critical thinking, orchestration, architecture, principles, harness analysis | `@orchestrator`, `@solution-architect`, `@principles-reviewer`, `@harness-analyst`, `@product-owner` |

### Parallelism Strategy

Each sprint separates streams by strictly disjoint `file_scope` so parallel dispatches never collide. Verify the scope matrix in `artefacts/build/HANDOFF.md` and write `artefacts/build/dispatch.md` before every parallel spawn (`build.yaml` §parallel_planning).

**Sprint 0** (Pre-Task: AGY/Gemini Projection & Model Tiering):
- Stream `harness_agy` (`SYS1-000`): `file_scope: [context/scripts/generators/adapters/gemini/, context/models.yaml, context/scripts/tests/test_gemini_adapter.py, GEMINI.md]`
- Complete Sprint 0 first so all subsequent dispatches run on the updated AGY/Gemini projection and cost-conscious tiering.

**Sprint 1** (Incidental Fixes & Config Foundation):
- Stream `harness_secrets` (`SYS1-001`): `file_scope: [context/rules/secrets.md, context/scripts/validators/secrets.py, context/scripts/tests/test_validators.py]`
- Stream `harness_targets` (`SYS1-002`): `file_scope: [context/scripts/generators/generate_adapters.py, context/scripts/validators/adapter_drift.py, context/scripts/tests/test_adapters_core.py, context/scripts/tests/test_adapter_drift.py]`
- Stream `devops_init` (`SYS1-003`, after `SYS1-001`): `file_scope: [.env.template, init.sh, context/scripts/tests/test_init_preflight.py]`
- Dispatch 1 (parallel): `SYS1-001` RED + `SYS1-002` RED
- Dispatch 2 (parallel): `SYS1-001` GREEN + `SYS1-002` GREEN
- Dispatch 3 (sequential after `SYS1-001`): `SYS1-003` RED -> `SYS1-003` GREEN

**Sprint 2** (Core `Sys1` Decision Adapter, Official SDKs & Backoff/Error Surfacing):
- Stream `harness_models` (`SYS1-004`): `file_scope: [context/models.yaml, context/scripts/tests/test_decision_config.py]`
- Stream `python_decisions` (`SYS1-005` -> `SYS1-006` -> `SYS1-007`, sequential after `SYS1-004`): `file_scope: [pyproject.toml, uv.lock, context/scripts/decisions/, context/scripts/tests/test_decision_core.py, context/scripts/tests/test_decision_providers.py, context/scripts/tests/test_decision_cli.py]`
- Note: `SYS1-004` can start in parallel with Sprint 1 `SYS1-003` because its `file_scope` is disjoint from `.env.template` and `init.sh`.

**Sprint 3** (Spend Telemetry, Validators & `decision-mode` Wiring):
- Stream `harness_templates` (`SYS1-008`): `file_scope: [context/templates/logging-template.md, context/templates/tasks-doc-template.md, context/templates/handoff-template.md, context/templates/commit-message-template.md]`
- Stream `harness_hook` (`SYS1-009`): `file_scope: [context/scripts/prepare-commit-msg.py, context/scripts/tests/test_runtime_telemetry.py]`
- Stream `harness_validator` (`SYS1-010`): `file_scope: [context/scripts/validators/workspace_conventions.py, context/scripts/tests/test_validators.py]`
- Stream `harness_wiring` (`SYS1-011`, after `SYS1-002` and `SYS1-008`): `file_scope: [context/workflows/agents-md.yaml, context/skills/tokenomics-audit.md, context/scripts/tests/test_e2e_compilation.py]`
- Dispatch 1 (parallel): `SYS1-008` + `SYS1-009` RED + `SYS1-010` RED
- Dispatch 2 (parallel): `SYS1-009` GREEN + `SYS1-010` GREEN + `SYS1-011` RED
- Dispatch 3: `SYS1-011` GREEN

**Sprint 4** (Phase 1 MVP Gates, Dual Documentation & Full-Harness Architecture Expansion):
- Stream `python_p1` (`SYS1-012`): `file_scope: [context/scripts/decisions/gates/, context/scripts/tests/test_decision_gates_p1.py]`
- Stream `harness_skill` (`SYS1-013`, after `SYS1-011` and `SYS1-012`): `file_scope: [context/skills/system-one-decisions.md, context/agents/orchestrator.md]`
- Stream `docs_ops` (`SYS1-014`, after `SYS1-003` and `SYS1-013`): `file_scope: [README.md, context/README.md, context/workflows/README.md, context/scripts/validators/README.md]`
- Stream `docs_manuscript` (`SYS1-015`, after `SYS1-013`, parallel with `SYS1-014` and `SYS1-016`): `file_scope: [context/docs/agentic-framework.md, context/docs/agentic-framework-reference.md, context/docs/rhythm-of-delivery.md]`
- Stream `arch_expansion` (`SYS1-016`, after `SYS1-013`, parallel with `SYS1-014` and `SYS1-015`): `file_scope: [artefacts/architecture/architecture-harness.md]`
- Stream `harness_verify` (`SYS1-017`, after `SYS1-009`, `SYS1-010`, `SYS1-014`, `SYS1-015`, `SYS1-016`): regenerates projections and runs full test and validator suite.

### Commit Strategy

One commit per completed subtask phase on `feat/system-one`, preserving two-commit TDD history (do not squash RED and GREEN commits). Agents write commit messages to `/tmp/{task-id}_commit_msg.txt` and report changed files; the orchestrator stages, commits, and pushes immediately after each subtask.

**`git-subrepo` and Validator Discipline**:
- Commit changes inside `context/` normally on `feat/system-one` in the parent repository; NEVER run `git subrepo push context` to upstream `main` from an unmerged feature branch (`git-subrepo-operations.md` §5).
- Run `uv run python context/scripts/generators/generate_adapters.py` and `uv run python context/scripts/validators/adapter_drift.py` before committing any task that modifies `context/agents/`, `context/workflows/`, `context/rules/`, or `context/skills/`.
- Run `uv run python context/scripts/validators/framework_docs_staleness.py` before committing `SYS1-015` and `SYS1-017`.

| Task | Conventional Commit Prefix |
| :--- | :--- |
| SYS1-000 | `chore(gemini): update AGY projection and cost-conscious model tiering` |
| SYS1-001 | `fix(secrets): permit gitignored local .env while blocking staged .env` |
| SYS1-002 | `feat(generators): parse kebab-case key=value and legacy .agent-targets` |
| SYS1-003 | `feat(init): add decision-engine, decision-mode, and pre-flight recovery` |
| SYS1-004 | `feat(models): extend tiers.decision LUT with providers and gate thresholds` |
| SYS1-005 | `feat(decisions): implement config, env loader, mode precedence, and rubric loader` |
| SYS1-006 | `feat(decisions): add official SDK deps and openrouter/typesafe/local/noop adapters` |
| SYS1-007 | `feat(decisions): implement backoff, hard-fault surfacing, telemetry, and decide CLI` |
| SYS1-008 | `docs(templates): add decision-log schema and decision-mode fields` |
| SYS1-009 | `feat(telemetry): add watermarked decisions rollup to prepare-commit-msg` |
| SYS1-010 | `feat(validators): validate decisions trailer and decision-log.jsonl metrics` |
| SYS1-011 | `feat(harness): wire decision-mode precedence and Sys1 tokenomics ROI audit` |
| SYS1-012 | `feat(decisions): add Phase 1 co-located prune, fitness, and triage gates` |
| SYS1-013 | `feat(harness): add system-one-decisions skill and orchestrator wiring` |
| SYS1-014 | `docs(readme): document Sys1 setup, telemetry, and error recovery` |
| SYS1-015 | `docs(framework): document Sys0/Sys1/Sys2 architecture and tokenomics` |
| SYS1-016 | `docs(architecture): expand architecture-harness.md to cover full harness` |
| SYS1-017 | `chore(harness): regenerate projections and verify MVP test suite` |

Push after: every commit (immediate push to `origin feat/system-one`).

### Effort Estimates

Token ranges follow `context/workflows/build.yaml` (`Small: 10-30k`, `Medium: 30-80k`, `Large: 80-150k`, `XLarge: 150k+`), factoring in TDD RED/GREEN handoffs and review gates.

| Task | Agent(s) | Model Tier (AGY) | Effort |
| :--- | :--- | :--- | :--- |
| SYS1-000 | `@functional-tester`, `@harness-analyst` | Hydrogen, Neon | Medium (30-50k tokens) |
| SYS1-001 | `@functional-tester`, `@harness-analyst` | Hydrogen, Neon | Medium (30-50k tokens) |
| SYS1-002 | `@functional-tester`, `@harness-analyst` | Hydrogen, Neon | Medium (30-50k tokens) |
| SYS1-003 | `@functional-tester`, `@devops` | Hydrogen | Medium (40-70k tokens) |
| SYS1-004 | `@functional-tester`, `@harness-analyst` | Hydrogen, Neon | Small (20-30k tokens) |
| SYS1-005 | `@functional-tester`, `@python-coder` | Hydrogen | Large (80-110k tokens) |
| SYS1-006 | `@functional-tester`, `@python-coder` | Hydrogen | Large (80-110k tokens) |
| SYS1-007 | `@functional-tester`, `@python-coder` | Hydrogen | Medium (60-90k tokens) |
| SYS1-008 | `@harness-analyst` | Neon | Small (20-30k tokens) |
| SYS1-009 | `@functional-tester`, `@harness-analyst` | Hydrogen, Neon | Medium (40-70k tokens) |
| SYS1-010 | `@functional-tester`, `@harness-analyst` | Hydrogen, Neon | Medium (50-80k tokens) |
| SYS1-011 | `@functional-tester`, `@harness-analyst` | Hydrogen, Neon | Medium (30-50k tokens) |
| SYS1-012 | `@functional-tester`, `@python-coder` | Hydrogen | Large (90-130k tokens) |
| SYS1-013 | `@harness-analyst` | Neon | Medium (40-60k tokens) |
| SYS1-014 | `@documentation` | Hydrogen | Medium (40-60k tokens) |
| SYS1-015 | `@documentation` | Hydrogen | Large (80-120k tokens) |
| SYS1-016 | `@solution-architect` | Neon | Large (80-120k tokens) |
| SYS1-017 | `@harness-analyst` | Neon | Small (20-30k tokens) |
| **MVP Total (Sprints 0 to 4)** | | | **~860k-1,290k tokens** |
| Post-MVP Sprint 5 (`SYS1-018` to `SYS1-020`) | `@functional-tester`, `@python-coder`, `@harness-analyst` | Hydrogen, Neon | Large (180-260k tokens) |
| Future Sprint 6 (`SYS1-021` to `SYS1-022`) | `@functional-tester`, `@python-coder`, `@harness-analyst` | Hydrogen, Neon | Large (160-240k tokens) |

### Backlog Cleanup

After MVP Sprints 0 to 4 complete, update `artefacts/build/todo-harness.md`:

- **Line 12** ("Orchestrator model is large which is unsuitable for small-tasks. Model router should be administered by a small Jev model. This will mean changes to AGENTS.md"): mark `[x]` (resolved in `SYS1-011`, `SYS1-012`, `SYS1-013`)
- **Line 13** ("Framework has token bloat for simple tasks. Implement system 1 thinking (Jev) to pre-classify the work: use Jev to pick which workflow to follow. Add system one models to model LUT."): mark `[x]` (resolved in `SYS1-004`, `SYS1-012`, `SYS1-013`)
- **Line 6** ("Analyse low level logs (see OpenRouter or Langfuse) to optimise the context delivery"): remains `[ ]` (partially addressed by `decision-log.jsonl` and `tokenomics-audit.md`; full runtime trace analysis out of scope)

---

## Change Log

**Branch**: `feat/system-one`  
**Status**: Planning  
**Scope**: Updates the Antigravity/Gemini projection and cost-conscious model tiering (`SYS1-000`), integrates a pluggable `Sys1` Decision Engine (`context/scripts/decisions/`) using official Python SDKs and 1:1 co-located gate-and-rubric pairs with four-level `decision-mode` precedence, bounded transient backoff and verbatim hard-fault surfacing, watermarked commit spend telemetry, `.env` and `init.sh` fixes, Phase 1 MVP gates, dual operational plus manuscript documentation, and full-harness architecture expansion.  
**Design**: `artefacts/architecture/architecture-harness.md`  
**Created**: 01/12/2026  
**Amended**: 02/12/2026 (Revised per post-architecture review: migrated to `*-harness.md` links and `Sys0`/`Sys1`/`Sys2` + `kebab-case` nomenclature; dropped `circuit.py` and `workspace_conventions.py` diff-blocker; added official SDK deps, 1:1 co-located `gates/` layout, Sprint 0 `SYS1-000` AGY/Gemini projection & Flash/Hydrogen/Neon tiering, and Sprint 4 `SYS1-016` full-harness architecture expansion)
