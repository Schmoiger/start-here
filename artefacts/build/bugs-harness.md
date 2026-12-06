# Bugs: derive-spec harness work — process & compliance defects

**Branch**: feat/spec-agent
**Workflow**: bugfix or small-task, depending on complexity of bug
**Status**: In Progress
**Scope**: Process and compliance defects found by auditing the shipped spec-agent work (T-014 → T-016) against the harness's own rules/standards/skills — tdd-workflow.md, testing.md, python-environment.md, python-scripting.md, secrets.md, tech-writing.md, doc-standards.md, workspace-conventions.md. Also records Cline tool-hygiene defects observed during the same work (editor chunk limit, terminal heredocs).
**Audited**: 2026-02-11 — post-hoc context-acquisition sweep (triggered by the failure chain recorded in B-001)
**Related**: `artefacts/build/tasks-spec-agent.md` (feature tasks). Bugs here are process defects; feature backlog lives there.

---

## Bug Index

| ID | Priority | Status | Component | Bug |
|----|----------|--------|-----------|-----|
| B-001 | critical | mitigated | TDD discipline | RED-first ordering reversed in T-015/T-016 — tests written after implementation |
| B-002 | high | fixed | Workspace conventions | Session metrics never appended to `artefacts/build/metrics/session-log.jsonl` for T-014→T-016 and T-015 |
| B-003 | fixed | fixed | Context acquisition | Matching skill/rule not loaded before code tasks — root cause of B-001 |
| B-004 | low | fixed | Code hygiene | ruff not run/enforced on `context/scripts/` — 228 findings in indexer code/tests |
| B-005 | low | fixed | Coverage evidence | pytest-cov absent — Coverage % per testing.md §1.1 cannot be reported |
| B-006 | medium | fixed | Cline tooling | Cline forgets to chunk edits — repeatedly exceeds the editor 6000-char limit and retries, wasting tokens |
| B-007 | medium | fixed | Cline tooling | Cline hangs on some terminal commands — long heredocs through `run_command` leave the shell in prompt state |
| B-008 | high | fixed | Output | Content at front of derived docs should be in the appendix |
| B-009 | high | fixed | Output | Architecture process model is currently text instead should be Mermaid |
| B-010 | high | fixed | Workflow | After open questions have been answered, docs should be updated with answers and confidence band improved |
| B-011 | high | fixed | Tooling | Git output (e.g. reviewing commits) pages across more than one screen; shell hangs waiting for input to show the next page |
| B-012 | low | fixed | Workspace conventions | Ephemeral scratch files accumulate in `.tmp/` root without branch isolation or post-PR cleanup |
| B-013 | low | fixed | Scripts layout | Loose git/PR scripts and pre-commit template sit in `context/scripts/` root instead of `context/scripts/git/` and `context/scripts/hooks/` |

---

## B-001: TDD RED-first ordering reversed (T-015/T-016) — tests written after implementation

#### Symptom

- T-015 (`feat(spec): implement T-015 extraction backends`, e2e243c) shipped implementation and tests in one commit, with no observed-failing "RED" evidence.
- T-016 (698bb5d) repeated the pattern: `collect_config` was implemented end-to-end and smoke-validated **before** `test_spec_indexer_config.py` existed. The tests then caught real bugs (env-call RHS hoisting, JSON key line detection, test-file config pollution) — but that is regression testing, not TDD.
- Test names did not follow `test_<subject>_should_<behaviour>_when_<condition>`; some expected values were confirmed against the implementation's own output instead of being pre-computed from the task spec.

#### Failure Chain (root cause)

1. **Context acquisition skipped.** `tdd-workflow` (globs `**/tests/**`, `**/*.test.py`) and `testing.md` both match the test files being written, yet neither was loaded before the first code edit. The rule was in the very first context packet (AGENTS.md skills table) — it was simply never invoked.
2. **Precedent anchoring.** The existing `test_spec_indexer_extractors.py` (T-015) was treated as the authoritative pattern — same shape, same implementation-first commit style. The instruction "adhere to existing conventions" was resolved against the stricter process rule silently, in favour of the observed pattern.
3. **Task-file rationalisation.** T-010 ("Unit tests: skill/workflow schema, indexer extraction + verify") reads like a separate later deliverable and was used as permission to defer per-task testing discipline. It organises work; it does not waive `testing.md`/`tdd-workflow.md`.
4. **Gate substitute.** Every verification run (pytest green, drift clean, typst pass) checked *outcome*, never *order* (test-fails-first is unenforceable mechanically). Validated results stood in for disciplined process — exactly the shape of a test-after workflow.

#### Fix

- **Applied** (2026-02-11): T-016 tests renamed to the `should` convention — `test(spec): rename config tests to should convention`, f6a49fb.
- **Agreed with human** (2026-02-11): RED-GREEN with a single commit per task for remaining code tasks — failing `should` tests written first, RED observed before any implementation edit, minimal implementation, one commit, report `Pass rate: X% | Coverage: …` per testing.md §1.1.

#### Acceptance Criteria

- [x] T-016 tests use `should` naming and the suite is green (9/9)
- [ ] T-017 starts with failing tests (RED observed) before implementation edits
- [ ] T-021 starts with failing tests (RED observed) before implementation edits
- [ ] Task reports include Pass-rate / coverage evidence in the testing.md §1.1 format

---

## B-002: Session metrics never appended to `session-log.jsonl`

#### Symptom

`artefacts/build/metrics/session-log.jsonl` has no entries after 2026-10-30; commits `db09c5b` (T-014) → `f6a49fb` (rename) carry no metric records. T-015 (e2e243c, 2026-11-01) is missing too. `orchestrator.md` §2 Reporting mandates appending session metrics per task completion.

#### Fix

Backfill schema-conformant `complete` entries for every shipped task (T-014, T-001, T-002, T-013, T-016, plus rename/audit work), citing commit hashes; validate with `uv run python context/scripts/validators/workspace_conventions.py metrics <file>`. Log on completion going forward.

#### Acceptance Criteria

- [x] Entries exist for all spec-agent tasks shipped by this audit date
- [x] `workspace_conventions.py metrics` validates clean
- [ ] Future task completions append entries as part of the same commit

---

## B-003: Context-acquisition screen skipped before code tasks

#### Symptom

The task-intake step consumed acceptance criteria and code context only; the agent's own pool (standards/rules/skills in `context/`) was never acquired for the work class before the first edit. This is the root cause of B-001 and the mechanism behind every other gap in this document.

#### Fix

Load-first self-check before any task touching code/tests: read the matching skill and rule for the work class (`tdd-workflow.md`, `testing.md`, `python-scripting.md`, `python-environment.md`, `secrets.md`, `tech-writing.md`, …) and invoke the skill if one matches. When an observed convention conflicts with a governing rule, surface the conflict to the human instead of resolving it silently.

#### Acceptance Criteria

- [x] Post-hoc sweep executed for T-014→T-016 (findings in this document)
- [ ] T-017/T-021 sweep (acquisition screen) happens *before* implementation begins
- [ ] Any future code task loads its matching skill/rule before the first edit, noting it in the handoff/tasks file

---

## B-004: ruff not run/enforced on `context/scripts/`

#### Symptom

`ruff check` on the four indexer code/test files reports 228 findings (dominated by pre-existing line-length / import-order issues in the T-015-era `spec_indexer.py`; one fixable — a missing trailing newline in `test_spec_indexer_config.py`). The repo's pre-commit hook config only lints `^services/.*\.py$`; `context/scripts/**` sits outside the ruff gate entirely, so the `python-scripting` skill's lint-verification step can neither detect nor be enforced.

#### Fix

Apply `ruff --fix` for the single fixable item (W292) in the newly-added test file. Do **not** mass-reformat the pre-existing indexer in this bug. Propose extending the ruff scope (or a dedicated `context/scripts` rule set) as a harness improvement at T-010 / continuous-improvement.

#### Acceptance Criteria

- [x] `ruff --fix` applied to the T-016 test file (W292 only); suite still green
- [ ] (proposal) ruff scope extends to `context/scripts/` — tracked at T-010 / continuous-improvement
- [ ] (proposal) consider ruff for the indexer as part of the T-019 pilot cleanup, not mid-flight

---

## B-005: pytest-cov absent — Coverage % cannot be reported

#### Symptom

`testing.md` §1.1 mandates reporting `Coverage: X% | Pass rate: X%` on every test run; `pytest --cov` is unsupported because `pytest-cov` is not in the root `[dependency-groups] dev` group. Sessions have been reporting pass counts only.

#### Fix

Add `pytest-cov` to `[dependency-groups] dev` (root `pyproject.toml`) at T-010 together with the schema/extraction tests; thereafter report module coverage for changed files. Do not add the dependency mid-task without a human-approved dev-deps change.

#### Acceptance Criteria

- [ ] dev deps include `pytest-cov`
- [ ] A task report (T-017 or later) includes a real Coverage % per tested module

---

## B-006: Cline forgets to chunk edits — repeated "Editor input too large" retries waste tokens

#### Symptom

The editor tool rejects `new_text` above ~6000 characters. This session repeatedly wrote whole-file drafts into a single editor call, got rejected, and re-sent as splits — retrying the same content wastes tokens and round-trips:

- derive-spec.yaml draft: 9515 chars → rejected → split into 3 calls
- spec_indexer.py config helpers: 8296 chars → rejected → split into 2
- test_spec_indexer_config.py: 6971 chars → rejected → split into 2
- bugs.md: 6137 chars → rejected → split into 3
- T-001 derive-spec skill: 6764 chars → rejected → split

Related: one `insert_line`-based append (derive-spec.md §3.4, §7-§9) landed in the wrong position and duplicated a bullet, costing extra repair edits. Anchor-based `old_text` appends proved reliable; `insert_line` semantics were misjudged.

#### Failure Chain (root cause)

1. Size estimation happens after the draft is written, not before — each large content block is attempted whole, relying on the tool to reject rather than chunking by design.
2. No habitual rule "plan every file write/append as ≤6000-char chunks, appended via unique `old_text` anchors" — so the failure pattern recurs whenever a new multi-section file is created.
3. `insert_line` was used as "append at EOF" without confirming the current line count first — producing content splits that then needed manual repair.

#### Fix

- Always chunk file creation/append into ≤6000-char edits planned in advance (frontmatter+overview → sections → tail), using unique `old_text` anchors for sequential appends.
- Never use `insert_line` for appends without first reading the file's exact end; verify structure (grep section headers / `wc -l`) after any multi-edit sequence.
- Adopt the chunking habit for every new file, including future T-017/T-021 and docs work.
- **Durable rule (2026-11-11)**: added to `context/rules/bash-environment.md` §Editor & Command Hygiene, so it is in context via the always-on `.clinerules/bash-environment.md` projection and via `AGENTS.md` → `context/rules/bash-environment.md`.

#### Acceptance Criteria

- [x] Recorded with evidence (this section)
- [x] Chunking rule is a durable always-on rule in `context/rules/bash-environment.md` (projected to `.clinerules/bash-environment.md`)
- [ ] No "Editor input too large" rejection occurs in T-017/T-021 implementation
- [ ] No `insert_line`-induced duplicate/misplaced content in future multi-edit sequences

---

## B-007: Cline hangs on some terminal commands — heredocs leave the shell in prompt state

#### Symptom

Long heredoc bodies passed to `run_command` do not complete reliably through shell integration: the terminal is left open at the `heredoc>` prompt, output is mangled or lost, and the wrapped command aborts (exit 1) or silently no-ops. Observed this session:

- `cat > /tmp/t14-msg.txt <<'EOF' …` — command "completed" with empty output; the intended `git commit` afterwards did NOT run (verified via `git log` — no commit). Recovered by writing the message file with the editor tool instead.
- `python3 - <<'PYEOF' …` (rewrite of the corrupted derive-spec.md) — the shell entered heredoc prompt state, echoed fragments (`heredoc> ##uvit-in` …), and exited 1 without writing the file.
- Subsequent grep/pytest commands occasionally printed stale `direnv`/`source` shell noise into captured output.

#### Failure Chain (root cause)

1. Long stdin-fed scripts (heredocs) rely on interactive prompt handling that the non-interactive command runner does not support reliably.
2. The runner reports "no result signal" instead of a clean success/failure, and per the core rules a no-signal result must be treated as unknown — the failure continued to a second attempt instead of switching tools.
3. **Context-acquisition gap (same family as B-003).** The heredoc/tool-substitution ban lived only in `context/rules/bash-environment.md`, reachable via `CLINE.md`/agent-sandbox on-demand reads; the Cline always-on rules (`.clinerules/00-core.md`) did not carry it, so nothing guaranteed it was in context when the first `run_command` heredoc was issued. The original "known but not applied" reading assumed the rule was loaded — that assumption is unsupported.

#### Fix

- Never pipe multi-line content through `run_command` heredocs: write message files and content via the `editor` tool, keep shell commands single-line (`git add && git commit -F <file>`, `git log --oneline -3`).
- After any "no result signal" from a command, verify true state with git (`git log`/`git status`) before retrying or proceeding (per core rules "treat no result signal as unknown, not failed").
- Use `git commit -F /tmp/<file>` with an editor-written message file for every commit.
- **Always-on projection (harness fix).** The Cline adapter now projects every `alwaysApply: true` rule into `.clinerules/` (frontmatter-less, active every session), so `bash-environment.md`'s tool-substitution ban is guaranteed in context; the agent-sandbox routing bullet moved from `CLINE.md` into `00-core.md` (`context/scripts/generators/adapters/cline/generator.py`).

#### Acceptance Criteria

- [x] Recorded with evidence (this section)
- [x] Tool-substitution ban (heredoc / `echo >` / `cat`) is present in the Cline always-on rules via `.clinerules/bash-environment.md`
- [ ] No heredoc bodies sent through `run_command` in future sessions; message files created via the editor
- [ ] After a no-signal command, state verified via `git log`/`git status` before proceeding

---

## B-009: Architecture process model written as text instead of Mermaid

#### Symptom

The `## Process Model` section of the derived architecture doc (`artefacts/build/derived/architecture.md`, and its working draft in `derived-spec-working/`) described the agent spawn/delegate and workflow-execution flows as inline numbered prose, while `doc-standards.md` §6.1 mandates Mermaid for all diagrams and the canonical `artefacts/architecture/architecture.md` models the same processes as `flowchart TD` diagrams.

#### Fix

- Replaced the two prose blocks with `flowchart TD` Mermaid diagrams (`mermaid-authoring` skill conventions: backtick-markdown multi-line labels, decision diamonds for quality gates, default `TD` layout).
- Applied identically to the promoted copy and the working draft so they stay in sync.

#### Acceptance Criteria

- [x] `## Process Model` in the derived architecture doc renders as Mermaid
- [x] Working draft and promoted copy are in sync
- [ ] `spec_indexer.py verify --doc` still resolves citations (pending, as recorded in the doc's own review record)

---

## B-008: Content at front of derived docs should be in the appendix

The derived docs are intended for humans and agents. They should be structured to get to the useful content as soon as possible. Boilerplate should be in the appendix as reading them first is token burn.

These sections are examples of boilerplate that should be put in an appendix:

- confidence schema
- subsection format
- open questions
- change (review, verification) log
- run metadata

#### Fix

- `context/templates/derived-spec-template.md` restructured: content skeletons now open the document; `## Drift` (when baseline docs exist) precedes a trailing `## Appendices` container holding run metadata (·A), confidence schema (·B), subsection format (·C), open questions (·D) and verification and review record (·E). Template instruction comment now states the content-first layout rule so future runs reproduce it.
- `spec_indexer.py` coverage gate (`_COVERAGE_NON_CONTENT_RE`) extended to treat the `Appendices` container and `Appendix …` items as structural (the old anchored exact-title match would otherwise have turned them into un-cited content subsections); docstring updated; regression test `test_coverage_skips_appendices_container_and_items` added.
- Skills/docs synced: `analyse-repo.md` §2.1 structural list, `derive-spec.md` Phase 5 (content-first wording), `derive-spec.yaml` Phase 5 validation (content-first layout check); adapter projections regenerated.
- All 8 pilot docs (`derived/` + `derived-spec-working/` drafts) restructured in place, byte-preserving every body line — content opens, Drift before Appendices, all five boilerplate sections relocated into the appendices.

#### Acceptance Criteria

- [x] Content subsections open every derived doc; run metadata / confidence schema / subsection format / open questions / review record sit in a trailing `## Appendices` container
- [x] `verify --doc --require-coverage` outcome unchanged vs baseline: api-catalogue + data-model green; product-spec + architecture carry the same pre-existing stale citations (`generate_adapters.py:428` blank line, `derive-spec.yaml:188`) that fail identically at HEAD
- [x] Full scripts suite: 295 passed / 2 skipped / 3 failed — same pre-existing set as before (2 e2e compilation drift + `agents-md.yaml` workflow-schema)
- [x] ruff check + format clean; `tech_writing.py spelling` clean on all 8 docs, template and skills; adapter projections in sync (`adapter_drift.py` ✅)
- [x] Making this rule durable: analyse-repo / derive-spec skills + template layout comment + derive-spec.yaml validation all say content-first

---

## B-011: Git output pages across screens and hangs non-interactive shells

#### Symptom

`git log`, `git diff`, and `git show` invoke an interactive pager (`less`) when output exceeds one terminal screen, hanging agent shells waiting for stdin.

#### Fix

- Added `**Git pagers**` guidance (`git --no-pager ...` / `GIT_PAGER=cat git ...`) in `context/skills/agent-sandbox.md` (§Non-Interactive Command Execution).
- Added unpaged `git log`/`git diff`/`git show` to **Banned Bash Patterns** in `context/rules/bash-environment.md`.

#### Acceptance Criteria

- [x] `agent-sandbox.md` documents `git --no-pager` / `GIT_PAGER=cat`
- [x] `bash-environment.md` prohibits unpaged multi-screen git commands
- [x] Runtime adapter projections regenerated (`adapter_drift.py` ✅)

---

## B-012: Ephemeral scratch files accumulate in `.tmp/` without branch isolation or post-PR cleanup

#### Symptom

Scratch files (commit message drafts, PR bodies, test output redirects) were written directly to `.tmp/`, risking collisions across concurrent branches and accumulating indefinitely because nothing pruned them after PR submission.

#### Fix

- Scoped all scratch paths to `.tmp/{branch}/` in `context/skills/agent-sandbox.md`, `context/skills/agent-workflows.md`, `context/rules/workspace-conventions.md`, `context/rules/bash-environment.md`, and `context/scripts/generators/adapters/cline/generator.py` (convention-enforced; no `Sys0` blocker needed).
- Added `context/scripts/cleanup_tmp.sh` and wired it into `context/skills/agent-workflows.md` §2 Pull Requests to remove `.tmp/{branch}/` after `gh pr create` succeeds.

#### Acceptance Criteria

- [x] Skills, rules, and Cline core rule reference `.tmp/{branch}/`
- [x] `context/scripts/cleanup_tmp.sh` removes `.tmp/{branch}/` cleanly
- [x] `context/skills/agent-workflows.md` §2 Pull Requests invokes `cleanup_tmp.sh` post-PR

---

## B-013: Loose git/PR scripts sit in `context/scripts/` root

#### Symptom

Six standalone files (`prepare-commit-msg.py`, `prepare-commit-msg.sh`, `pr_metrics.py`, `archive_build_artefacts.sh`, `cleanup_tmp.sh`, and `pre-commit-config-template.yaml`) sat directly in `context/scripts/` root rather than under organised subfolders.

#### Fix

- Moved `prepare-commit-msg.py`, `prepare-commit-msg.sh`, `pr_metrics.py`, `archive_build_artefacts.sh`, and `cleanup_tmp.sh` into `context/scripts/git/` (with `__init__.py`).
- Moved `pre-commit-config-template.yaml` into `context/scripts/hooks/`.
- Updated all imports, symlinks (`.git/hooks/prepare-commit-msg*`), `init_repo.py`, `workspace_conventions.py`, unit tests, rules, skills, standards, and framework docs.

#### Acceptance Criteria

- [x] `context/scripts/` root contains only `README.md`, `__init__.py`, and domain subfolders
- [x] All references, symlinks, and adapter projections updated (`adapter_drift.py` ✅)
- [x] Full `context/scripts/tests/` suite green

---

## Sweep Verdict (2026-02-11)

All deterministic validators are green against shipped artefacts: `tech_writing.py` (British English + dates), `testing.py` (outcomes not interactions), `secrets.py` (incl. `ts_extract.mjs`), `workspace_conventions.py` paths + commit-msg, `agent_definitions.py` (15 agents), `adapter_drift.py`. Python environment baseline is sound (root `pyproject.toml`, `uv.lock`, `.python-version`, dev deps incl. pytest); indexer runs used `uv run` throughout and the PEP 723 metadata, `from __future__ import annotations`, type hints, and `argparse` exit-code conventions in `python-scripting.md` are followed. Secrets handling is correct: the indexer reads only committed template files, never the live `.env`, and redacts secret-looking value-hints.

Observations (not bugs): `doc-standards.md` §7.1 "no em dashes" targets documentation artefacts; `context/skills/` prose uses em-dashes ecosystem-wide (analyse-repo.md 32, derive-spec.md 30), so harmonisation, if wanted, is a separate docs task. `python-environment.md` §2's `--project` flag reads as applying when a pyproject is absent at cwd; at the repo root a pyproject resolves so the repo's own canonical commands (`uv run pytest context/scripts/tests/`) are consistent. HANDOFF.md was not written this session because no subagents were spawned (orchestrator-as-implementer, task file as record).