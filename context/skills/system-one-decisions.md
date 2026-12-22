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

| When you are... | Gate | Expected `payload` (`max-input-tokens`) |
| :--- | :--- | :--- |
| Compiling a subagent prompt | `prune` | Selected citations `< 2,500` tokens; identical rubric citations for implementer and reviewer (`8000`). |
| Screening `small-task.yaml` (`H1`-`H8`, `R1`-`R7`) | `fitness` | `GREEN` / `AMBER` / `RED` + `lean-away-items` (`RED` overrides weaker verdicts; human `APPROVED` stays mandatory) (`2000`). |
| Triaging a subagent failure or escalation | `triage` | `< 300`-token off-context summary, `same_root_failure`, `escalation_action` (`resolve_dispatch` / `resolve_document` / `forward_to_human`) (`8000`). |
| Pre-screening a `build.yaml` review (`--build-gate`) | `review-gate` | `selected_agents` (and `matched_protected_paths` if `Sys0` globs matched). `tasks-review` (`0.90`) allows `short-circuit`; `test-plan-review` (`0.92`) and `sprint-review` (`0.92`) support `short-circuit` behind `shadow-short-circuit: true`; `final-holistic-review` (`0.90`) is `narrow-only` (`>= 1` `Sys2` agent) (`16000`). |
| Ranking `derive-spec.yaml` doc-vs-code drift | `derive-drift` | `ranked_candidates` (`drift` ahead of `code-fact`) in `Verified` (`85`-`100%`), `Needs Confirmation` (`50`-`84%`), or `Assumed` (`< 50%`). Canonical docs are never mutated (`16000`). |
| Checking artefact or commit quality pre-commit | `compliance` | `pass` / `block` / `advisory-warn`, `violations`, `remediation` (by `artifact-kind`: `bugfix`, `test`, `commit`, `bug`, `content`) (`12000`). |
| Screening a risky shell command or staged diff | `safety` | `pass` / `block` / `advisory-warn`, `risk_category`, `findings` (provider secrets redacted, including `GEMINI_API_KEY`) (`12000`). |
| Verifying acceptance criteria / EARS vs diff | `intent-check` | Per-criterion `noul` scores (`satisfied` / `partial` / `missing`) and `scope-creep` flag (`16000`). |
| Checking test diffs for quality anti-patterns | `test-intent` | Flags mock-tautologies, assertion-free coverage padding, duplicate tests, and slow patterns (`12000`). |
| Choosing task model tier at dispatch | `route-tier` | Classifies scope, file count, ambiguity, and `protected-paths` into `small` / `medium` / `large` / `max` (`protected-paths` never downgrade to `small`) (`2000`). |
| Classifying workflow surfaces at dispatch | `surface-classify` | 7-`noul` batch (`touches_ui`, `touches_schema`, `touches_security`, `touches_python`, `touches_typescript`, `touches_infra`, `has_technical_claims`) to skip inapplicable phases/agents (`2000`). |

**Engine selection (`<runtime>[:<model>]`)**: `openrouter:jev` (default; `~typesafe/jev-latest` via native Decisions API `POST /api/alpha/decisions`), `openrouter:gemini` (`~google/gemini-decision-latest` via Decisions API), `openrouter:haiku` (`anthropic/claude-haiku-5.5`, explicit only via chat completions), `agy:gemini` (`agy --print`, in-session `delegate-runtime`, or non-blocking headless CI skip), `typesafe`, `local`, or `off`.

---

## 3. Run Gate

- **Do**: Pass a bounded JSON input matching the gate's asymmetric ceiling (`16000` diff/spec, `12000` compliance/safety/test-intent, `8000` prune/triage, `2000` compact `fitness`/`route-tier`/`surface-classify`; `max-output-tokens: 250`, `$0` output on native Decisions API) via file or stdin:

```bash
uv run python context/scripts/decisions/decide.py evaluate \
  --gate <gate> [--build-gate <phase>] --input <path|-> [--task-id <id>] [--workflow <name>]
```

  Push-based helpers: `run_hook_gates.py` runs `safety`, `compliance`, and `test-intent` on staged/PR diffs; `run_checked.py` trims noisy failing output and calls `triage` to break retry loops; `decide.py finalize` completes `delegate-runtime` calls for `agy:gemini`. Run `uv run python context/scripts/decisions/decide.py preflight` if you need to verify `.env` credentials, endpoint reachability, or credits.
- **Expect**: Exit `0` (exit `2` on bad arguments or missing input) and a single JSON object on `stdout`:
  `action`, `confidence`, `threshold`, `degraded`, `http-status`, `error-message`, `payload`.
  Redacted diagnostics go to `stderr`. Telemetry appends automatically to `artefacts/build/metrics/decision-log.jsonl` (never hand-write entries).

---

## 4. Act on Outcome

- **Do**: Route strictly on `action`. Any match against `tiers.decision.protected-paths` in `context/models.yaml`, `confidence < threshold`, `off`, or `degraded: true` always forces escalation.

| `action` | What to do |
| :--- | :--- |
| `short-circuit` | Skip redundant `Sys2` spawn (`tasks-review` at `>= 0.90`; `test-plan-review` / `sprint-review` at `>= 0.92` once `shadow-short-circuit` is disabled). Record outcome in `HANDOFF.md`. |
| `narrow` | Spawn only `payload.selected_agents` (`>= 1` `Sys2` specialist). Record outcome in `HANDOFF.md`. |
| `pass` | Proceed with the gated step or commit. |
| `block` | Halt and fix `payload.violations` or `payload.findings` before proceeding. |
| `delegate-runtime` | `agy:gemini` sandbox fallback: invoke `invoke_subagent(Model="flash_lite")` with the emitted schema, then call `decide.py finalize`. |
| `escalate-ide` | Run the full `Sys2` check or review panel. Record outcome and any `matched_protected_paths` in `HANDOFF.md`. |
| `advisory-warn` | Do not block `git commit`; review the warning in `Sys2` before finalising. |

- **Expect**: Every `gate: true` phase ends with an explicit verdict, and `prepare-commit-msg.py` rolls up `decisions=<calls>/<in>/<out>/$<usd>[/degraded]` into the commit `Agent-Session:` trailer automatically.

---

## 5. Handle Fault

- **Automatic behaviour**: `decide.py` retries transient errors (`HTTP 429`, `5xx`, timeout) up to 3 times with backoff (`0.5s`, `1.5s`), then returns exit `0` with `degraded: true` and `action: "escalate-ide"` (or `"advisory-warn"` for `compliance` and `safety`). **No silent degraded-transport fallback**: if the OpenRouter Decisions API returns `HTTP 404`/`410` or an unexpected schema, `decide.py` fails loudly with `fault-code: "endpoint-changed"` and an actionable `error-message` naming `decisions-endpoint` (never falling back to `/api/v1/chat/completions`). In headless CI without `agy`, `agy:gemini` exits `0` with one non-blocking `advisory-warn` (`fault-code: "headless-runtime-unavailable"`, zero retries, never billing `OPENROUTER_API_KEY`). Other hard errors (`HTTP 401`, `402`, invalid schema) fail immediately without retry. Free-text fields (`rationale`, `remediation`) are clamped server-side instead of failing schema validation.
- **Do**:
  - **Log**: Record `**Decision-Mode**: degraded (<reason>)` with verbatim `error-message` and `http-status` in `artefacts/build/HANDOFF.md`.
  - **Fallback**: Complete the check in `Sys2` (never skip a gate or auto-approve).
  - **Escalate**: If `Sys1` degrades across consecutive turns, stop retrying, append a record to `artefacts/build/interruptions/{task-id}.jsonl`, and escalate to the human with verbatim error evidence.
- **Expect**: Quality gates stay intact via `Sys2`, full diagnostics are preserved in `HANDOFF.md` and `decision-log.jsonl`, and persistent provider failures surface cleanly to the human.
