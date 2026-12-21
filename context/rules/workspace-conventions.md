---
description: Universal workspace conventions covering output locations, git commits, metrics logging, interruption logging, and effort estimation
globs: []
alwaysApply: true
---

# Workspace Conventions

**Applies to**: All agent operations, file generation, and version control.

---

## 1. Output Locations

### Directory Structure
```
{project-root}/
├── artefacts/                    # All build outputs
│   ├── architecture/             # Architecture docs, diagrams
│   ├── build/                    # Tasks, reviews, implementation docs
│   ├── product/                  # Requirements, user stories
│   ├── test-results/             # Test output files
│   └── design/                   # UI designs, wireframes
├── .tmp/{branch}/                # Branch-scoped agent scratch files (gitignored)
├── secrets/                      # Credentials (gitignored)
└── services/{name}/              # Service implementation
    └── tests/                    # Service tests
```

### File Naming
| Type | Convention | Example |
|------|------------|---------|
| Test results | `v2-{task-id}-results.txt` | `v2-004-red-results.txt` |
| Reviews | `{phase}-review.md` | `phase-2-3-tech-review.md` |
| Implementation docs | `{TASK-ID}-IMPLEMENTATION.md` | `BUG-UI-030-IMPLEMENTATION.md` |

---

## 2. Git Commits

1. **Who Commits**: If invoked directly by a human, **commit directly**. If spawned as a subagent by an Orchestrator, **DO NOT commit** — write your message to `.tmp/{branch}/{task-id}_commit_msg.txt` and return the file paths. All ephemeral scratch files MUST live under `.tmp/{branch}/` (never top-level `.tmp/`).
2. **When to Commit**: If following a workflow, commit after conclusion of every workflow step, in logical groups. If not following a workflow, commit when human directs.
3. **Pre-Commit**: Always format before staging (e.g. `uv run ruff format {files}` or `yarn biome check --write {files}`). If a hook reverts your changes, read the formatted file and commit it.
4. **Message Format**: Commit header MUST follow `{type}({scope}): {description}` and less than 72 characters. Separate commit body MUST be present and follow `context/templates/commit-message-template.md`.
5. **Agent Trailers**: Do not guess the data for the agent trailer (`Agent-Session` and `Co-Authored-By`); let `.git/hooks/prepare-commit-msg` (`context/scripts/git/prepare-commit-msg.sh`) populate them at commit time.
   - `Co-Authored-By` must match `^Co-Authored-By: .+ <.+@.+\..+>$` — a real email-shaped address. Placeholders such as `<[EMAIL]>` seen in rendered templates/fixtures are **not** validator-valid; they are render-layer redactions of a real address.
   - `tool=`, `model=`, `tokens=`, `agent-tokens=`, and `decisions=` in `Agent-Session` are populated by `prepare-commit-msg.sh` from runtime session telemetry. Do not hand-write them: the validator rejects values that runtime telemetry contradicts or cannot corroborate.
   - `prepare-commit-msg.sh` also appends a compliant `Co-Authored-By:` line when one is absent and an agent runtime was detected, so the failure cannot recur.
6. **Committing via hooks**: Include `Agent-Session: agents=<role> dispatch=<human|orchestrator>` in `.tmp/{branch}/commit_msg.txt`, then run `git --no-pager commit -F .tmp/{branch}/commit_msg.txt`. Git automatically invokes `prepare-commit-msg` (to inject telemetry and `Co-Authored-By:`) followed by `commit-msg` (`workspace_conventions.py commit-msg`) — do **not** run those two scripts manually beforehand.
   

---

## 3. Metrics Logging

1. **Session Log**: Append events (start, handoff, escalate, complete, blocked) to `artefacts/build/metrics/session-log.jsonl`.
2. **Schema**: Fields, token-source rules, and examples are defined in `context/templates/logging-template.md` § Session Metrics Log.
3. **Format**: One JSON object per line. Never overwrite.
4. **Location**: Metrics are build records, so they live under `artefacts/build/` alongside tasks, reviews, and interruption logs. A repository-root `metrics/` directory is not permitted.

---

## 4. Interruption Logging

1. **Task Log**: Append each blocking interruption to `artefacts/build/interruptions/{task-id}.jsonl` — one rolling log per task.
2. **Schema**: The record fields are defined in `context/templates/logging-template.md` § Interruption Log; the log's filename stem MUST equal the `task_id` of every record it contains.
3. **Format**: One JSON object per line, appended and never rewritten. Record the interruption when it is resolved; if logged at the point of blocking, leave outcome fields `null` and append a `resolution` record referencing the original `id`.

---

## 5. Effort Estimation

1. Estimate effort in tokens, not time — models consume tokens, not minutes; token estimates are stable across machines and interruptions.
2. Every `artefacts/build/tasks-{branch}.md` must include a `### Effort Estimates` table with per-task token ranges and a `**Total**` row (per `context/templates/tasks-doc-template.md`).
3. Commits and PR descriptions record `est=<range>` on `Agent-Session:` (auto-populated by `prepare-commit-msg.py` from `Tasks:` IDs when present) so estimated vs actual tokens can be compared.

