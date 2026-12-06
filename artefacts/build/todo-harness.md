[ ] Upgrade `tech_writing.py` British English checks beyond a hardcoded list to dictionary-based checks (e.g. `pyspelling`/Hunspell) and wire toolchain/`tech_writing.py` checks into `context/scripts/hooks/pre-commit`.
[ ] Replace per-repo context in existing repositories (e.g. bollinger) with the canonical standards subrepo (`git subrepo clone git@github.com:Schmoiger/start-here.git context -b standards`).
[ ] Configure GitHub Actions secrets and variables in repository settings (`ANTHROPIC_API_KEY`, `RUN_LLM_TESTS` in .env) to support CI LLM consistency testing.
[ ] Analyise low level logs (see Openrouter or Langfuse) to optimise the context delivery (there's a lot going on, not all relevant).
[ ] How to project skills as Claude superpowers? Do we even need to, as skills will be available anyway.
[ ] Add projection to OpenRouter runtime e.g. new telemetry location
[ ] Update harness to work with Intent Driven Design
[ ] Build model routing. At the moment, whilst the harness recognises different models for different tasks, if Cline harness is used they all route through the single chosen model.

---

## Done

[x] Refactor root `init.sh` into a thin ~20-line bootstrap shim that ensures `uv` / `context/` exist and delegates `"$@"` verbatim to a pure-Python `context/scripts/setup/init_repo.py` distributed via `git-subrepo`, removing Python-in-Bash and eliminating child-repo `init.sh` drift.

[x] Add `context/scripts/README.md` providing an inventory of all scripts and what they do across all subfolders (`validators/`, `generators/`, `decisions/`, `hooks/`, `code-specs/`, `setup/`, `tests/`, and root scripts).

[x] Add `context/scripts/archive_build_artefacts.sh` (pre-PR) to move `HANDOFF.md`, `tasks-{branch-slug}.md`, and `*-review.md` into `artefacts/build/archive/` (emitting `[WARN]` and exiting `0` if any are missing so orchestrators spot missing subagent deliverables), and wire into `agent-workflows.md` §2 Pull Requests.

[x] Capture PR-creation and uncommitted runtime token deltas in PR Agent Metrics: reuse `prepare-commit-msg.py`'s runtime telemetry extractor in a post-`gh pr create` step (`gh pr edit`) so `### Models & Tokens` includes tokens spent after the final commit (and any asynchronously flushed runtime rows).

[x] Audit `context/standards/` for DRYness, code samples, and installation notes.
[x] Clean up `context/standards/tech-standards.md`: remove Python/TS/Swift code samples (lines 403–444), embedded YAML stack blocks, environment setup commands, and implementation overlap (`Monitoring & Observability`, `Performance Considerations`).
[x] Clean up `context/standards/coding-standards.md`: remove ~16 TS/Python/JSON/Bash code blocks and keep only language-agnostic/reviewable rules.
[x] Clean up `context/standards/testing-standards.md`: remove ~20 Python/TS/Bash/Markdown code blocks (defer commands/examples to `tdd-workflow.md` / `tech-standards.md`).
[x] Clean up `context/standards/build-standards.md`: remove ~9 Bash/JSON/TS/Python code blocks and `pip/poetry` installation note (line 232).
[x] Clean up `context/standards/workflow-standards.md` and `context/standards/security-standards.md`: remove embedded code/command blocks (lines 222–240 in `security-standards.md`, ~9 blocks in `workflow-standards.md`).
[x] Enforce forbidden toolchains via validators (`typescript_environment.py`, `ui_testing.py`).
[x] revise Persona to be formatted the same (as author.md)
[x] Do we need context/agents/cursor-workflow-helper.mdc? Is it created by the Cursor runtime projection? Check.
[WON'TDO] Orchestrator model is large which is unsuitable for small-tasks. Model router should be administered by a small Jev model. This will mean changes to AGENTS.md — Anthropic ("Building Effective Agents") and multi-agent research (CypherMAS, LLMRouterBench) advise keeping the orchestrator on a large/frontier model for decomposition, coordination, and synthesis; pre-flight routing via Sys1 (Jev) is already covered in line 13 and small-task cost via per-task model selection in line 53.
[x] Framework has token bloat for simple tasks. Implement system 1 thinking (Jev) to pre-classify the work: use Jev to pick which workflow to follow. Add system one models to model LUT.
[x] build#schema-migration workflow step assumes Supabase.
[x] AlwaysApply: True is only available for Cursor, Windsurf runtime. Each runtime will need its own implementation. Done for Cline.
[x] Block `git commit --no-verify` and `git push --no-verify`: add an explicit prohibition in `context/rules/bash-environment.md` and enforce it in `Sys1` `safety` / pre-command checks so agents cannot skip `Sys0` pre-commit validators.
[x] Audit `Sys0` validator escape hatches (`[docs-ok]` in `framework_docs_staleness.py`, `# io-boundary` in `testing.py`): surface or flag their use in `HANDOFF.md` / review gates so agents under context pressure cannot silently bypass intent checks.
[x] Enforce subagent file scope deterministically (`Sys0`): add a pre-commit / post-subagent check in `@orchestrator` (or `context/scripts/validators/`) that diffs modified paths against the workflow phase's declared `scope:` before committing, rather than relying solely on prompt-level compliance.
[x] Guard against shallow test satisfaction ("reward hacking"): add an explicit check in `context/skills/code-review.md` and `context/standards/testing.md` requiring reviewers to verify that implementations solve the general requirement rather than hardcoding or narrowly gaming test assertions.
[x] Review folder structure in bollinger project and figure out which best practice to standardise in start-here project. For example: whether to use /build folder or /handoff.
[x] Review agents for DRY compliance. For example: @python-coder has assumptions on tech (Pytest) embedded whereas it should look at tech-standards.md
[x] Create agent that specifically looks at the effectiveness of other agents, i.e. efficient tokenomics.
[x] Update all start-here /context from bollinger /context
[x] When agents commit they should push as well (to protect from accidental deletion) - update agent-standards
[x] When an orchestrator spawns a sub-agent does it give the right context files (rules, standards)? They always seem to forget.
[WON'TDO] Keep both context and context-compressed folders - don't know which is more effective yet.
[x] Update the readme
[x] Adopt British English 'artefact' convention
[x] Workflow should have tasks.md for tracking
[x] Add persona (e.g. Dr. Sarah Chen from new-dev)
[x] Formalise the parallel workflow. Solution architect identifies 1) context domains and 2) dependencies between context domains (blocking points). Tasks are written as phases = work between blocking points. Each domain works in parallel up to those blocking points. Within each domain there might be further opportunities for parallel working. At blocking points tech-lead then solution-architect does quality verification. A diagram will help.
[x] We have security agent at the end. Better is to have LESS agents by-design = at QA points: architecture, tasks, blocking points. Bugs are added and fixed before proceeding.
[x] For full YOLO mode how can we have some bash commands authorised and not others? Need a risk rating surfaced with all human intervention requests.
[x] Add section in agent-standards on agent invocation because it's not in the expected .claude/agents way
[x] Merge ui-designer and visual-designer agents
[x] Add template for settings.local.json
[x] Investigate Option 2 (Failure-Mode Transparency / Fail-Fast Rule): Update agent-standards with an explicit invariant forbidding silent tool substitution when standard-mandated tools (e.g. uv, yarn dlx) fail.
[x] Remove `context/scripts/coordinate.sh` — superseded by YAML workflow definitions (`context/workflows/*.yaml`) and agent runtime orchestration.
[x] Fix `prepare-commit-msg` git hook and telemetry extraction via the runtime adapter layer (install hook symlink, support Claude Code, Antigravity, and Codex session telemetry per `context/models.yaml`).
[x] Make `Agent-Session` `model=` verifiable instead of agent-typed — commit a6d1f40 records `model=claude-sonnet-4.5` although that session ran on DeepSeek: the authoring agent substituted a default from repo precedent (`git log --all` shows 87 `Co-Authored-By: Claude Sonnet 4.5` trailers) because no runtime signal existed (`env` exposes only `CLINE_BUILD_ENV`/`CLINE_CONNECTOR_CLI_LAUNCH`/`CLINE_DESKTOP_CLI_PATH` etc., no model variable; `git config` has none). This violates `context/templates/commit-message-template.md:71` ("Do not substitute a default; use what was actually used") and line 83 ("Do not use a fixed co-author"), yet nothing catches it: `context/scripts/prepare-commit-msg.py:562-641` only injects/replaces `tokens=`, and `context/scripts/validators/workspace_conventions.py:87-95` accepts any `model=[a-z0-9.-]+` regardless of truth. Fix: populate `model=` and `tool=` in the hook from the same runtime extraction it already runs for tokens (Claude Code / Antigravity / Copilot / Codex / Cline), have the `commit-msg` validator reject a hand-written `model=` that runtime telemetry does not corroborate or cannot confirm, and state in `context/rules/workspace-conventions.md:43`, `context/skills/agent-workflows.md:24`, and `context/templates/commit-message-template.md:59-60` that both fields are hook-owned. Acceptance: a commit whose `model=` contradicts the runtime session fails `commit-msg`; hook-written `tool=`/`model=` match the runtime for at least Cline and Claude Code; `uv run pytest context/scripts/tests/` green.
[x] Extend harness to the Cline runtime (including adding generated files to gitignore, working out how to extract telemetry information)
[WON'TDO] Retire the code-reviewer agent into a coder-executed code-review skill — self-review loses the independent gate (REQ-WF-003). Kept the gate agent and extracted context/skills/code-review.md instead (TASK-020).
[x] Fix the hard-coded `Co-Authored-By: Claude <noreply@anthropic.com>` trailer — agents write it literally (the one in 160f756 was chosen by hand) while `context/scripts/validators/workspace_conventions.py:77` only validates the shape `^Co-Authored-By: .+ <.+@.+\..+>$`. Derive it from git config or runtime identity instead of hardcoding it.
[x] Add new workflow for trivial work, uses a general purpose agent. 
[x] Add telemetry source to projection script
[x] Fully revise AGENTS.md (its generator) as it is currently a repeat of inventory of agents so not DRY. Instead it should list the base workflow e.g. system one, system two; workflow selection, if multi-agent.
[x] Improve use of HANDOFF.md: orchestrator only maintains build/HANDOFF.md but agents maintain service-scoped HANDOFF.md. Should be described in multi-agent skill. How is HANDOFF.md different to the status payload the sub-agent returns to the orchestrator.
[WON'TDO] TDD skill should enforce commit after each phase (not assuming this will be by the orchestrator)
[x] Committing is token-intesive. Investigate and rationalise.
[x] Model selection should be per-task, not per-agent. Model should persist for task to make use of cached context economies.
