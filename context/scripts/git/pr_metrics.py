#!/usr/bin/env python3
# /// script
# dependencies = []
# ///
"""Aggregate PR Agent Metrics (`### Models & Tokens`) including uncommitted runtime deltas.

Reuses `context/scripts/git/prepare-commit-msg.py`'s runtime telemetry extractors
and watermark state to roll up committed `Agent-Session:` trailers plus any
tokens / Sys1 decisions spent after the final commit (e.g. during PR prep),
and optionally updates an existing GitHub PR description via `gh pr edit`.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PREPARE_COMMIT_MSG_PATH = Path(__file__).resolve().parent / "prepare-commit-msg.py"


def _load_prepare_commit_msg() -> Any:
    """Dynamically load `prepare-commit-msg.py` (hyphenated filename)."""
    spec = importlib.util.spec_from_file_location("prepare_commit_msg", _PREPARE_COMMIT_MSG_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {_PREPARE_COMMIT_MSG_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("prepare_commit_msg", mod)
    spec.loader.exec_module(mod)
    return mod


def parse_token_count(raw: str) -> int:
    """Convert formatted token counts (`723`, `8.2K`, `1.5M`) to integer token counts."""
    cleaned = raw.strip()
    if not cleaned:
        return 0
    upper = cleaned.upper()
    multiplier = 1
    if upper.endswith("K"):
        multiplier = 1_000
        upper = upper[:-1]
    elif upper.endswith("M"):
        multiplier = 1_000_000
        upper = upper[:-1]
    try:
        return int(round(float(upper) * multiplier))
    except ValueError:
        return 0


def format_token_count(count: int) -> str:
    """Format integer token counts concisely (`723`, `8.2K`, `1.50M`)."""
    if count >= 1_000_000:
        return f"{count / 1_000_000:.2f}M"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K"
    return str(count)


@dataclass
class ModelMetricsRow:
    """Aggregated commit + uncommitted metrics for one `(runtime, model)` pair."""

    runtime: str
    model: str
    commits: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    decision_calls: int = 0
    decision_usd: float = 0.0
    includes_uncommitted: bool = False


def aggregate_agent_sessions(
    log_text: str,
    uncommitted_delta: dict[str, Any] | None = None,
) -> list[ModelMetricsRow]:
    """Aggregate `Agent-Session:` trailer lines plus an optional uncommitted runtime delta."""
    rows: dict[tuple[str, str], ModelMetricsRow] = {}

    def _get_row(runtime: str, model: str) -> ModelMetricsRow:
        key = (runtime, model)
        if key not in rows:
            rows[key] = ModelMetricsRow(runtime=runtime, model=model)
        return rows[key]

    for line in log_text.splitlines():
        if not line.startswith("Agent-Session:"):
            continue
        tool_m = re.search(r"\btool=([a-z0-9-]+)", line)
        model_m = re.search(r"\bmodel=([a-z0-9.-]+)", line)
        runtime = tool_m.group(1) if tool_m else "unknown"
        model = model_m.group(1) if model_m else "unknown"

        mt_m = re.search(r"\bmodel-tokens=(\S+)", line)
        parsed_models: list[tuple[str, int, int]] = []
        if mt_m:
            for item in mt_m.group(1).split(","):
                m = re.match(r"^([a-z0-9.-]+):([\d.]+[KkMm]?)/([\d.]+[KkMm]?)$", item.strip())
                if m:
                    parsed_models.append((m.group(1), parse_token_count(m.group(2)), parse_token_count(m.group(3))))

        if parsed_models:
            primary_row: ModelMetricsRow | None = None
            for m_name, m_in, m_out in parsed_models:
                row = _get_row(runtime, m_name)
                row.commits += 1
                row.tokens_in += m_in
                row.tokens_out += m_out
                if m_name == model or primary_row is None:
                    primary_row = row
            row = primary_row
        else:
            row = _get_row(runtime, model)
            row.commits += 1

            tok_m = re.search(r"\btokens=([\d.]+[KkMm]?)/([\d.]+[KkMm]?)", line)
            if tok_m:
                row.tokens_in += parse_token_count(tok_m.group(1))
                row.tokens_out += parse_token_count(tok_m.group(2))

        dec_m = re.search(
            r"\bdecisions=(\d+)(?:/[\d.]+[KkMm]?/[\d.]+[KkMm]?)?/\$(\d+(?:\.\d+)?)",
            line,
        )
        if dec_m:
            row.decision_calls += int(dec_m.group(1))
            row.decision_usd += float(dec_m.group(2))

    if uncommitted_delta:
        u_in = int(uncommitted_delta.get("tokens_in") or 0)
        u_out = int(uncommitted_delta.get("tokens_out") or 0)
        u_calls = int(uncommitted_delta.get("decision_calls") or 0)
        u_usd = float(uncommitted_delta.get("decision_usd") or 0.0)
        u_model_tokens = uncommitted_delta.get("model_tokens") or {}
        if u_in > 0 or u_out > 0 or u_calls > 0:
            u_runtime = str(uncommitted_delta.get("runtime") or "unknown")
            u_model = str(uncommitted_delta.get("model") or "unknown")
            if isinstance(u_model_tokens, dict) and u_model_tokens:
                primary_u_row: ModelMetricsRow | None = None
                for m_name, pair in sorted(u_model_tokens.items()):
                    m_in, m_out = int(pair[0]), int(pair[1])
                    if m_in <= 0 and m_out <= 0:
                        continue
                    row = _get_row(u_runtime, str(m_name))
                    row.tokens_in += m_in
                    row.tokens_out += m_out
                    row.includes_uncommitted = True
                    if str(m_name) == u_model or primary_u_row is None:
                        primary_u_row = row
                if primary_u_row is None:
                    primary_u_row = _get_row(u_runtime, u_model)
                    primary_u_row.includes_uncommitted = True
                primary_u_row.decision_calls += u_calls
                primary_u_row.decision_usd += u_usd
            else:
                row = _get_row(u_runtime, u_model)
                row.tokens_in += u_in
                row.tokens_out += u_out
                row.decision_calls += u_calls
                row.decision_usd += u_usd
                row.includes_uncommitted = True

    return sorted(rows.values(), key=lambda r: (r.runtime, r.model))


def collect_uncommitted_delta(repo_root: Path, declared_tool: str | None = None) -> dict[str, Any] | None:
    """Read uncommitted runtime tokens and Sys1 decisions since the last commit watermark."""
    pcm = _load_prepare_commit_msg()
    repo_str = str(repo_root.resolve())
    extractor = pcm.select_extractor(declared_tool, repo_str)
    wm_path = pcm.get_watermark_path(repo_str, extractor.name)
    watermark = pcm.read_watermark(wm_path)
    result = extractor.extract_delta(repo_str, watermark)

    tokens_in = 0
    tokens_out = 0
    model = None
    if not result.error:
        tokens_in = max(0, int(result.tokens_in or 0))
        tokens_out = max(0, int(result.tokens_out or 0))
        model = pcm.short_model(result.model) or result.model

    dec_str, _ = pcm.extract_decision_delta(repo_str)
    dec_calls = 0
    dec_usd = 0.0
    if dec_str:
        dec_m = re.match(r"^(\d+)(?:/[\d.]+[KkMm]?/[\d.]+[KkMm]?)?/\$(\d+(?:\.\d+)?)", dec_str)
        if dec_m:
            dec_calls = int(dec_m.group(1))
            dec_usd = float(dec_m.group(2))

    raw_mt = getattr(result, "model_tokens", None) if not result.error else None
    model_tokens = {pcm.short_model(m) or m: (int(v[0]), int(v[1])) for m, v in raw_mt.items()} if raw_mt else None

    if tokens_in == 0 and tokens_out == 0 and dec_calls == 0:
        return None
    return {
        "runtime": extractor.name,
        "model": model or "unknown",
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "model_tokens": model_tokens,
        "decision_calls": dec_calls,
        "decision_usd": dec_usd,
    }


def render_models_and_tokens_section(rows: Sequence[ModelMetricsRow]) -> str:
    """Render the `### Models & Tokens` Markdown table matching `pr-description-template.md`."""
    lines = [
        "### Models & Tokens",
        "",
        "| Runtime | Model | Commits | Tokens (in) | Tokens (out) | Sys1 Decisions (calls / $USD) |",
        "|---------|-------|---------|-------------|--------------|-------------------------------|",
    ]
    if not rows:
        lines.append("| — | — | 0 | 0 | 0 | 0 / $0.000 |")
        return "\n".join(lines)

    for row in rows:
        commit_label = f"{row.commits} (+uncommitted)" if row.includes_uncommitted else str(row.commits)
        lines.append(
            f"| `{row.runtime}` | `{row.model}` | {commit_label} | "
            f"{format_token_count(row.tokens_in)} | {format_token_count(row.tokens_out)} | "
            f"{row.decision_calls} / ${row.decision_usd:.3f} |"
        )
    return "\n".join(lines)


@dataclass
class AgentMetricsRow:
    """Aggregated commit + uncommitted metrics for one agent role."""

    agent: str
    commits: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    includes_uncommitted: bool = False


def aggregate_agent_tokens(
    log_text: str,
    uncommitted_delta: dict[str, Any] | None = None,
) -> list[AgentMetricsRow]:
    """Aggregate per-agent token spend from `agent-tokens=` (or single-agent `agents=`) trailers."""
    rows: dict[str, AgentMetricsRow] = {}

    def _get_row(agent: str) -> AgentMetricsRow:
        if agent not in rows:
            rows[agent] = AgentMetricsRow(agent=agent)
        return rows[agent]

    for line in log_text.splitlines():
        if not line.startswith("Agent-Session:"):
            continue
        at_m = re.search(r"\bagent-tokens=(\S+)", line)
        if at_m:
            for item in at_m.group(1).split(","):
                m = re.match(r"^([a-z0-9-]+):([\d.]+[KkMm]?)/([\d.]+[KkMm]?)$", item.strip())
                if not m:
                    continue
                row = _get_row(m.group(1))
                row.commits += 1
                row.tokens_in += parse_token_count(m.group(2))
                row.tokens_out += parse_token_count(m.group(3))
            continue

        agents_m = re.search(r"\bagents=([a-z0-9,-]+)", line)
        tok_m = re.search(r"\btokens=([\d.]+[KkMm]?)/([\d.]+[KkMm]?)", line)
        agents = [a.strip() for a in agents_m.group(1).split(",") if a.strip()] if agents_m else []
        t_in = parse_token_count(tok_m.group(1)) if tok_m else 0
        t_out = parse_token_count(tok_m.group(2)) if tok_m else 0
        if len(agents) == 1:
            row = _get_row(agents[0])
            row.commits += 1
            row.tokens_in += t_in
            row.tokens_out += t_out
        elif t_in > 0 or t_out > 0:
            row = _get_row("unknown")
            row.commits += 1
            row.tokens_in += t_in
            row.tokens_out += t_out

    if uncommitted_delta:
        u_in = int(uncommitted_delta.get("tokens_in") or 0)
        u_out = int(uncommitted_delta.get("tokens_out") or 0)
        if u_in > 0 or u_out > 0:
            u_agent = str(uncommitted_delta.get("agent") or "orchestrator")
            row = _get_row(u_agent)
            row.tokens_in += u_in
            row.tokens_out += u_out
            row.includes_uncommitted = True

    return sorted(rows.values(), key=lambda r: r.agent)


def render_agents_and_tokens_section(rows: Sequence[AgentMetricsRow]) -> str:
    """Render the `### Agents & Tokens` Markdown table."""
    lines = [
        "### Agents & Tokens",
        "",
        "| Agent | Commits | Tokens (in) | Tokens (out) |",
        "|-------|---------|-------------|--------------|",
    ]
    if not rows:
        lines.append("| — | 0 | 0 | 0 |")
        return "\n".join(lines)

    for row in rows:
        commit_label = f"{row.commits} (+uncommitted)" if row.includes_uncommitted else str(row.commits)
        lines.append(
            f"| `{row.agent}` | {commit_label} | "
            f"{format_token_count(row.tokens_in)} | {format_token_count(row.tokens_out)} |"
        )
    return "\n".join(lines)


def render_rolled_up_trailer(
    model_rows: Sequence[ModelMetricsRow],
    agent_rows: Sequence[AgentMetricsRow],
) -> str | None:
    """Render a rolled-up `Agent-Session:` trailer summarising all PR models and agents."""
    if not model_rows and not agent_rows:
        return None

    tools = ",".join(sorted({r.runtime for r in model_rows if r.runtime})) or "unknown"
    models = ",".join(sorted({r.model for r in model_rows if r.model})) or "unknown"
    agents = ",".join(r.agent for r in agent_rows if r.agent) or "unknown"

    total_in = sum(r.tokens_in for r in model_rows) if model_rows else sum(r.tokens_in for r in agent_rows)
    total_out = sum(r.tokens_out for r in model_rows) if model_rows else sum(r.tokens_out for r in agent_rows)
    parts = [
        f"Agent-Session: tool={tools}",
        f"model={models}",
        f"agents={agents}",
        f"tokens={format_token_count(total_in)}/{format_token_count(total_out)}",
    ]

    agent_entries = [
        f"{r.agent}:{format_token_count(r.tokens_in)}/{format_token_count(r.tokens_out)}"
        for r in agent_rows
        if r.tokens_in > 0 or r.tokens_out > 0
    ]
    if agent_entries:
        parts.append(f"agent-tokens={','.join(agent_entries)}")

    total_calls = sum(r.decision_calls for r in model_rows)
    total_usd = sum(r.decision_usd for r in model_rows)
    if total_calls > 0:
        parts.append(f"decisions={total_calls}/${total_usd:.3f}")

    return " ".join(parts)


def replace_rolled_up_trailer(pr_body: str, trailer: str | None) -> str:
    """Replace an existing `Agent-Session:` line in `pr_body`, or append it at the end."""
    if not trailer:
        return pr_body
    pattern = re.compile(r"^Agent-Session: .*$", flags=re.MULTILINE)
    if pattern.search(pr_body):
        return pattern.sub(trailer, pr_body, count=1)
    return pr_body.rstrip() + "\n\n" + trailer + "\n"


def replace_agents_and_tokens_section(pr_body: str, section_md: str) -> str:
    """Replace `### Agents & Tokens` in a PR body, or insert after `### Models & Tokens`."""
    pattern = re.compile(
        r"^### Agents & Tokens\b.*?(?=\n#{2,3}\s|\Z)",
        flags=re.DOTALL | re.MULTILINE,
    )
    if pattern.search(pr_body):
        return pattern.sub(section_md.rstrip(), pr_body, count=1)

    models_sec = re.search(
        r"^### Models & Tokens\b.*?(?=\n#{2,3}\s|\Z)",
        pr_body,
        flags=re.DOTALL | re.MULTILINE,
    )
    if models_sec:
        insert_at = models_sec.end()
        return pr_body[:insert_at].rstrip() + "\n\n" + section_md.rstrip() + "\n" + pr_body[insert_at:].lstrip("\n")
    return replace_models_and_tokens_section(pr_body, section_md)


def replace_models_and_tokens_section(pr_body: str, section_md: str) -> str:
    """Replace `### Models & Tokens` in a PR body, or append under `## Agent Metrics`."""
    pattern = re.compile(
        r"^### Models & Tokens\b.*?(?=\n#{2,3}\s|\Z)",
        flags=re.DOTALL | re.MULTILINE,
    )
    if pattern.search(pr_body):
        return pattern.sub(section_md.rstrip(), pr_body, count=1)

    metrics_hdr = re.search(r"^## Agent Metrics\b.*$", pr_body, flags=re.MULTILINE)
    if metrics_hdr:
        insert_at = metrics_hdr.end()
        return pr_body[:insert_at] + "\n\n" + section_md.rstrip() + pr_body[insert_at:]
    return pr_body.rstrip() + "\n\n## Agent Metrics\n\n" + section_md.rstrip() + "\n"


@dataclass
class TargetTestEvidence:
    """Verified test evidence and suggested command for one changed code target."""

    target: str
    verified: bool
    evidence: list[str]
    suggested_command: str


_TEST_EVIDENCE_RE = re.compile(
    r"\b(?:\d+\s+passed|pytest|vitest|passed|pass(?:ed)?|coverage|test-results)\b",
    flags=re.IGNORECASE,
)


def detect_changed_targets(changed_files: Sequence[str]) -> list[str]:
    """Extract unique `services/<name>`, `packages/<name>`, and `frontend` targets from diff paths."""
    targets: set[str] = set()
    for raw_path in changed_files:
        cleaned = raw_path.strip().lstrip("./")
        if not cleaned:
            continue
        parts = Path(cleaned).parts
        if len(parts) < 2:
            continue
        top = parts[0]
        if top == "frontend":
            targets.add("frontend")
        elif top in {"services", "packages"} and len(parts) >= 3:
            targets.add(f"{top}/{parts[1]}")
    return sorted(targets)


def suggest_test_command(target: str, repo_root: Path | None = None) -> str:
    """Return the exact pytest or yarn test command for a changed target."""
    root = repo_root or _REPO_ROOT
    if target == "frontend":
        return "yarn --cwd frontend test"
    if target.startswith("services/"):
        return f"uv run --project {target} pytest"
    if target.startswith("packages/"):
        target_dir = root / target
        if (target_dir / "pyproject.toml").exists():
            return f"uv run --project {target} pytest"
        if (target_dir / "python" / "pyproject.toml").exists():
            return f"uv run --project {target}/python pytest"
        if (target_dir / "typescript" / "package.json").exists():
            return f"yarn --cwd {target}/typescript test"
        if (target_dir / "package.json").exists():
            return f"yarn --cwd {target} test"
        return f"uv run --project {target} pytest"
    return f"uv run --project {target} pytest"


def _target_matches_line(target: str, short_name: str, text: str) -> bool:
    """Return True when `text` references `target` or its `short_name` as a distinct token."""
    lower = text.lower()
    return target.lower() in lower or bool(
        re.search(rf"(?<![a-z0-9_-]){re.escape(short_name.lower())}(?![a-z0-9_-])", lower)
    )


def _find_commit_evidence(target: str, short_name: str, log_text: str) -> list[str]:
    """Scan commit log lines for test pass/runner evidence mentioning `target`."""
    matches: list[str] = []
    for line in log_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("Agent-Session:"):
            continue
        if _target_matches_line(target, short_name, stripped) and _TEST_EVIDENCE_RE.search(stripped):
            snippet = stripped if len(stripped) <= 90 else stripped[:87] + "..."
            if snippet not in matches:
                matches.append(f"commit: {snippet}")
    return matches


def _find_artefact_evidence(
    target: str,
    short_name: str,
    artefacts_dir: Path,
    root: Path,
) -> list[str]:
    """Scan `artefacts/test-results/` for files referencing `target` with test evidence."""
    if not artefacts_dir.is_dir():
        return []
    matches: list[str] = []
    text_suffixes = {".txt", ".md", ".json", ".log"}
    for path in sorted(artefacts_dir.rglob("*")):
        if not path.is_file() or path.name == ".DS_Store":
            continue
        try:
            rel = str(path.relative_to(root))
        except ValueError:
            rel = str(path)
        name_hit = _target_matches_line(target, short_name, path.name)
        content_hit = False
        if not name_hit and path.suffix.lower() in text_suffixes:
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                text = ""
            content_hit = _target_matches_line(target, short_name, text) and bool(_TEST_EVIDENCE_RE.search(text))
        if name_hit or content_hit:
            matches.append(rel)
    return matches


def collect_test_evidence(
    targets: Sequence[str],
    log_text: str,
    artefacts_dir: Path | None = None,
    repo_root: Path | None = None,
) -> list[TargetTestEvidence]:
    """Collect commit and `artefacts/test-results/` evidence for each changed target."""
    root = repo_root or _REPO_ROOT
    resolved_artefacts = artefacts_dir if artefacts_dir is not None else root / "artefacts" / "test-results"
    results: list[TargetTestEvidence] = []
    for target in targets:
        short_name = target.split("/")[-1]
        evidence = _find_commit_evidence(target, short_name, log_text)
        evidence.extend(_find_artefact_evidence(target, short_name, resolved_artefacts, root))
        results.append(
            TargetTestEvidence(
                target=target,
                verified=bool(evidence),
                evidence=evidence,
                suggested_command=suggest_test_command(target, repo_root=root),
            )
        )
    return results


def render_test_results_section(evidence_rows: Sequence[TargetTestEvidence]) -> str:
    """Render the `## Test Results` Markdown section for changed targets."""
    lines = ["## Test Results", ""]
    if not evidence_rows:
        lines.append("No changed targets under `services/**`, `packages/**`, or `frontend/**`.")
        return "\n".join(lines)

    lines.extend(
        [
            "| Target | Status | Evidence | Command |",
            "|--------|--------|----------|---------|",
        ]
    )
    for row in evidence_rows:
        status = "Verified" if row.verified else "Missing"
        evidence_text = "; ".join(row.evidence[:2]) if row.evidence else "No test evidence found"
        lines.append(f"| `{row.target}` | {status} | {evidence_text} | `{row.suggested_command}` |")
    return "\n".join(lines)


def replace_test_results_section(pr_body: str, section_md: str) -> str:
    """Replace `## Test Results` in a PR body, or insert before `## Test Plan` / `## Links`."""
    pattern = re.compile(
        r"^## Test Results\b.*?(?=\n##\s|\n---\n|\nAgent-Session:|\Z)",
        flags=re.DOTALL | re.MULTILINE,
    )
    if pattern.search(pr_body):
        return pattern.sub(section_md.rstrip(), pr_body, count=1)

    for anchor in (r"^## Test Plan\b", r"^## Links\b", r"^---\s*$", r"^Agent-Session: "):
        m = re.search(anchor, pr_body, flags=re.MULTILINE)
        if m:
            before = pr_body[: m.start()].rstrip()
            after = pr_body[m.start() :].lstrip("\n")
            return f"{before}\n\n{section_md.rstrip()}\n\n{after}"

    return pr_body.rstrip() + "\n\n" + section_md.rstrip() + "\n"


def format_untested_targets_hint(evidence_rows: Sequence[TargetTestEvidence]) -> str | None:
    """Return an explicit agent-actionable warning listing untested targets and commands."""
    missing = [row for row in evidence_rows if not row.verified]
    if not missing:
        return None
    lines = [
        "[pr-metrics] Warning: Untested changed targets detected "
        "(missing test evidence in commits or artefacts/test-results/). "
        "Run tests before marking the PR ready:",
    ]
    for row in missing:
        lines.append(f"  - {row.target}: {row.suggested_command}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for generating or updating PR `### Models & Tokens` metrics."""
    parser = argparse.ArgumentParser(
        prog="pr-metrics",
        description="Compute PR Models & Tokens rollup including uncommitted runtime token deltas.",
    )
    parser.add_argument("--base", default="origin/main", help="Base ref for git log (default: origin/main).")
    parser.add_argument("--head", default="HEAD", help="Head ref for git log (default: HEAD).")
    parser.add_argument("--tool", default=None, help="Optional runtime hint for extractor selection.")
    parser.add_argument("--pr", default=None, help="Optional PR number/URL to update via `gh pr edit`.")
    parser.add_argument(
        "--skip-uncommitted",
        action="store_true",
        help="Skip live runtime delta extraction and use committed trailers only.",
    )
    args = parser.parse_args(argv)

    proc = subprocess.run(
        ["git", "--no-pager", "log", f"{args.base}..{args.head}", "--format=%B"],
        check=True,
        capture_output=True,
        text=True,
    )
    diff_proc = subprocess.run(
        ["git", "--no-pager", "diff", "--name-only", f"{args.base}..{args.head}"],
        check=True,
        capture_output=True,
        text=True,
    )
    uncommitted = None if args.skip_uncommitted else collect_uncommitted_delta(_REPO_ROOT, args.tool)
    if not any(line.startswith("Agent-Session:") for line in proc.stdout.splitlines()):
        sys.stderr.write(
            "[pr-metrics] Warning: 0 Agent-Session trailers found in git log; "
            "ensure commits include Agent-Session: before prepare-commit-msg.\n"
        )
    rows = aggregate_agent_sessions(proc.stdout, uncommitted_delta=uncommitted)
    agent_rows = aggregate_agent_tokens(proc.stdout, uncommitted_delta=uncommitted)
    models_md = render_models_and_tokens_section(rows)
    agents_md = render_agents_and_tokens_section(agent_rows)
    trailer = render_rolled_up_trailer(rows, agent_rows)

    changed_targets = detect_changed_targets(diff_proc.stdout.splitlines())
    test_evidence = collect_test_evidence(changed_targets, proc.stdout, repo_root=_REPO_ROOT)
    test_results_md = render_test_results_section(test_evidence)
    untested_hint = format_untested_targets_hint(test_evidence)
    if untested_hint:
        sys.stderr.write(untested_hint + "\n")

    if not args.pr:
        output_parts = [models_md, agents_md, test_results_md]
        if trailer:
            output_parts.append(trailer)
        print("\n\n".join(output_parts))
        return 0

    view_proc = subprocess.run(
        ["gh", "pr", "view", args.pr, "--json", "body", "-q", ".body"],
        check=True,
        capture_output=True,
        text=True,
    )
    updated_body = replace_models_and_tokens_section(view_proc.stdout, models_md)
    updated_body = replace_agents_and_tokens_section(updated_body, agents_md)
    updated_body = replace_test_results_section(updated_body, test_results_md)
    updated_body = replace_rolled_up_trailer(updated_body, trailer)
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as tmp:
        tmp.write(updated_body)
        tmp_path = Path(tmp.name)
    try:
        subprocess.run(
            ["gh", "pr", "edit", args.pr, "--body-file", str(tmp_path)],
            check=True,
        )
    finally:
        tmp_path.unlink(missing_ok=True)
    print(f"✅ Updated PR {args.pr} Models & Tokens section.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
