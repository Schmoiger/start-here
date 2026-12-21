# PR Description Template

---

## Format

```markdown
## Summary

<1-3 sentence description of what this PR accomplishes>

## Changes

| Task | Description | Estimate | Status |
|------|-------------|----------|--------|
| #ID | Brief description | 30–50k | Done/Partial |

## Agent Metrics

### Efficiency

| Metric | Total | Mean | SD |
|--------|-------|------|----|
| Commits | <count> | — | — |
| Duration | <total> | <mean> | <sd> |
| Tokens (in) | <total> | <mean> | <sd> |
| Tokens (out) | <total> | <mean> | <sd> |
| Est. vs Actual | <total_est> vs <total_in>/<total_out> | — | — |

### Autonomy

| Mode | Count | % |
|------|-------|----|
| Fully autonomous | <n> | <pct> |
| With human input | <n> | <pct> |
| Human-directed | <n> | <pct> |

### Models & Tokens

| Runtime | Model | Commits | Tokens (in) | Tokens (out) | Sys1 Decisions (calls / $USD) |
|---------|-------|---------|-------------|--------------|-------------------------------|
| <tool> | <model> | <count> | <total> | <total> | <calls> / $<usd> |

### Agents & Tokens

| Agent | Commits | Tokens (in) | Tokens (out) |
|-------|---------|-------------|--------------|
| <agent> | <count> | <total> | <total> |

## Test Results

| Target | Status | Evidence | Suggested Command |
|--------|--------|----------|-------------------|
| `<target>` | <PASS / MISSING> | <commit / test-results artefact> | `<test command>` |

## Test Plan

- [ ] <verification step>

## Links

- [Task details](<path-to-tasks-file>): link to the actual tasks file if it exists (e.g., `artefacts/build/tasks-<branch>.md`, `tasks.md`, or relevant task index)

---
<runtime-footer>: insert the correct runtime here (e.g., `[Claude Code](https://claude.ai/code)`, `[GitHub Copilot](https://github.com/features/copilot)`, `[Google Gemini](https://gemini.google.com)`, `[OpenAI Codex](https://openai.com/codex)`, `[Cline](https://cline.bot)`). Do not hard-code.

Agent-Session: tool=<tools> model=<models> agents=<agents> est=<total_range> tokens=<total_in>/<total_out> agent-tokens=<agent>:<in>/<out>[,...]
```