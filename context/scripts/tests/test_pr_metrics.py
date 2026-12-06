from __future__ import annotations

from context.scripts.git.pr_metrics import (
    aggregate_agent_sessions,
    aggregate_agent_tokens,
    parse_token_count,
    render_agents_and_tokens_section,
    render_models_and_tokens_section,
    render_rolled_up_trailer,
    replace_agents_and_tokens_section,
    replace_models_and_tokens_section,
    replace_rolled_up_trailer,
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
    rows = aggregate_agent_sessions(
        "Agent-Session: tool=antigravity model=gemini-4-hydrogen tokens=100.0K/1.0K\n"
    )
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
