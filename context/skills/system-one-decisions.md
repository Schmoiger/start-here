---
name: system-one-decisions
description: Operational workflow for invoking System-One (Sys1) calibrated decision gates via decide.py, acting on verdicts, and handling degraded fallbacks.
globs: [".agent-targets", "context/models.yaml", "context/scripts/decisions/**", "artefacts/build/HANDOFF.md"]
---

# System-One Decisions

Use this index to jump straight to the step you need. Each numbered box maps 1:1 to a section below.

```mermaid
flowchart TD
    S1["1. Resolve Mode (once at intake)"] --> D1{"mode == system-one?"}
    D1 -- No --> Off["Log rationale in HANDOFF.md & run in Sys2"]
    D1 -- Yes --> S2

    subgraph PerGate["Per Gate"]
        S2["2. Select Gate"] --> S3["3. Run Gate"]
        S3 --> D2{"degraded == true?"}
        D2 -- No --> S4["4. Act on Outcome"]
        D2 -- Yes --> S5["5. Handle Fault"]
    end
```


---

## 1. Resolve Mode

- **Do**: Resolve `{decision-mode}` **once at session intake** (or after compaction / an explicit mode change) from the files already read: `artefacts/build/HANDOFF.md` > `artefacts/build/tasks-{branch}.md` > `.agent-targets` (`decision-mode=`) > default `off`. Run `uv run python context/scripts/decisions/decide.py status` only when checking an env-var override (`DECISION_MODE`) or debugging precedence. Do **not** run `decide.py status` before every gate; `decide.py evaluate` enforces mode internally.
- **Expect**: `{decision-mode}` (`system-one` | `off`) held in session context. Per-gate calls start directly at `## 2. Select Gate`.
- **If `off`**: Record `**Decision-Mode**: off (<rationale>)` in `artefacts/build/HANDOFF.md` and run the check in `Sys2`. Never skip a `gate: true` check or auto-approve.

---

## 2. Select Gate

- **Do**: Match your current step to a gate (each lives in `context/scripts/decisions/gates/` with a co-located rubric).

| When you are... | Gate | Expected `payload` |
| :--- | :--- | :--- |
| Compiling a subagent prompt | `prune` | Selected citations `< 2,500` tokens; identical rubric citations for implementer and reviewer. |
| Screening `small-task.yaml` (`H1`-`H8`, `R1`-`R7`) | `fitness` | `GREEN` / `AMBER` / `RED` + `lean-away-items` (`RED` overrides weaker verdicts; human `APPROVED` stays mandatory). |
| Triaging a subagent failure or escalation | `triage` | `< 300`-token off-context summary, `same_root_failure`, `escalation_action` (`resolve_dispatch` / `resolve_document` / `forward_to_human`). |
| Pre-screening a `build.yaml` review (`--build-gate`) | `review-gate` | `selected_agents` (and `matched_protected_paths` if `Sys0` globs matched). `tasks-review` (`0.90`) allows `short-circuit`; `test-plan-review` (`0.85`), `sprint-review` (`0.85`), and `final-holistic-review` (`0.90`) are `narrow-only` (`>= 1` `Sys2` agent). |
| Ranking `derive-spec.yaml` doc-vs-code drift | `derive-drift` | `ranked_candidates` (`drift` ahead of `code-fact`) in `Verified` (`85`-`100%`), `Needs Confirmation` (`50`-`84%`), or `Assumed` (`< 50%`). Canonical docs are never mutated. |
| Checking artefact or commit quality pre-commit | `compliance` | `pass` / `block` / `advisory-warn`, `violations`, `remediation` (by `artifact-kind`: `bugfix`, `test`, `commit`, `bug`, `content`). |
| Screening a risky shell command or staged diff | `safety` | `pass` / `block` / `advisory-warn`, `risk_category`, `findings` (provider secrets redacted). |

---

## 3. Run Gate

- **Do**: Pass a bounded JSON input (`<= 1,000` tokens) via file or stdin:

```bash
uv run python context/scripts/decisions/decide.py evaluate \
  --gate <gate> [--build-gate <phase>] --input <path|-> [--task-id <id>] [--workflow <name>]
```

  Run `uv run python context/scripts/decisions/decide.py preflight` if you need to verify `.env` credentials, endpoint reachability, or credits.
- **Expect**: Exit `0` (exit `2` on bad arguments or missing input) and a single JSON object on `stdout`:
  `action`, `confidence`, `threshold`, `degraded`, `http-status`, `error-message`, `payload`.
  Redacted diagnostics go to `stderr`. Telemetry appends automatically to `artefacts/build/metrics/decision-log.jsonl` (never hand-write entries).

---

## 4. Act on Outcome

- **Do**: Route strictly on `action`. Any match against `tiers.decision.protected-paths` in `context/models.yaml`, `confidence < threshold`, `off`, or `degraded: true` always forces escalation.

| `action` | What to do |
| :--- | :--- |
| `short-circuit` | Skip redundant `Sys2` spawn (`tasks-review` only, clean, `confidence >= 0.90`). Record outcome in `HANDOFF.md`. |
| `narrow` | Spawn only `payload.selected_agents` (`>= 1` `Sys2` specialist). Record outcome in `HANDOFF.md`. |
| `pass` | Proceed with the gated step or commit. |
| `block` | Halt and fix `payload.violations` or `payload.findings` before proceeding. |
| `escalate-ide` | Run the full `Sys2` check or review panel. Record outcome and any `matched_protected_paths` in `HANDOFF.md`. |
| `advisory-warn` | Do not block `git commit`; review the warning in `Sys2` before finalising. |

- **Expect**: Every `gate: true` phase ends with an explicit verdict, and `prepare-commit-msg.py` rolls up `decisions=<calls>/<in>/<out>/$<usd>[/degraded]` into the commit `Agent-Session:` trailer automatically.

---

## 5. Handle Fault

- **Automatic behaviour**: `decide.py` retries transient errors (`HTTP 429`, `5xx`, timeout) up to 3 times with backoff (`0.5s`, `1.5s`), then returns exit `0` with `degraded: true` and `action: "escalate-ide"` (or `"advisory-warn"` for `compliance` and `safety`). Hard errors (`HTTP 401`, `402`, invalid schema) fail immediately without retry.
- **Do**:
  - **Log**: Record `**Decision-Mode**: degraded (<reason>)` with verbatim `error-message` and `http-status` in `artefacts/build/HANDOFF.md`.
  - **Fallback**: Complete the check in `Sys2` (never skip a gate or auto-approve).
  - **Escalate**: If `Sys1` degrades across consecutive turns, stop retrying, append a record to `artefacts/build/interruptions/{task-id}.jsonl`, and escalate to the human with verbatim error evidence.
- **Expect**: Quality gates stay intact via `Sys2`, full diagnostics are preserved in `HANDOFF.md` and `decision-log.jsonl`, and persistent provider failures surface cleanly to the human.
