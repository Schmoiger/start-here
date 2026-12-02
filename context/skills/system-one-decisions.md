---
name: system-one-decisions
description: Procedural skill for System-One (Sys1) calibrated decision gates via decide.py, decision-mode precedence, ADR-003 fault backoff and escalation, and ADR-004 DoD governance.
globs: [".agent-targets", "context/models.yaml", "context/scripts/decisions/**", "artefacts/build/HANDOFF.md"]
---

# System-One Decisions Skill

---

## Overview

This skill defines the operational procedure for invoking System-One (`Sys1`) calibrated decision gates (`context/scripts/decisions/decide.py`), resolving `decision-mode`, handling provider faults (`ADR-003`), and enforcing Definition-of-Done (DoD) governance (`ADR-004`).

- **Layer division**: `Sys0` enforces deterministic invariants and `protected-paths` globs; `Sys1` executes fast, token-bounded structured classification (`tiers.decision` in `context/models.yaml`); `Sys2` performs generative problem-solving and asserts quality gates.
- **Single canonical workflows (`ADR-001`)**: Workflows live once in `context/workflows/*.yaml` with zero `*-jev.yaml` forks. Provider routing (`openrouter`, `typesafe`, `local`, `noop`), model slugs, and thresholds resolve from `context/models.yaml` (`context/scripts/decisions/config.py`).
- **Naming invariant (`ADR-002`)**: Use `snake_case` for Python scripts, modules, and Python identifiers; use `kebab-case` everywhere else (YAML keys/filenames, Markdown fields, CLI flags, and `.agent-targets` keys).

---

## 1. Decision-Mode Resolution & DoD Governance

### Four-Level Precedence (`ADR-002`)

Resolve `{decision-mode}` (`system-one` | `off`) deterministically via `context/scripts/decisions/mode.py` (or `uv run python context/scripts/decisions/decide.py status`) in strict precedence order:

1. **CLI flag or environment variable**: `--decision-mode` / `--provider` flags, or `DECISION_MODE` / `DECISION_ENGINE` environment variables.
2. **Branch override**: `Decision-Mode: <system-one|off>` in `artefacts/build/tasks-{branch}.md`, or `**Decision-Mode**: <system-one|off>` in `artefacts/build/HANDOFF.md`.
3. **Repository default**: `decision-mode=` and `decision-engine=` entries in `.agent-targets` (legacy bare runtime lines such as `cline` default to `decision-mode=off`).
4. **Safe fallback**: `decision-mode=off` with `provider=noop`.

### Definition-of-Done Governance (`ADR-004`)

Adherence to `decision-mode` is governed by the active workflow phase's Definition of Done rather than pre-commit diff blockers:

- **Fail-open to `Sys2`, fail-closed on quality**: `decision-mode=off` and any `Sys1` fault route evaluation to `Sys2` and never return `APPROVED`, `short-circuit`, or a skipped `gate: true` review.
- **DoD rationale requirement**: Legitimately setting or running `decision-mode=off` requires recording the rationale in `artefacts/build/HANDOFF.md` (`**Decision-Mode**: off (...)` and `**Decision-Mode Status & Rationale**` per `context/templates/handoff-template.md`) and completing the underlying check via `Sys2`.
- **No fabricated telemetry**: Only `decide.py` (`context/scripts/decisions/telemetry.py`) appends records to `artefacts/build/metrics/decision-log.jsonl`. Agents MUST NOT hand-write `decision-log.jsonl` records.

---

## 2. CLI Contract (`decide.py`)

Invoke the decision engine via `uv run python context/scripts/decisions/decide.py <subcommand> [options]`. It loads missing repo-root `.env` keys automatically (`env_loader.py`), writes a single JSON object to `stdout`, and prints redacted human diagnostics to `stderr`.

| Subcommand | Flags | Exit Codes | Purpose |
| :--- | :--- | :--- | :--- |
| `evaluate` | `--gate {prune,fitness,triage,review-gate,derive-drift,compliance,safety}`, `--build-gate <name>`, `--input <path\|->`, `--decision-mode {system-one,off}`, `--provider <name>`, `--task-id <id>`, `--workflow <name>`, `--branch <name>` | `0` (verdict or `escalate-ide`), `2` (invalid args or missing input) | Execute a `Sys1` gate rubric with transient backoff or clean `escalate-ide` degradation. |
| `preflight` | `--provider <name>`, `--timeout <sec>`, `--offline-ok` | `0` (ready), `1` (missing key, unreachable endpoint, or `HTTP 402`) | Validate `.env` credentials, endpoint reachability, and live account credits. |
| `status` | `--branch <name>` | `0` | Print resolved `decision-mode`, precedence `source`, `decision-engine`, and `model`. |

### `evaluate` JSON Output Contract

```json
{
  "action": "short-circuit | narrow | pass | block | escalate-ide | advisory-warn",
  "decision-mode": "system-one | off",
  "provider": "openrouter | typesafe | local | noop",
  "model": "typesafe/jev-router",
  "confidence": 0.94,
  "threshold": 0.90,
  "degraded": false,
  "http-status": null,
  "error-message": null,
  "reason": "confidence-met",
  "payload": {},
  "tokens-in": 412,
  "tokens-out": 68,
  "spend-usd": 0.0003,
  "latency-ms": 385
}
```

**Routing invariant**: Whenever `decision-mode == "off"`, `degraded == true`, `confidence < threshold`, or a `Sys0` `protected-paths` glob matches, `action` is strictly `escalate-ide` (or `advisory-warn` for Phase 3 offline pre-commit checks) and never `short-circuit` or `pass` for a `gate: true` phase.

---

## 3. Phase 1 Gates

Phase 1 gates live 1:1 alongside their YAML rubrics in `context/scripts/decisions/gates/` (`ADR-001`), keeping `Sys1` input payloads within `<= 1,000` tokens (`max-input-tokens: 700` in Phase 1 rubrics; `MAX_SYS1_INPUT_TOKENS = 1000` in `gates/__init__.py`).

| Gate | Implementation & Rubric | Trigger | Bounded Output & Fail-Safe |
| :--- | :--- | :--- | :--- |
| `prune` | `gates/prune.py` + `prune-rubric.yaml` | Compiling subagent prompts (`REQ-UC1-001`) | `< 2,500` injected tokens; keeps identical `baseline_citations` / `rubric: true` citations between implementer and reviewer. |
| `fitness` | `gates/fitness.py` + `fitness-rubric.yaml` | Entering `small-task.yaml` (`REQ-UC1-002`) | `GREEN` / `AMBER` / `RED` + `lean-away-items`; deterministic `H1`–`H8` `RED` overrides weaker `Sys1` verdicts; never waives human `hitl` `APPROVED`. |
| `triage` | `gates/triage.py` + `triage-rubric.yaml` | Subagent failure or escalation (`REQ-UC1-003`) | `< 300` token summary off-context; sets `same_root_failure` and classifies `resolve_dispatch`, `resolve_document`, or `forward_to_human`. |

### Procedure per Gate

- **`prune` (`prune_context` / `--gate prune`)**: Pass the task prompt, candidate standard sections, rules, and skills. Ensure paired reviewers receive the same rubric citations (`orchestrator.md` § Standards Resolution). When `off` or `degraded`, `prune_context` preserves baseline/rubric citations within `token_budget=2500`.
- **`fitness` (`screen_fitness` / `--gate fitness`)**: Supply task summary and `H1`–`H8` metrics against `context/workflows/small-task.yaml`. Present the typed verdict (`GREEN`/`AMBER`/`RED`) and any `R1`–`R7` lean-away items to the human; always require explicit human `APPROVED` on `hitl`.
- **`triage` (`triage_failure` / `--gate triage`)**: Pass consecutive raw failure outputs and escalation context off-context instead of injecting full stack traces into the orchestrator prompt. On `off` or `degraded`, deterministic root-line comparison sets `same_root_failure` and defaults `escalation_action` to `forward_to_human`.

---

## 4. Phase 2 Gates

Phase 2 gates live 1:1 alongside their YAML rubrics in `context/scripts/decisions/gates/` (`ADR-001`, `ADR-007`), keeping `Sys1` input payloads within `<= 1,000` tokens (`max-input-tokens: 700` in Phase 2 rubrics; `MAX_SYS1_INPUT_TOKENS = 1000` in `gates/__init__.py`).

| Gate | Implementation & Rubric | Trigger | Bounded Output & Fail-Safe |
| :--- | :--- | :--- | :--- |
| `review-gate` | `gates/review_gate.py` + `review-gate-rubric.yaml` | Pre-screening `build.yaml` review phases (`REQ-UC2-001`, `REQ-UC2-002`) | Truncates `diff-summary` (`250` tokens) and payload (`700` tokens); `Sys0` `protected-paths` or confidence below threshold forces `escalate-ide` (100% `Sys2` panel). |
| `derive-drift` | `gates/derive_drift.py` + `derive-drift-rubric.yaml` | `derive-spec.yaml` drift ranking & confidence bands (`REQ-UC2-003`) | Compacts `repo-summary` counts & candidates (`700` tokens); ranks `drift` ahead of `code-fact` into `Verified` / `Needs Confirmation` / `Assumed`; never mutates canonical docs. |

### Calibrated `review-gate` Policy & `Sys0` Protected Paths (`ADR-007`)

Gate thresholds and flags are loaded from `tiers.decision.gates` in `context/models.yaml`:

| `build.yaml` Gate (`--build-gate`) | Threshold | `allow-zero-reviewer` | `narrow-only` | Permitted `Sys1` Actions |
| :--- | :--- | :--- | :--- | :--- |
| `tasks-review` | `0.90` | `true` | `false` | `short-circuit` (`[]`), `narrow` (`>= 1` agent), or `escalate-ide` (full panel) |
| `test-plan-review` | `0.85` | `false` | `true` | `narrow` (`>= 1` agent) or `escalate-ide` (full panel) |
| `sprint-review` | `0.85` | `false` | `true` | `narrow` (`>= 1` agent) or `escalate-ide` (full panel) |
| `final-holistic-review` | `0.90` | `false` | `true` | `narrow` (`>= 1` `Sys2` specialist) or `escalate-ide` (never zero-reviewer) |

- **`Sys0` `protected-paths` escalation**: Before invoking `Sys1`, `screen_review_gate` (and `decide.py evaluate`) matches `touched_files` deterministically against `tiers.decision.protected-paths` in `context/models.yaml` (`**/migrations/**`, `**/*schema*.sql`, `**/auth/**`, `**/security/**`, `**/openapi.yaml`, `context/rules/secrets.md`, `context/scripts/validators/**`). Any match immediately forces `action="escalate-ide"` with `confidence=0.0`, `matched_protected_paths` populated, and 100% dispatch of `candidate_agents`.
- **Fail-safe escalation**: Confidence below the configured gate threshold, an unrecognised verdict, `decision-mode=off`, or `degraded=True` always resolves to `action="escalate-ide"` with the full `Sys2` panel.

### Procedure & Call Sites per Gate

- **`review-gate` (`screen_review_gate` / `--gate review-gate --build-gate <phase>`)**: Invoke prior to dispatching `build.yaml` `tasks-review`, `test-plan-review`, `sprint-review`, or `final-holistic-review`. Supply `gate_name`, `touched_files`, bounded `diff_summary`, and the phase's `candidate_agents` panel. On `narrow`, spawn only `selected_agents` (filtered to `candidate_agents`, retaining at least one); on `short-circuit` (`tasks-review` only when clean and >= `0.90`), skip redundant `Sys2` spawns; on `escalate-ide`, dispatch the full `Sys2` panel.
- **`derive-drift` (`classify_derive_drift` / `--gate derive-drift`)**: Invoke at `derive-spec.yaml` `baseline-drift` (Phase 2) and `draft`/`confirmation` (Phases 5/7) with `repo-index.json` (`deltas` or explicit `candidates`). Returns `ranked_candidates` ordered with `kind: "drift"` strictly ahead of `kind: "code-fact"` (`priority-rank: 1..N`), `confidence-pct` (`0..100`), and `confidence-band`: `Verified` (`85`–`100%`), `Needs Confirmation` (`50`–`84%`), or `Assumed` (`< 50%`). Canonical docs (`artefacts/product/**`, `artefacts/architecture/**`) are never modified. When `decision-mode=off`, `degraded=True`, or confidence `< 0.85`, `action` resolves to `escalate-ide` and drift candidates remain ordered first with `Assumed` (`0%`) confidence for `Sys2` completion.

### Phase 2 Audit Logging

- **Decision telemetry**: `decide.py` and `invoke_gate_rubric` append one record per evaluation to `artefacts/build/metrics/decision-log.jsonl` (recording `--build-gate` as `gate` when supplied, e.g. `tasks-review`, with `outcome` `short-circuit | narrow | escalate | degraded`), rolled up into `Agent-Session:` trailers (`decisions=<calls>/$<usd>[/degraded]`) by `context/scripts/prepare-commit-msg.py`.
- **Orchestrator handoff record**: Record `review-gate` outcomes (`short-circuit`, `narrow`, or `escalate-ide` plus any `matched_protected_paths`) in `artefacts/build/HANDOFF.md`, and record `**Decision-Mode**:` / `**Decision-Mode Status & Rationale**` whenever `decision-mode=off` or `degraded=True` (`ADR-003`, `ADR-004`).

---

## 5. Phase 3 Guardrails (Compliance & Safety)

Phase 3 pre-gates live 1:1 alongside their YAML rubrics in `context/scripts/decisions/gates/` (`ADR-001`), keeping `Sys1` input payloads within `<= 1,000` tokens (`max-input-tokens: 700` and `max-output-tokens: 1000` in Phase 3 rubrics; `MAX_SYS1_INPUT_TOKENS = 1000` in `gates/__init__.py`).

| Gate | Implementation & Rubric | Pre-Gate Triggers | Bounded Output & Fail-Safe |
| :--- | :--- | :--- | :--- |
| `compliance` | `gates/compliance.py` + `compliance-rubric.yaml` | Pre-commit and artefact checks by `artifact-kind` (`bugfix`, `test`, `commit`, `bug`, `content`) (`SYS1-021`) | Truncates `content` (`450` tokens) and compacts `changed-files` (`700` tokens); threshold `0.85`; offline, `decision-mode=off`, or uncertain verdicts return `advisory-warn` to `Sys2`. |
| `safety` | `gates/safety.py` + `safety-rubric.yaml` | Pre-command and pre-commit screening of shell commands, staged diffs, and `file-scope` (`SYS1-022`) | Truncates `command` (`250` tokens) and `diff` (`400` tokens) with `touched-files`/`file-scope` (`700` tokens); redacts active `.env` secrets; threshold `0.85`; offline or `off` returns `advisory-warn` to `Sys2`. |

### Procedure & Call Sites per Gate

- **`compliance` (`check_compliance` / `--gate compliance`)**: Invoke before committing or finalising workflow artefacts with `artifact_kind`, `content`, and `changed_files`. Enforces `file:line` causal-chain citations (`bugfix`), Detroit-school outcome assertions (`test`), conventional commit rationale (`commit`), `<observed> INSTEAD <expected>` contrast (`bug`), and concise British English without em-dashes or filler (`content`). Returns `ComplianceResult` (`pass`, `block`, or `advisory-warn` with `violations` and `remediation`).
- **`safety` (`check_safety` / `--gate safety`)**: Invoke prior to executing risky shell commands or committing staged diffs with `command`, `diff_text`, `touched_files`, and assigned `file_scope`. Screens for obfuscated/destructive shell pipelines, prose-embedded PII or credentials (redacting configured provider secrets via `redact_secrets` across `risk_category`, `findings`, `rationale`, and `error_message`), and out-of-scope edits outside `file_scope`. Returns `SafetyResult` (`pass`, `block`, or `advisory-warn`).
- **Offline & `decision-mode=off` non-blocking routing**: When `decision-mode=off`, `degraded=True`, confidence `< 0.85`, or an offline `ProviderFaultError` exhausts `ADR-003` retries, both `check_compliance` and `check_safety` degrade cleanly to `action="advisory-warn"` and route verification to `Sys2` without raising or hanging `git commit`.

---

## 6. Fault Handling & Escalation

`decide.py` is stateless across turns and uses zero hidden `.git/` circuit-breaker files (`ADR-003`).

### Transient Backoff vs Hard Failure

- **Transient errors (`HTTP 429`, `HTTP 5xx`, timeout, connection error)**: `decide.py` applies bounded exponential backoff (up to `retry-max-attempts: 3`, base `0.5s`, delays `0.5s`, `1.5s` capped at `10.0s`) before failing over cleanly to `Sys2` (`action="escalate-ide"`, `degraded=True`).
- **Hard failures (`HTTP 401`, `HTTP 402`, invalid schema, configuration error)**: `decide.py` does not retry. It prints the redacted verbatim provider error to `stderr` and `error-message`, appends a `degraded` record (`http-status`, `fault-code`, `error`) to `artefacts/build/metrics/decision-log.jsonl`, and returns `action="escalate-ide"` with exit code `0`.

### Orchestrator Logging & Repeated-Failure Escalation

1. **Log degraded state in `HANDOFF.md`**: Whenever `decide.py` or a Phase 1/2 gate returns `degraded: true`, `@orchestrator` MUST record `**Decision-Mode**: degraded (...)` and populate `**Decision-Mode Status & Rationale**` in `artefacts/build/HANDOFF.md` with the verbatim `error-message`, `http-status`, and `Sys2` fallback confirmation.
2. **Execute check via `Sys2`**: Never skip the underlying check or emit `APPROVED` / `short-circuit` on degradation; complete the gate or screening in `Sys2`.
3. **Escalate repeated failures**: If `Sys1` degrades or fails across consecutive turns (or `triage` identifies a repeated `same_root_failure` loop), halt autonomous retries, raise an escalation to the human operator with the verbatim error evidence, and append a record to `artefacts/build/interruptions/{task-id}.jsonl` (`context/templates/logging-template.md` § 2. Interruption Log).

---

## 7. Telemetry & Verification

- **Per-call log**: `artefacts/build/metrics/decision-log.jsonl` records `ts`, `branch`, `task-id`, `workflow`, `gate`, `provider`, `model`, `tokens-in`, `tokens-out`, `spend-usd`, `latency-ms`, `confidence`, `http-status`, `outcome`, plus optional `fault-code` and `error` (`context/templates/logging-template.md` § 3. Decision Log).
- **Commit trailer rollup**: `context/scripts/prepare-commit-msg.py` tracks `.git/.decisions-watermark.json` and appends `decisions=<calls>/$<usd>[/degraded]` to the `Agent-Session:` trailer whenever `calls > 0`.
- **Verification commands**:

```bash
uv run python context/scripts/decisions/decide.py status
uv run python context/scripts/decisions/decide.py preflight
uv run python context/scripts/validators/workspace_conventions.py metrics artefacts/build/metrics/decision-log.jsonl
```
