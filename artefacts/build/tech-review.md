# Tech Review: System-One Decision Engine Integration (`feat/system-one`)

**Date**: 02/12/2026  
**Reviewer**: @tech-lead  
**Type**: tech  
**Status**: approved  

---

## Summary

**Verdict**: **APPROVED** (`feat/system-one`, post-`5c1c88f` remediation). All three prior blockers (`BLK-001`, `BLK-002`, `BLK-003`) plus `MED-002` and `LOW-001` are verified resolved. The `Sys1` decision test suite passes `167/167` with `98%` aggregate coverage across `context/scripts/decisions/` (every module `>= 95%`), all non-loopback unit tests pass (`512 passed, 6 skipped`), `ruff check` passes with zero errors, and all `Sys0` validators exit `0`.

**Issue Counts**:
- Critical: 0 (1 resolved: `BLK-001`)
- High: 0 (2 resolved: `BLK-002`, `BLK-003`)
- Medium: 1 (`MED-001` open non-blocker; `MED-002` resolved)
- Low: 1 (`LOW-002` open sandbox-only non-blocker; `LOW-001` resolved)

**Blockers**: None

---

## Resolved Blockers

- **BLK-001 (Resolved)** `context/scripts/decisions/gates/__init__.py:127-158` & `context/scripts/decisions/decide.py:410-931`: `invoke_gate_rubric()` now delegates directly to `decide.evaluate()`, unifying `.env` loading (`load_dotenv`), `ADR-003` transient backoff (`_invoke_with_retry`), secret redaction (`redact_secrets`), and `REQ-TEL-001` `decision-log.jsonl` appends (`telemetry.append_record`). `_handle_evaluate` routes `--gate prune|fitness|triage` through `_handle_phase1_evaluate` -> `prune_context`/`screen_fitness`/`triage_failure` using `_CLI_EVAL_CONTEXT` for single-write telemetry, and `_map_verdict_to_action()` maps `"green"`/`"amber"`/`"red"` and `"resolve-dispatch"`/`"resolve-document"`/`"forward-to-human"` cleanly (`"red"` -> `"block"`).
- **BLK-002 (Resolved)** Documentation and configuration sync verified across all seven files:
  - `artefacts/architecture/architecture-harness.md:23,224,295,374,437,447,495` (`typesafe/jev-router`, `max-input-tokens: 700`, `max-output-tokens: 1000`).
  - `context/skills/system-one-decisions.md:59,80` (`typesafe/jev-router`, `<= 1,000` input tokens / `max-input-tokens: 700`, `ADR-002`/`003`/`004`).
  - `context/models.yaml:26,32,38` (`typesafe/jev-router`, `max-total-tokens: 1000` with `max-output-tokens: 1000` reasoning headroom).
  - `artefacts/product/requirements-harness.md:25,203` (`NFR-003` aligned with `<= 1,000` input tokens and `max-output-tokens: 1000` headroom for `typesafe/jev-router`).
  - `context/templates/logging-template.md:96,108-109` (`typesafe/jev-router`; resolves `LOW-001`).
  - `artefacts/build/HANDOFF.md:8,59,62-64` (`**Decision-Mode**: off`, `**Decision-Mode Status & Rationale**`, `typesafe/jev-router`, `ADR-002`/`003`/`004` compliance).
  - `artefacts/build/tasks-feat-system-one.md:4,48-82,100-247` (`Status: In Progress (MVP Build Complete — Quality Review)`, MVP tasks `SYS1-000`..`SYS1-017` completed and checked off).
- **BLK-003 (Resolved)** `pyproject.toml:37-43` & `uv.lock`: `pytest-cov>=5.0.0` is declared in `[dependency-groups] dev`, enabling `uv run pytest ... --cov=context/scripts/decisions --cov-report=term-missing` cleanly with `98%` TOTAL coverage (`1361` statements, `29` missed; minimum per-file coverage `95%`).

---

## Medium/Low Issues

| ID | Status | Location | Note |
|----|--------|----------|------|
| MED-001 | Open (non-blocker) | `pytest.ini:1-3` | Duplicates `pyproject.toml:61-63` and emits `WARNING: ignoring pytest config in pyproject.toml!` on `pytest` runs |
| MED-002 | Resolved | `context/scripts/generators/adapters/cline/generator.py:90` | Updated to `.tmp/<name>-out.txt`; `.clinerules/00-core.md:7` matches and `adapter_drift.py` exits `0` |
| LOW-001 | Resolved | `context/templates/logging-template.md:96,108-109` | Examples aligned to `"typesafe/jev-router"` |
| LOW-002 | Open (sandbox-only) | `context/scripts/tests/test_init_preflight.py:336,447,484,521` | 4 tests bind `127.0.0.1` loopback HTTP servers, failing with `Errno 1 Operation not permitted` inside network-isolated sandboxes; run outside sandbox for release verification |

---

## Positives & Verification Results

- **`Sys1` decision suite + coverage (`uv run pytest context/scripts/tests/test_decision_*.py --cov=context/scripts/decisions --cov-report=term-missing`)**: `167 passed in 5.44s`, `TOTAL 98%` (`1361` stmts, `29` miss; all modules `95%`–`100%`, exceeding `>= 95%` gate).
- **Sandboxed non-loopback suite (`uv run pytest context/scripts/tests/ -q -k "not test_init" -rs`)**: `512 passed, 6 skipped, 9 deselected in 23.42s` (4 runtime-local storage skips in `test_runtime_telemetry.py`; 2 `tree_sitter_language_pack` skips in `test_spec_indexer_extractors.py`).
- **Loopback sandbox check (`uv run pytest context/scripts/tests/test_init_preflight.py -q`)**: `5 passed, 4 failed in 6.74s` (`LOW-002` loopback socket restriction only).
- **Lint (`uv run ruff check context/scripts/decisions context/scripts/tests context/scripts/validators context/scripts/generators context/scripts/prepare-commit-msg.py`)**: exit `0` (`All checks passed!`).
- **Validators**:
  - `agent_definitions.py`: exit `0` (`All 15 agent definitions valid`).
  - `adapter_drift.py`: exit `0` (`All runtime adapter projections are in sync with context/.`).
  - `secrets.py`: exit `0` (`Secrets invariants verified`).
  - `testing.py`: exit `0` (`Testing invariants verified`).
  - `framework_docs_staleness.py`: exit `0`.
  - `tech_writing.py spelling` (modified markdown docs + `tech-review.md`): exit `0` (`British English spelling verified`).
  - `verify_typst_formatting.py`: exit `0`.
- **Hygiene**: zero `*-jev.yaml` workflow forks in `context/workflows/`; zero `TODO`/`FIXME`/`console.log`/`pdb.set_trace` artefacts in changed `decisions/` or `cline/generator.py` files.

---

## Recommendations

**Now**:
- Proceed to `final-holistic-review` (`@solution-architect`, `@tech-lead`, `@principles-reviewer` per `context/workflows/build.yaml`).

**Soon** (non-blocking cleanup):
- Remove duplicate `pytest.ini` (`MED-001`) so `pyproject.toml` is the single `pytest` configuration source.
- Run `uv run pytest context/scripts/tests/test_init_preflight.py -v` outside the network-isolated sandbox before merging `feat/system-one` -> `main` (`LOW-002`).
