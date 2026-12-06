from __future__ import annotations

from context.scripts.git.pr_metrics import (
    aggregate_agent_sessions,
    parse_token_count,
    render_models_and_tokens_section,
    replace_models_and_tokens_section,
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
