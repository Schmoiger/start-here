---
description: Bash invocation safety for autonomous agent execution — tool substitution, sandbox compliance, and banned patterns
globs: []
alwaysApply: true
---

# Bash Environment

**Applies to**: All bash commands and file operations

---

## Tool Substitution

Always use dedicated tools instead of bash where available:

| Action | Correct | Wrong |
|--------|---------|-------|
| Create file | Write tool | `echo "..." > file`, `cat << EOF > file`, heredoc |
| Edit file | Edit tool | `sed -i`, `awk`, bash heredoc |
| Read file | Read tool | `cat file`, `head`, `tail` |
| Find files | Glob tool | `find . -name`, `ls -R` |
| Search content | Grep tool | `grep`, `rg` via bash |
| Run inline script | Write to `.tmp/{branch}/script.py`, then `uv run --project /abs/path python .tmp/{branch}/script.py` | `python -c "..."` multiline or with `#` comments |

Dedicated Write/Edit/Glob/Grep tools execute with higher precision, structured diffing, and reduced permission friction across runtimes.

---

## Banned Bash Patterns

| Pattern | Problem | Fix |
|---------|---------|-----|
| `cd /path && command` | Triggers bare-repository attack heuristics and breaks cwd isolation | Use `git -C /path` for git; use `--project /abs/path` for uv |
| `python ...`, `python3 ...` | Bypasses project virtualenv and managed dependencies | Use `uv run [--project <path>] python ...` |
| `pytest ...` | Bypasses project virtualenv and test dependencies | Use `uv run [--project <path>] pytest ...` |
| `pip ...`, `pip3 ...` | Non-deterministic unpinned dependency management | Use `uv add` or `uv sync` |
| `PYTHONPATH=...` path hacks | Masks broken environment configurations and violates isolation | Fix project virtualenv via `uv sync` |
| Silent fallback when tool fails | Masks defects, causes environment drift, violates fail-fast invariant | Diagnose root cause of failure or escalate per `multi-agent-collaboration.md` §1 Escalation |
| `printf ... \| git commit -F -` | Pipe splits at `\|`; each segment checked independently | Write to `.tmp/{branch}/msg.txt`, then `git commit -F .tmp/{branch}/msg.txt` |
| `$(...)` command substitution | Blocked by terminal sandboxes | Write output to temp file; read separately |
| `<(...)` process substitution | Blocked by terminal sandboxes | Write to temp file |
| `VAR=value && command` | Compound token syntax breaks prefix-matching security filters | Use `ENV=value uv run ...` (env prefix before the command) |
| `(cd /path && ...)` subshell | Subshell wrapper breaks prefix matching | Use `git -C /path` or `--project /abs/path` |
| `python -c "..."` multiline with `#` lines | `#`-prefixed lines inside quoted blocks trigger injection heuristics | Write script to `.tmp/{branch}/script.py`; run as file |
| Consecutive `''` at word start | Flagged as potential shell obfuscation | Write script to temp file |
| Batch Edit then report without verifying | Edits can silently fail if snapshot is stale | After batch edits, run `git diff --stat` to confirm changes are on disk before reporting back; re-read and re-apply any missing edits |
| Retrying or "correcting" after an apparent command failure without first verifying true state | Duplicate side effects (double commits, double issues) when the first command actually succeeded but result-reporting broke; wasted retries | After any apparent failure, verify true state with `git -C <root> log --oneline -3`, `git -C <root> status`, `git -C <root> diff --stat`, or by reading the command's redirect/output temp file before retrying. Treat "no result signal" as unknown, not failed |
| File create/append >6000 char | Editors have a 6000 char limit which causes large edit actions to fail, causing token-wasting retry loops | Split any file creation/append into ≤6000‑char chunks in logical sections (e.g. frontmatter → overview → sections → tail); use unique `old_text` anchors for sequential appends |
| Pipe multi‑line content through `run_command stdin` or `heredocs` | Leaves the shell in prompt state and causes the session to hangs/exit‑1 | Write messages to `.tmp/{branch}/<file>` via the `editor` tool and run single‑line commands |
| `git commit --no-verify`, `git commit -n`, `git push --no-verify` | Bypasses `Sys0` pre-commit, commit-msg, and pre-push validators (secrets, telemetry, drift, spelling) | Fix the failing hook check and commit/push normally; never pass `--no-verify` |
| Unpaged `git log`, `git diff`, `git show` without `--no-pager` / `GIT_PAGER=cat` | Spawns interactive pager (`less`) and hangs non-interactive agent shells on multi-screen output | Use `git --no-pager ...` or `GIT_PAGER=cat git ...` (or redirect to `.tmp/{branch}/`) |
| Scratch files in `.tmp/` root outside `.tmp/{branch}/` | Collides across concurrent branches/sessions and prevents safe per-PR cleanup | Always place ephemeral files under `.tmp/{branch}/` |
| Chaining `&&` / `;` on unsandboxed (`BypassSandbox`) or `git`/`gh` commands | Disables prefix-matching "Always Allow" approvals and forces a manual approval prompt on every invocation | Run each `git`, `gh`, or unsandboxed command in its own unchained `run_command` call |
| Running `prepare-commit-msg.sh` or `workspace_conventions.py commit-msg` manually before `git commit` | Duplicates work already run by `.git/hooks/prepare-commit-msg` and `.git/hooks/commit-msg` and doubles unsandboxed approval prompts | Write the draft with `Agent-Session: agents=<role> dispatch=<human\|orchestrator>` to `.tmp/{branch}/commit_msg.txt`, then run `git --no-pager commit -F ...` |
