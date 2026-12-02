# Logging Template

Canonical schema for the three append-only logs written in the workspace. Rules and agent definitions reference this file rather than restating the fields, so the schema has exactly one home.

- Rules: `context/rules/workspace-conventions.md` §3 (metrics) and §4 (interruptions)
- Validator: `context/scripts/validators/workspace_conventions.py` (`metrics`, `interruptions` subcommands)
- Decision telemetry writer: `context/scripts/decisions/telemetry.py`

All three logs share one discipline: **one JSON object per line, appended, never rewritten**. A line already written is immutable — corrections are new records, not edits.

---

## 1. Session Metrics Log

**Path**: `artefacts/build/metrics/session-log.jsonl`

One log for the workspace. Append one record at each lifecycle event: session `start`, agent `handoff`, `escalate`, `complete`, or `blocked`.

| Field | Required | Value |
| :--- | :--- | :--- |
| `ts` | yes | ISO-8601 UTC timestamp, e.g. `2026-10-23T14:05:11Z` |
| `task` | yes | Task identifier, e.g. `TASK-004` |
| `agent` | yes | Agent name without the `@`, e.g. `python-coder` |
| `event` | yes | `start` \| `handoff` \| `escalate` \| `complete` \| `blocked` |
| `tokens` | yes | Object: `in` (int), `out` (int), `source` (`api_response` \| `estimated` \| `unavailable`) |
| `to` | for `handoff` and `escalate` | Target agent, e.g. `tech-lead` |
| `notes` | no | Free-text context |

### Token Estimation

| Source | When | Accuracy |
| :--- | :--- | :--- |
| `api_response` | Platform provides usage metadata | Exact |
| `estimated` | Calculate as characters / 4 | Roughly 80% |
| `unavailable` | Platform exposes nothing and nothing can be estimated | Log anyway — accuracy beats silence |

Never backfill a `source` you did not observe. A fabricated `api_response` count is worse than an honest `unavailable`.

```jsonl
{"ts":"2026-10-23T14:00:02Z","task":"TASK-004","agent":"python-coder","event":"start","tokens":{"in":0,"out":0,"source":"unavailable"}}
{"ts":"2026-10-23T15:12:40Z","task":"TASK-004","agent":"python-coder","event":"handoff","tokens":{"in":18400,"out":2100,"source":"api_response"},"to":"tech-lead"}
{"ts":"2026-10-23T15:41:09Z","task":"TASK-004","agent":"tech-lead","event":"complete","tokens":{"in":5200,"out":600,"source":"estimated"},"notes":"review passed, no rework"}
```

---

## 2. Interruption Log

**Path**: `artefacts/build/interruptions/{task-id}.jsonl`

One rolling log per task. The filename stem MUST equal the `task_id` of every record it contains, so a task's interruptions stay in one place for retrospective analysis.

Base fields, carried by every record:

| Field | Value |
| :--- | :--- |
| `id` | Unique short identifier within the log, e.g. `a1f3` |
| `ts` | ISO-8601 UTC timestamp, e.g. `2026-10-23T14:05:11Z` |
| `agent` | Your agent name, without the `@`, e.g. `python-coder` |
| `task_id` | The task identifier, e.g. `TASK-004` |
| `type` | `question` \| `tool_approval` \| `escalation` \| `resolution` |

Fields by `type`:

| `type` | Additional fields |
| :--- | :--- |
| `question` | `question`, `blocker`, `answered_by`, `resolution` |
| `tool_approval` | `tool`, `action`, `decision` (`approved` \| `denied`), `decision_by` |
| `escalation` | `impact` (`high` \| `medium` \| `low`), `escalated_to`, `options` (array), `resolution`, `decided_by` |
| `resolution` | `ref` (the `id` of the record it resolves), `resolution`, `decided_by` |

```jsonl
{"id":"a1f3","ts":"2026-10-23T14:05:11Z","agent":"python-coder","task_id":"TASK-004","type":"question","question":"Which schema applies to the audit fields?","blocker":"AC-2 cannot be met without it","answered_by":"orchestrator","resolution":"Use the schema in artefacts/architecture/data-model.md"}
{"id":"b7c2","ts":"2026-10-23T14:05:19Z","agent":"python-coder","task_id":"TASK-004","type":"tool_approval","tool":"supabase","action":"db push --linked","decision":"approved","decision_by":"user"}
{"id":"c9d4","ts":"2026-10-23T15:01:02Z","agent":"solution-architect","task_id":"TASK-008","type":"escalation","impact":"high","escalated_to":"human","options":["frontmatter-only","body-table"],"resolution":"frontmatter-only","decided_by":"human"}
```

Write the record when the interruption is resolved, so the ask and its outcome share a line. If you must log at the moment of blocking — you are halting and cannot continue — leave the outcome fields `null` and append a `resolution` record with `ref` set to that record's `id`.

---

## 3. Decision Log

**Path**: `artefacts/build/metrics/decision-log.jsonl`

Append-only `kebab-case` JSONL telemetry for System-One (`Sys1`) decisions (`REQ-TEL-001`, `ADR-006`). Records are appended exclusively by `context/scripts/decisions/telemetry.py` (invoked by `context/scripts/decisions/decide.py`); agents and hooks read this log and must not hand-write records (`ADR-004`).

| Field | Required | Value |
| :--- | :--- | :--- |
| `ts` | yes | ISO-8601 UTC timestamp, e.g. `2026-12-02T12:05:12Z` |
| `branch` | yes | Active git branch name, e.g. `feat/system-one` |
| `task-id` | yes | Task identifier, e.g. `BUILD-001` |
| `workflow` | yes | Active workflow name, e.g. `build` |
| `gate` | yes | `Sys1` gate identifier, e.g. `tasks-review`, `prune`, `fitness`, `triage`, `review-gate`, `derive-drift`, `compliance`, `safety` |
| `provider` | yes | Provider adapter name: `openrouter` \| `typesafe` \| `local` \| `noop` |
| `model` | yes | Resolved model slug, e.g. `typesafe/jev-latest`, `so1`, `noop` |
| `tokens-in` | yes | Input token count (integer `>= 0`) |
| `tokens-out` | yes | Output token count (integer `>= 0`) |
| `spend-usd` | yes | Provider API cost in USD (float `>= 0.0`) |
| `latency-ms` | yes | End-to-end call latency in milliseconds (integer `>= 0`) |
| `confidence` | yes | Calibrated float in `[0.0, 1.0]`, or `null` when degraded or `noop` |
| `http-status` | yes | Upstream HTTP status code (integer, e.g. `200`, `402`, `429`), or `null` when no HTTP call completed |
| `outcome` | yes | `short-circuit` \| `narrow` \| `escalate` \| `pass` \| `block` \| `degraded` |
| `fault-code` | no | Machine-readable fault code on `degraded` records, e.g. `transport-error`, `invalid-schema` |
| `error` | no | Redacted upstream error diagnostic on `degraded` records (secrets stripped) |

```jsonl
{"ts":"2026-12-02T12:05:12Z","branch":"feat/system-one","task-id":"BUILD-001","workflow":"build","gate":"tasks-review","provider":"openrouter","model":"typesafe/jev-latest","tokens-in":412,"tokens-out":68,"spend-usd":0.0003,"latency-ms":385,"confidence":0.94,"http-status":200,"outcome":"short-circuit"}
{"ts":"2026-12-02T12:08:40Z","branch":"feat/system-one","task-id":"BUILD-002","workflow":"build","gate":"review-gate","provider":"openrouter","model":"typesafe/jev-latest","tokens-in":0,"tokens-out":0,"spend-usd":0.0,"latency-ms":142,"confidence":null,"http-status":402,"outcome":"degraded","fault-code":"http-402","error":"Insufficient credits on OpenRouter account"}
```

---

## 4. Validation

```bash
uv run python context/scripts/validators/workspace_conventions.py metrics artefacts/build/metrics/session-log.jsonl
uv run python context/scripts/validators/workspace_conventions.py metrics artefacts/build/metrics/decision-log.jsonl
uv run python context/scripts/validators/workspace_conventions.py interruptions artefacts/build/interruptions/TASK-004.jsonl
```

The pre-commit hooks `workspace-conventions-metrics` and `workspace-conventions-interruptions` run the same checks on staged logs (dispatching `session-log.jsonl` and `decision-log.jsonl` to their respective schema validators). A bare path argument auto-detects the log type from the path.
