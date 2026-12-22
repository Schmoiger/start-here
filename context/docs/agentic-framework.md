# Hive Mind: Designing a Harness for the Agentic Software Development Lifecycle

**Document Status**: Draft  
**Version**: 0.8.0  
**Last Updated**: 4 December 2026  
**Word Count**: ~6,700 words  
**Reading Time**: ~28 minutes

**Companion**: *Hive Mind: Framework Reference* (`context/docs/agentic-framework-reference.md`)

---

## Table of Contents

1. [Optimising The New Iron Triangle](#optimising-the-new-iron-triangle)
2. [Scope](#scope)
3. [Design Principles](#design-principles)
4. [How the Harness Works](#how-the-harness-works)
   - [The Layer Model](#the-layer-model)
   - [Execution Model](#execution-model)
5. [Optimising Autonomy](#optimising-autonomy)
   - [Agent Structure and The Roster](#agent-structure-and-the-roster)
   - [Orchestration Patterns](#orchestration-patterns)
   - [Workflows as the Autonomy Dial](#workflows-as-the-autonomy-dial)
   - [Recovery Design](#recovery-design)
6. [Optimising Tokenomics](#optimising-tokenomics)
   - [The Three-System Division of Labour](#the-three-system-division-of-labour)
   - [The Rules, Standards, and Skills Split](#the-rules-standards-and-skills-split)
   - [Tokenomics and Calibration Trade-Offs](#tokenomics-and-calibration-trade-offs)
   - [Fault Transparency and DoD Governance](#fault-transparency-and-dod-governance)
7. [Preserving Intent](#preserving-intent)
   - [Constraints and Incentives Going In](#constraints-and-incentives-going-in)
   - [Guardrails Checking the Work Done](#guardrails-checking-the-work-done)
8. [Portability and Limitations](#portability-and-limitations)
   - [Portability and Runtime Projections](#portability-and-runtime-projections)
   - [Limitations](#limitations)
9. [Further Reading](#further-reading)
10. [Related Documents](#related-documents)
11. [Revision History](#revision-history)

---

## Optimising The New Iron Triangle

![The New Iron Triangle](diagrams/new-iron-triangle.png)

At its core, software engineering has always been a capital problem rather than an engineering problem. The challenge remains to build something that solves a great need but is affordable by the organisation and its customers. 

This tension is expressed in the concept of an inviolable Iron Triangle. In the age of the (human) Software Development Lifecycle (SDLC) the Iron Triange was expressed as Time- Cost- Scope: keep to a deadline but trade scope and probably spend more to do so; or keep to a strict budget but choose either to spend longer or achieve less scope (or both); or maintain scope with open-ended time and/or budget.

With the advent of the Agentic Software Development Lifecycle (ADLC) the Iron Triange still exists but with different sides: Autonomy- Tokenomics- Intent. Autonomy is how long an agent can run and still produce accurate results safely. Tokenomics is the idea that not all tokens are created equally and their use should be optimised. The new work is no longer about creating outcomes but defining the problem space; this is Intent.

This document describes a framework designed to optimise the new Iron Triangle. It is a full agent harness that attempts to enable the developer to choose which side of the triange to optimise. It is structured as a portable `context/` directory that encodes features that optimise each side: who does work, how work should be done, when work happens, what gets produced, and how quality is maintained.

---

## Scope

At its core, this harness is an **orchestration framework** rather an application architecture. It does not prescribe how to structure app routes or components; rather it prescribes how AI agents should coordinate whilst building them. It is not opinionated as to how to optimise the Iron Triangle; rather it implements optional mechanisms to do so:

- **Autonomy**: hive agent orchestration model comprising specialied agents, their skills, workflows and templates that assures repeatable autonomous work.
- **Tokenomics**: token-efficient system-zero, system-one, system-two execution model.
- **Intent**: context hierarchy of standards and rules coupled with review gates and validators that preserves intent.

---

## Design Principles

Three strategic ideas shape every structural decision: if it matters, it should be code (everything as code); humans govern the verification systems rather than reviewing every line (humans above the loop); and the binding constraint keeps moving, so the framework must move with it (elevate the next constraint). The principles below are the framework's specific expression of those ideas.

**Everything important is code.** Specifications, rules, agent definitions, workflows, templates, and handoffs are all versioned artefacts in the repository. The `context/` directory is the codified operating model. If knowledge is not committed and governed, it drifts, and drifted context degrades agent output more reliably than a weak model does.

**Context durability has higher leverage than code quality.** Code quality is downstream of context quality. An agent that receives a clear handoff, a focused task, and the correct rules will produce better code than a capable agent operating blind. The critical path is usually context plus workflow, not model capability; a better model with poor context loses to a weaker model with strong context. The framework treats documentation, tasks, and handoffs as first-class deliverables, not optional support material.

**Policy and explanation serve different purposes.** Rules are short, binary, and cheap to inject into agent prompts. Standards are rich, contextual, and expensive to load. Merging them would force a choice between token-efficient prompts and comprehensive reference material. Separating them serves both needs without compromise. (The token cost analysis appears in [The Rules, Standards, and Skills Split](#the-rules-standards-and-skills-split) below.)

**Specialist agents outperform generalists on complex, parallelisable, or context-heavy work — at the cost of coordination overhead.** A single large prompt that covers all responsibilities tends toward diluted output. Fifteen focused agents, each with a bounded responsibility, a curated rule set, and a defined workflow position, produce more reliable work and cleaner handoffs when a task spans multiple domains or risks context pollution. The trade-off is real: 15 agents means 15 handoff boundaries, 15 prompt injections, and higher token spend. For simpler, tightly scoped tasks, a single well-prompted agent with good tools (via `small-task.yaml`) avoids that coordination tax; for production-quality multi-domain delivery, the improved output quality and accountability justify the cost.

**The orchestrator controls the blast radius.** The orchestrator selects the agent, constrains the files it may touch, injects only the relevant rules and standards, monitors progress, and sequences the commits. No agent has unconstrained access to the repository. This is why the framework defaults to a hive model rather than a swarm: specialist agents work within bounded scopes under centralised coordination, rather than exploring the problem space independently. The orchestrator carries the coordination cost so that individual agents remain focused and their impact remains contained.

**Coordination must be explicit.** Agents need context, not instructions. They do not attend stand-ups, read between the lines, or ask clarifying questions mid-task. Implicit coordination (relying on agents to infer the correct sequence, ownership boundaries, or quality bar) is where hidden coupling and inconsistent behaviour originate. The framework encodes dependencies, gates, file ownership, and parallel execution boundaries in workflow YAML. Where context is ambiguous, agent rules encourage escalation rather than assumption. What is not in the file is not in the process.

**Speed and rigour are sequenced, not opposed.** The New DevX workflow sequences four phases (Prototype, Specify, Build, Deploy), each with a different standard of rigour matched to its purpose. Not all work needs 15 agents and mandatory quality gates. `prototype.yaml` provides fast iteration with minimal agents and no gates, because exploration matters more than engineering discipline when prototyping. `build.yaml` provides the full TDD cycle with parallel specialists, review sequencing, and coverage gates, because production quality is non-negotiable for deployed code. The workflow determines the rigour.

**Humans govern above the loop.** TDD phases, coverage gates, browser screenshots, `Sys0` pre-commit validators, `Sys1` calibrated review gates, and `Sys2` specialist reviewers bias the framework toward outputs that can be checked rather than merely asserted. An agent reporting "all tests pass" is not evidence. A command's stdout showing green is. Human attention moves from reviewing every line to designing the verification systems, calibrating confidence thresholds, classifying risk, and intervening where automated checks escalate.

**The constraint keeps moving.** Accelerating code generation does not eliminate bottlenecks; it relocates them. The binding constraint will migrate from code to review, from review to deployment, from deployment to intent clarity. The operating model must follow the constraint, not defend a fixed process. The `continuous-improvement` workflow is the mechanism for this: in incident mode, failures are traced through a causal chain (symptom, mechanism, file, gap) to a fixable defect in the framework itself; in retrospective mode, commit telemetry, interruption logs, and incident patterns are parsed to surface recurring weaknesses in rules, standards, or templates. Both modes target the coordination and verification systems, not just the code those systems govern.

**Portability is a structural requirement.** Agent definitions are markdown files. Workflows are YAML. The framework includes deterministic adapter generators for Antigravity/Gemini, Claude Code, Cline, GitHub Copilot, and OpenAI/Codex. Illustrative guidance for LangGraph, CrewAI, AutoGen, and IDE-based systems is maintained in the reference document for runtimes without a built adapter. The design ensures that no single tool is a hard dependency. See `context/docs/agentic-framework-reference.md` (Portability and Framework Adapters) for cross-runtime integration guidance.

These design principles together enable the overarching principle: **Optimise for Autonomy, Tokenomics, and Intent Preservation.** 

---

## How the Harness Works

Before examining how the harness optimises each side of the Iron Triangle, it helps to see the static map of the `context/` directory and the runtime loop that connects its parts.

### The Layer Model

The framework is organised as a context hierarchy: a layered directory structure ordered below by how frequently each layer is accessed during execution. The layers that touch every agent spawn sit at the top; the layers consulted once per task or occasionally sit at the bottom.

| Layer | Location | Responsibility | Access frequency |
|-------|----------|---------------|-----------------|
| Rules | `context/rules/` | State *what must happen*: short, binary, injectable constraints | Every agent spawn: glob-matched and injected into the prompt |
| Agents | `context/agents/` | Define *who*: specialised roles with frontmatter linking rules and standards | Every agent spawn: orchestrator reads the definition to resolve rules, standards, and file scope |
| Templates | `context/templates/` | Define *what shape*: standardised formats for reviews, tasks, handoffs, design docs | Every output: agents consult templates when producing artefacts |
| Standards | `context/standards/` | Explain *why* and *how*: engineering rationale for coding, testing, security, documentation | On demand: agents load a standard when deeper reference is needed |
| Skills | `context/skills/` | Provide *procedural guidance*: step-by-step instructions for specific workflows or unusual tech boundaries | On demand: agents load or trigger skills to navigate complex boundaries (e.g. technical-authoring) |
| Scripts | `context/scripts/` | Enforce *everything above*: validators, generators, git hooks | Every commit: pre-commit validators check output against rules |
| Workflows | `context/workflows/` | Define *when*: phase order, dependencies, gates, outputs, recovery | Once per task: orchestrator reads at the start to plan the work |
| Docs | `context/docs/` | Provide *further reading*: design rationale, strategic context, orchestration patterns, workflow guides, portability how-tos | Human reference: guides and design documents for contributors and operators, not consumed by agents |
| Personas | `context/persona/` | Provide *voice, perspective, and heuristics* orthogonal to agents (`applies_to`) | Optional per workflow phase via `persona:` or explicit human choice; agent rules/standards/templates always override |

The layering determines where changes should be made. To change what agents do, edit a workflow. To change how they do it, edit a standard or rule. To change who does it, edit an agent definition. To change what the output looks like, edit a template. To add procedural steps for complex tools, add a skill. Nothing bleeds across boundaries unless explicitly designed to.

### Execution Model

![Execution Model](diagrams/execution-model.png)

```mermaid
---
title: Execution Model
---
flowchart TD
    A[User request] --> B[Orchestrator]
    B --> C[Selects workflow]
    C --> D[Reads agent definitions]
    D --> E[Injects rules + standards + file scope]
    E --> F[Specialised agent executes]
    F --> G[Produces code, tests, artefacts, handoffs]
    G --> H[Validators + review gates check output]
    H --> I[Durable context written to disk]
    I --> J[Next agent or next session resumes cleanly]
```


1. The **orchestrator** selects a workflow based on the task type (e.g. `build.yaml` for feature work, `bugfix.yaml` for defect resolution, or `small-task.yaml` when the human wants direct supervision).
2. The workflow defines the phase sequence: plan, then write failing tests, then implement, then refactor, then review.
3. For each phase, the orchestrator reads the agent definition, resolves which rules apply by glob-matching the task's files against each rule's scope, and injects them into the spawn prompt.
4. The agent executes within its assigned file scope. Agents do not commit; only the orchestrator commits, one at a time, preventing ref-lock collisions when parallel agents finish simultaneously.
5. Validators and review gates check the output against the workflow's validation criteria.
6. Handoffs, task updates, and generated registries record what happened, ensuring the next agent or next session can resume without reconstruction.

The core design decision: orchestration state lives on disk, not in a conversation. Conversations are ephemeral. Disk is durable.

---

## Optimising Autonomy

Autonomy in the ADLC is not simply letting a model run unattended; it is **how long an agent system can run and still produce accurate results safely**. The framework achieves repeatable autonomy by decomposing work across specialised agent structures, coordinating them with explicit orchestration patterns, letting the operator dial supervision up or down via workflows, and treating session recovery as a first-class design concern.

### Agent Structure and The Roster

A single generalist prompt carrying every engineering, testing, security, and operational rule suffers from attention dilution and blurred accountability. Instead, the framework defines 15 specialised agents, organised by **kind of judgement** rather than technology alone:

- **Discovery**: `product-owner` (elicitation mode understands the problem, structuring mode formalises it)
- **Design**: `solution-architect` (including the canonical OpenAPI contract), `ui-designer`
- **Implementation**: `python-coder`, `typescript-coder`
- **Testing**: `functional-tester` (TDD), `ui-tester` (browser automation)
- **Review**: `tech-lead` (the gate), `code-reviewer`, `principles-reviewer`, `security-tester`
- **Operations**: `devops`, `documentation`, `harness-analyst` (owns the agent-facing harness; workflow-analysis and tokenomics-audit lenses)
- **Coordination**: `orchestrator`

Each agent definition is structured to make autonomous execution reliable:

1. **Declarative frontmatter**: Declares the exact rules, standards, and skills the role requires. At spawn time, `@orchestrator` resolves applicable rules by matching file globs against the task scope, injecting only what is relevant.
2. **Bounded responsibility and file scope**: Each role owns a narrow slice of judgement (e.g. writing failing tests vs. implementing production code vs. reviewing principles) and operates only within its assigned file scope.
3. **Explicit handoff contract**: Agents do not commit directly and do not improvise downstream steps; they return structured artefacts and handoff notes to `@orchestrator`.

This produces narrow, focused prompts with clear handoff boundaries, which extends the safe autonomy horizon before drift or context rot sets in. The roster is extensible: copy the agent template, fill in the frontmatter, add the agent to a workflow phase, and regenerate.

### Orchestration Patterns

Specialised agents are only as effective as the coordination between them. The framework documents four shipped coordination patterns, from simple to complex:

1. **Single Agent**: one specialist, one task, no dependencies.
2. **Sequential Chain**: agents in strict order (A then B then C).
3. **Hive**: parallel agents sharing artefacts (tests, API specs, plans) with coordination points before and after — this is what `parallel: true` means in shipped workflow YAML.
4. **Iterative Loop**: review-fix cycles until approval.

**Parallel swarm** (independent agents exploring alternative solutions in parallel) is **not** encoded in `context/workflows/*.yaml`; it appears only as forward-looking product narrative in `context/docs/vision.md` and under **Limitations** below.

Production workflows combine these patterns. **Design** adds one parallel phase (database and API designers on the same architecture handoff). **Build** uses a sequential chain for planning, a **hive** for parallel Python and TypeScript implementation against the **same** test contract (with disjoint file scopes), parallel **review** passes that still share one plan or codebase, and iterative loops at quality gates. Most `parallel: true` phases in the shipped YAML are hive-style coordination, not independent “swarms.” The hive pattern is the hardest to manage well and where explicit orchestration adds the most value. The framework's title reflects this emphasis.

### Workflows as the Autonomy Dial

Workflows are YAML files encoding phase dependencies, agent assignments, quality gates, validation criteria, state recovery procedures, and execution rules. Storing orchestration logic in versionable YAML rather than ad hoc conversation makes it inspectable, diffable, reviewable, and recoverable after context compaction.

Crucially, the workflow set lets the human operator **choose how much autonomy to grant** versus how closely to supervise. The framework ships ten workflows:

| Workflow | Purpose |
|----------|---------|
| **design** | Discovery through design review; run before build |
| **build** | Primary TDD loop: plan, red, green, blue, review, regress, docs cleanup |
| **prototype** | Fast iteration, no quality gates; rewrite before production |
| **deploy** | Cloud deployment after local verification |
| **bugfix** | Empirical reproduction, diagnosis, fix, verification |
| **full-test** | Complete regression across all modules |
| **content** | Human-facing writing with personas |
| **continuous-improvement** | Incident response and retrospective analysis (proactive review is a mode) |
| **small-task** | Small implementation done directly by the default agent (the orchestrator when it does not delegate), gated on human approval |
| **derive-spec** | Derive product and/or technical specifications from an existing codebase via deterministic indexer and agent synthesis |

Per-file summaries, phase tables, and how **design → build → deploy** compose as default delivery: `context/docs/agentic-framework-reference.md` (Workflows).

When full autonomous delivery is desired, `design.yaml` and `build.yaml` run multi-agent phases, TDD cycles, and automated review gates with minimal human interruption. For repeatable delivery, inspectable YAML workflows outperform ad hoc improvisation; where the path cannot be fixed upfront, the framework provides explicit alternatives: `prototype.yaml` strips away gates for fast exploration, `design.yaml` puts more capable models upfront to resolve architectural uncertainty before build starts, and `bugfix.yaml` follows an empirical reproduction-and-diagnosis loop rather than a predetermined feature plan.

When the developer wants to **stay closely involved and supervise directly**, `small-task.yaml` provides a sanctioned human-in-the-loop (HITL) path. In `small-task`, the default agent (`orchestrator` acting in non-delegating mode) implements directly using the matching skill without spawning subagents, presents the diff, and waits for explicit human `APPROVED` sign-off before committing. Built-in pre-flight fitness heuristics (`H1`–`H8`, e.g. flagging `> 3` files or `> 100` lines as `AMBER`, and `> 5` files, `> 200` lines, or task-decomposition needs as `RED`) and an overshoot protocol ensure that if a "small" task grows mid-run, the agent pauses and escalates rather than silently drifting into unreviewed autonomous work.

### Recovery Design

Long autonomous runs inevitably hit context compaction: accumulated conversational state vanishes and the next turn starts cold. The framework treats this systemised forgetfulness as a first-class design concern rather than an edge case.

Workflow YAMLs include a `state_recovery` section listing the workflow-specific files an orchestrator reads to reconstruct its position; generic recovery steps live in `orchestrator.md` (§State Recovery Protocol). Every agent handoff writes durable state to disk. `artefacts/build/HANDOFF.md` records the active phase *before* agents are spawned — not after they report back — alongside the active `**Decision-Mode**` status and any degraded-mode rationale. This ensures both phase and governance state survive compaction mid-execution.

The overhead is real: pre-spawn handoff writes and `state_recovery` blocks in every workflow. The justification is straightforward: a single failed recovery (agents re-reading entire codebases, duplicating completed work, or losing review context) breaks autonomy and wastes more tokens than the cumulative cost of pre-emptive state recording. Durable context is also the primary defence against the comprehension gap, where agent throughput outpaces the organisation's ability to understand what changed.

---

## Optimising Tokenomics

Not all tokens are created equal. Paying a frontier reasoning model (`Sys2`) to verify deterministic syntax invariants, read every standard on every spawn, or triage repetitive stack traces wastes inference spend and dilutes attention. The framework optimises tokenomics by **pushing verification and classification down the stack** and **delivering context just-in-time**.

### The Three-System Division of Labour

The framework partitions cognitive and verification work across three complementary execution layers:

| System | Mechanism | Architectural Role | Token Budget |
| :--- | :--- | :--- | :--- |
| **System-Zero (`Sys0`)** | Python AST, regex, schema, secret, and path validators (`context/scripts/validators/`), plus deterministic `protected-paths` globs in `context/models.yaml` | **Asserts invariants and tests those assertions.** Binary, structural rules are checked in code with zero ambiguity. | `0` tokens |
| **System-One (`Sys1`)** | Calibrated structured decision CLI (`context/scripts/decisions/decide.py`) backed by `tiers.decision` in `context/models.yaml`, OpenRouter native Decisions API (`POST /api/alpha/decisions`), and 11 co-located `<gate>.py` + `<gate>-rubric.yaml` pairs | **Prunes the context space.** Bounded semantic classification filters candidate context, routes model tiers, checks intent and test quality, triages failures off-context, and gates routine reviews before synthesis starts. | `2,000`–`16,000` in / `<= 250` out (`$0` out on Decisions API) |
| **System-Two (`Sys2`)** | Frontier and workhorse IDE/CLI agents (`small`, `medium`, `large`, `thinking` tiers) | **Performs generative problem-solving.** Open-ended design, code and test authorship, nuanced judgement, and all escalated reviews operate over the pruned context. | `80k` to `1M` tokens |

```mermaid
---
title: Three-System Decision and Escalation Flow
---
flowchart TD
    Call["Orchestrator or Hook invokes decide.py"] --> Mode{"Resolve decision-mode"}
    Mode -->|"off"| Sys2["Route to Sys2 Generative Agent"]
    Mode -->|"system-one"| Protected{"Sys0 protected-paths matched?"}
    Protected -->|"Yes"| Sys2
    Protected -->|"No"| Invoke["Sys1 DecisionProvider (2K–16K in, <= 250 out)"]
    Invoke -->|"HTTP 200 + Valid Schema"| LogOK["Append decision-log.jsonl"]
    LogOK --> Conf{"Confidence >= Gate Threshold?"}
    Conf -->|"Yes"| Verdict["Return short-circuit / narrow / pass"]
    Conf -->|"No"| Sys2
    Invoke -->|"Transient: 429 / 5xx / Timeout"| Retry{"Attempts < 3?"}
    Retry -->|"Yes"| Backoff["Bounded Backoff (0.5s base, cap 10s)"]
    Backoff --> Invoke
    Retry -->|"No"| Degrade["Surface Error + Append degraded record"]
    Invoke -->|"Hard Fault: 401 / 402 / Invalid Schema"| Degrade
    Degrade --> Handoff["Orchestrator logs verbatim error in HANDOFF.md"]
    Handoff --> Repeat{"Repeated Failure?"}
    Repeat -->|"Yes"| Escalate["Escalate to Human Operator"]
    Repeat -->|"No"| Sys2
```


### The Rules, Standards, and Skills Split

The most consequential token-efficiency decision in the framework is separating **Rules**, **Skills**, and **Standards** by **verification mechanism** and **runtime projection** — not by length or topic:

- **Rules** are deterministic invariants. Binary: followed or not. Verified at **zero token cost** by code (pre-commit hooks, linters, AST parsers). *If it requires an LLM to verify, it is not a rule.* They split into two projection modes:
  - `alwaysApply: true`: injected into every agent spawn. Must be aggressively succinct. Currently ~2,600 tokens total — roughly 1.3%–2% of a 128k–200k context window, under 0.3% on 1M+ models.
  - `alwaysApply: false`: injected JIT by glob match. Still succinct; domain-specific.
  Content is pure constraints: no tutorials, no explanations.
- **Skills** are procedural runbooks. "How to accomplish X." Verified by **LLM-as-a-judge**: one agent executes the skill, and a separate reviewer agent checks the outcome. Because LLM judges exhibit known biases (self-enhancement when judging their own outputs, verbosity bias, and position bias), the framework intentionally separates execution from verification across distinct specialist agents rather than letting an agent grade its own work. Injected JIT when an agent matches globs or needs to navigate a complex boundary. Step-by-step instructions, tool commands, code snippets.
- **Standards** are the reference canon and benchmark rubrics. "What good looks like and why." Used as the **evaluation rubric** against which LLM judges assess skill execution. Loaded JIT by any agent that needs them — design and dev agents when they need deep context on a decision, reviewer agents when evaluating output. Architectural patterns, design philosophy, trade-offs, detailed rationale.

The split is driven by the Iron Triangle (Autonomy, Tokenomics, Intent). A typical agent spawn injects the `alwaysApply` rules plus 2–5 glob-matched rules alongside the agent definition (~500–1,000 tokens) — roughly 2,500–3,500 tokens of framework overhead. Loading a single full standard would add 2,000–5,000 tokens. The split keeps the execution path lean, the reference path comprehensive, and the procedural path available JIT via skills.

An agent executing a simple Python task needs the 15-token rule that says "run tests with `uv run pytest`." A reviewer evaluating test sufficiency needs the full testing standard. A coder navigating a `uv` PEP 723 inline script needs the `python-scripting` skill. The framework serves all three without forcing any to carry the others' weight.

### Tokenomics and Calibration Trade-Offs

In agentic software delivery, the cost of verifying output often exceeds the cost of generating it. Flooding a `Sys2` context window with every standard, full stack traces, or redundant specialist panels raises inference spend whilst diluting attention. Pushing verification down the stack restores the balance:

- **Move binary invariants to `Sys0`**: Format rules, secret detection, import boundaries, and test-style checks cost `0` tokens when executed by pre-commit scripts rather than LLM reviewers.
- **Move classification and pruning to `Sys1` with asymmetric budgets**: Eleven co-located gates separate diff/spec ceilings (`16,000` tokens for `review-gate`, `derive-drift`, `intent-check`; `12,000` for `compliance`, `safety`, `test-intent`; `8,000` for `prune`, `triage`) from compact routing gates (`2,000` tokens for `fitness`, `route-tier`, `surface-classify`), while capping generative output at `<= 250` tokens (`$0` output on native Decisions API). Push-based execution runs `safety`, `compliance`, and `test-intent` via `run_hook_gates.py` (pre-commit and CI), while `run_checked.py` breaks repeated failure loops via `triage`.
- **Calibrate review gating with hard `Sys0` guardrails**: Confidence thresholds live in `tiers.decision.gates` inside `context/models.yaml` (`0.90` for `tasks-review`; `0.92` for `test-plan-review` and `sprint-review` behind `shadow-short-circuit: true`). High-risk decisions cannot be short-circuited away: `final-holistic-review` enforces `narrow-only: true` so at least one `Sys2` specialist always reviews the release, and any file matching `tiers.decision.protected-paths` (migrations, auth, security, `openapi.yaml`, `secrets.md`, validators) escalates unconditionally to the full `Sys2` panel regardless of `Sys1` confidence.

All `Sys1` provider routing uses `<runtime>[:<model>]` syntax (`openrouter:jev` → `~typesafe/jev-latest`, `openrouter:gemini` → `~google/gemini-decision-latest`, explicit `openrouter:haiku` → `anthropic/claude-haiku-5.5`, `agy:gemini`, `typesafe`, `local`, and `noop`) resolved through `context/models.yaml` and adapters under `context/scripts/decisions/providers/`, leaving `context/workflows/*.yaml` free of vendor URLs or provider-forked workflow files.

### Fault Transparency and DoD Governance

External decision providers fail through rate limits, transient outages, expired keys, or exhausted credits (`HTTP 402`). Concealing those faults behind hidden `.git/` circuit-breaker state or silent auto-approvals corrupts quality gates. The framework handles faults statelessly and visibly:

- **Transient faults (`HTTP 429`, `HTTP 5xx`, timeouts, connection errors)**: `decide.py` runs bounded exponential backoff up to `3` attempts (`0.5s` base, `1.5s`, capped at `10.0s`) before failing over to `Sys2` with `action: "escalate-ide"` and `degraded: true`.
- **Hard failures and no silent fallback (`HTTP 401`, `HTTP 402`, `404`/`410`, invalid schema, configuration error)**: `decide.py` performs zero retries. When the OpenRouter Decisions API returns `HTTP 404`/`410` or an unexpected response schema, it fails loudly with `fault-code: "endpoint-changed"` and an actionable `error-message` naming the configured `decisions-endpoint` rather than silently falling back to `/api/v1/chat/completions`. For `agy:gemini` in headless CI without `agy`, it exits `0` with one non-blocking `advisory-warn` (`fault-code: "headless-runtime-unavailable"`, zero retries, never billing `OPENROUTER_API_KEY`). Free-text fields (`rationale`, `remediation`) are clamped server-side instead of failing schema validation. Redacted verbatim errors appear on `stderr`, in JSON `error-message`, and in `artefacts/build/metrics/decision-log.jsonl`, returning `action: "escalate-ide"` (`exit 0`).
- **Durable `HANDOFF.md` logging and escalation**: Whenever `decide.py` degrades, `@orchestrator` logs `**Decision-Mode**: degraded (...)`, the verbatim error, and `Sys2` fallback confirmation in `artefacts/build/HANDOFF.md`. If `Sys1` fails across consecutive turns, `@orchestrator` halts autonomous retries, records an interruption entry in `artefacts/build/interruptions/{task-id}.jsonl`, and escalates to the human operator.

Execution mode resolves deterministically across four levels: CLI flag or environment variable (`--decision-mode`, `DECISION_MODE`), branch override in `artefacts/build/tasks-{branch}.md` or `HANDOFF.md`, repository default in `.agent-targets` (`decision-engine=` and `decision-mode=`), and a safe fallback to `off` (`noop`). Adherence is governed by each workflow's Definition of Done (DoD) rather than brittle pre-commit diff blockers. Both `decision-mode=off` and any `Sys1` fault fail open to `Sys2` and fail closed on quality: they never emit `APPROVED`, `short-circuit`, or a skipped `gate: true` review. Setting `decision-mode=off` legitimately requires recording the rationale in `HANDOFF.md` and completing the underlying evaluation in `Sys2`.

To close the tokenomics feedback loop, agent session telemetry is recorded in git commits via a `prepare-commit-msg` hook. This multi-runtime token extractor reads `Sys2` telemetry from Antigravity (SQLite protobuf), GitHub Copilot (JSONL), Claude Code (JSONL), and Codex, using per-runtime watermark files for incremental delta computation. It injects `tokens=<in>K/<out>K` into every `Agent-Session:` commit trailer, and never blocks the commit on extraction failure. For `Sys1` decisions, `context/scripts/decisions/telemetry.py` appends one `kebab-case` JSONL record per invocation to `artefacts/build/metrics/decision-log.jsonl`, and `prepare-commit-msg.py` uses `.git/.decisions-watermark.json` to append `decisions=<calls>/<in>/<out>/$<usd>[/degraded]` whenever `Sys1` calls occurred since the previous commit. Token usage, `Sys1` decision tokens and spend, duration, and interaction count are all reconstructable from `git log`, eliminating the need for a separate metrics database.

---

## Preserving Intent

High autonomy and low token spend are useless if the agent solves the wrong problem or quietly cuts corners to make a build appear green. Preserving intent requires two complementary halves: **constraints and incentives going into the work**, and **independent guardrails checking the work done**.

### Constraints and Incentives Going In

Before an agent writes a line of code, the context hierarchy shapes what it can see, what shape its output must take, and what behaviour is rewarded:

- **Rules as hard boundaries**: `context/rules/` defines binary invariants (toolchain discipline, workspace conventions, secrets hygiene, testing style) injected at spawn time so agents know the non-negotiables upfront.
- **Templates as structural contracts**: The framework ships 21 templates standardising requirements, tasks, bugs, reviews, handoffs, design docs, commit messages, PR descriptions, CI subrepo workflows, and agent definitions. Standardised shapes reduce cognitive load for both producing and consuming agents, and make downstream automation reliable.
- **Standards and Skills as quality rubrics**: Standards (`context/standards/`) define what good looks like and why, whilst Skills (`context/skills/`) give step-by-step runbooks for complex boundaries so agents do not have to guess.
- **Incentives against guardrail subversion**: Most agent shortcutting happens when a model is implicitly rewarded for "finishing" at all costs. The framework counters this structurally:
  - *Separation of powers*: Subagents cannot commit (`workspace-conventions.md`); test authorship (`functional-tester`), implementation (`python-coder`/`typescript-coder`), and review (`tech-lead`, `code-reviewer`, `principles-reviewer`, `security-tester`) are separate roles, so agents cannot grade their own homework.
  - *Rewarding escalation over silent failure*: `multi-agent-collaboration.md` explicitly mandates stopping on high-impact uncertainty and forbids declaring success early when blocked; `bash-environment.md` forbids silent tool fallbacks.
  - *Preserving momentum without hiding defects*: When a non-blocking warning or missing tool surfaces, `orchestrator.md` logs a one-line `INSTEAD` entry in `artefacts/build/bugs.md` before committing, removing the incentive to silence linters just to keep moving.
  - *Sanctioned escape hatches*: `small-task.yaml` and `prototype.yaml` give the operator explicit ways to right-size rigour rather than forcing oversized ceremony onto simple changes.

### Guardrails Checking the Work Done

Constraints going in are necessary, but not sufficient — *a rule without a validator is a suggestion that we trust agents will follow; a rule with a validator is an enforceable standard.* Coming out of execution, intent is verified across three layers:

1. **`Sys0` pre-commit and utility validators**: Deterministic Python checks run at commit time at zero token cost.
2. **`Sys1` pre-gate screens**: Calibrated `compliance`, `safety`, and `derive-drift` gates screen artefacts, commands, and doc-versus-code drift before commit.
3. **`Sys2` independent review gates and tamper-resistant telemetry**: `@orchestrator` validates subagent reports against workflow `validation:` blocks rather than taking them at face value, specialist reviewers inspect semantic quality, and `prepare-commit-msg.sh` populates `Agent-Session:` (`tool=`, `model=`, `tokens=`) directly from runtime telemetry — rejecting hand-written trailers that telemetry contradicts.

The framework ships 8 rule-mapped pre-commit validators and 5 repository utility validators:

| Validator | Rule / Purpose | How it works |
|-----------|----------------|-------------|
| `workspace_conventions.py` | `workspace-conventions.md` | Reads `.git/COMMIT_EDITMSG` to validate conventional commit format, imperative mood, and `Agent-Session:` trailers (including optional `decisions=` telemetry) with co-author. Validates `artefacts/build/metrics/*.jsonl` event schemas (both `session-log.jsonl` and 14-field `kebab-case` `decision-log.jsonl`), interruption log schemas (`artefacts/build/interruptions/{task-id}.jsonl`), and output file paths. |
| `tech_writing.py` | `tech-writing.md` | Scans files for American spellings (`color`, `behavior`, `organize`, `center`, `license`, `artifact`) and enforces British English. Validates EARS syntax in requirements files. |
| `ui_dev.py` | `ui-dev.md` | Scans frontend code to prohibit `!important`, raw hex colours, multiple CSS files, and off-barrel Heroicon imports; enforces DaisyUI semantic tokens and spacing scales. |
| `supabase.py` | `db-platform` / `supabase-operations.md` | Scans imports against single-wrapper database boundaries (`supabase` when `db-platform=supabase`; `supabase`, `psycopg`, `psycopg2`, `asyncpg`, `sqlalchemy` when `db-platform=postgres`). Verifies `schema_migrations` audit rows in SQL migrations when `db-platform=supabase`. |
| `testing.py` | `testing.md` | Enforces Detroit-school outcome-based testing by prohibiting interaction assertions (`mock.assert_called_once_with`) on internal collaborators unless marked with `# io-boundary`. |
| `typescript_environment.py` | `typescript-environment.md` | Prohibits `package-lock.json` (enforces Yarn Berry), validates strict compiler flags in `tsconfig.json`, and verifies workspace declarations. |
| `ui_testing.py` | `ui-testing.md` | Prohibits full `puppeteer`, `playwright`, and `cypress` in UI package dependencies, requiring lightweight `puppeteer-core`. |
| `secrets.py` | `secrets.md` | Scans files (including YAML, TOML, shell, and Terraform) for private key blocks, committed API keys, PostgreSQL URIs with embedded passwords, GCP service-account JSON blocks, JWTs, and git-tracked or staged `.env` files while permitting gitignored local `.env` files alongside `.env.template`. |
| `framework_docs_staleness.py` | Utility | Queries `git diff --cached` for staged `context/` files. If any are found, blocks unless `agentic-framework-reference.md` is also staged; warns if `agentic-framework.md` is missing. Bypassed with `[docs-ok]`. |
| `agent_definitions.py` | Utility | Validates agent definition frontmatter, required fields, and verifies that all referenced standards, rules, and skills exist — in the frontmatter and in the body's `Source` cells and `file.md §section` citations. |
| `adapter_drift.py` | Utility | Regenerates all adapter projections in-memory and compares against on-disk files to detect drift. |
| `verify_typst_formatting.py` | Utility | Validates and formats Markdown files according to Typst typesetting rules. |
| `subrepo_freshness.py` | Utility | Detects divergence between tracked subrepos and canonical upstream repositories before merge to main. |
| `file_scope.py` | Utility | Enforces subagent and workflow phase `file_scope` deterministically (`Sys0`) against modified, staged, or explicit paths before committing. |
| `escape_hatch_audit.py` | Utility | Audits `Sys0` escape hatches (`[docs-ok]` in git history and `# io-boundary` / `mock-allowed` in test files) for `HANDOFF.md` and review gates. |

Consistency compounds. Drift taxes. The templates and validators exist to keep that equation favourable over time.

Validators are activated in host repositories during project bootstrap (`bootstrap-workflow.md`) by copying `context/scripts/hooks/pre-commit-config-template.yaml` to `.pre-commit-config.yaml` and running `uv run pre-commit install && uv run pre-commit install --hook-type commit-msg`. Each hook uses regex file matching to run differentially only when relevant files are staged, skipping irrelevant validators with zero overhead.

---

## Portability and Limitations

### Portability and Runtime Projections

**Adapters are generated, not authored.** The `generate_adapters.py` CLI compiles all five native runtime projections (Antigravity/Gemini, Claude Code, Cline, GitHub Copilot, and OpenAI/Codex) from the same canonical sources in a single invocation, with smart change detection and per-target filtering. This is a unified CLI, not a single-file generator. It produces `AGENTS.md`, `CLAUDE.md`, `CLINE.md`, `GEMINI.md`, and runtime-specific prompts and skills.

The `AGENTS.md` projection reads its content from `context/workflows/agents-md.yaml` — a lightweight workflow file containing the token-efficient source of truth for `AGENTS.md` prose sections (Harness Context, Project Context). It is not a phase DAG (no `name:` key) so the canonical loader skips it; the adapter generator reads it directly via `source_file`. The Runtime Context section is generator-owned, rendered as self-identifying conditional bullets from the active target set (`.agent-targets`), each pointing at one runtime's real projection path. The generator is a thin adapter; the sources are the portable asset. The generator is also the enforcement point for consistency. If an agent definition references a rule that does not exist, or a workflow references an agent that has no definition, the mismatch surfaces at generation time rather than at runtime. Editing derived projections by hand is always wrong; editing the sources and regenerating is the only valid path.

### Limitations

**This is not an application architecture.** It does not prescribe service boundaries, data models, or UI patterns. It prescribes how agents coordinate whilst building those things.

**Rule compliance is probabilistic.** Injecting a rule into a spawn prompt does not guarantee the agent will follow it. Models sometimes ignore injected instructions, particularly under context pressure. `Sys0` pre-commit validators and `Sys1` pre-gate screens catch many violations before commit, and `Sys2` review gates catch deeper defects whenever `decision-mode=off` or `Sys1` degrades, though continuous real-time enforcement inside every model step remains out of reach.

**Guardrail escape hatches and OS sandboxing boundaries.** While `Sys0` now deterministically enforces subagent `file_scope` (`file_scope.py`), blocks `git commit --no-verify` / `git commit -n` / `git push --no-verify` (`safety.py` + `bash-environment.md`), and surfaces `[docs-ok]` and `# io-boundary` escape hatches for review (`escape_hatch_audit.py`), OS/tool sandboxing is still required when a runtime executes shell commands outside `safety.py`. Shallow test satisfaction ("reward hacking" within passing assertions) also remains a `Sys2` semantic review responsibility (`code-review.md`, `testing-standards.md`, `testing.md`).

**Personal agent settings and memories undermine framework authority.** Most agent runtimes load user-level configuration before project-level files. Claude Code reads `~/.claude/CLAUDE.md` and accumulated session memories before it reads the project's `CLAUDE.md` or `AGENTS.md`. Cursor reads user-scoped rules and settings before workspace rules. This means personal preferences, habits, and stale memories can silently override framework rules, standards, and workflows. The framework cannot enforce its operating model if the runtime has already loaded contradictory instructions at higher precedence.

**This is not a replacement for human judgement.** Human judgement sits at review gates, design approvals, escalation boundaries, and framework evolution decisions. The framework automates the mechanical coordination so that human attention is spent governing above the loop rather than embedded in every step.

**This is not the only viable approach.** Simpler configurations (a single well-prompted agent with good context) can be effective for smaller or less demanding projects where supervision overhead is acceptable. A swarm model (multiple agents exploring different approaches in parallel, with the best result selected) trades coordination overhead for exploration breadth and may suit problems where the optimal solution is unclear. This framework defaults to a hive model because production-quality work benefits more from coordinated specialisation than parallel exploration.

---

## Further Reading

The framework's design claims are grounded in distributed systems, software engineering, and empirical LLM/agentic research. The mapping below pairs each core claim in this paper with its corroborating literature and noted caveats.

| Framework Claim | Corroborating Work & Nuance |
|---|---|
| **Specialisation and bounded responsibilities** (*Agent Structure*, *Design Principles*) | **Newman (2021)**, *Building Microservices* (2nd ed., O'Reilly), and **Evans (2003)**, *Domain-Driven Design* (Addison-Wesley), establish bounded contexts and cohesion-vs-coupling trade-offs. Empirically, **Anthropic** (*Building Effective Agents*; *Claude Research* case study) confirms multi-agent specialisation beats single agents when tasks suffer from context pollution or benefit from parallel breadth (90.2% gain on breadth-first research at ~15× token cost vs. ~4× for single-agent loops), while cautioning that single agents with good tools outperform unnecessary multi-agent hierarchies on simpler tasks. |
| **Explicit orchestration over implicit choreography** (*Orchestration Patterns*, *Workflows*) | **Richardson (2018)**, *Microservices Patterns* (Manning, ch. 4–5), and **Helland (2007)**, "Life beyond Distributed Transactions" (*CIDR*), argue for explicit saga orchestration over implicit choreography. **Cemri et al. (2025)**, "Why Do Multi-Agent LLM Systems Fail?" (UC Berkeley MAST taxonomy across 1,600+ traces), corroborate this in LLM systems: 41%–86% failure rates stem primarily from ambiguous specs, inter-agent misalignment, and missing verification/termination checks rather than base model capability alone. |
| **Lean, curated context outperforms bloated windows** (*The Rules, Standards, and Skills Split*, *Design Principles*) | **Liu et al. (2023)**, "Lost in the Middle" (*TACL*), demonstrate U-shaped attention decay where instructions in the middle of long prompts are missed. **RULER**, **NoLiMa**, and Chroma's *Context Rot* benchmarks confirm reasoning and instruction adherence degrade well before advertised context limits. |
| **Durable disk state over conversation memory** (*Recovery Design*, *Execution Model*) | **Kleppmann (2017)**, *Designing Data-Intensive Applications* (O'Reilly, ch. 11), establishes deriving state from durable, immutable logs rather than ephemeral memory. **Anthropic's** *Claude Research* architecture applies the same pattern, writing lead-agent plans to external memory to survive context limits. |
| **Cascading verification (`Sys0` → `Sys1` → `Sys2`) cuts spend** (*Optimising Tokenomics*) | **Chen et al. (2023)**, *FrugalGPT* (Stanford), demonstrate up to 98% cost reduction via model cascades; **Ong et al. (2024)**, *RouteLLM* (LMSYS), achieve >2× cost reduction while retaining ~95% of frontier performance. |
| **Verification over assertion and separated LLM judges** (*Preserving Intent*, *The Rules, Standards, and Skills Split*) | **Beck (2002)**, *Test-Driven Development: By Example* (Addison-Wesley), and **Fowler (2007)**, "Mocks Aren't Stubs" (martinfowler.com), establish executable state verification over reported behaviour. **Zheng et al. (2023)**, "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena" (*NeurIPS*), show frontier judges reach >85% agreement with human experts, but document self-enhancement, verbosity, and position biases—motivating separated reviewer agents and structured Standards rubrics. |
| **Portability and tool-agnostic design** (*Portability and Runtime Projections*) | **Fowler and Lewis (2014)**, "Microservices" (martinfowler.com), establish "smart endpoints and dumb pipes"—keeping domain logic in portable artefacts rather than coupling it to a single runtime. |
| **Strategic principles and operating model** (*Optimising The New Iron Triangle*) | **Sinharay (2026)**, *New DevX Vision* (`context/docs/vision.md`), *Journey to New DevX* (`context/docs/journey.md`), and *Roadmap: Planning the Journey to New DevX* (`context/docs/roadmap.md`), define the three strategic principles (Elevate the Next Constraint, Everything as Code, Humans Above The Loop), the operating triangle, AgentOps, the RACER loop, and adoption metrics. |

---

<!-- typst-skip-start -->

## Related Documents

- [GitHub Repository](https://github.com/Schmoiger/start-here): framework source code and adapters
- `context/docs/agentic-framework-reference.md`: directory-level reference map
- `context/README.md`: framework entry point
- `context/standards/context-framework.md`: context theory
- `context/agents/orchestrator.md`: orchestrator behaviour
- `context/skills/system-one-decisions.md`: `Sys1` decision engine CLI, fault handling, and DoD governance
- `context/models.yaml`: canonical model tiering, `tiers.decision` thresholds, and `Sys0` `protected-paths`

---

## Revision History

| Version | Date       | Author    | Changes |
| ------- | ---------- | --------- | ------- |
| 0.1.0   | 2026-04-13 | Initial   | First publication: coordination problem framing, design principles, layer model, execution model, source-of-truth hierarchy, rules/standards/skills split, agent roster, workflow architecture, templates and validators, limitations, further reading. |
| 0.4.0   | 2026-09-12 | Editorial | Document skills layer in design principles, layer model, source-of-truth hierarchy, and the rules/standards/skills split section. |
| 0.5.0   | 2026-09-15 | AS        | Restate rules/skills/standards split by verification mechanism: rules verified at zero token cost by code; skills verified by LLM-as-a-judge; standards serve as judge rubrics. Update rule overhead to ~1,300 tokens (<1% of 128k–200k windows). Add `python-scripting` skill as third-agent example. Update `adapter_drift.py` description to reflect that all generated projections are gitignored. |
| 0.6.0   | 2026-09-11 | AS        | Add `context/workflows/agents-md.yaml` as authoritative source of truth for AGENTS.md content. Document token-efficient, DRY generation from YAML source with dynamic Runtime Context bullets from `.agent-targets`. Update Source of Truth Hierarchy and Adapters section. |
| 0.7.0   | 2026-12-02 | @documentation | Formalise `Sys0` / `Sys1` / `Sys2` division of labour, tokenomics iron-triangle trade-offs, calibrated thresholds and `protected-paths`, bounded backoff and `HANDOFF.md` escalation, workflow DoD governance, and `decision-log.jsonl` / `decisions=` telemetry. |
| 0.8.0   | 2026-12-04 | AS        | Add Table of Contents; restructure around the Architecture Spine and the three Iron Triangle pillars (Autonomy, Tokenomics, Intent); add incentives-vs-guardrails framing, empirical caveats, and claim-to-corroboration Further Reading map; align workflow, template, validator, and `alwaysApply` token counts with `context/`. |

<!-- typst-skip-end -->
