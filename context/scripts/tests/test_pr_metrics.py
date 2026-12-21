from __future__ import annotations

from pathlib import Path

from context.scripts.git.pr_metrics import (
    aggregate_agent_sessions,
    aggregate_agent_tokens,
    collect_test_evidence,
    detect_changed_targets,
    format_untested_targets_hint,
    parse_token_count,
    render_agents_and_tokens_section,
    render_models_and_tokens_section,
    render_rolled_up_trailer,
    render_test_results_section,
    replace_agents_and_tokens_section,
    replace_models_and_tokens_section,
    replace_rolled_up_trailer,
    replace_test_results_section,
)


def test_parse_token_count_handles_units() -> None:
    assert parse_token_count("723") == 723
    assert parse_token_count("8.2K") == 8_200
    assert parse_token_count("1.5M") == 1_500_000


def test_aggregate_agent_sessions_rolls_up_committed_and_uncommitted() -> None:
    log_text = (
        "Agent-Session: agents=orchestrator tool=antigravity model=gemini-4-hydrogen tokens=500.0K/1.2K\n"
        "Agent-Session: agents=python-coder tool=claude-code model=sonnet tokens=10.0K/2.0K decisions=4/1.0K/200/$0.004\n"
        "Agent-Session: agents=orchestrator tool=antigravity model=gemini-4-hydrogen tokens=200.0K/800\n"
    )
    uncommitted = {
        "runtime": "antigravity",
        "model": "gemini-4-hydrogen",
        "tokens_in": 50_000,
        "tokens_out": 500,
        "decision_calls": 1,
        "decision_usd": 0.002,
    }
    rows = aggregate_agent_sessions(log_text, uncommitted_delta=uncommitted)

    assert len(rows) == 2
    agy = rows[0]
    assert agy.runtime == "antigravity"
    assert agy.commits == 2
    assert agy.tokens_in == 750_000
    assert agy.tokens_out == 2_500
    assert agy.decision_calls == 1
    assert agy.includes_uncommitted is True

    claude = rows[1]
    assert claude.runtime == "claude-code"
    assert claude.commits == 1
    assert claude.tokens_in == 10_000
    assert claude.decision_calls == 4
    assert claude.includes_uncommitted is False


def test_replace_models_and_tokens_section_updates_existing_table() -> None:
    original = (
        "## Summary\n\nAdded `### Models & Tokens` to template.\n\n"
        "## Agent Metrics\n\n"
        "### Efficiency\n\n| M | T |\n|---|---|\n\n"
        "### Models & Tokens\n\n| old |\n|---|\n\n"
        "## Test Plan\n\n- [x] ok\n"
    )
    rows = aggregate_agent_sessions("Agent-Session: tool=antigravity model=gemini-4-hydrogen tokens=100.0K/1.0K\n")
    new_section = render_models_and_tokens_section(rows)
    updated = replace_models_and_tokens_section(original, new_section)

    assert "Added `### Models & Tokens` to template." in updated
    assert "| old |" not in updated
    assert "| `antigravity` | `gemini-4-hydrogen` | 1 | 100.0K | 1.0K | 0 / $0.000 |" in updated
    assert "## Test Plan" in updated


def test_aggregate_agent_tokens_handles_explicit_and_single_agent_fallbacks() -> None:
    log_text = (
        "Agent-Session: agents=orchestrator,python-coder tool=antigravity model=gemini-4-neon "
        "tokens=1.50M/10.0K agent-tokens=orchestrator:1.00M/6.0K,python-coder:500.0K/4.0K\n"
        "Agent-Session: agents=functional-tester tool=antigravity model=gemini-4-hydrogen "
        "tokens=200.0K/2.0K\n"
    )
    uncommitted = {"agent": "orchestrator", "tokens_in": 100_000, "tokens_out": 500}
    rows = aggregate_agent_tokens(log_text, uncommitted_delta=uncommitted)

    by_agent = {r.agent: r for r in rows}
    assert by_agent["orchestrator"].commits == 1
    assert by_agent["orchestrator"].tokens_in == 1_100_000
    assert by_agent["orchestrator"].tokens_out == 6_500
    assert by_agent["orchestrator"].includes_uncommitted is True
    assert by_agent["python-coder"].tokens_in == 500_000
    assert by_agent["functional-tester"].tokens_in == 200_000


def test_replace_agents_and_tokens_section_inserts_after_models_table() -> None:
    body = (
        "## Agent Metrics\n\n"
        "### Models & Tokens\n\n| Runtime | Model |\n|---|---|\n| `antigravity` | `gemini-4-neon` |\n\n"
        "## Test Plan\n\n- [x] ok\n"
    )
    rows = aggregate_agent_tokens(
        "Agent-Session: agents=orchestrator tool=antigravity model=gemini-4-neon "
        "tokens=100.0K/1.0K agent-tokens=orchestrator:100.0K/1.0K\n"
    )
    updated = replace_agents_and_tokens_section(body, render_agents_and_tokens_section(rows))
    assert "### Agents & Tokens" in updated
    assert "| `orchestrator` | 1 | 100.0K | 1.0K |" in updated
    assert "## Test Plan" in updated


def test_render_and_replace_rolled_up_trailer() -> None:
    log_text = (
        "Agent-Session: agents=orchestrator tool=antigravity model=gemini-4-neon "
        "tokens=1.00M/5.0K agent-tokens=orchestrator:1.00M/5.0K decisions=2/1.0K/200/$0.004\n"
        "Agent-Session: agents=python-coder tool=antigravity model=gemini-4-hydrogen "
        "tokens=500.0K/2.0K agent-tokens=python-coder:500.0K/2.0K\n"
    )
    model_rows = aggregate_agent_sessions(log_text)
    agent_rows = aggregate_agent_tokens(log_text)
    trailer = render_rolled_up_trailer(model_rows, agent_rows)

    assert trailer == (
        "Agent-Session: tool=antigravity model=gemini-4-hydrogen,gemini-4-neon "
        "agents=orchestrator,python-coder tokens=1.50M/7.0K "
        "agent-tokens=orchestrator:1.00M/5.0K,python-coder:500.0K/2.0K "
        "decisions=2/$0.004"
    )

    body = "## Summary\n\nBody.\n"
    updated = replace_rolled_up_trailer(body, trailer)
    assert updated.endswith(f"{trailer}\n")
    replaced = replace_rolled_up_trailer(updated, "Agent-Session: tool=antigravity tokens=2.00M/8.0K")
    assert replaced.count("Agent-Session:") == 1
    assert "tokens=2.00M/8.0K" in replaced


def test_aggregate_agent_sessions_splits_model_tokens_and_uncommitted_deltas() -> None:
    from context.scripts.validators.workspace_conventions import AGENT_SESSION_PATTERN

    trailer = (
        "Agent-Session: tool=antigravity model=gemini-4-hydrogen effort=medium agents=orchestrator "
        "tokens=1.50M/7.0K agent-tokens=orchestrator:1.50M/7.0K "
        "model-tokens=gemini-4-hydrogen:1.00M/5.0K,gemini-4-neon:500.0K/2.0K"
    )
    assert AGENT_SESSION_PATTERN.match(trailer)

    rows = aggregate_agent_sessions(
        trailer + "\n",
        uncommitted_delta={
            "runtime": "antigravity",
            "model": "gemini-4-hydrogen",
            "tokens_in": 300_000,
            "tokens_out": 1_500,
            "model_tokens": {
                "gemini-4-hydrogen": (100_000, 500),
                "gemini-4-neon": (200_000, 1_000),
            },
            "decision_calls": 1,
            "decision_usd": 0.002,
        },
    )
    by_model = {r.model: r for r in rows}
    assert by_model["gemini-4-hydrogen"].tokens_in == 1_100_000
    assert by_model["gemini-4-hydrogen"].tokens_out == 5_500
    assert by_model["gemini-4-hydrogen"].includes_uncommitted is True
    assert by_model["gemini-4-hydrogen"].decision_calls == 1
    assert by_model["gemini-4-neon"].tokens_in == 700_000
    assert by_model["gemini-4-neon"].tokens_out == 3_000
    assert by_model["gemini-4-neon"].includes_uncommitted is True
    assert by_model["gemini-4-neon"].decision_calls == 0


def test_detect_changed_targets_extracts_services_packages_and_frontend() -> None:
    diff_files = [
        "services/bronze-service/src/main.py",
        "services/bronze-service/tests/test_main.py",
        "services/compute-service/app.py",
        "packages/portfolio-computation/portfolio_computation/calc.py",
        "packages/shared-types/python/models.py",
        "frontend/src/App.tsx",
        "frontend/src/index.css",
        "context/scripts/git/pr_metrics.py",
        "README.md",
        "services/README.md",
        "",
    ]

    targets = detect_changed_targets(diff_files)

    assert targets == [
        "frontend",
        "packages/portfolio-computation",
        "packages/shared-types",
        "services/bronze-service",
        "services/compute-service",
    ]


def test_collect_and_render_test_results_from_commits_and_artefacts(tmp_path: Path) -> None:
    artefacts_dir = tmp_path / "artefacts" / "test-results"
    unit_dir = artefacts_dir / "unit"
    unit_dir.mkdir(parents=True)
    (unit_dir / "bronze-service-results.txt").write_text(
        "services/bronze-service: 42 passed in 1.23s\n", encoding="utf-8"
    )
    (tmp_path / "packages" / "portfolio-computation").mkdir(parents=True)
    (tmp_path / "packages" / "portfolio-computation" / "pyproject.toml").write_text(
        '[project]\nname = "portfolio-computation"\n', encoding="utf-8"
    )
    (tmp_path / "frontend").mkdir(parents=True)
    (tmp_path / "frontend" / "package.json").write_text('{"name": "frontend"}\n', encoding="utf-8")

    log_text = (
        "feat(portfolio): add sharpe ratio helper\n\n"
        "Tests: packages/portfolio-computation 18 passed via pytest\n"
        "Agent-Session: tool=antigravity model=gemini-4-hydrogen tokens=10.0K/1.0K\n"
    )
    targets = ["frontend", "packages/portfolio-computation", "services/bronze-service"]

    evidence = collect_test_evidence(
        targets,
        log_text=log_text,
        artefacts_dir=artefacts_dir,
        repo_root=tmp_path,
    )
    by_target = {row.target: row for row in evidence}

    assert by_target["services/bronze-service"].verified is True
    assert any("bronze-service-results.txt" in item for item in by_target["services/bronze-service"].evidence)
    assert by_target["packages/portfolio-computation"].verified is True
    assert any("18 passed" in item for item in by_target["packages/portfolio-computation"].evidence)
    assert by_target["frontend"].verified is False
    assert by_target["frontend"].suggested_command == "yarn --cwd frontend test"

    section_md = render_test_results_section(evidence)
    assert section_md.startswith("## Test Results")
    assert "| `services/bronze-service` | Verified |" in section_md
    assert "| `packages/portfolio-computation` | Verified |" in section_md
    assert "| `frontend` | Missing |" in section_md
    assert "`yarn --cwd frontend test`" in section_md


def test_replace_test_results_section_inserts_before_test_plan_or_replaces_existing() -> None:
    body = (
        "## Summary\n\nSome summary.\n\n"
        "## Agent Metrics\n\n### Models & Tokens\n\n| Runtime |\n|---|\n\n"
        "## Test Plan\n\n- [ ] Check\n"
    )
    section_md = "## Test Results\n\n| Target | Status | Evidence | Command |\n|---|---|---|---|\n| `frontend` | Verified | commit: 5 passed | `yarn --cwd frontend test` |"
    inserted = replace_test_results_section(body, section_md)

    assert "## Test Results" in inserted
    assert inserted.index("## Test Results") < inserted.index("## Test Plan")

    updated_section = "## Test Results\n\n| Target | Status | Evidence | Command |\n|---|---|---|---|\n| `frontend` | Verified | commit: 9 passed | `yarn --cwd frontend test` |"
    replaced = replace_test_results_section(inserted, updated_section)
    assert replaced.count("## Test Results") == 1
    assert "9 passed" in replaced
    assert "5 passed" not in replaced


def test_format_untested_targets_hint_lists_targets_and_exact_commands(tmp_path: Path) -> None:
    (tmp_path / "services" / "compute-service").mkdir(parents=True)
    (tmp_path / "services" / "compute-service" / "pyproject.toml").write_text(
        '[project]\nname = "compute-service"\n', encoding="utf-8"
    )
    (tmp_path / "frontend").mkdir(parents=True)
    (tmp_path / "frontend" / "package.json").write_text('{"name": "frontend"}\n', encoding="utf-8")

    evidence = collect_test_evidence(
        ["services/compute-service", "frontend"],
        log_text="chore: wip without test evidence\n",
        artefacts_dir=tmp_path / "artefacts" / "test-results",
        repo_root=tmp_path,
    )
    hint = format_untested_targets_hint(evidence)

    assert hint is not None
    assert "services/compute-service" in hint
    assert "uv run --project services/compute-service pytest" in hint
    assert "frontend" in hint
    assert "yarn --cwd frontend test" in hint

    verified_evidence = collect_test_evidence(
        ["services/compute-service"],
        log_text="test(compute): 14 passed via uv run --project services/compute-service pytest\n",
        artefacts_dir=tmp_path / "artefacts" / "test-results",
        repo_root=tmp_path,
    )
    assert format_untested_targets_hint(verified_evidence) is None
