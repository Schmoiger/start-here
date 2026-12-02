# Architecture: Agentic Orchestration Harness (System-One Integration)

**Date**: 02/12/2026  
**Branch**: `feat/system-one`

**Canonical references**:
> - **Product Requirements**: `artefacts/product/requirements-harness.md`
> - **Resolved Open Questions**: `artefacts/product/open-questions-harness.md`
> - **Architecture Decisions**: `artefacts/architecture/architecture-decision-harness.md`

---

## 1. System Purpose and Systems Architecture

The Agentic Orchestration Harness is a development-time multi-agent coordination framework that decouples engineering workflows, rules, and agent definitions from specific LLM runtimes (`claude`, `gemini`, `cline`, `github`, and `openai`). It compiles a vendor-agnostic canonical core (`context/`) into runtime-native projections while enforcing quality gates and git-embedded telemetry.

The harness separates responsibilities across three complementary execution systems based on the nature of the cognitive and verification work:

| System | Mechanism | Architectural Role | Token Budget |
| :--- | :--- | :--- | :--- |
| **System-Zero (`Sys0`) Deterministic Scripts** | Python AST, regex, schema, secret, and path validators (`context/scripts/validators/`) | **Asserting invariants and testing those assertions.** Where a rule is binary and structural, deterministic code provides exact, repeatable, zero-ambiguity verification. | `0` tokens |
| **System-One (`Sys1`) Decision Engine** | Calibrated structured decision adapter (`context/scripts/decisions/decide.py`) via OpenRouter (TypeSafe Jev), direct TypeSafe API, local open-weights, or `noop` | **Pruning the context space.** Bounded, calibrated semantic classification narrows context windows, filters noise, and routes work before expensive generative synthesis begins. | `<= 1,000` tokens (`NFR-003`) |
| **System-Two (`Sys2`) Generative Agents** | Frontier and workhorse IDE/CLI LLMs (`small`, `medium`, `large`, `thinking` tiers) | **Generative problem-solving.** Open-ended synthesis, code and test authorship, architecture design, and nuanced judgement operate over the pruned context and handle all escalated reviews. | `80k` to `1M` tokens |

---

## 2. System Context and Lifecycle Phases

The harness operates across two distinct lifecycle phases: **`init`** (project setup, projection compilation, and environment verification) and **`run`** (live workflow execution, `Sys1` context pruning/routing, `Sys2` specialist execution, and `Sys0` commit-time hooks and validators).

```mermaid
flowchart TD
    Dev["Developer / Tech Lead"]

    subgraph InitPhase["Phase 1: init"]
        Init["init.sh"]
        Targets[".agent-targets"]
        EnvCheck["decide.py preflight (.env and credits)"]
        Gen["generate_adapters.py"]
    end

    subgraph RunPhase["Phase 2: run"]
        Runtimes["Sys2 AI Coding Runtimes"]
        Sys1["Sys1 Decision Engine (decide.py)"]
        Provider["External Decision Provider (OpenRouter / TypeSafe / Local)"]
        Sys0["Sys0 Hooks and Validators"]
    end

    CI["CI Validation Pipeline"]

    Dev -->|"Configures runtimes, decision-engine, .env"| Init
    Init -->|"Writes runtimes, decision-engine, decision-mode"| Targets
    Init -->|"Verifies API key and live credits"| EnvCheck
    Init -->|"Compiles AGENTS.md and runtime projections"| Gen
    Gen -->|"Consumed at session start"| Runtimes
    Runtimes -->|"Invokes calibrated gate rubrics"| Sys1
    Sys1 -->|"Sub-1k-token SDK calls"| Provider
    Provider -->|"Typed JSON verdict and USD usage"| Sys1
    Runtimes -->|"Commits code and artefacts"| Sys0
    Sys0 -->|"Pushes verified commits with telemetry"| CI
```


| Actor / External System | Phase | Interaction | Protocol |
| :--- | :--- | :--- | :--- |
| Developer / Tech Lead | `init`, `run` | Runs `./init.sh`, manages local `.env`, approves `hitl` gates, tunes `context/models.yaml` | Local CLI, Markdown/YAML |
| `Sys2` Coding Runtimes (`claude`, `gemini`, `cline`, `github`, `openai`) | `run` | Consume generated projections, run `@orchestrator` and specialist subagents, invoke `decide.py` | Local filesystem, subprocess CLI |
| `Sys1` Decision Providers (OpenRouter wrapping TypeSafe Jev, direct TypeSafe API, local open-weights) | `init`, `run` | Receive compact structured rubric prompts; return typed JSON verdicts, confidence scores, and token/USD usage | Official Python SDKs over HTTPS (or localhost HTTP) |
| CI Validation Pipeline | `run` | Runs `pytest`, `adapter_drift.py`, `secrets.py`, `workspace_conventions.py`, `framework_docs_staleness.py` | GitHub Actions |

---

## 3. Container and Module Map

```mermaid
flowchart TD
    subgraph Root["Repository Root (Project-Owned)"]
        Init["init.sh"]
        Targets[".agent-targets"]
        Env[".env (gitignored) and .env.template"]
        Projections["Generated Projections (AGENTS.md, CLINE.md, etc.)"]
    end

    subgraph Core["Canonical Core (context/ git-subrepo)"]
        Models["context/models.yaml"]
        Workflows["context/workflows/*.yaml"]
        Skills["context/skills/system-one-decisions.md"]
        Generators["context/scripts/generators/"]
        Decisions["context/scripts/decisions/"]
        Validators["context/scripts/validators/"]
        Hooks["context/scripts/prepare-commit-msg.py"]
    end

    subgraph State["Artefacts and Git State"]
        Artefacts["artefacts/build/ (HANDOFF.md, tasks, metrics)"]
        GitState[".git/ (.decisions-watermark.json, token watermarks)"]
    end

    subgraph External["External Decision API"]
        OpenRouter["OpenRouter / TypeSafe / Local"]
    end

    Init --> Targets
    Init --> Env
    Init --> Generators
    Init --> Decisions
    Models --> Decisions
    Workflows --> Generators
    Targets --> Generators
    Generators --> Projections
    Decisions --> Env
    Decisions --> Artefacts
    Decisions --> OpenRouter
    Hooks --> Artefacts
    Hooks --> GitState
    Validators --> Artefacts
    Validators --> Env
```


### Naming Convention

- **`snake_case`**: Python scripts, modules, functions, and Python variable identifiers only (for example `decide.py`, `env_loader.py`, `review_gate.py`).
- **`kebab-case`**: Everything outside Python identifiers, including YAML keys and filenames (`models.yaml` decision keys, `prune-rubric.yaml`), Markdown headings and metadata fields, CLI flags (`--decision-mode`, `--task-id`), `.agent-targets` keys (`decision-engine`, `decision-mode`), and verdict/action values (`short-circuit`, `escalate-ide`, `advisory-warn`).

### `context/scripts/decisions/` Module Layout (1:1 Co-Located Gates and Rubrics)

Gate scripts and their YAML rubrics are co-located 1:1 inside `context/scripts/decisions/gates/` so prompt and schema edits stay paired:

```
context/scripts/decisions/
├── __init__.py
├── decide.py               # CLI entry point (evaluate, preflight, status)
├── config.py               # models.yaml loader + module-top fallback constant LUT
├── env_loader.py           # .env fallback parser + secret redactor (REQ-FIX-002)
├── mode.py                 # 4-level decision-mode resolver + .agent-targets parser
├── telemetry.py            # Append-only decision-log.jsonl writer (REQ-TEL-001)
├── rubric_loader.py        # YAML rubric loader and response schema validator
├── providers/
│   ├── __init__.py         # Provider registry factory
│   ├── base.py             # DecisionProvider ABC + DecisionRequest / DecisionResponse
│   ├── openrouter.py       # OpenRouter adapter via official OpenAI/OpenRouter Python SDK
│   ├── typesafe.py         # Direct TypeSafe API adapter via official TypeSafe Python SDK
│   ├── local.py            # Local OpenAI-compatible adapter (Laya / so1) via OpenAI SDK
│   └── noop.py             # Zero-cost passthrough (decision-mode=off / Sys2 escalation)
└── gates/
    ├── __init__.py
    ├── prune.py            # Phase 1: JIT standards/rules/skills pruner (REQ-UC1-001)
    ├── prune-rubric.yaml
    ├── fitness.py          # Phase 1: small-task H1-H8 + R1-R7 screener (REQ-UC1-002)
    ├── fitness-rubric.yaml
    ├── triage.py           # Phase 1: failure-loop & escalation triage (REQ-UC1-003)
    ├── triage-rubric.yaml
    ├── review_gate.py      # Phase 2: build.yaml confidence + protected-path gate (REQ-UC2-001..002)
    ├── review-gate-rubric.yaml
    ├── derive_drift.py     # Phase 2: derive-spec drift & confidence classifier (REQ-UC2-003)
    ├── derive-drift-rubric.yaml
    ├── compliance.py       # Phase 3: bugfix/test/commit/content compliance (REQ-UC3-001)
    ├── compliance-rubric.yaml
    ├── safety.py           # Phase 3: shell & diff safety guardrail (REQ-UC3-002..003)
    └── safety-rubric.yaml
```

### Python Dependencies (`pyproject.toml`)

Provider adapters use official Python SDKs rather than hand-rolled HTTP wrappers (`ADR-001`). Add the following dependencies to `pyproject.toml`:

- `openai>=1.0.0` (official OpenAI Python SDK configured with `base_url="https://openrouter.ai/api/v1"` for OpenRouter and configurable `base_url` for local OpenAI-compatible endpoints)
- Official TypeSafe Python SDK (pinned when direct TypeSafe API credentials are configured, with `httpx>=0.27.0` retained for OpenRouter `/api/v1/auth/key` credit pre-flight probes)
- `pyyaml>=6.0` (existing dependency for `models.yaml` and `*-rubric.yaml` parsing)

---

## 4. Component Contracts and Interfaces

### 4.1. CLI Contract (`context/scripts/decisions/decide.py`)

Invoked via `uv run python context/scripts/decisions/decide.py <subcommand> [options]`. Always writes a single JSON object to `stdout` and human diagnostics (with redacted secrets) to `stderr`.

| Subcommand | Flags | Exit Codes | Purpose |
| :--- | :--- | :--- | :--- |
| `evaluate` | `--gate {prune,fitness,triage,review-gate,derive-drift,compliance,safety}`, `--build-gate <name>`, `--input <path\|->`, `--decision-mode {system-one,off}`, `--provider <name>`, `--task-id <id>`, `--workflow <name>` | `0` (verdict or `escalate-ide`), `2` (invalid CLI args or missing input file) | Executes a `Sys1` gate rubric with transient backoff or degrades cleanly to `escalate-ide` (`NFR-004`). |
| `preflight` | `--provider <name>`, `--timeout <sec>`, `--offline-ok` | `0` (ready), `1` (missing key, unreachable endpoint, or `HTTP 402` credit error) | Called during `init` by `init.sh` to validate `.env` keys, endpoint reachability, and live credit balance (`REQ-FIX-003`, `REQ-FIX-004`). |
| `status` | `--branch <name>` | `0` | Prints resolved `decision-mode`, precedence source, active `decision-engine`, and model slug. |

#### `evaluate` Stdout JSON Contract

```json
{
  "action": "short-circuit | narrow | pass | block | escalate-ide | advisory-warn",
  "decision-mode": "system-one | off",
  "provider": "openrouter | typesafe | local | noop",
  "model": "typesafe/jev-latest",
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

Invariant: whenever `decision-mode == "off"`, `degraded == true`, `confidence < threshold`, or a `Sys0` protected path is matched, `action` is strictly `escalate-ide` (or `advisory-warn` for Phase 3 offline pre-commit checks per `REQ-UC3-003`) and never `short-circuit` or `pass` for a `gate: true` phase (`NFR-007`).

### 4.2. Provider Adapter ABC (`context/scripts/decisions/providers/base.py`)

```python
@dataclass(frozen=True)
class DecisionRequest:
    rubric_id: str
    system_prompt: str
    user_payload: dict[str, Any]
    response_schema: dict[str, Any]
    max_tokens: int = 256
    temperature: float = 0.0
    timeout_seconds: float = 10.0

@dataclass(frozen=True)
class DecisionResponse:
    verdict: dict[str, Any]
    confidence: float
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    spend_usd: float
    latency_ms: int
    http_status: int = 200

class ProviderFaultError(Exception):
    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        fault_code: str = "transport-error",
        transient: bool = False,
    ) -> None: ...

class DecisionProvider(ABC):
    name: str
    @abstractmethod
    def invoke(self, request: DecisionRequest) -> DecisionResponse: ...
    @abstractmethod
    def preflight(self, timeout_seconds: float = 5.0) -> tuple[bool, int | None, str]: ...
```

- **`OpenRouterProvider` (`openrouter`)**: Uses the official OpenAI Python SDK (`OpenAI(base_url="https://openrouter.ai/api/v1", api_key=...)`) with `default_headers={"X-Title": "agent-harness"}`, `response_format={"type": "json_object"}`, and `extra_body={"usage": {"include": True}}`. Extracts `usage.prompt_tokens`, `usage.completion_tokens`, and OpenRouter's `usage.cost` (USD). `preflight()` queries `GET https://openrouter.ai/api/v1/auth/key` to verify key validity and non-zero credit balance.
- **`TypeSafeProvider` (`typesafe`)**: Uses the official TypeSafe Python SDK (configured with `TYPESAFE_API_KEY` and endpoint from `context/models.yaml`) and translates the typed classification response into `DecisionResponse`.
- **`LocalProvider` (`local`)**: Uses the official OpenAI Python SDK against `LOCAL_DECISION_URL` (default `http://127.0.0.1:11434/v1`) for open-weights models (such as Laya / `so1`) with `spend_usd = 0.0`.
- **`NoopProvider` (`noop`)**: Performs zero network I/O and returns an immediate `escalate-ide` signal with `0` tokens and `$0.0` spend.

### 4.3. `context/models.yaml` Extension and Fallback LUT (`config.py`)

`tiers.decision` in `context/models.yaml` adds provider definitions, calibrated gate thresholds, and `Sys0` protected-path globs using `kebab-case` keys:

```yaml
tiers:
  decision:
    default-provider: "openrouter"
    max-total-tokens: 1000
    retry-max-attempts: 3
    providers:
      openrouter:
        family: "jev"
        runtime-alias: "~typesafe/jev-latest"
        model-slug: "typesafe/jev-latest"
        base-url: "https://openrouter.ai/api/v1"
        preflight-endpoint: "https://openrouter.ai/api/v1/auth/key"
        api-key-env: "OPENROUTER_API_KEY"
        resolution: "OpenRouter-hosted TypeSafe Jev structured decision model"
      typesafe:
        family: "jev"
        runtime-alias: "~typesafe/jev-latest"
        model-slug: "jev-latest"
        base-url: "https://api.typesafe.ai/v1"
        api-key-env: "TYPESAFE_API_KEY"
        resolution: "Direct TypeSafe System-One API"
      local:
        family: "open-weights"
        runtime-alias: "local/so1"
        model-slug: "so1"
        base-url: "http://127.0.0.1:11434/v1"
        api-key-env: ""
        resolution: "Local OpenAI-compatible decision endpoint (e.g. Laya / so1)"
      noop:
        family: "none"
        runtime-alias: "noop"
        model-slug: "noop"
        base-url: ""
        api-key-env: ""
        resolution: "Zero-cost passthrough to Sys2 IDE agent"
    gates:
      tasks-review:
        threshold: 0.90
        allow-zero-reviewer: true
      test-plan-review:
        threshold: 0.85
        allow-zero-reviewer: false
        narrow-only: true
      sprint-review:
        threshold: 0.85
        allow-zero-reviewer: false
        narrow-only: true
      final-holistic-review:
        threshold: 0.90
        allow-zero-reviewer: false
        narrow-only: true
    protected-paths:
      - "**/migrations/**"
      - "**/*schema*.sql"
      - "**/auth/**"
      - "**/security/**"
      - "**/openapi.yaml"
      - "context/rules/secrets.md"
      - "context/scripts/validators/**"
```

`context/scripts/decisions/config.py` defines an identical module-top constant LUT (`DEFAULT_DECISION_LUT`) as a deterministic fallback if `context/models.yaml` is missing or omits optional subkeys (`REQ-DEC-001`, `OQ-001`).

### 4.4. Rubric YAML Schema (`context/scripts/decisions/gates/*-rubric.yaml`)

Each `<gate>.py` loads its co-located `<gate>-rubric.yaml` via `rubric_loader.py`:

```yaml
id: "review-gate"
version: "1.0.0"
gate: "review-gate"
max-input-tokens: 700
max-output-tokens: 256
system-prompt: |
  You are a calibrated software engineering classifier. Return JSON only matching the schema.
required-output-fields:
  verdict: ["pass", "narrow", "escalate"]
  confidence: "float(0.0..1.0)"
  recommended-agents: "list[str]"
  rationale: "str(max-chars=240)"
```

`rubric_loader.py` validates every declared output field and confirms `0.0 <= confidence <= 1.0`. Any mismatch raises `ProviderFaultError(fault_code="invalid-schema", transient=False)`.

### 4.5. `.agent-targets`, `decision-mode` Precedence, and Projection Wiring

`.agent-targets` supports both legacy bare lines (`cline`) and `kebab-case` `key=value` entries:

```ini
# Target AI coding runtimes and decision engine configured by init.sh
runtimes=cline
decision-engine=openrouter
decision-mode=system-one
```

- **`generate_adapters.py`**: `load_configured_targets(repo_root)` parses `runtimes=...` lines into target names while ignoring `decision-engine=` and `decision-mode=`. Legacy bare lines without `=` continue to parse as comma-separated runtime targets (`REQ-DEC-005`).
- **`mode.py`**: Resolves `(decision_mode, provider, source)` in four levels (`REQ-DEC-004`):
  1. CLI `--decision-mode` / `--provider` or env `DECISION_MODE` / `DECISION_ENGINE`
  2. Branch override in `artefacts/build/tasks-{branch}.md` (`Decision-Mode: <system-one|off>`) or `artefacts/build/HANDOFF.md` (`**Decision-Mode**: <system-one|off>`)
  3. Repo default `decision-mode=` and `decision-engine=` in `.agent-targets` (absent or legacy bare file yields unset)
  4. Safe fallback: `decision-mode=off`, `provider=noop`
- **`context/workflows/agents-md.yaml`**: Adds a bullet under `Project Context` instructing agents to resolve `{decision-mode}` via the four-level precedence and load `context/skills/system-one-decisions.md` when `system-one` is active (`REQ-DEC-006`).

### 4.6. `init.sh` Pre-Flight Contract (`REQ-FIX-003`, `REQ-FIX-004`)

- **New CLI options**: `--decision-engine <openrouter|typesafe|local|off>` and `--decision-mode <system-one|off>`.
- **Step 2 (Configuration)**: Reads existing `runtimes=`, `decision-engine=`, and `decision-mode=` from `.agent-targets` (treating legacy bare lines as `runtimes=<line>` and `decision-mode=off`). Prompts interactively for Decision Engine selection (`1) OpenRouter (TypeSafe Jev) [recommended]`, `2) Direct TypeSafe API`, `3) Local endpoint`, `4) Off (Sys2 only)`), or defaults in `-y` mode to the existing `.agent-targets` value (or `off` if unset).
- **Step 4 (Persistence and Pre-Flight)**:
  1. Writes `runtimes=...`, `decision-engine=...`, and `decision-mode=...` to `.agent-targets`.
  2. When `decision-mode=system-one`, runs `uv run python context/scripts/decisions/decide.py preflight --provider "$SELECTED_DECISION_ENGINE"`.
  3. On non-zero pre-flight exit (missing `OPENROUTER_API_KEY`, unreachable endpoint, or `HTTP 402` exhausted credits):
     - **Interactive mode**: Prints the upstream error message and prompts `[r] Retry / [o] Switch to off / [c] Continue offline`. Selecting `o` updates `.agent-targets` cleanly to `decision-mode=off`.
     - **Non-interactive (`-y`) mode**: Logs the error, sets `decision-mode=off` in `.agent-targets` (unless `--offline-ok` is passed), and finishes without partial state.

### 4.7. Telemetry, Hook, and Validator Deltas

#### `artefacts/build/metrics/decision-log.jsonl` Schema (`REQ-TEL-001`)

One JSON object per line appended exclusively by `telemetry.py`:

```json
{
  "ts": "2026-12-02T12:05:12Z",
  "branch": "feat/system-one",
  "task-id": "BUILD-001",
  "workflow": "build",
  "gate": "tasks-review",
  "provider": "openrouter",
  "model": "typesafe/jev-latest",
  "tokens-in": 412,
  "tokens-out": 68,
  "spend-usd": 0.0003,
  "latency-ms": 385,
  "confidence": 0.94,
  "http-status": 200,
  "outcome": "short-circuit"
}
```

Valid `outcome` values: `short-circuit`, `narrow`, `escalate`, `pass`, `block`, `degraded`.

#### `context/scripts/prepare-commit-msg.py` Delta (`REQ-TEL-002`, `OQ-003`)

- Add `extract_decision_delta(repo_root: str) -> tuple[Optional[str], dict[str, Any]]`:
  - Reads `.git/.decisions-watermark.json` (`{"byte_offset": 0, "file_size": 0}`).
  - Opens `artefacts/build/metrics/decision-log.jsonl` if present; resets `byte_offset = 0` if `file_size < byte_offset`.
  - Sums `calls`, `spend-usd`, and `any_degraded = any(rec.get("outcome") == "degraded")` across new lines.
  - Returns `(None, new_watermark)` when `calls == 0` so `decisions=` is omitted.
  - Otherwise formats `decisions={calls}/${usd_str}{'/degraded' if any_degraded else ''}` (`3` decimal places, or `4` when `0 < spend < 0.001`).
- Extend `update_commit_message(..., decision_str: Optional[str] = None)` to set or strip `decisions=` via `_set_trailer_field()`.

#### `context/scripts/validators/workspace_conventions.py` Delta (`REQ-TEL-003`, `ADR-004`)

- Append optional `decisions=` capture to both canonical and hook-appended branches of `AGENT_SESSION_PATTERN`:
  ```python
  r"(?:\s+decisions=\d+/\$\d+(?:\.\d{1,6})?(?:/degraded)?)?"
  ```
- Dispatch `validate_metrics_file()` on filename: `decision-log.jsonl` invokes `validate_decision_metrics_entry()` (validating all 14 fields, ISO 8601 UTC `ts`, numeric counts/spend/latency, `0.0 <= confidence <= 1.0` or `null` when degraded, valid `outcome`); other `metrics/*.jsonl` files retain existing `session-log.jsonl` validation.
- No pre-commit diff blocker on `.agent-targets` or `tasks-*.md` (`ADR-004`): `decision-mode` adherence is governed via the workflow/orchestrator Definition of Done and `HANDOFF.md` rationale.

#### `context/scripts/validators/secrets.py` Delta (`REQ-FIX-001`)

- Add `_is_git_tracked_or_staged(file_path: Path) -> bool` using `git ls-files --error-unmatch` and `git diff --cached --name-only`.
- For `.env` / `*.env`: permit `.env.template` (unless it matches `RESTRICTED_PATTERNS`) and permit gitignored untracked local `.env`; reject any git-tracked or staged `.env` with exit `1`. Source-code `RESTRICTED_PATTERNS` checks remain unchanged.

---

## 5. Data Flow, Error Handling, and Sequence Diagrams

### 5.1. Telemetry and Error-Handling Flow

```mermaid
flowchart TD
    Call["Orchestrator or Hook invokes decide.py"] --> Mode{"Resolve decision-mode"}
    Mode -->|"off"| Sys2["Route to Sys2 IDE Agent"]
    Mode -->|"system-one"| Protected{"Sys0 protected-paths matched?"}
    Protected -->|"Yes"| Sys2
    Protected -->|"No"| Invoke["Invoke DecisionProvider SDK"]
    Invoke -->|"HTTP 200 + Valid Schema"| LogOK["Append decision-log.jsonl"]
    LogOK --> Conf{"Confidence >= Gate Threshold?"}
    Conf -->|"Yes"| Verdict["Return short-circuit / narrow / pass"]
    Conf -->|"No"| Sys2
    Invoke -->|"Transient: 429 / 5xx / Timeout"| Retry{"Attempts < 3?"}
    Retry -->|"Yes"| Backoff["Exponential Backoff (0.5s, 1.5s, 3.5s)"]
    Backoff --> Invoke
    Retry -->|"No"| Degrade["Surface Error + Append degraded record"]
    Invoke -->|"Hard Fault: 401 / 402 / Invalid Schema"| Degrade
    Degrade --> Handoff["Orchestrator logs error in HANDOFF.md"]
    Handoff --> Repeat{"Repeated Failure?"}
    Repeat -->|"Yes"| Escalate["Raise Escalation to Human Operator"]
    Repeat -->|"No"| Sys2
    LogOK -.->|"On git commit"| Hook["prepare-commit-msg.py (.git/.decisions-watermark.json)"]
    Degrade -.->|"On git commit"| Hook
    Hook --> Trailer["Agent-Session: ... decisions=N/$X.XXX[/degraded]"]
```


### 5.2. Happy Path Sequence

```mermaid
sequenceDiagram
    participant Orch as "@orchestrator"
    participant CLI as "decide.py"
    participant Mode as "mode.py"
    participant LUT as "config.py (models.yaml)"
    participant Prov as "OpenRouterProvider (OpenAI SDK)"
    participant Log as "telemetry.py (decision-log.jsonl)"

    Orch->>CLI: decide.py evaluate --gate review-gate --build-gate tasks-review --input payload.json
    CLI->>Mode: resolve_mode(cli_args, branch, repo_root)
    Mode-->>CLI: ResolvedMode(decision_mode="system-one", provider="openrouter")
    CLI->>LUT: get_provider_config("openrouter") + get_gate_config("tasks-review")
    LUT-->>CLI: base-url, model-slug, threshold=0.90, protected-paths
    CLI->>CLI: Check Sys0 protected-paths against touched files
    CLI->>Prov: invoke(DecisionRequest, timeout=10s, max_tokens=256)
    Prov-->>CLI: DecisionResponse(verdict="pass", confidence=0.94, spend_usd=0.0003)
    CLI->>Log: append_record(outcome="short-circuit", confidence=0.94, spend_usd=0.0003)
    CLI-->>Orch: stdout JSON {action: "short-circuit", confidence: 0.94, ...} (exit 0)
```


### 5.3. Fault Path Sequence (Transient Backoff and Hard 402 Surfacing)

```mermaid
sequenceDiagram
    participant Orch as "@orchestrator"
    participant CLI as "decide.py"
    participant Prov as "OpenRouterProvider (OpenAI SDK)"
    participant Log as "telemetry.py (decision-log.jsonl)"
    participant Handoff as "artefacts/build/HANDOFF.md"

    Note over CLI,Prov: Case A: Transient 429 / 5xx -> bounded exponential backoff (3 attempts)
    Orch->>CLI: decide.py evaluate --gate triage ...
    CLI->>Prov: invoke() attempt 1
    Prov-->>CLI: HTTP 429 Too Many Requests
    CLI->>Prov: backoff 0.5s -> invoke() attempt 2
    Prov-->>CLI: HTTP 200 OK
    CLI->>Log: append_record(outcome="pass", ...)
    CLI-->>Orch: stdout JSON {action: "pass", ...} (exit 0)

    Note over CLI,Prov: Case B: Hard 401 / 402 -> immediate surface, zero retries
    Orch->>CLI: decide.py evaluate --gate review-gate ...
    CLI->>Prov: invoke()
    Prov-->>CLI: HTTP 402 ("Insufficient credits on OpenRouter account")
    CLI->>Log: append_record(outcome="degraded", http_status=402, spend_usd=0.0)
    CLI-->>Orch: stderr + stdout JSON {action: "escalate-ide", degraded: true, http-status: 402, error-message: "..."} (exit 0)
    Orch->>Handoff: Record error + Sys2 fallback (escalate to human on repeated failure)
```


### 5.4. Commit-Time Watermark Rollup Sequence

```mermaid
sequenceDiagram
    participant Git as "git commit"
    participant Hook as "prepare-commit-msg.py"
    participant WM as ".git/.decisions-watermark.json"
    participant Log as "decision-log.jsonl"
    participant Val as "workspace_conventions.py"

    Git->>Hook: prepare-commit-msg COMMIT_EDITMSG
    Hook->>WM: read_watermark()
    WM-->>Hook: {byte_offset: 1024}
    Hook->>Log: seek(1024) and read new JSONL records
    Log-->>Hook: 3 records, sum(spend-usd)=0.001, any_degraded=True
    Hook->>Hook: Format "decisions=3/$0.001/degraded"
    Hook->>Git: Append decisions=3/$0.001/degraded to Agent-Session trailer
    Hook->>WM: write_watermark({byte_offset: new_offset})
    Git->>Val: commit-msg COMMIT_EDITMSG
    Val->>Val: Match AGENT_SESSION_PATTERN
    Val-->>Git: Exit 0 (valid) or Exit 1 (malformed trailer)
```


---

## 6. Data Architecture and Portability

### Storage Split Rule

| Store | Location | Git Status | Owner | Data Characteristics |
| :--- | :--- | :--- | :--- | :--- |
| Canonical Framework Config | `context/models.yaml`, `context/scripts/decisions/gates/*-rubric.yaml` | Tracked (`git-subrepo`) | Framework maintainers | Vendor-agnostic LUT, gate thresholds, protected-path globs, co-located rubrics |
| Project Default Config | `.agent-targets`, `.env.template` | Tracked (project root) | `init.sh` / Developer | Target runtimes, default `decision-engine` and `decision-mode`; blank key template |
| Local Credentials | `.env` | Gitignored | Developer workstation | Real API keys (`OPENROUTER_API_KEY`, etc.); never staged or committed |
| Durable Session and Telemetry | `artefacts/build/HANDOFF.md`, `tasks-{branch}.md`, `metrics/decision-log.jsonl` | Tracked (project root) | `@orchestrator`, `decide.py` | Compaction-durable state, append-only JSONL audit logs |
| Ephemeral Hook Cursors | `.git/.decisions-watermark.json`, `.git/.tokens-watermark-*.json` | Untracked (inside `.git/`) | `prepare-commit-msg.py` | Local byte-offset watermarks for commit telemetry deltas |

### `git-subrepo` Boundary and Cross-Repo Symlink (`OQ-006`)

Files inside `context/` travel bi-directionally to downstream projects via `git subrepo pull/push context`, while root files (`init.sh`, `.agent-targets`, `.env.template`, `pyproject.toml`, `README.md`) belong to each project repository. Everything under `context/scripts/decisions/` operates safely even in downstream repos that have not re-run `init.sh` (legacy bare `.agent-targets` or absent `.env`), defaulting cleanly to `decision-mode=off`.

`context/docs/rhythm-of-delivery.md` resolves via in-repo symlink (`../../../rhythm-of-delivery/docs/drafts/rhythm-of-delivery.md`) and is updated alongside `context/docs/agentic-framework.md` and `context/docs/agentic-framework-reference.md` for `REQ-DOC-002`.

---

## 7. Requirement-to-Component Traceability

| Requirement / Decision | Primary Component(s) | Verification Mechanism |
| :--- | :--- | :--- |
| `REQ-DEC-001`, `OQ-001` | `context/models.yaml`, `context/scripts/decisions/config.py`, `decide.py` | Unit tests verifying YAML LUT resolution and fallback constant LUT |
| `REQ-DEC-002` | `context/scripts/decisions/providers/{openrouter,typesafe,local,noop}.py` | Official SDK adapter unit tests against mock fixtures per provider |
| `REQ-DEC-003` | `context/workflows/*.yaml` | Zero `*-jev.yaml` check; `adapter_drift.py` |
| `REQ-DEC-004` | `context/scripts/decisions/mode.py` | 16-case precedence truth-table unit test suite |
| `REQ-DEC-005` | `.agent-targets`, `init.sh`, `generate_adapters.py`, `mode.py` | Parser unit tests for `key=value` and legacy bare lines |
| `REQ-DEC-006` | `context/workflows/agents-md.yaml`, `generate_adapters.py`, `agents_md.py` | `generate_adapters.py` determinism + `adapter_drift.py` exit `0` |
| `REQ-RES-001`..`003`, `OQ-002` | `context/scripts/decisions/decide.py`, `telemetry.py`, `@orchestrator` (`HANDOFF.md`) | Transient backoff tests (`429`/`5xx`/timeout) + hard-fault immediate surfacing (`401`/`402`/bad JSON) + `Sys2` escalation |
| `REQ-RES-004`, `OQ-005` | Workflow YAML DoD + `context/skills/system-one-decisions.md` + `HANDOFF.md` | Orchestrator DoD compliance check confirming `decision-mode=off` logs rationale and completes `Sys2` review |
| `REQ-TEL-001` | `context/scripts/decisions/telemetry.py`, `workspace_conventions.py` | JSONL schema validation across pass, escalate, short-circuit, block, degraded |
| `REQ-TEL-002`, `REQ-TEL-003`, `OQ-003` | `context/scripts/prepare-commit-msg.py`, `workspace_conventions.py` | Hook and `commit-msg` validator tests for omitted, healthy, degraded, and malformed `decisions=` tokens |
| `REQ-TEL-004` | `context/skills/tokenomics-audit.md`, `@harness-analyst` | Report schema and ROI calculation verification |
| `REQ-UC1-001`..`003` | `context/scripts/decisions/gates/{prune,fitness,triage}.py` + co-located `*-rubric.yaml` | Unit tests with fixture standards, heuristics `H1`–`H8`, and duplicate stack traces |
| `REQ-UC2-001`..`003`, `OQ-004` | `context/models.yaml` (`gates`, `protected-paths`), `gates/{review_gate,derive_drift}.py` | Threshold, `Sys0` protected-path glob, and `narrow-only` unit tests |
| `REQ-UC3-001`..`003`, `OQ-005` | `context/scripts/decisions/gates/{compliance,safety}.py`, `system-one-decisions.md` | Adversarial fixture tests + offline advisory fallback verification |
| `REQ-FIX-001`, `REQ-FIX-002` | `context/rules/secrets.md`, `context/scripts/validators/secrets.py`, `env_loader.py` | Gitignored `.env` pass, `git add -f .env` fail, `env -i` subshell load + redaction |
| `REQ-FIX-003`, `REQ-FIX-004` | `init.sh`, `decide.py preflight`, `.env.template` | `--help`, `-y`, missing key, and mock `HTTP 402` interactive/non-interactive tests |
| `REQ-DOC-001`, `REQ-DOC-002`, `OQ-006` | Operational READMEs + `context/docs/{agentic-framework,agentic-framework-reference,rhythm-of-delivery}.md` | `framework_docs_staleness.py`, `tech_writing.py`, `verify_typst_formatting.py` |

---

## 8. Troubleshooting

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `decide.py` returns `HTTP 402` (`Insufficient credits`) and routes to `Sys2` | OpenRouter or TypeSafe account balance is exhausted | Top up credits on the provider dashboard, or set `decision-mode=off` in `.agent-targets` (or `tasks-{branch}.md` with rationale in `HANDOFF.md`) until topped up. |
| `decide.py` returns `HTTP 401` (`Unauthorized`) in an agent subshell even though `.env` has `OPENROUTER_API_KEY` | Typo in key name, expired key, or `.env` located outside repository root | Run `uv run python context/scripts/decisions/decide.py preflight --provider openrouter` from the repo root; verify `OPENROUTER_API_KEY` in repo-root `.env` and regenerate the key if revoked. |
| `decide.py` retries 3 times on `HTTP 429` or `5xx` and escalates to `Sys2` | Upstream provider rate limit or transient outage | No immediate action required for a single turn (`Sys2` handles the gate). If failures repeat across consecutive turns, follow the orchestrator's escalation to switch `decision-mode=off` or select `provider=local`. |
| `secrets.py` fails on `.env` during `git commit` | `.env` was accidentally staged or tracked via `git add -f .env` | Run `git rm --cached .env`, confirm `.env` is listed in `.gitignore`, and re-run `uv run python context/scripts/validators/secrets.py`. |
| `prepare-commit-msg` omits `decisions=` from `Agent-Session:` | Either `0` `Sys1` calls occurred since the last commit, or `.git/.decisions-watermark.json` already passed the end of `decision-log.jsonl` | Confirm `artefacts/build/metrics/decision-log.jsonl` has new lines since the last commit; check `decide.py status` to confirm `decision-mode=system-one` is active. |
| `workspace_conventions.py commit-msg` rejects `decisions=` trailer | Manual edit broke the `decisions=<calls>/$<usd>[/degraded]` grammar | Remove the hand-typed `decisions=` token and let `prepare-commit-msg.py` populate it automatically from `decision-log.jsonl`. |
| Phase 2 `review-gate` always escalates to full `Sys2` panel despite high confidence | Modified files match a `Sys0` glob under `tiers.decision.protected-paths` in `context/models.yaml` | Expected behaviour for protected surfaces (migrations, auth, security, `openapi.yaml`, validators). Review via the full `Sys2` panel; do not weaken `protected-paths` to bypass review. |
| `generate_adapters.py` ignores or errors on `.agent-targets` | Outdated downstream `context/` checkout reading `key=value` `.agent-targets` | Run `git subrepo pull context` (or `./init.sh`) so `generate_adapters.py` includes the `runtimes=...` / `decision-engine=...` parser. |

---

## Related Documents

- **Product Requirements**: `artefacts/product/requirements-harness.md`
- **Resolved Open Questions**: `artefacts/product/open-questions-harness.md`
- **Discovery Notes**: `artefacts/product/discovery-notes-harness.md`
- **User Stories**: `artefacts/product/user-stories-harness.md`
- **Architecture Decisions**: `artefacts/architecture/architecture-decision-harness.md`
- **Model Lookup Table**: `context/models.yaml`
