# Hive Mind: Designing an Orchestration Framework for Multi-Agent Software Delivery

**Document Status**: Draft  
**Version**: 0.7.0  
**Last Updated**: 2 December 2026  
**Word Count**: ~4,300 words  
**Reading Time**: ~18 minutes

**Companion**: *Hive Mind: Framework Reference* (`context/docs/agentic-framework-reference.md`)

---

## Solving The Coordination Problem

Getting an LLM to write a function is table stakes in 2026. Getting *fifteen* of them to build a system together without losing their context is not.

Without deliberate coordination, multi-agent workflows break in familiar ways. Agents do not know what the previous agent did so risk redoing work that has already been done. And it's done slightly differently, because each agent makes slightly different judgements. Reviewers lack a consistent standard to check against. Testers write tests against the code as-built rather than the intended interface, ossifying bugs into the test suite. Sessions compact mid-sprint, systemising forgetfulness. The symptoms look unpredictable, a different thing going wrong each time. But the outcome is the same: wasted effort, no consistency, incorrect assumptions, and no mechanism to prevent any of it. These are coordination problems, and they require coordination solutions.

This document describes a framework designed to solve them. It is structured as a portable `context/` directory that encodes who does work, how work should be done, when work happens, what gets produced, and how quality is maintained. The patterns it applies (specialisation, explicit orchestration, durable context, verification over assertion) draw on established practices in distributed systems engineering and software delivery, adapted here for multi-agent coordination.

---

## Scope

This is an **orchestration framework**, not an application architecture. It does not prescribe how to structure FastAPI routes or React components. It prescribes how AI agents should coordinate whilst building them.

It answers five questions:

- **Who** does work? Specialised agent definitions.
- **How** should work be done? Standards and rules.
- **When** does work happen? Workflow phase definitions.
- **What** gets produced? Templates and output conventions.
- **How is quality maintained?** Review gates, tests, and validators.

---

## Design Principles

Three strategic ideas shape every structural decision: if it matters, it should be code (everything as code); humans govern the verification systems rather than reviewing every line (humans above the loop); and the binding constraint keeps moving, so the framework must move with it (elevate the next constraint). The principles below are the framework's specific expression of those ideas.

**Everything important is code.** Specifications, rules, agent definitions, workflows, templates, and handoffs are all versioned artefacts in the repository. The `context/` directory is the codified operating model. If knowledge is not committed and governed, it drifts, and drifted context degrades agent output more reliably than a weak model does.

**Optimise for Autonomy, Tokenomics, and Intent Preservation.** These three Non-Functional Requirements (NFRs) replace the legacy iron triangle of Time, Cost, and Scope. Autonomy measures how long an agentic system can run without human intervention. Tokenomics measures the fully loaded cost of verifying output, not just generating it. Intent Preservation ensures human design intent survives delegation and context compaction. The framework balances these three axes by routing deterministic assertions to zero-token scripts (`Sys0`), context pruning and structured gating to sub-1k-token decision models (`Sys1`), and open-ended synthesis to generative agents (`Sys2`).

**Context durability has higher leverage than code quality.** Code quality is downstream of context quality. An agent that receives a clear handoff, a focused task, and the correct rules will produce better code than a capable agent operating blind. The critical path is usually context plus workflow, not model capability; a better model with poor context loses to a weaker model with strong context. The framework treats documentation, tasks, and handoffs as first-class deliverables, not optional support material.

**Policy and explanation serve different purposes.** Rules are short, binary, and cheap to inject into agent prompts. Standards are rich, contextual, and expensive to load. Merging them would force a choice between token-efficient prompts and comprehensive reference material. Separating them serves both needs without compromise. (The token cost analysis appears in [The Rules, Standards, and Skills Split](#the-rules-standards-and-skills-split) below.)

**Specialist agents outperform generalists at the cost of coordination overhead.** A single large prompt that covers all responsibilities tends toward diluted output. Fifteen focused agents, each with a bounded responsibility, a curated rule set, and a defined workflow position, produce more reliable work and cleaner handoffs. The trade-off is real: 15 agents means 15 handoff boundaries and 15 prompt injections. For production-quality work, the improved output quality and accountability justify this cost.

**The orchestrator controls the blast radius.** The orchestrator selects the agent, constrains the files it may touch, injects only the relevant rules and standards, monitors progress, and sequences the commits. No agent has unconstrained access to the repository. This is why the framework defaults to a hive model rather than a swarm: specialist agents work within bounded scopes under centralised coordination, rather than exploring the problem space independently. The orchestrator carries the coordination cost so that individual agents remain focused and their impact remains contained.

**Coordination must be explicit.** Agents need context, not instructions. They do not attend stand-ups, read between the lines, or ask clarifying questions mid-task. Implicit coordination (relying on agents to infer the correct sequence, ownership boundaries, or quality bar) is where hidden coupling and inconsistent behaviour originate. The framework encodes dependencies, gates, file ownership, and parallel execution boundaries in workflow YAML. Where context is ambiguous, agent rules encourage escalation rather than assumption. What is not in the file is not in the process.

**Speed and rigour are sequenced, not opposed.** The New DevX workflow sequences four phases (Prototype, Specify, Build, Deploy), each with a different standard of rigour matched to its purpose. Not all work needs 15 agents and mandatory quality gates. `prototype.yaml` provides fast iteration with minimal agents and no gates, because exploration matters more than engineering discipline when prototyping. `build.yaml` provides the full TDD cycle with parallel specialists, review sequencing, and coverage gates, because production quality is non-negotiable for deployed code. The workflow determines the rigour.

**Humans govern above the loop.** TDD phases, coverage gates, browser screenshots, `Sys0` pre-commit validators, `Sys1` calibrated review gates, and `Sys2` specialist reviewers bias the framework toward outputs that can be checked rather than merely asserted. An agent reporting "all tests pass" is not evidence. A command's stdout showing green is. Human attention moves from reviewing every line to designing the verification systems, calibrating confidence thresholds, classifying risk, and intervening where automated checks escalate.

**The constraint keeps moving.** Accelerating code generation does not eliminate bottlenecks; it relocates them. The binding constraint will migrate from code to review, from review to deployment, from deployment to intent clarity. The operating model must follow the constraint, not defend a fixed process. The `continuous-improvement` workflow is the mechanism for this: in incident mode, failures are traced through a causal chain (symptom, mechanism, file, gap) to a fixable defect in the framework itself; in retrospective mode, commit telemetry, interruption logs, and incident patterns are parsed to surface recurring weaknesses in rules, standards, or templates. Both modes target the coordination and verification systems, not just the code those systems govern.

**Portability is a structural requirement.** Agent definitions are markdown files. Workflows are YAML. The framework includes deterministic adapter generators for Antigravity/Gemini, Claude Code, Cline, GitHub Copilot, and OpenAI/Codex. Illustrative guidance for LangGraph, CrewAI, AutoGen, and IDE-based systems is maintained in the reference document for runtimes without a built adapter. The design ensures that no single tool is a hard dependency. See `context/docs/agentic-framework-reference.md` (Portability and Framework Adapters) for cross-runtime integration guidance.

---

## The Layer Model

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
| Personas | `context/persona/` | Provide *voice*: writing style for human-facing content only | Content workflows only: applied when writing human-facing material |

The layering determines where changes should be made. To change what agents do, edit a workflow. To change how they do it, edit a standard or rule. To change who does it, edit an agent definition. To change what the output looks like, edit a template. To add procedural steps for complex tools, add a skill. Nothing bleeds across boundaries unless explicitly designed to.

---

## Execution Model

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


1. The **orchestrator** selects a workflow based on the task type (e.g. `build.yaml` for feature work, `bugfix.yaml` for defect resolution).
2. The workflow defines the phase sequence: plan, then write failing tests, then implement, then refactor, then review.
3. For each phase, the orchestrator reads the agent definition, resolves which rules apply by glob-matching the task's files against each rule's scope, and injects them into the spawn prompt.
4. The agent executes within its assigned file scope. Agents do not commit; only the orchestrator commits, one at a time, preventing ref-lock collisions when parallel agents finish simultaneously.
5. Validators and review gates check the output against the workflow's validation criteria.
6. Handoffs, task updates, and generated registries record what happened, ensuring the next agent or next session can resume without reconstruction.

The core design decision: orchestration state lives on disk, not in a conversation. Conversations are ephemeral. Disk is durable.

---

## Source of Truth Hierarchy

Not all framework files carry equal authority. Some define behaviour; others project or summarise it. Editing the wrong tier is a common contributor mistake.

| Tier | Examples | Action |
|------|----------|--------|
| **Authoritative** | `context/workflows/agents-md.yaml` (AGENTS.md content source), phase workflows (`context/workflows/*.yaml`), `context/agents/*.md`, `context/rules/*.mdc`, `context/standards/*.md`, `context/skills/*.md`, `context/models.yaml` | Edit these to change framework behaviour. `context/workflows/agents-md.yaml` is a lightweight content file (no phase DAG `name:` key) that the adapter generator reads as the source of truth for AGENTS.md. |
| **Derived** | `AGENTS.md`, `CLAUDE.md`, `CLINE.md`, `GEMINI.md`, `.agents/skills/`, `.clinerules/`, `.cline/skills/`, `.github/prompts/`, `.openai/` | Read for orientation; never hand-edit. Regenerate from source. |
| **Operator guidance** | `context/docs/*.md`, `README.md`, this document | Use to understand and apply the framework |
| **Enforcement** | `context/scripts/validators/*`, `context/scripts/prepare-commit-msg.*` | Use to keep the repository aligned with the design |

The principle: change the authoritative source, let derived projections follow.

---

## The Rules, Standards, and Skills Split

This is the most consequential design decision in the framework. The separation is enforced by **verification mechanism** and **runtime projection** — not by length or topic.

**Rules** are deterministic invariants. Binary: followed or not. Verified at **zero token cost** by code (pre-commit hooks, linters, AST parsers). *If it requires an LLM to verify, it is not a rule.* They split into two projection modes:
- `alwaysApply: true`: injected into every agent spawn. Must be aggressively succinct. Currently ~1,300 tokens total — less than 1% of a 128k–200k context window, under 0.1% on 1M+ models.
- `alwaysApply: false`: injected JIT by glob match. Still succinct; domain-specific.

Content is pure constraints: no tutorials, no explanations.

**Skills** are procedural runbooks. "How to accomplish X." Verified by **LLM-as-a-judge**: an agent executes the skill; a reviewer agent checks the outcome. Injected JIT when an agent matches globs or needs to navigate a complex boundary. Step-by-step instructions, tool commands, code snippets.

**Standards** are the reference canon and benchmark rubrics. "What good looks like and why." Used as the **evaluation rubric** against which LLM judges assess skill execution. Loaded JIT by any agent that needs them — design and dev agents when they need deep context on a decision, reviewer agents when evaluating output. Architectural patterns, design philosophy, trade-offs, detailed rationale.

The split is driven by the operating triangle: execution time, token cost, and autonomy horizon. A typical agent spawn injects 5–8 rules at ~100–200 tokens each, plus the agent definition at ~500–1,000 tokens — roughly 1,500–2,500 tokens of framework overhead. Loading a single full standard would add 2,000–5,000 tokens. The split keeps the execution path lean, the reference path comprehensive, and the procedural path available JIT via skills.

An agent executing a simple Python task needs the 15-token rule that says "run tests with `uv run pytest`." A reviewer evaluating test sufficiency needs the full testing standard. A coder navigating a `uv` PEP 723 inline script needs the `python-scripting` skill. The framework serves all three without forcing any to carry the others' weight.

---

## The Three-System Division of Labour

Generative language models excel at open-ended synthesis, yet paying a large reasoning model to verify deterministic invariants or read bloated context files wastes tokens and degrades focus. The framework resolves this by partitioning cognitive and verification work across three complementary execution layers.

| System | Mechanism | Architectural Role | Token Budget |
| :--- | :--- | :--- | :--- |
| **System-Zero (`Sys0`)** | Python AST, regex, schema, secret, and path validators (`context/scripts/validators/`), plus deterministic `protected-paths` globs in `context/models.yaml` | **Asserts invariants and tests those assertions.** Binary, structural rules are checked in code with zero ambiguity. | `0` tokens |
| **System-One (`Sys1`)** | Calibrated structured decision CLI (`context/scripts/decisions/decide.py`) backed by `tiers.decision` in `context/models.yaml` and 1:1 co-located `<gate>.py` + `<gate>-rubric.yaml` pairs | **Prunes the context space.** Bounded semantic classification filters candidate context, screens task fitness, triages failures off-context, and gates routine reviews before synthesis starts. | `<= 1,000` tokens (`NFR-003`) |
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
    Protected -->|"No"| Invoke["Sys1 DecisionProvider SDK (<= 1,000 tokens)"]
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


### Tokenomics and Calibration Trade-Offs

In agentic software delivery, the cost of verifying output exceeds the cost of generating it. Flooding a `Sys2` context window with every standard, full stack traces, or redundant specialist panels raises inference spend whilst diluting attention. Pushing verification down the stack restores the balance across Autonomy, Tokenomics, and Intent Preservation:

- **Move binary invariants to `Sys0`**: Format rules, secret detection, import boundaries, and test-style checks cost `0` tokens when executed by pre-commit scripts rather than LLM reviewers.
- **Move classification and pruning to `Sys1`**: Phase 1 gates keep `Sys1` prompts within `<= 1,000` tokens (`max-input-tokens: 700` in Phase 1 rubrics) so `prune` caps injected subagent context below `2,500` tokens, `fitness` screens `small-task.yaml` heuristics (`H1` to `H8`) with deterministic `RED` overrides, and `triage` condenses repeated failures off-context below `300` tokens (`ADR-001`).
- **Calibrate review gating with hard `Sys0` guardrails**: Confidence thresholds live in `tiers.decision.gates` inside `context/models.yaml` (`0.90` for `tasks-review`; `0.85` for `test-plan-review` and `sprint-review` narrowing). High-risk decisions cannot be short-circuited away: `final-holistic-review` enforces `narrow-only: true` so at least one `Sys2` specialist always reviews the release, and any file matching `tiers.decision.protected-paths` (migrations, auth, security, `openapi.yaml`, `secrets.md`, validators) escalates unconditionally to the full `Sys2` panel regardless of `Sys1` confidence (`ADR-007`).

All `Sys1` provider routing (`openrouter` wrapping TypeSafe Jev, direct `typesafe`, `local` open-weights such as `so1`, and `noop`) resolves through `context/models.yaml` and official SDK adapters under `context/scripts/decisions/providers/`, leaving `context/workflows/*.yaml` free of vendor URLs or provider-forked workflow files (`ADR-001`).

### Fault Transparency and DoD Governance

External decision providers fail through rate limits, transient outages, expired keys, or exhausted credits (`HTTP 402`). Concealing those faults behind hidden `.git/` circuit-breaker state or silent auto-approvals corrupts quality gates. The framework handles faults statelessly and visibly (`ADR-003`):

- **Transient faults (`HTTP 429`, `HTTP 5xx`, timeouts, connection errors)**: `decide.py` runs bounded exponential backoff up to `3` attempts (`0.5s` base, `1.5s`, capped at `10.0s`) before failing over to `Sys2` with `action: "escalate-ide"` and `degraded: true`.
- **Hard failures (`HTTP 401`, `HTTP 402`, invalid schema, configuration error)**: `decide.py` performs zero retries. It surfaces the redacted verbatim provider error on `stderr` and in the JSON `error-message` field, appends a `degraded` record with `http-status` to `artefacts/build/metrics/decision-log.jsonl`, and returns `action: "escalate-ide"` (`exit 0`).
- **Durable `HANDOFF.md` logging and escalation**: Whenever `decide.py` degrades, `@orchestrator` logs `**Decision-Mode**: degraded (...)`, the verbatim error, and `Sys2` fallback confirmation in `artefacts/build/HANDOFF.md`. If `Sys1` fails across consecutive turns, `@orchestrator` halts autonomous retries, records an interruption entry in `artefacts/build/interruptions/{task-id}.jsonl`, and escalates to the human operator.

Execution mode resolves deterministically across four levels (`ADR-002`): CLI flag or environment variable (`--decision-mode`, `DECISION_MODE`), branch override in `artefacts/build/tasks-{branch}.md` or `HANDOFF.md`, repository default in `.agent-targets` (`decision-engine=` and `decision-mode=`), and a safe fallback to `off` (`noop`). Adherence is governed by each workflow's Definition of Done (DoD) rather than brittle pre-commit diff blockers (`ADR-004`). Both `decision-mode=off` and any `Sys1` fault fail open to `Sys2` and fail closed on quality: they never emit `APPROVED`, `short-circuit`, or a skipped `gate: true` review. Setting `decision-mode=off` legitimately requires recording the rationale in `HANDOFF.md` and completing the underlying evaluation in `Sys2`.

---

## The Agent Roster

The framework defines 15 specialised agents, organised by kind of judgement rather than technology alone:

- **Discovery**: `product-owner` (elicitation mode understands the problem, structuring mode formalises it)
- **Design**: `solution-architect` (including the canonical OpenAPI contract), `ui-designer`
- **Implementation**: `python-coder`, `typescript-coder`
- **Testing**: `functional-tester` (TDD), `ui-tester` (browser automation)
- **Review**: `tech-lead` (the gate), `code-reviewer`, `principles-reviewer`, `security-tester`
- **Operations**: `devops`, `documentation`, `harness-analyst` (owns the agent-facing harness; workflow-analysis and tokenomics-audit lenses)
- **Coordination**: `orchestrator`

Each agent's frontmatter declares which rules and standards it requires. The orchestrator resolves the applicable rules by matching file globs against the task scope, injecting only what is relevant.

This produces narrow, focused prompts with clear handoff boundaries. The roster is extensible: copy the agent template, fill in the frontmatter, add the agent to a workflow phase, and regenerate.

**Adapters are generated, not authored.** The `generate_adapters.py` CLI compiles all five native runtime projections (Antigravity/Gemini, Claude Code, Cline, GitHub Copilot, and OpenAI/Codex) from the same canonical sources in a single invocation, with smart change detection and per-target filtering. This is a unified CLI, not a single-file generator. It produces `AGENTS.md`, `CLAUDE.md`, `CLINE.md`, `GEMINI.md`, and runtime-specific prompts and skills.

The `AGENTS.md` projection reads its content from `context/workflows/agents-md.yaml` — a lightweight workflow file containing the token-efficient source of truth for AGENTS.md prose sections (Harness Context, Project Context). It is not a phase DAG (no `name:` key) so the canonical loader skips it; the adapter generator reads it directly via `source_file`. The Runtime Context section is generator-owned, rendered as self-identifying conditional bullets from the active target set (`.agent-targets`), each pointing at one runtime's real projection path. The generator is a thin adapter; the sources are the portable asset. The generator is also the enforcement point for consistency. If an agent definition references a rule that does not exist, or a workflow references an agent that has no definition, the mismatch surfaces at generation time rather than at runtime. Editing derived projections by hand is always wrong; editing the sources and regenerating is the only valid path.

---

## Workflow Architecture

Workflows are YAML files encoding phase dependencies, agent assignments, quality gates, validation criteria, state recovery procedures, and execution rules. The framework ships nine:

| Workflow | Purpose |
|----------|---------|
| **design** | Discovery through design review; run before build |
| **build** | Primary TDD loop: plan, red, green, blue, review, regress, docs cleanup |
| **prototype** | Fast iteration, no quality gates; rewrite before production |
| **deploy** | GCP cloud deployment after local verification |
| **bugfix** | Empirical reproduction, diagnosis, fix, verification |
| **full-test** | Complete regression across all modules |
| **content** | Human-facing writing with personas |
| **continuous-improvement** | Incident response and retrospective analysis (proactive review is a mode) |
| **small-task** | Small implementation done directly by the default agent (the orchestrator when it does not delegate), gated on human approval |

Per-file summaries, phase tables, and how **design → build → deploy** compose as default delivery: `context/docs/agentic-framework-reference.md` (Workflows).

Storing orchestration logic in versionable YAML rather than ad hoc conversation makes it inspectable, diffable, reviewable, and recoverable after context compaction. The orchestration process itself is a governed, versioned artefact. The trade-off is reduced flexibility for novel situations. The `prototype.yaml` workflow addresses this by providing a minimal path with no gates or rigid sequencing, suited to exploratory work where speed matters more than rigour. For production-quality work, inspectable process consistently outperforms adaptive improvisation.

---

## Orchestration Patterns

The framework documents five coordination patterns, from simple to complex:

1. **Single Agent**: one specialist, one task, no dependencies
2. **Sequential Chain**: agents in strict order (A then B then C)
3. **Hive**: parallel agents sharing artefacts (tests, API specs, plans) with coordination points before and after — this is what `parallel: true` means in shipped workflow YAML
4. **Iterative Loop**: review-fix cycles until approval

**Parallel swarm** (independent agents exploring alternative solutions in parallel) is **not** encoded in `context/workflows/*.yaml`; it appears only as forward-looking product narrative in `context/docs/vision.md` and under **Limitations** below.

Production workflows combine these. **Design** adds one parallel phase (database and API designers on the same architecture handoff). **Build** uses a sequential chain for planning, a **hive** for parallel Python and TypeScript implementation against the **same** test contract (with disjoint file scopes), parallel **review** passes that still share one plan or codebase, and iterative loops at quality gates. Most `parallel: true` phases in the shipped YAML are hive-style coordination, not independent “swarms.” The hive pattern is the hardest to manage well and where explicit orchestration adds the most value. The framework's title reflects this emphasis.

---

## Recovery Design

Context compaction during active work is a routine occurrence in long-running agent sessions: all accumulated state vanishes and the next agent starts from zero. The framework treats this systemised forgetfulness as a first-class design concern rather than an edge case.

Workflow YAMLs include a `state_recovery` section with the workflow-specific files an orchestrator reads to reconstruct its position; the generic recovery steps live in `orchestrator.md` §State Recovery Protocol. Every agent handoff writes durable state to disk. The `HANDOFF.md` file records the active phase *before* agents are spawned, not after they report back, alongside the active `**Decision-Mode**` status and any degraded-mode rationale (`ADR-004`). This ensures both phase and governance state survive compaction during execution.

Agent session telemetry is recorded in git commits via a `prepare-commit-msg` hook. This multi-runtime token extractor reads `Sys2` telemetry from Antigravity (SQLite protobuf), GitHub Copilot (JSONL), Claude Code (JSONL), and Codex, using per-runtime watermark files for incremental delta computation. It injects `tokens=<in>K/<out>K` into every `Agent-Session:` commit trailer, and never blocks the commit on extraction failure. For `Sys1` decisions, `context/scripts/decisions/telemetry.py` appends one `kebab-case` JSONL record per invocation to `artefacts/build/metrics/decision-log.jsonl`, and `prepare-commit-msg.py` uses `.git/.decisions-watermark.json` to append `decisions=<calls>/$<usd>[/degraded]` whenever `Sys1` calls occurred since the previous commit (`ADR-006`). Token usage, `Sys1` decision spend, duration, and interaction count are all reconstructable from `git log`, eliminating the need for a separate metrics database.

The overhead is real: pre-spawn handoff writes, `state_recovery` blocks in every workflow, telemetry in every commit. The justification is straightforward: a single failed recovery (agents re-reading entire codebases, duplicating completed work, losing review context) wastes more tokens than the cumulative cost of pre-emptive state recording. Durable context is also the primary defence against the comprehension gap, where agent throughput outpaces the organisation's ability to understand what changed. If the trail of decisions is inspectable, both agents and humans can reconstruct what happened without relying on conversation memory.

---

## Templates and Validators

The framework ships 14 output templates, 8 rule-mapped pre-commit validators, and repository utility validators.

**Templates** standardise recurring artefacts: requirements, tasks, bugs, reviews, handoffs, design docs, commit messages, PR descriptions, and agent definitions. Standardised shapes reduce cognitive load for both producing and consuming agents, and make downstream automation reliable.

**Validators** enforce rules at commit time. A rule without a validator is a suggestion that we trust agents will follow. A rule with a validator is an enforceable standard.

| Validator | Rule / Purpose | How it works |
|-----------|----------------|-------------|
| `workspace_conventions.py` | `workspace-conventions.md` | Reads `.git/COMMIT_EDITMSG` to validate conventional commit format, imperative mood, and `Agent-Session:` trailers (including optional `decisions=` telemetry) with co-author. Validates `artefacts/build/metrics/*.jsonl` event schemas (both `session-log.jsonl` and 14-field `kebab-case` `decision-log.jsonl`), interruption log schemas (`artefacts/build/interruptions/{task-id}.jsonl`), and output file paths. |
| `tech_writing.py` | `tech-writing.md` | Scans files for American spellings (`color`, `behavior`, `organize`, `center`, `license`, `artifact`) and enforces British English. Validates EARS syntax in requirements files. |
| `ui_dev.py` | `ui-dev.md` | Scans frontend code to prohibit `!important`, raw hex colours, multiple CSS files, and off-barrel Heroicon imports; enforces DaisyUI semantic tokens and spacing scales. |
| `supabase.py` | `supabase-operations.md` (skill) | Scans imports to prohibit `import supabase` outside database services/stores. Verifies SQL migrations insert audit records into `schema_migrations`. |
| `testing.py` | `testing.md` | Enforces Detroit-school outcome-based testing by prohibiting interaction assertions (`mock.assert_called_once_with`) on internal collaborators unless marked with `# io-boundary`. |
| `typescript_environment.py` | `typescript-environment.md` | Prohibits `package-lock.json` (enforces Yarn Berry), validates strict compiler flags in `tsconfig.json`, and verifies workspace declarations. |
| `ui_testing.py` | `ui-testing.md` | Prohibits full `puppeteer`, `playwright`, and `cypress` in UI package dependencies, requiring lightweight `puppeteer-core`. |
| `secrets.py` | `secrets.md` | Scans files for private key blocks, committed API keys, and git-tracked or staged `.env` files while permitting gitignored local `.env` files alongside `.env.template`. |
| `framework_docs_staleness.py` | Utility | Queries `git diff --cached` for staged `context/` files. If any are found, blocks unless `agentic-framework-reference.md` is also staged; warns if `agentic-framework.md` is missing. Bypassed with `[docs-ok]`. |
| `agent_definitions.py` | Utility | Validates agent definition frontmatter, required fields, and verifies that all referenced standards, rules, and skills exist — in the frontmatter and in the body's `Source` cells and `file.md §section` citations. |
| `adapter_drift.py` | Utility | Regenerates all adapter projections in-memory and compares against on-disk files to detect drift. |
| `verify_typst_formatting.py` | Utility | Validates and formats Markdown files according to Typst typesetting rules. |

Consistency compounds. Drift taxes. The templates and validators exist to keep that equation favourable over time.

Validators are activated in host repositories during project bootstrap (`bootstrap-workflow.md`) by copying `context/scripts/pre-commit-config-template.yaml` to `.pre-commit-config.yaml` and running `uv run pre-commit install && uv run pre-commit install --hook-type commit-msg`. Each hook uses regex file matching to run differentially only when relevant files are staged, skipping irrelevant validators with zero overhead.

---

## Limitations

**This is not an application architecture.** It does not prescribe service boundaries, data models, or UI patterns. It prescribes how agents coordinate whilst building those things.

**Rule compliance is probabilistic.** Injecting a rule into a spawn prompt does not guarantee the agent will follow it. Models sometimes ignore injected instructions, particularly under context pressure. `Sys0` pre-commit validators and `Sys1` pre-gate screens catch many violations before commit, and `Sys2` review gates catch deeper defects whenever `decision-mode=off` or `Sys1` degrades, though continuous real-time enforcement inside every model step remains out of reach.

**Personal agent settings and memories undermine framework authority.** Most agent runtimes load user-level configuration before project-level files. Claude Code reads `~/.claude/CLAUDE.md` and accumulated session memories before it reads the project's `CLAUDE.md` or `AGENTS.md`. Cursor reads user-scoped rules and settings before workspace rules. This means personal preferences, habits, and stale memories can silently override framework rules, standards, and workflows. The framework cannot enforce its operating model if the runtime has already loaded contradictory instructions at higher precedence.

**This is not a replacement for human judgement.** Human judgement sits at review gates, design approvals, escalation boundaries, and framework evolution decisions. The framework automates the mechanical coordination so that human attention is spent governing above the loop rather than embedded in every step.

**This is not the only viable approach.** Simpler configurations (a single well-prompted agent with good context) can be effective for smaller or less demanding projects where supervision overhead is acceptable. A swarm model (multiple agents exploring different approaches in parallel, with the best result selected) trades coordination overhead for exploration breadth and may suit problems where the optimal solution is unclear. This framework defaults to a hive model because production-quality work benefits more from coordinated specialisation than parallel exploration.

---

## Further Reading

The framework's design principles are not novel; they adapt ideas from distributed systems, software engineering, and domain-driven design. The following references ground each principle in its source material.

**Specialisation and bounded responsibilities:**

- Newman, S. (2021). *Building Microservices: Designing Fine-Grained Systems*, 2nd ed. O'Reilly. Chapters on modelling service boundaries around bounded contexts, and the trade-offs between cohesion and coupling in fine-grained systems.
- Evans, E. (2003). *Domain-Driven Design: Tackling Complexity in the Heart of Software*. Addison-Wesley. The original treatment of bounded contexts: explicit boundaries within which a model applies, with well-defined interfaces between them.

**Explicit orchestration over implicit choreography:**

- Richardson, C. (2018). *Microservices Patterns: With Examples in Java*. Manning. Chapters 4-5 on saga orchestration vs choreography: when a central coordinator should manage workflow state and when event-driven coordination is preferable.
- Helland, P. (2007). "Life beyond Distributed Transactions: an Apostate's Opinion." *CIDR 2007*. The case for managing state through explicit workflow and messaging rather than distributed transactions, and why uncertainty at a distance must be designed for rather than abstracted away.

**Durable context and externalised state:**

- Kleppmann, M. (2017). *Designing Data-Intensive Applications*. O'Reilly. Chapter 11 on stream processing, event sourcing, and deriving state from immutable logs. The principle that state should be reconstructable from a durable record rather than held only in memory.

**Verification over assertion:**

- Beck, K. (2002). *Test-Driven Development: By Example*. Addison-Wesley. The foundational TDD cycle (red, green, refactor) and the discipline of writing executable verification before implementation.
- Fowler, M. (2007). "Mocks Aren't Stubs." martinfowler.com. The distinction between state verification (checking outcomes) and interaction verification (checking method calls), and why observable evidence is more trustworthy than reported behaviour.

**Portability and tool-agnostic design:**

- Fowler, M. and Lewis, J. (2014). "Microservices." martinfowler.com. The principle of smart endpoints and dumb pipes: keeping logic in the services (agents) rather than coupling it to the transport or runtime infrastructure.

**Strategic principles and operating model:**

- Sinharay, A. (2026). *New DevX Vision*. `context/docs/vision.md`. Establishes the three strategic principles (Elevate the Next Constraint, Everything as Code, Humans Above The Loop) and three shifts in perspective (Sequence Speed and Rigour, Work the Way Agents Work, Navigate Don't Arrive) that this framework implements. Covers the four-phase workflow, context hierarchy, risk-based oversight, and the autonomy horizon.
- Sinharay, A. (2026). *Journey to New DevX*. `context/docs/journey.md`. The implementation companion to the Vision. Introduces the operating triangle (execution time, token cost, autonomy horizon), AgentOps as an operational discipline, the comprehension gap, the three maturity stages (DevX as Supervisor, Reviewer, Orchestrator), and context infrastructure. This framework implements those concepts as a portable directory structure.
- Sinharay, A. (2026). *Roadmap: Planning the Journey to New DevX*. `context/docs/roadmap.md`. Adoption planning and measurement companion. Covers readiness assessment, present-forward vs future-back postures, stage benchmarks, the RACER operating loop for constraint elevation, and the metrics taxonomy (Focus, Speed, Predictability, Quality, Durability).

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
| 0.7.0   | 2026-12-02 | @documentation | Formalise `Sys0` / `Sys1` / `Sys2` division of labour, tokenomics iron-triangle trade-offs, calibrated thresholds and `protected-paths`, bounded backoff and `HANDOFF.md` escalation (`ADR-003`), workflow DoD governance (`ADR-004`), and `decision-log.jsonl` / `decisions=` telemetry (`ADR-006`). |

<!-- typst-skip-end -->
