"""Tests for validation scripts."""

import json
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from context.scripts.validators import secrets as secrets_validator
from context.scripts.validators import supabase as supabase_validator
from context.scripts.validators.secrets import (
    main as secrets_main,
)
from context.scripts.validators.secrets import (
    scan_file_for_secrets,
)
from context.scripts.validators.subrepo_freshness import (
    check_subrepo_freshness,
    find_subrepos,
    query_upstream_head,
)
from context.scripts.validators.subrepo_freshness import (
    main as subrepo_freshness_main,
)
from context.scripts.validators.supabase import (
    check_migration_audit,
    check_supabase_imports,
)
from context.scripts.validators.supabase import (
    main as supabase_main,
)
from context.scripts.validators.tech_writing import (
    is_ears_requirement,
    validate_british_english,
    validate_requirements_file,
)
from context.scripts.validators.testing import (
    check_forbidden_mocks,
)
from context.scripts.validators.typescript_environment import (
    check_package_lock,
    check_tsconfig_strictness,
    check_workspaces,
)
from context.scripts.validators.ui_dev import (
    check_css_files,
    check_important,
    check_raw_hex,
)
from context.scripts.validators.ui_testing import (
    check_forbidden_ui_test_deps,
)
from context.scripts.validators.verify_typst_formatting import check_and_fix_file
from context.scripts.validators.workspace_conventions import (
    INTERRUPTION_BASE_FIELDS,
    INTERRUPTION_TYPE_FIELDS,
    REQUIRED_METRICS_FIELDS,
    VALID_INTERRUPTION_DECISIONS,
    VALID_INTERRUPTION_IMPACTS,
    VALID_INTERRUPTION_TYPES,
    VALID_METRICS_EVENTS,
    VALID_TOKEN_SOURCES,
    is_interruptions_log,
    validate_commit_message,
    validate_interruptions_entry,
    validate_interruptions_file,
    validate_metrics_entry,
    validate_metrics_file,
    validate_output_path,
    validate_output_paths,
)
from context.scripts.validators.workspace_conventions import (
    main as workspace_conventions_main,
)


class TestConventionalCommits:
    """Tests for conventional commit validator."""

    def test_valid_commit(self, valid_commit):
        """Test that valid commit passes validation."""
        msg = valid_commit.read_text()
        is_valid, error = validate_commit_message(msg)
        assert is_valid, f"Expected valid commit to pass: {error}"
        assert error == ""

    def test_invalid_no_scope(self, invalid_commit_no_scope):
        """Test that commit without scope fails validation."""
        msg = invalid_commit_no_scope.read_text()
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "Invalid subject line" in error

    def test_invalid_too_long(self, invalid_commit_too_long):
        """Test that commit over 72 chars fails validation."""
        msg = invalid_commit_too_long.read_text()
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "too long" in error

    def test_invalid_no_body(self, invalid_commit_no_body):
        """Test that a commit without an explanatory body fails validation."""
        msg = invalid_commit_no_body.read_text()
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "body" in error.lower()

    def test_invalid_past_tense(self, invalid_commit_past_tense):
        """Test that past tense description fails validation."""
        msg = invalid_commit_past_tense.read_text()
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "imperative mood" in error

    def test_valid_with_agent_session(self, valid_commit_with_agent_session):
        """Test that agent session metadata is validated."""
        msg = valid_commit_with_agent_session.read_text()
        is_valid, error = validate_commit_message(msg)
        assert is_valid, f"Expected valid agent commit to pass: {error}"

    def test_merge_commit_allowed(self, merge_commit):
        """Test that merge commits don't require validation."""
        # Note: Main script skips merge commits, so we test the detection
        msg = merge_commit.read_text()
        assert msg.startswith("Merge ")

    def test_empty_commit_fails(self):
        """Test that empty commit message fails."""
        is_valid, error = validate_commit_message("")
        assert not is_valid
        # Empty string still fails validation, error message indicates invalid format
        assert "Invalid subject line" in error or "Empty" in error

    def test_invalid_type(self):
        """Test that invalid commit type fails."""
        msg = "invalid(scope): description"
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "Invalid subject line" in error

    def test_invalid_scope_uppercase(self):
        """Test that uppercase scope fails."""
        msg = "feat(DataService): add feature"
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "Invalid subject line" in error

    def test_coauthor_format(self):
        """Test Co-Authored-By format validation."""
        msg = """feat(test): valid subject

Co-Authored-By: Invalid Format"""
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "Co-Authored-By format" in error

    def test_agent_session_requires_coauthor(self):
        """Test that Agent-Session requires Co-Authored-By."""
        msg = """feat(test): valid subject

Agent-Session: tool=cursor model=sonnet agents=python-coder duration=5m tokens=1K/2K"""
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "require Co-Authored-By" in error

    def test_agent_session_tokens_mega_suffix(self):
        """prepare-commit-msg formats >=1M token counts with an M suffix."""
        msg = """feat(test): valid subject

Implements the endpoint under test.

Agent-Session: tool=cursor model=sonnet agents=python-coder tokens=3.59M/7.4K
Co-Authored-By: Agent <a@b.c>"""
        is_valid, error = validate_commit_message(msg)
        assert is_valid, f"expected M token suffix to pass: {error}"

    def test_agent_session_tokens_lowercase_suffix(self):
        """Lowercase k/m token suffixes are accepted."""
        msg = """feat(test): valid subject

Implements the endpoint under test.

Agent-Session: tool=cursor model=sonnet agents=python-coder tokens=1m/2k
Co-Authored-By: Agent <a@b.c>"""
        is_valid, error = validate_commit_message(msg)
        assert is_valid, f"expected lowercase token suffixes to pass: {error}"

    def test_agent_session_hook_appended_form(self):
        """prepare-commit-msg appends tool=/model=/tokens= when the author omits them."""
        msg = """feat(test): valid subject

Implements the endpoint under test.

Agent-Session: agents=python-coder dispatch=human interactions=2 approvals=0 tool=cursor model=sonnet tokens=35.01M/47.2K
Co-Authored-By: Agent <a@b.c>"""
        is_valid, error = validate_commit_message(msg)
        assert is_valid, f"expected hook-appended trailer to pass: {error}"

    def test_agent_session_malformed_tokens_fails(self):
        """A tokens= value without the in/out slash is still rejected."""
        msg = """feat(test): valid subject

Agent-Session: tool=cursor model=sonnet agents=python-coder tokens=35M
Co-Authored-By: Agent <a@b.c>"""
        is_valid, error = validate_commit_message(msg)
        assert not is_valid
        assert "Invalid Agent-Session format" in error


class TestAgentSessionCorroboration:
    """Tests for runtime-telemetry corroboration of Agent-Session tool=/model=.

    Framework tools (cline, claude-code, antigravity, copilot, codex, ...) must be
    corroborated by an active runtime session; unknown third-party tools (e.g.
    cursor) are not adjudicated.
    """

    def _cline_session_for_repo(self, root: Path, session_id: str, repo: str, model: str):
        sdir = root / "sessions" / session_id
        sdir.mkdir(parents=True)
        (sdir / f"{session_id}.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "session_id": session_id,
                    "provider": "openrouter",
                    "model": model,
                    "cwd": repo,
                    "workspace_root": repo,
                    "metadata": {},
                }
            )
        )
        (sdir / f"{session_id}.messages.json").write_text(json.dumps([]))

    @staticmethod
    def _agent_commit(tool: str, model: str) -> str:
        return (
            f"feat(test): subject\n\n"
            f"Implements the feature under test.\n\n"
            f"Agent-Session: tool={tool} model={model} agents=python-coder\n\n"
            f"Co-Authored-By: Agent <a@b.c>"
        )

    def test_model_corroborated_for_cline(self, tmp_path, monkeypatch):
        """A cline session matching the runtime reports the declared model: valid."""
        monkeypatch.setenv("CLINE_DATA_DIR", str(tmp_path / "cline"))
        self._cline_session_for_repo(tmp_path / "cline", "sess1", str(tmp_path), "deepseek/test-model")
        is_valid, error = validate_commit_message(self._agent_commit("cline", "test-model"), repo_root=str(tmp_path))
        assert is_valid, f"expected corroborated model to pass: {error}"

    def test_model_contradicting_runtime_fails(self, tmp_path, monkeypatch):
        """A model that contradicts the runtime session is rejected."""
        monkeypatch.setenv("CLINE_DATA_DIR", str(tmp_path / "cline"))
        self._cline_session_for_repo(tmp_path / "cline", "sess1", str(tmp_path), "deepseek/test-model")
        is_valid, error = validate_commit_message(self._agent_commit("cline", "sonnet"), repo_root=str(tmp_path))
        assert not is_valid
        assert "contradicts runtime telemetry" in error

    def test_unconfirmable_model_fails(self, tmp_path, monkeypatch):
        """A model the runtime cannot corroborate (no session) is rejected."""
        monkeypatch.setenv("CLINE_DATA_DIR", str(tmp_path / "empty-cline"))
        is_valid, error = validate_commit_message(self._agent_commit("cline", "test-model"), repo_root=str(tmp_path))
        assert not is_valid
        assert "cannot be corroborated" in error

    def test_third_party_tool_not_adjudicated(self):
        """Unknown tool names without a canonical telemetry store are allowed."""
        is_valid, error = validate_commit_message(self._agent_commit("cursor", "sonnet"))
        assert is_valid, f"third-party tool should not be adjudicated: {error}"

    def test_agent_session_allows_est_field(self):
        """Agent-Session accepts optional est=<range> in both canonical and hook-appended forms."""
        hook_msg = (
            "chore(repo): subject\n\n"
            "Explanatory body.\n\n"
            "Tasks: CLEAN-001\n"
            "Agent-Session: agents=orchestrator dispatch=human tool=cursor model=sonnet effort=medium est=15-25k\n\n"
            "Co-Authored-By: Cursor <cursor@cursor.com>"
        )
        is_valid, error = validate_commit_message(hook_msg)
        assert is_valid, f"expected est= hook-appended trailer to pass: {error}"

        canon_msg = (
            "chore(repo): subject\n\n"
            "Explanatory body.\n\n"
            "Tasks: CLEAN-001\n"
            "Agent-Session: tool=cursor model=sonnet agents=orchestrator tokens=10K/2K est=15-25k\n\n"
            "Co-Authored-By: Cursor <cursor@cursor.com>"
        )
        is_valid, error = validate_commit_message(canon_msg)
        assert is_valid, f"expected est= canonical trailer to pass: {error}"

    def test_agent_session_allows_est_before_tokens_in_hook_appended_form(
        self, tmp_path, monkeypatch
    ):
        """prepare-commit-msg emits est= after effort= and before tokens=."""
        from types import SimpleNamespace

        from context.scripts.validators import workspace_conventions as wc

        class _AntigravityExtractor:
            def is_available(self):
                return True

            def extract_delta(self, repo_root, watermark):
                return SimpleNamespace(
                    error=None,
                    model="gemini-4-helium",
                    model_tokens={"gemini-4-helium": (5_540_000, 8_000)},
                )

        fake_mod = SimpleNamespace(
            EXTRACTORS={"antigravity": _AntigravityExtractor},
            short_model=lambda m: m.rsplit("/", 1)[-1] if m else None,
        )
        monkeypatch.setattr(wc, "_load_runtime_telemetry", lambda: fake_mod)

        msg = (
            "chore(repo): subject\n\n"
            "Explanatory body.\n\n"
            "Tasks: CLEAN-001\n"
            "Agent-Session: agents=orchestrator,functional-tester dispatch=orchestrator tool=antigravity model=gemini-4-helium effort=medium est=20-30k tokens=5.54M/8.0K model-tokens=gemini-4-helium:5.54M/8.0K\n\n"
            "Co-Authored-By: Antigravity <antigravity@google.com>"
        )
        is_valid, error = validate_commit_message(msg, repo_root=str(tmp_path))
        assert is_valid, f"expected est= before tokens= to pass: {error}"

    def test_model_corroborated_via_model_tokens_after_switch(self, tmp_path, monkeypatch):
        """A model present in model_tokens passes even when result.model switched later."""
        from types import SimpleNamespace

        from context.scripts.validators import workspace_conventions as wc

        class _MultiModelExtractor:
            def is_available(self):
                return True

            def extract_delta(self, repo_root, watermark):
                return SimpleNamespace(
                    error=None,
                    model="gemini-4-helium",
                    model_tokens={"gemini-4-hydrogen": (100, 20), "gemini-4-helium": (50, 10)},
                )

        fake_mod = SimpleNamespace(
            EXTRACTORS={"antigravity": _MultiModelExtractor},
            short_model=lambda m: m.rsplit("/", 1)[-1] if m else None,
        )
        monkeypatch.setattr(wc, "_load_runtime_telemetry", lambda: fake_mod)

        is_valid, error = validate_commit_message(
            self._agent_commit("antigravity", "gemini-4-hydrogen"),
            repo_root=str(tmp_path),
        )
        assert is_valid, f"expected model in model_tokens to pass: {error}"

        is_valid, error = validate_commit_message(
            self._agent_commit("antigravity", "fake-model"),
            repo_root=str(tmp_path),
        )
        assert not is_valid
        assert "contradicts runtime telemetry" in error


class TestEARSNotation:
    """Tests for EARS notation validator."""

    def test_valid_requirements(self, valid_requirements):
        """Test that valid EARS requirements pass."""
        errors = validate_requirements_file(valid_requirements)
        assert len(errors) == 0, f"Expected no errors, got: {errors}"

    def test_invalid_requirements(self, invalid_requirements):
        """Test that invalid requirements fail."""
        errors = validate_requirements_file(invalid_requirements)
        assert len(errors) > 0
        assert any("EARS notation" in error for error in errors)

    def test_ubiquitous_pattern(self):
        """Test ubiquitous EARS pattern recognition."""
        assert is_ears_requirement("THE system SHALL fetch data")
        assert is_ears_requirement("the system shall fetch data")  # case insensitive

    def test_event_pattern(self):
        """Test event-driven EARS pattern."""
        assert is_ears_requirement("WHEN user clicks button, THE system SHALL save data")

    def test_state_pattern(self):
        """Test state-driven EARS pattern."""
        assert is_ears_requirement("WHILE offline, THE system SHALL use cached data")

    def test_optional_pattern(self):
        """Test optional EARS pattern."""
        assert is_ears_requirement("IF user is admin, THE system SHALL show controls")

    def test_forbidden_pattern(self):
        """Test forbidden EARS pattern."""
        assert is_ears_requirement("THE system SHALL NOT store passwords in plain text")

    def test_complex_pattern(self):
        """Test complex EARS pattern."""
        assert is_ears_requirement("WHEN user requests data, IF cache is stale, THE system SHALL fetch from API")

    def test_non_ears_requirement(self):
        """Test that non-EARS text is not matched."""
        assert not is_ears_requirement("The system should do something")
        assert not is_ears_requirement("Users must be able to view data")

    def test_code_blocks_ignored(self, tmp_path):
        """Test that code blocks are ignored."""
        req_file = tmp_path / "test.md"
        req_file.write_text("""# Requirements

```python
# This shall not be validated
system.shall_do_something()
```

THE system SHALL validate requirements.
""")
        errors = validate_requirements_file(req_file)
        assert len(errors) == 0


class TestBritishEnglish:
    """Tests for British English validator."""

    def test_valid_british_english(self, valid_british_english):
        """Test that British English passes validation."""
        violations = validate_british_english(valid_british_english)
        assert len(violations) == 0, f"Expected no violations, got: {violations}"

    def test_invalid_american_english(self, invalid_british_english):
        """Test that American English fails validation."""
        violations = validate_british_english(invalid_british_english)
        assert len(violations) > 0
        # Should catch: color, behavior, organize, center, license
        assert len(violations) >= 4

    def test_color_vs_colour(self):
        """Test color/colour detection."""
        # Create temp file with American spelling
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("The color is red\n")
            f.flush()
            violations = validate_british_english(Path(f.name))
            assert len(violations) > 0
            assert any("colour" in v for v in violations)
            Path(f.name).unlink()

    def test_behavior_vs_behaviour(self):
        """Test behavior/behaviour detection."""
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("The behavior is normal\n")
            f.flush()
            violations = validate_british_english(Path(f.name))
            assert len(violations) > 0
            assert any("behaviour" in v for v in violations)
            Path(f.name).unlink()

    def test_organize_vs_organise(self):
        """Test organize/organise detection."""
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
            f.write("Users can organize their files\n")
            f.flush()
            violations = validate_british_english(Path(f.name))
            assert len(violations) > 0
            assert any("organise" in v for v in violations)
            Path(f.name).unlink()

    def test_code_blocks_ignored(self, tmp_path):
        """Test that code blocks are ignored."""
        test_file = tmp_path / "test.md"
        test_file.write_text("""# Documentation

```python
# color = "red"  # This should be ignored
print("color")
```

The colour is red.
""")
        violations = validate_british_english(test_file)
        assert len(violations) == 0

    def test_inline_code_ignored(self, tmp_path):
        """Test that inline code is ignored."""
        test_file = tmp_path / "test.md"
        test_file.write_text("Use the `color` parameter.\n\nThe colour is red.")
        violations = validate_british_english(test_file)
        # Should only catch "color" if not in inline code
        # Current implementation checks for backticks in line
        assert len(violations) == 0  # Line has backticks, so skipped


class TestMetricsLogging:
    """Tests for metrics logging validator."""

    def test_valid_metrics(self, valid_metrics):
        """Test that valid metrics pass validation."""
        errors = validate_metrics_file(valid_metrics)
        assert len(errors) == 0, f"Expected no errors, got: {errors}"

    def test_invalid_metrics(self, invalid_metrics):
        """Test that invalid metrics fail validation."""
        errors = validate_metrics_file(invalid_metrics)
        assert len(errors) > 0

    def test_metrics_log_location_under_build(self):
        """Test that metrics logs are build records at artefacts/build/metrics/."""
        assert validate_output_path("artefacts/build/metrics/session-log.jsonl") == []

    def test_metrics_log_requires_jsonl_suffix(self):
        """Test that output path validation requires a .jsonl metrics log."""
        errors = validate_output_path("artefacts/build/metrics/session-log.log")
        assert any(".jsonl" in e for e in errors)

    def test_metrics_log_rejects_repository_root(self):
        """Test that a repository-root metrics/ directory is rejected."""
        errors = validate_output_path("metrics/session-log.jsonl")
        assert any("artefacts/build/metrics/" in e for e in errors)

    def test_missing_required_field(self):
        """Test that missing required field is caught."""
        entry = {
            "ts": "2025-01-28T09:00:00Z",
            "task": "TEST-001",
            # Missing 'agent', 'event', 'tokens'
        }
        errors = validate_metrics_entry(entry, 1)
        assert len(errors) >= 3  # Should catch all missing fields
        assert any("agent" in e for e in errors)
        assert any("event" in e for e in errors)
        assert any("tokens" in e for e in errors)

    def test_invalid_timestamp(self):
        """Test that invalid timestamp format is caught."""
        entry = {
            "ts": "2025-01-28",  # Missing time and timezone
            "task": "TEST-001",
            "agent": "test-agent",
            "event": "start",
            "tokens": {"in": 100, "out": 50, "source": "api_response"},
        }
        errors = validate_metrics_entry(entry, 1)
        assert len(errors) > 0
        assert any("timestamp" in e.lower() for e in errors)

    def test_invalid_event(self):
        """Test that invalid event type is caught."""
        entry = {
            "ts": "2025-01-28T09:00:00Z",
            "task": "TEST-001",
            "agent": "test-agent",
            "event": "invalid-event",
            "tokens": {"in": 100, "out": 50, "source": "api_response"},
        }
        errors = validate_metrics_entry(entry, 1)
        assert len(errors) > 0
        assert any("event" in e.lower() for e in errors)

    def test_invalid_token_source(self):
        """Test that invalid token source is caught."""
        entry = {
            "ts": "2025-01-28T09:00:00Z",
            "task": "TEST-001",
            "agent": "test-agent",
            "event": "start",
            "tokens": {"in": 100, "out": 50, "source": "invalid"},
        }
        errors = validate_metrics_entry(entry, 1)
        assert len(errors) > 0
        assert any("source" in e.lower() for e in errors)

    def test_missing_tokens_fields(self):
        """Test that missing token fields are caught."""
        entry = {
            "ts": "2025-01-28T09:00:00Z",
            "task": "TEST-001",
            "agent": "test-agent",
            "event": "start",
            "tokens": {"source": "api_response"},  # Missing 'in' and 'out'
        }
        errors = validate_metrics_entry(entry, 1)
        assert len(errors) > 0
        assert any("'in' and 'out'" in e for e in errors)

    def test_handoff_requires_to_field(self):
        """Test that handoff event requires 'to' field."""
        entry = {
            "ts": "2025-01-28T09:00:00Z",
            "task": "TEST-001",
            "agent": "test-agent",
            "event": "handoff",
            # Missing 'to' field
            "tokens": {"in": 100, "out": 50, "source": "api_response"},
        }
        errors = validate_metrics_entry(entry, 1)
        assert len(errors) > 0
        assert any("'to' field" in e for e in errors)

    def test_empty_file_valid(self, tmp_path):
        """Test that empty metrics file is valid."""
        empty_file = tmp_path / "metrics" / "empty.jsonl"
        empty_file.parent.mkdir(exist_ok=True)
        empty_file.write_text("")
        errors = validate_metrics_file(empty_file)
        assert len(errors) == 0

    def test_invalid_json(self, tmp_path):
        """Test that invalid JSON is caught."""
        bad_file = tmp_path / "metrics" / "bad.jsonl"
        bad_file.parent.mkdir(exist_ok=True)
        bad_file.write_text("not valid json\n")
        errors = validate_metrics_file(bad_file)
        assert len(errors) > 0
        assert any("Invalid JSON" in e for e in errors)


class TestInterruptionsLogging:
    """Tests for interruption log validator (logging-template.md § Interruption Log)."""

    @staticmethod
    def _question(**overrides):
        entry = {
            "id": "a1f3",
            "ts": "2026-10-23T14:05:11Z",
            "agent": "python-coder",
            "task_id": "TASK-004",
            "type": "question",
            "question": "Which schema applies to the audit fields?",
            "blocker": "AC-2 cannot be met without it",
            "answered_by": "orchestrator",
            "resolution": "Use the schema in logging-template.md",
        }
        entry.update(overrides)
        return entry

    def test_valid_interruptions(self, valid_interruptions):
        """Test that a valid per-task log passes validation."""
        errors = validate_interruptions_file(valid_interruptions)
        assert errors == [], f"Expected no errors, got: {errors}"

    def test_invalid_interruptions(self, invalid_interruptions):
        """Test that a malformed log fails validation."""
        errors = validate_interruptions_file(invalid_interruptions)
        assert len(errors) > 0

    def test_missing_required_field(self):
        """Test that a missing base field is caught."""
        entry = self._question()
        del entry["task_id"]
        errors = validate_interruptions_entry(entry, 1)
        assert any("task_id" in e for e in errors)

    def test_null_outcome_fields_allowed(self):
        """Test that unresolved outcome fields may be null (log-at-blocking moment)."""
        entry = self._question(answered_by=None, resolution=None)
        assert validate_interruptions_entry(entry, 1) == []

    def test_invalid_type(self):
        """Test that an unknown record type is caught."""
        entry = self._question(type="approval")
        errors = validate_interruptions_entry(entry, 1)
        assert any("Invalid type" in e for e in errors)

    def test_invalid_timestamp(self):
        """Test that a non-UTC or non-ISO timestamp is caught."""
        entry = self._question(ts="2026-10-23 14:05:11")
        errors = validate_interruptions_entry(entry, 1)
        assert any("timestamp" in e.lower() for e in errors)

    def test_agent_at_prefix_rejected(self):
        """Test that the agent name must be recorded without '@'."""
        entry = self._question(agent="@python-coder")
        errors = validate_interruptions_entry(entry, 1)
        assert any("without '@'" in e for e in errors)

    def test_invalid_decision(self):
        """Test that a tool_approval decision must be approved or denied."""
        entry = {
            "id": "b7c2",
            "ts": "2026-10-23T14:05:19Z",
            "agent": "python-coder",
            "task_id": "TASK-004",
            "type": "tool_approval",
            "tool": "supabase",
            "action": "db push --linked",
            "decision": "maybe",
            "decision_by": "user",
        }
        errors = validate_interruptions_entry(entry, 1)
        assert any("Invalid decision" in e for e in errors)

    def test_invalid_impact(self):
        """Test that escalation impact is one of high, medium, low."""
        entry = {
            "id": "c9d4",
            "ts": "2026-10-23T15:01:02Z",
            "agent": "solution-architect",
            "task_id": "TASK-004",
            "type": "escalation",
            "impact": "critical",
            "escalated_to": "human",
            "options": ["frontmatter-only", "body-table"],
            "resolution": "frontmatter-only",
            "decided_by": "human",
        }
        errors = validate_interruptions_entry(entry, 1)
        assert any("Invalid impact" in e for e in errors)

    def test_options_must_be_array(self):
        """Test that escalation options must be a non-empty array."""
        entry = {
            "id": "c9d4",
            "ts": "2026-10-23T15:01:02Z",
            "agent": "solution-architect",
            "task_id": "TASK-004",
            "type": "escalation",
            "impact": "high",
            "escalated_to": "human",
            "options": "frontmatter-only",
            "resolution": "frontmatter-only",
            "decided_by": "human",
        }
        errors = validate_interruptions_entry(entry, 1)
        assert any("'options'" in e for e in errors)

    def test_mixed_tasks_rejected(self, tmp_path):
        """Test that a log may not mix records from different tasks."""
        log = tmp_path / "TASK-004.jsonl"
        log.write_text(
            json.dumps(self._question()) + "\n" + json.dumps(self._question(id="a1f4", task_id="TASK-005")) + "\n"
        )
        errors = validate_interruptions_file(log)
        assert any("multiple tasks" in e for e in errors)

    def test_legacy_filename_rejected(self, tmp_path):
        """Test that per-agent/per-timestamp log names are rejected as drift."""
        legacy = tmp_path / "python-coder-TASK-004-20261023T140511Z.jsonl"
        legacy.write_text(json.dumps(self._question()) + "\n")
        errors = validate_interruptions_file(legacy)
        assert any("one rolling log per task" in e for e in errors)

    def test_duplicate_ids_rejected(self, tmp_path):
        """Test that record ids must be unique within a log."""
        log = tmp_path / "TASK-004.jsonl"
        log.write_text(json.dumps(self._question()) + "\n" + json.dumps(self._question()) + "\n")
        errors = validate_interruptions_file(log)
        assert any("Duplicate record id" in e for e in errors)

    def test_resolution_ref_must_resolve(self, tmp_path):
        """Test that a resolution record must reference an existing record id."""
        log = tmp_path / "TASK-004.jsonl"
        log.write_text(
            json.dumps(self._question())
            + "\n"
            + json.dumps(
                {
                    "id": "d5e6",
                    "ts": "2026-10-23T15:10:00Z",
                    "agent": "python-coder",
                    "task_id": "TASK-004",
                    "type": "resolution",
                    "ref": "zzzz",
                    "resolution": "Use the schema in logging-template.md",
                    "decided_by": "orchestrator",
                }
            )
            + "\n"
        )
        errors = validate_interruptions_file(log)
        assert any("does not match any record id" in e for e in errors)

    def test_resolution_record_resolves(self, tmp_path):
        """Test that a resolution record referencing a real id passes."""
        log = tmp_path / "TASK-004.jsonl"
        log.write_text(
            json.dumps(self._question(answered_by=None, resolution=None))
            + "\n"
            + json.dumps(
                {
                    "id": "d5e6",
                    "ts": "2026-10-23T15:10:00Z",
                    "agent": "python-coder",
                    "task_id": "TASK-004",
                    "type": "resolution",
                    "ref": "a1f3",
                    "resolution": "Use the schema in logging-template.md",
                    "decided_by": "orchestrator",
                }
            )
            + "\n"
        )
        assert validate_interruptions_file(log) == []

    def test_empty_file_valid(self, tmp_path):
        """Test that an empty log is valid."""
        log = tmp_path / "TASK-004.jsonl"
        log.write_text("")
        assert validate_interruptions_file(log) == []

    def test_invalid_json(self, tmp_path):
        """Test that invalid JSON is caught."""
        log = tmp_path / "TASK-004.jsonl"
        log.write_text("not valid json\n")
        errors = validate_interruptions_file(log)
        assert any("Invalid JSON" in e for e in errors)

    def test_interruptions_path_detection(self):
        """Test that only artefacts/build/interruptions/ paths route to this validator."""
        assert is_interruptions_log("artefacts/build/interruptions/TASK-004.jsonl")
        assert not is_interruptions_log("artefacts/build/interruptions/nested/TASK-004.jsonl")
        assert not is_interruptions_log("artefacts/build/metrics/session-log.jsonl")

    def test_interruption_log_requires_jsonl_suffix(self):
        """Test that output path validation requires a .jsonl interruption log."""
        assert validate_output_path("artefacts/build/interruptions/TASK-004.jsonl") == []
        errors = validate_output_path("artefacts/build/interruptions/TASK-004.log")
        assert any(".jsonl" in e for e in errors)

    def test_main_auto_detects_interruptions_log(self, tmp_path, monkeypatch, capsys):
        """Test that a bare interruption log path routes to the interruption validator."""
        log_dir = tmp_path / "artefacts" / "build" / "interruptions"
        log_dir.mkdir(parents=True)
        log = log_dir / "TASK-004.jsonl"
        log.write_text(json.dumps(self._question()) + "\n")

        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(sys, "argv", ["workspace_conventions.py", str(log)])

        assert workspace_conventions_main() == 0
        assert "interruption logging format" in capsys.readouterr().out

    def test_main_auto_detects_metrics_log(self, tmp_path, monkeypatch, capsys):
        """Test that a bare metrics path still routes to the metrics validator."""
        metrics_dir = tmp_path / "artefacts" / "build" / "metrics"
        metrics_dir.mkdir(parents=True)
        log = metrics_dir / "session-log.jsonl"
        log.write_text(
            json.dumps(
                {
                    "ts": "2025-01-28T09:00:00Z",
                    "task": "DS-001",
                    "agent": "python-coder",
                    "event": "start",
                    "tokens": {"in": 1200, "out": 450, "source": "api_response"},
                }
            )
            + "\n"
        )

        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(sys, "argv", ["workspace_conventions.py", str(log)])

        assert workspace_conventions_main() == 0
        assert "metrics logging format" in capsys.readouterr().out


class TestTypstFormatting:
    """Tests for Typst markdown formatting validator."""

    def test_valid_formatting(self, tmp_path):
        """Test that well-formatted markdown passes."""
        md_file = tmp_path / "valid.md"
        md_file.write_text(
            "# Title\n\n"
            "## Table of Contents\n\n"
            "---\n\n"
            "## Section One\n\n"
            "Some text here.\n\n"
            "```mermaid\ngraph TD\nA --> B\n```\n\n\n"
            "---\n\n"
            "## Section Two\n"
        )
        errors = check_and_fix_file(md_file, fix=False)
        assert len(errors) == 0

    def test_mermaid_insufficient_blank_lines(self, tmp_path):
        """Test that mermaid fence without 2 trailing blanks fails and can be fixed."""
        md_file = tmp_path / "mermaid_bad.md"
        md_file.write_text(
            "# Title\n\n---\n\n## Diagrams\n\n```mermaid\ngraph TD\nA --> B\n```\nNext paragraph without blank lines.\n"
        )
        errors = check_and_fix_file(md_file, fix=False)
        assert len(errors) == 1
        assert "Mermaid diagram fence must be followed by at least 2 blank lines" in errors[0]

        # Fix and re-check
        check_and_fix_file(md_file, fix=True)
        errors_after = check_and_fix_file(md_file, fix=False)
        assert len(errors_after) == 0
        content = md_file.read_text()
        assert "```\n\n\nNext paragraph" in content

    def test_section_heading_without_separator(self, tmp_path):
        """Test that level 2 heading without --- separator fails and can be fixed."""
        md_file = tmp_path / "heading_bad.md"
        md_file.write_text("# Title\n\n## Section Without Rule\n\nSome content.\n")
        errors = check_and_fix_file(md_file, fix=False)
        assert len(errors) == 1
        assert "must be preceded by '---' horizontal rule" in errors[0]

        # Fix and re-check
        check_and_fix_file(md_file, fix=True)
        errors_after = check_and_fix_file(md_file, fix=False)
        assert len(errors_after) == 0
        content = md_file.read_text()
        assert "---\n\n## Section Without Rule" in content

    def test_typst_skip_blocks_ignored(self, tmp_path):
        """Test that headings inside typst-skip blocks are not flagged."""
        md_file = tmp_path / "skipped.md"
        md_file.write_text("# Title\n\n<!-- typst-skip-start -->\n## Skipped Heading\n<!-- typst-skip-end -->\n")
        errors = check_and_fix_file(md_file, fix=False)
        assert len(errors) == 0

    def test_headings_in_code_blocks_ignored(self, tmp_path):
        """Test that headings inside code blocks are not flagged."""
        md_file = tmp_path / "code_block.md"
        md_file.write_text(
            "# Title\n\n"
            "---\n\n"
            "## Real Heading\n\n"
            "```yaml\n"
            "## Heading In Code\n"
            "key: value\n"
            "```\n\n\n"
            "---\n\n"
            "## Another Heading\n"
        )
        errors = check_and_fix_file(md_file, fix=False)
        assert len(errors) == 0


class TestWorkspaceOutputLocations:
    """Tests for workspace output locations validator."""

    def test_valid_output_paths(self):
        """Test valid directory structure and file naming."""
        paths = [
            "artefacts/build/tasks.md",
            "artefacts/architecture/architecture.md",
            "artefacts/test-results/v2-001-results.txt",
            "services/auth/tests/test_auth.py",
        ]
        errors = validate_output_paths(paths)
        assert len(errors) == 0

    def test_invalid_artefact_subdir(self):
        """Test invalid artefact subdirectory."""
        paths = ["artefacts/invalid_sub/tasks.md"]
        errors = validate_output_paths(paths)
        assert len(errors) > 0
        assert "Invalid artefact subdirectory" in errors[0]

    def test_invalid_test_result_name(self):
        """Test test result not following convention."""
        paths = ["artefacts/test-results/bad_results.md"]
        errors = validate_output_paths(paths)
        assert len(errors) > 0
        assert "v2-{task-id}-results.txt" in errors[0]


class TestUIDev:
    """Tests for UI development invariants validator."""

    def test_important_forbidden(self, tmp_path):
        """Test that !important is flagged."""
        p = tmp_path / "Component.tsx"
        content = "const styles = { color: 'red !important' };"
        violations = check_important(p, content)
        assert len(violations) > 0
        assert "!important" in violations[0][1]

    def test_raw_hex_forbidden(self, tmp_path):
        """Test that raw hex colours are flagged."""
        p = tmp_path / "Button.tsx"
        content = '<button className="bg-[#1a2b3c]">Click</button>'
        violations = check_raw_hex(p, content)
        assert len(violations) > 0
        assert "raw hex colour" in violations[0][1]

    def test_css_files_restriction(self, tmp_path):
        """Test that multiple/scoped CSS files are flagged."""
        css_dir = tmp_path / "frontend" / "src"
        css_dir.mkdir(parents=True)
        (css_dir / "index.css").write_text("/* main */")
        (css_dir / "Button.css").write_text("/* scoped */")
        violations = check_css_files(css_dir)
        assert len(violations) == 1
        assert "component-scoped CSS/SCSS" in violations[0]


class TestSupabase:
    """Tests for Supabase invariants validator."""

    def test_supabase_import_outside_database_service(self, tmp_path):
        """Test that importing supabase in app code is flagged."""
        app_file = tmp_path / "services" / "billing" / "charge.py"
        app_file.parent.mkdir(parents=True)
        app_file.write_text("import supabase\nclient = supabase.create_client()")
        violations = check_supabase_imports([app_file])
        assert len(violations) == 1
        assert "imported outside database service" in violations[0]

    def test_supabase_import_inside_database_service_allowed(self, tmp_path):
        """Test that importing supabase inside database service is allowed."""
        db_file = tmp_path / "services" / "database_service" / "client.py"
        db_file.parent.mkdir(parents=True)
        db_file.write_text("import supabase\nclient = supabase.create_client()")
        violations = check_supabase_imports([db_file])
        assert len(violations) == 0

    def test_migration_audit_row_required(self, tmp_path):
        """Test that migration SQL requires audit row insert."""
        migration_file = tmp_path / "supabase" / "migrations" / "20260915_init.sql"
        migration_file.parent.mkdir(parents=True)
        migration_file.write_text("CREATE TABLE users (id serial primary key);")
        violations = check_migration_audit([migration_file])
        assert len(violations) == 1
        assert "schema_migrations" in violations[0]

        # Add audit row
        migration_file.write_text(
            "CREATE TABLE users (id serial primary key);\n"
            "INSERT INTO schema_migrations (migration_file, applied_at) VALUES ('20260915_init.sql', now());"
        )
        violations_after = check_migration_audit([migration_file])
        assert len(violations_after) == 0

    def test_supabase_validator_should_enforce_postgres_import_boundary_when_db_platform_is_postgres(
        self, tmp_path, monkeypatch
    ):
        """Postgres mode enforces direct DB driver import boundary across allowed/disallowed dirs."""
        # Given .agent-targets declaring db-platform=postgres and files importing DB drivers
        (tmp_path / ".agent-targets").write_text("db-platform=postgres\n")
        monkeypatch.chdir(tmp_path)
        if hasattr(supabase_validator, "REPO_ROOT"):
            monkeypatch.setattr(supabase_validator, "REPO_ROOT", tmp_path)

        disallowed_imports = [
            "import psycopg\n",
            "import psycopg2\n",
            "import asyncpg\n",
            "import sqlalchemy\n",
            "import supabase\n",
        ]
        allowed_dirs = [
            "services/database_service",
            "services/mq_service",
            "database",
            "stores",
            "migrations",
            "alembic",
        ]

        # When running the validator on disallowed app code and allowed persistence dirs
        disallowed_codes = []
        for idx, stmt in enumerate(disallowed_imports):
            app_file = tmp_path / "services" / "billing" / f"handler_{idx}.py"
            app_file.parent.mkdir(parents=True, exist_ok=True)
            app_file.write_text(stmt)
            monkeypatch.setattr(sys, "argv", ["supabase.py", str(app_file)])
            disallowed_codes.append((stmt.strip(), supabase_main()))

        allowed_codes = []
        for dir_rel in allowed_dirs:
            db_file = tmp_path / dir_rel / "client.py"
            db_file.parent.mkdir(parents=True, exist_ok=True)
            db_file.write_text("import psycopg\nimport asyncpg\nimport sqlalchemy\n")
            monkeypatch.setattr(sys, "argv", ["supabase.py", str(db_file)])
            allowed_codes.append((dir_rel, supabase_main()))

        # Then disallowed files exit 1 and allowed persistence directories exit 0
        assert all(code == 1 for _, code in disallowed_codes), (
            f"Expected exit code 1 for disallowed imports, got: {disallowed_codes}"
        )
        assert all(code == 0 for _, code in allowed_codes), (
            f"Expected exit code 0 for allowed directories, got: {allowed_codes}"
        )

    def test_supabase_validator_should_skip_schema_migrations_audit_when_db_platform_is_postgres(
        self, tmp_path, monkeypatch
    ):
        """Postgres mode skips Supabase-only schema_migrations SQL audit; supabase mode enforces it."""
        # Given a SQL migration file without an INSERT INTO schema_migrations audit row
        migration_file = tmp_path / "migrations" / "001_init.sql"
        migration_file.parent.mkdir(parents=True)
        migration_file.write_text("CREATE TABLE users (id serial primary key);\n")
        monkeypatch.chdir(tmp_path)
        if hasattr(supabase_validator, "REPO_ROOT"):
            monkeypatch.setattr(supabase_validator, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(sys, "argv", ["supabase.py", str(migration_file)])

        # When running with db-platform=postgres vs db-platform=supabase
        (tmp_path / ".agent-targets").write_text("db-platform=postgres\n")
        postgres_exit = supabase_main()

        (tmp_path / ".agent-targets").write_text("db-platform=supabase\n")
        supabase_exit = supabase_main()

        # Then postgres mode skips the audit (exit 0) and supabase mode enforces it (exit 1)
        assert postgres_exit == 0
        assert supabase_exit == 1

    def test_get_db_platform_should_default_to_postgres_when_missing_commented_or_unreadable(
        self, tmp_path, monkeypatch
    ):
        """Missing, comment-only/omitted, or unreadable .agent-targets falls back to postgres."""
        # Given a root without .agent-targets, one with comments/no db-platform, and one raising OSError
        missing_root = tmp_path / "missing"
        missing_root.mkdir()

        comment_root = tmp_path / "commented"
        comment_root.mkdir()
        (comment_root / ".agent-targets").write_text("# comment\n\ncloud-platform=gcp\n")

        error_root = tmp_path / "error"
        error_root.mkdir()
        error_targets = error_root / ".agent-targets"
        error_targets.write_text("db-platform=supabase\n")

        # When resolving db-platform for each root
        missing_platform = supabase_validator.get_db_platform(missing_root)
        comment_platform = supabase_validator.get_db_platform(comment_root)

        original_read_text = Path.read_text

        def fail_on_error_targets(self: Path, *args, **kwargs):
            if self == error_targets:
                raise OSError("permission denied")
            return original_read_text(self, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", fail_on_error_targets)
        error_platform = supabase_validator.get_db_platform(error_root)

        # Then all three cases fall back to 'postgres'
        assert missing_platform == "postgres"
        assert comment_platform == "postgres"
        assert error_platform == "postgres"

    def test_get_db_platform_should_fail_closed_when_db_platform_invalid(self, tmp_path, monkeypatch, capsys):
        """Invalid db-platform in .agent-targets raises ValueError and exits 1 in main()."""
        # Given .agent-targets with an unrecognised db-platform value
        invalid_root = tmp_path / "invalid"
        invalid_root.mkdir()
        (invalid_root / ".agent-targets").write_text("db-platform=mysql\n")
        monkeypatch.setattr(supabase_validator, "REPO_ROOT", invalid_root)
        monkeypatch.setattr(sys, "argv", ["supabase.py"])

        # When calling get_db_platform() and supabase_main()
        with pytest.raises(ValueError, match="Invalid db-platform 'mysql'"):
            supabase_validator.get_db_platform(invalid_root)
        exit_code = supabase_main()
        stderr = capsys.readouterr().err

        # Then main() fails closed with exit code 1 and an error message
        assert exit_code == 1
        assert "Invalid db-platform 'mysql'" in stderr

    def test_supabase_validator_should_allow_hyphenated_database_and_mq_service_dirs(self, tmp_path, monkeypatch):
        """Hyphenated services/database-service and services/mq-service dirs are allowed."""
        # Given .agent-targets with db-platform=postgres and DB driver imports in hyphenated service dirs
        (tmp_path / ".agent-targets").write_text("db-platform=postgres\n")
        monkeypatch.setattr(supabase_validator, "REPO_ROOT", tmp_path)

        for service_dir in ("database-service", "mq-service"):
            db_file = tmp_path / "services" / service_dir / "scripts" / "migrate.py"
            db_file.parent.mkdir(parents=True)
            db_file.write_text("import psycopg\nimport psycopg2\nimport asyncpg\nimport supabase\n")
            monkeypatch.setattr(sys, "argv", ["supabase.py", str(db_file)])
            assert supabase_main() == 0

    def test_check_supabase_imports_should_flag_ts_import_and_skip_unreadable_files(self, tmp_path):
        """TS/JS @supabase/supabase-js imports are flagged and unreadable files are skipped."""
        # Given a TS file importing @supabase/supabase-js and a binary file failing UTF-8 decode
        ts_file = tmp_path / "services" / "web" / "client.ts"
        ts_file.parent.mkdir(parents=True)
        ts_file.write_text("import { createClient } from '@supabase/supabase-js';\n")

        bad_file = tmp_path / "services" / "web" / "binary.py"
        bad_file.write_bytes(b"\xff\xfe\x00\x01")

        # When checking imports in supabase mode
        violations = check_supabase_imports([ts_file, bad_file], db_platform="supabase")

        # Then the TS import is flagged and the unreadable file is skipped
        assert len(violations) == 1
        assert "@supabase/supabase-js" in violations[0]

    def test_check_migration_audit_should_skip_unreadable_sql_when_decode_fails(self, tmp_path):
        """Unreadable SQL migration files are skipped without crashing."""
        # Given a SQL file under migrations/ with invalid UTF-8 bytes
        bad_sql = tmp_path / "migrations" / "002_bad.sql"
        bad_sql.parent.mkdir(parents=True)
        bad_sql.write_bytes(b"\xff\xfe\x00\x01")

        # When auditing migration files
        violations = check_migration_audit([bad_sql])

        # Then zero violations are returned
        assert violations == []

    def test_supabase_main_should_skip_when_db_platform_none_and_handle_missing_or_repo_scan(
        self, tmp_path, monkeypatch, capsys
    ):
        """main() skips when db-platform=none, handles no existing files, and scans REPO_ROOT."""
        # Given a temp repo configured with db-platform=none
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(supabase_validator, "REPO_ROOT", tmp_path)
        (tmp_path / ".agent-targets").write_text("db-platform=none\n")
        monkeypatch.setattr(sys, "argv", ["supabase.py"])

        # When running main() with db-platform=none
        none_code = supabase_main()
        none_out = capsys.readouterr().out

        # Then it exits 0 with a skip message
        assert none_code == 0
        assert "skipped (db-platform=none)" in none_out

        # Given db-platform=postgres and an explicit non-existent file argument
        (tmp_path / ".agent-targets").write_text("db-platform=postgres\n")
        monkeypatch.setattr(sys, "argv", ["supabase.py", str(tmp_path / "does_not_exist.py")])

        # When running main() with no existing files
        empty_code = supabase_main()
        empty_out = capsys.readouterr().out

        # Then it exits 0 reporting no files to check
        assert empty_code == 0
        assert "no files to check" in empty_out

        # Given a clean app .py file and an ignored .venv .py file importing psycopg
        clean_py = tmp_path / "services" / "api" / "app.py"
        clean_py.parent.mkdir(parents=True)
        clean_py.write_text("x = 1\n")
        venv_py = tmp_path / ".venv" / "lib" / "db.py"
        venv_py.parent.mkdir(parents=True)
        venv_py.write_text("import psycopg\n")
        monkeypatch.setattr(sys, "argv", ["supabase.py"])

        # When running main() with no file arguments (full repo scan)
        scan_code = supabase_main()

        # Then ignored dirs are skipped and the clean repo exits 0
        assert scan_code == 0

    def test_supabase_entrypoint_should_exit_zero_when_invoked_as_main(self, tmp_path, monkeypatch):
        """Executing supabase.py as __main__ invokes sys.exit(main())."""
        # Given a clean file in a temp repo
        clean_py = tmp_path / "app.py"
        clean_py.write_text("x = 1\n")
        monkeypatch.setattr(sys, "argv", ["supabase.py", str(clean_py)])

        # When running the module as __main__
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_path(str(Path(supabase_validator.__file__)), run_name="__main__")

        # Then it exits with code 0
        assert exc_info.value.code == 0

    def test_secrets_exempt_markers_should_only_exempt_postgres_dsns_not_other_secrets(self, tmp_path):
        """EXEMPT_MARKERS only exempt PostgreSQL DSNs, never API keys, SA JSON, or JWTs."""
        # Given non-exempt source files containing non-DSN secrets alongside exempt marker words
        samples = {
            "openrouter.py": 'KEY = "sk-or-v1-0123456789abcdef0123456789abcdef0123456789abcdef"  # example\n',
            "openai_proj.py": 'KEY = "sk-proj-AbCdEf1234567890_abcdef1234567890abcdef"  # localhost\n',
            "sb_secret.py": 'KEY = "sb_secret_AbCdEfGhIjKlMnOpQrStUvWxYz0123"  # dummy\n',
            "sb_pat.py": f'KEY = "{"sbp_" + "0123456789abcdef" * 2 + "01234567"}"  # placeholder\n',
            "sa.json": '{"type": "service_account", "project_id": "example-proj", "private_key_id": "abc123"}\n',
            "jwt.py": (
                'TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.'
                'eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"  # example\n'
            ),
        }

        # When scanning each file
        for filename, content in samples.items():
            f = tmp_path / "src" / filename
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content)
            violations = scan_file_for_secrets(f)
            # Then every non-DSN secret is still flagged despite the marker word
            assert len(violations) > 0, f"Expected {filename} not to be exempted by EXEMPT_MARKERS"

    def test_secrets_service_account_should_flag_multiline_json_regardless_of_key_order(self, tmp_path):
        """Multi-line pretty-printed GCP service_account JSON is flagged in either key order."""
        # Given pretty-printed GCP service-account JSON files in forward and reversed key order
        forward_sa = tmp_path / "src" / "sa_forward.json"
        forward_sa.parent.mkdir(parents=True, exist_ok=True)
        forward_sa.write_text(
            '{\n  "type": "service_account",\n  "project_id": "bollinger-prod",\n  "private_key_id": "abc123def456"\n}\n'
        )

        reversed_sa = tmp_path / "src" / "sa_reversed.json"
        reversed_sa.write_text(
            '{\n  "private_key_id": "abc123def456",\n  "project_id": "bollinger-prod",\n  "type": "service_account"\n}\n'
        )

        # When scanning both files
        forward_violations = scan_file_for_secrets(forward_sa)
        reversed_violations = scan_file_for_secrets(reversed_sa)

        # Then both are flagged as GCP service-account JSON
        assert len(forward_violations) == 1
        assert "GCP service-account JSON" in forward_violations[0]
        assert len(reversed_violations) == 1
        assert "GCP service-account JSON" in reversed_violations[0]

    def test_secrets_openai_project_key_should_be_flagged(self, tmp_path):
        """OpenAI sk-proj- project keys are detected by RESTRICTED_PATTERNS."""
        # Given a source file containing an sk-proj- OpenAI project key
        py_file = tmp_path / "src" / "llm.py"
        py_file.parent.mkdir(parents=True, exist_ok=True)
        py_file.write_text('OPENAI_API_KEY = "sk-proj-AbCdEf1234567890_abcdef1234567890abcdef"\n')

        # When scanning the file
        violations = scan_file_for_secrets(py_file)

        # Then the sk-proj- key is flagged
        assert len(violations) == 1
        assert "OpenAI API signature" in violations[0]

    def test_secrets_env_should_reject_unquoted_password_and_token_when_not_gitignored(self, tmp_path):
        """Non-gitignored .env files with unquoted PASSWORD= or TOKEN= assignments are rejected."""
        # Given non-gitignored .env files with unquoted PASSWORD= and TOKEN=
        pw_env = tmp_path / "pw" / ".env"
        pw_env.parent.mkdir(parents=True)
        pw_env.write_text("DB_PASSWORD=mysecretpassword\n")

        tok_env = tmp_path / "tok" / ".env"
        tok_env.parent.mkdir(parents=True)
        tok_env.write_text("AUTH_TOKEN=mysecrettokenvalue\n")

        # When scanning both .env files
        pw_violations = scan_file_for_secrets(pw_env)
        tok_violations = scan_file_for_secrets(tok_env)

        # Then both are rejected
        assert len(pw_violations) == 1
        assert ".env files with credentials are strictly forbidden" in pw_violations[0]
        assert len(tok_violations) == 1
        assert ".env files with credentials are strictly forbidden" in tok_violations[0]


class TestTestingInvariants:
    """Tests for testing invariants validator."""

    def test_forbidden_interaction_mock(self, tmp_path):
        """Test that interaction assertions on internal collaborators are flagged."""
        test_file = tmp_path / "test_service.py"
        content = "mock_service.assert_called_once_with('data')"
        violations = check_forbidden_mocks(test_file, content)
        assert len(violations) == 1
        assert "interaction-based assertion prohibited" in violations[0][1]

    def test_exempt_interaction_mock(self, tmp_path):
        """Test that mocks with # io-boundary marker are exempt."""
        test_file = tmp_path / "test_service.py"
        content = "mock_network.assert_called_once_with('url')  # io-boundary"
        violations = check_forbidden_mocks(test_file, content)
        assert len(violations) == 0


class TestTypeScriptEnvironment:
    """Tests for TypeScript environment invariants validator."""

    def test_package_lock_flagged(self, tmp_path):
        """Test that package-lock.json is flagged."""
        lock = tmp_path / "package-lock.json"
        lock.write_text("{}")
        violations = check_package_lock(tmp_path)
        assert len(violations) == 1
        assert "package-lock.json is strictly forbidden" in violations[0]

    def test_tsconfig_strictness(self, tmp_path):
        """Test that strict compiler options are enforced."""
        tsconfig = tmp_path / "tsconfig.json"
        tsconfig.write_text("""{
            "compilerOptions": {
                "strict": false,
                "noImplicitAny": true
            }
        }""")
        violations = check_tsconfig_strictness(tsconfig)
        assert any("compilerOptions.strict" in v for v in violations)
        assert any("compilerOptions.strictNullChecks" in v for v in violations)

    def test_workspaces_validation(self, tmp_path):
        """Test that subprojects are registered in root package.json."""
        root_pkg = tmp_path / "package.json"
        root_pkg.write_text("""{
            "workspaces": ["frontend"]
        }""")
        sub_pkg = tmp_path / "packages" / "common" / "package.json"
        sub_pkg.parent.mkdir(parents=True)
        sub_pkg.write_text("{}")
        violations = check_workspaces(tmp_path)
        assert len(violations) == 1
        assert "must be listed in root package.json workspaces" in violations[0]


class TestUITesting:
    """Tests for UI testing invariants validator."""

    def test_banned_dependencies_flagged(self, tmp_path):
        """Test that full puppeteer, playwright, and cypress are banned."""
        pkg = tmp_path / "package.json"
        pkg.write_text("""{
            "devDependencies": {
                "puppeteer": "^22.0.0",
                "playwright": "^1.40.0"
            }
        }""")
        violations = check_forbidden_ui_test_deps(pkg)
        assert len(violations) == 2
        assert any("puppeteer is banned" in v for v in violations)
        assert any("playwright is banned" in v for v in violations)

    def test_puppeteer_core_allowed(self, tmp_path):
        """Test that puppeteer-core is permitted."""
        pkg = tmp_path / "package.json"
        pkg.write_text("""{
            "devDependencies": {
                "puppeteer-core": "^22.0.0"
            }
        }""")
        violations = check_forbidden_ui_test_deps(pkg)
        assert len(violations) == 0


class TestSecrets:
    """Tests for secrets invariants validator."""

    def test_private_key_flagged(self, tmp_path):
        """Test that private key block is flagged."""
        key_file = tmp_path / "key.pem"
        key_file.write_text("-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n-----END RSA PRIVATE KEY-----")
        violations = scan_file_for_secrets(key_file)
        assert len(violations) == 1
        assert "Private key block" in violations[0]

    def test_env_file_with_secret_flagged(self, tmp_path):
        """Test that .env file with secrets is flagged."""
        env_file = tmp_path / ".env"
        env_file.write_text("API_SECRET_KEY='supersecret123456789012345'")
        violations = scan_file_for_secrets(env_file)
        assert len(violations) == 1
        assert ".env files with credentials are strictly forbidden" in violations[0]

    @staticmethod
    def _init_git_repo(repo_dir: Path) -> None:
        subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
        subprocess.run(
            ["git", "config", "user.email", "tester@example.com"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Tester"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
        )
        (repo_dir / ".gitignore").write_text(".env\n.env.*\n!.env.template\n")
        subprocess.run(["git", "add", ".gitignore"], cwd=repo_dir, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "--no-verify", "-m", "chore: initial commit"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
        )

    def test_secrets_env_should_accept_gitignored_local_env_when_scanning_repo(self, tmp_path, monkeypatch):
        """Test that a local gitignored .env with credentials is accepted."""
        # Given a git repository ignoring .env and a local .env with an API key
        self._init_git_repo(tmp_path)
        env_file = tmp_path / ".env"
        env_file.write_text('OPENROUTER_API_KEY="sk-or-v1-1234567890abcdef1234567890abcdef"\n')
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(secrets_validator, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(sys, "argv", ["secrets.py"])

        # When scanning the .env file directly and scanning the full repository
        file_violations = scan_file_for_secrets(env_file)
        exit_code = secrets_main()

        # Then zero violations are reported and the validator exits 0
        assert file_violations == []
        assert exit_code == 0

    def test_secrets_env_should_reject_env_when_staged_with_git_add_force(self, tmp_path, monkeypatch):
        """Test that staging a gitignored .env via git add -f is rejected."""
        # Given a git repository with a gitignored .env containing credentials
        self._init_git_repo(tmp_path)
        env_file = tmp_path / ".env"
        env_file.write_text('OPENROUTER_API_KEY="sk-or-v1-1234567890abcdef1234567890abcdef"\n')
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(secrets_validator, "REPO_ROOT", tmp_path)

        # When untracked it is accepted, then when force-staged via git add -f
        assert scan_file_for_secrets(env_file) == []
        subprocess.run(["git", "add", "-f", ".env"], cwd=tmp_path, check=True, capture_output=True)
        monkeypatch.setattr(sys, "argv", ["secrets.py", str(env_file)])
        staged_violations = scan_file_for_secrets(env_file)
        exit_code = secrets_main()

        # Then the staged .env is rejected with non-zero violations and exit code 1
        assert len(staged_violations) > 0
        assert exit_code == 1

    def test_secrets_env_should_reject_env_when_tracked_in_git(self, tmp_path, monkeypatch):
        """Test that a git-tracked .env file containing credentials is rejected."""
        # Given a git repository with a tracked .env committed to history
        self._init_git_repo(tmp_path)
        env_file = tmp_path / ".env"
        env_file.write_text('OPENROUTER_API_KEY="sk-or-v1-1234567890abcdef1234567890abcdef"\n')
        subprocess.run(["git", "add", "-f", ".env"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "--no-verify", "-m", "chore: track env"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(secrets_validator, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(sys, "argv", ["secrets.py"])

        # When scanning the tracked .env file and repository
        tracked_violations = scan_file_for_secrets(env_file)
        exit_code = secrets_main()

        # Then the tracked .env is rejected with non-zero violations and exit code 1
        assert len(tracked_violations) > 0
        assert exit_code == 1

    def test_secrets_env_should_accept_empty_template_and_reject_populated_template(self, tmp_path, monkeypatch):
        """Test that .env.template allows empty placeholders but rejects real keys."""
        # Given a committed .env.template with empty placeholder values
        self._init_git_repo(tmp_path)
        template_file = tmp_path / ".env.template"
        template_file.write_text('OPENROUTER_API_KEY=""\nOPENAI_API_KEY=""\n')
        subprocess.run(["git", "add", ".env.template"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "--no-verify", "-m", "chore: add env template"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(secrets_validator, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(sys, "argv", ["secrets.py"])

        # When scanning the empty template, then after writing a real API key
        empty_violations = scan_file_for_secrets(template_file)
        empty_exit_code = secrets_main()
        template_file.write_text('OPENROUTER_API_KEY="sk-or-v1-1234567890abcdef1234567890abcdef"\n')
        populated_violations = scan_file_for_secrets(template_file)
        populated_exit_code = secrets_main()

        # Then empty placeholders pass and a real key in .env.template is rejected
        assert empty_violations == []
        assert empty_exit_code == 0
        assert len(populated_violations) > 0
        assert populated_exit_code == 1

    def test_secrets_env_should_reject_hardcoded_secrets_when_in_py_or_ts_sources(self, tmp_path, monkeypatch):
        """Test that hardcoded secrets in .py and .ts source files remain rejected."""
        # Given a repository with hardcoded API keys in Python and TypeScript files
        self._init_git_repo(tmp_path)
        src_dir = tmp_path / "src"
        src_dir.mkdir(parents=True)
        py_file = src_dir / "app.py"
        py_file.write_text('OPENROUTER_API_KEY = "sk-or-v1-1234567890abcdef1234567890abcdef"\n')
        ts_file = src_dir / "client.ts"
        ts_file.write_text('export const api_key = "sk-or-v1-1234567890abcdef1234567890abcdef";\n')
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(secrets_validator, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(sys, "argv", ["secrets.py"])

        # When scanning both source files and the repository
        py_violations = scan_file_for_secrets(py_file)
        ts_violations = scan_file_for_secrets(ts_file)
        exit_code = secrets_main()

        # Then both source files produce violations and the validator exits 1
        assert len(py_violations) > 0
        assert len(ts_violations) > 0
        assert exit_code == 1

    def test_secrets_restricted_patterns_should_flag_cloud_and_db_credentials_when_present_in_source(self, tmp_path):
        """New RESTRICTED_PATTERNS flag Postgres DSNs, OpenRouter/Supabase keys, SA JSON, and JWTs."""
        # Given non-exempt source files containing each restricted credential pattern
        samples = {
            "db.py": 'DATABASE_URL = "postgresql://appuser:s3cr3tPass@db.prod.internal:5432/bollinger"\n',
            "openrouter.py": 'OR_KEY = "sk-or-v1-0123456789abcdef0123456789abcdef0123456789abcdef"\n',
            "sb_secret.py": 'SB_KEY = "sb_secret_AbCdEfGhIjKlMnOpQrStUvWxYz0123"\n',
            "sb_pat.py": f'SB_PAT = "{"sbp_" + "0123456789abcdef" * 2 + "01234567"}"\n',
            "sa.json": '{"type": "service_account", "private_key_id": "abc123def456"}\n',
            "jwt.py": (
                'TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.'
                'eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"\n'
            ),
        }

        # When scanning each file for secrets
        results = {}
        for filename, content in samples.items():
            f = tmp_path / "src" / filename
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content)
            results[filename] = scan_file_for_secrets(f)

        # Then every sample produces at least one violation
        for filename, violations in results.items():
            assert len(violations) > 0, f"Expected violation for {filename}, got []"

    def test_secrets_restricted_patterns_should_scan_infra_and_config_globs_when_running_repo_scan(
        self, tmp_path, monkeypatch
    ):
        """Repo scan includes *.yaml, *.yml, *.toml, *.sh, *.tf, and *.tfvars."""
        # Given separate repo directories each containing a single infra/config file with a real DSN
        extensions = ["yaml", "yml", "toml", "sh", "tf", "tfvars"]
        dsn = "postgresql://produser:RealSecret99@db.prod.internal:5432/appdb"
        exit_codes = {}

        # When running secrets_main() without explicit file arguments (default repo glob scan)
        for ext in extensions:
            repo_dir = tmp_path / f"repo_{ext}"
            repo_dir.mkdir(parents=True)
            target = repo_dir / f"config.{ext}"
            target.write_text(f'dsn = "{dsn}"\n')
            monkeypatch.chdir(repo_dir)
            monkeypatch.setattr(secrets_validator, "REPO_ROOT", repo_dir)
            monkeypatch.setattr(sys, "argv", ["secrets.py"])
            exit_codes[ext] = secrets_main()

        # Then every extension is scanned and causes exit code 1
        for ext, code in exit_codes.items():
            assert code == 1, f"Expected exit code 1 for *.{ext}, got {code}"

    def test_secrets_exempt_dsn_should_allow_placeholder_dsns_when_in_non_test_files(self, tmp_path):
        """Placeholder DSNs in non-test config/infra files are exempt; real DSNs are flagged."""
        # Given non-test files with placeholder DSNs and one with a real production DSN
        placeholder_cases = {
            "local.yaml": "database_url: postgresql://app:secret@localhost:5432/appdb\n",
            "run.sh": "export DATABASE_URL=postgresql://user:pass@db.internal:5432/appdb\n",
            "main.tf": 'default = "postgresql://app:secret@db.example.com:5432/appdb"\n',
            "sample.env.template": "DATABASE_URL=postgresql://app:your_password@db.internal:5432/appdb\n",
            "pw.yaml": "database_url: postgresql://app:<pw>@db.internal:5432/appdb\n",
            "password.yaml": "database_url: postgresql://app:<password>@db.internal:5432/appdb\n",
        }
        real_file = tmp_path / "infra" / "prod.yaml"
        real_file.parent.mkdir(parents=True, exist_ok=True)
        real_file.write_text("database_url: postgresql://produser:RealSecret99@db.prod.internal:5432/appdb\n")

        # When scanning placeholder files and the real DSN file
        placeholder_violations = {}
        for filename, content in placeholder_cases.items():
            f = tmp_path / "infra" / filename
            f.write_text(content)
            placeholder_violations[filename] = scan_file_for_secrets(f)
        real_violations = scan_file_for_secrets(real_file)

        # Then placeholder DSNs produce zero violations and the real DSN is flagged
        for filename, violations in placeholder_violations.items():
            assert violations == [], f"Unexpected violation for placeholder {filename}: {violations}"
        assert len(real_violations) > 0

    def test_secrets_resolve_repo_relative_should_return_none_when_missing_parent_empty_output_or_outside_root(
        self, tmp_path
    ):
        """_resolve_repo_relative returns None for missing parent, empty git output, or outside-root path."""
        # Given a file with a missing parent directory and an existing file
        missing_env = tmp_path / "nonexistent_dir" / ".env"
        existing_env = tmp_path / ".env"
        existing_env.write_text("FOO=bar\n")
        other_root = tmp_path / "other_repo"
        other_root.mkdir()

        # When resolving with a missing parent, empty stdout, and unrelated git root
        missing_res = secrets_validator._resolve_repo_relative(missing_env)

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["git", "rev-parse"], returncode=0, stdout="", stderr=""
            )
            empty_res = secrets_validator._resolve_repo_relative(existing_env)

        with patch("subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["git", "rev-parse"], returncode=0, stdout=str(other_root) + "\n", stderr=""
            )
            outside_res = secrets_validator._resolve_repo_relative(existing_env)

        # Then all three edge cases return None
        assert missing_res is None
        assert empty_res is None
        assert outside_res is None

    def test_secrets_scan_should_skip_exempt_paths_and_unreadable_files_when_scanning(self, tmp_path):
        """scan_file_for_secrets skips exempt dirs and handles OSError/UnicodeDecodeError gracefully."""
        # Given a file in an exempt tests/ directory, a binary .env, and a binary .py file
        exempt_file = tmp_path / "tests" / "fixture_key.py"
        exempt_file.parent.mkdir(parents=True)
        exempt_file.write_text('OPENROUTER_API_KEY = "sk-or-v1-0123456789abcdef0123456789abcdef0123456789abcdef"\n')

        binary_env = tmp_path / ".env"
        binary_env.write_bytes(b"\xff\xfe\x00\x01")

        binary_py = tmp_path / "src" / "blob.py"
        binary_py.parent.mkdir(parents=True)
        binary_py.write_bytes(b"\xff\xfe\x00\x01")

        # When scanning each file
        exempt_violations = scan_file_for_secrets(exempt_file)
        env_violations = scan_file_for_secrets(binary_env)
        py_violations = scan_file_for_secrets(binary_py)

        # Then zero violations are returned and no decode errors propagate
        assert exempt_violations == []
        assert env_violations == []
        assert py_violations == []

    def test_secrets_entrypoint_should_exit_zero_when_invoked_as_main(self, tmp_path, monkeypatch):
        """Executing secrets.py as __main__ invokes sys.exit(main())."""
        # Given a clean Python file
        clean_py = tmp_path / "src" / "clean.py"
        clean_py.parent.mkdir(parents=True)
        clean_py.write_text("VALUE = 42\n")
        monkeypatch.setattr(sys, "argv", ["secrets.py", str(clean_py)])

        # When running the module as __main__
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_path(str(Path(secrets_validator.__file__)), run_name="__main__")

        # Then it exits with code 0
        assert exc_info.value.code == 0

    def test_secrets_exempt_markers_should_only_exempt_postgres_dsns_not_other_secrets(self, tmp_path):
        """EXEMPT_MARKERS only exempt PostgreSQL DSNs, never API keys, SA JSON, or JWTs."""
        # Given non-exempt source files containing non-DSN secrets alongside exempt marker words
        samples = {
            "openrouter.py": 'KEY = "sk-or-v1-0123456789abcdef0123456789abcdef0123456789abcdef"  # example\n',
            "openai_proj.py": 'KEY = "sk-proj-AbCdEf1234567890_abcdef1234567890abcdef"  # localhost\n',
            "sb_secret.py": 'KEY = "sb_secret_AbCdEfGhIjKlMnOpQrStUvWxYz0123"  # dummy\n',
            "sb_pat.py": f'KEY = "{"sbp_" + "0123456789abcdef" * 2 + "01234567"}"  # placeholder\n',
            "sa.json": '{"type": "service_account", "project_id": "example-proj", "private_key_id": "abc123"}\n',
            "jwt.py": (
                'TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.'
                'eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"  # example\n'
            ),
        }

        # When scanning each file
        for filename, content in samples.items():
            f = tmp_path / "src" / filename
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content)
            violations = scan_file_for_secrets(f)
            # Then every non-DSN secret is still flagged despite the marker word
            assert len(violations) > 0, f"Expected {filename} not to be exempted by EXEMPT_MARKERS"

    def test_secrets_service_account_should_flag_multiline_json_regardless_of_key_order(self, tmp_path):
        """Multi-line pretty-printed GCP service_account JSON is flagged in either key order."""
        # Given pretty-printed GCP service-account JSON files in forward and reversed key order
        forward_sa = tmp_path / "src" / "sa_forward.json"
        forward_sa.parent.mkdir(parents=True, exist_ok=True)
        forward_sa.write_text(
            '{\n  "type": "service_account",\n  "project_id": "bollinger-prod",\n  "private_key_id": "abc123def456"\n}\n'
        )

        reversed_sa = tmp_path / "src" / "sa_reversed.json"
        reversed_sa.write_text(
            '{\n  "private_key_id": "abc123def456",\n  "project_id": "bollinger-prod",\n  "type": "service_account"\n}\n'
        )

        # When scanning both files
        forward_violations = scan_file_for_secrets(forward_sa)
        reversed_violations = scan_file_for_secrets(reversed_sa)

        # Then both are flagged as GCP service-account JSON
        assert len(forward_violations) == 1
        assert "GCP service-account JSON" in forward_violations[0]
        assert len(reversed_violations) == 1
        assert "GCP service-account JSON" in reversed_violations[0]

    def test_secrets_openai_project_key_should_be_flagged(self, tmp_path):
        """OpenAI sk-proj- project keys are detected by RESTRICTED_PATTERNS."""
        # Given a source file containing an sk-proj- OpenAI project key
        py_file = tmp_path / "src" / "llm.py"
        py_file.parent.mkdir(parents=True, exist_ok=True)
        py_file.write_text('OPENAI_API_KEY = "sk-proj-AbCdEf1234567890_abcdef1234567890abcdef"\n')

        # When scanning the file
        violations = scan_file_for_secrets(py_file)

        # Then the sk-proj- key is flagged
        assert len(violations) == 1
        assert "OpenAI API signature" in violations[0]

    def test_secrets_env_should_reject_unquoted_password_and_token_when_not_gitignored(self, tmp_path):
        """Non-gitignored .env files with unquoted PASSWORD= or TOKEN= assignments are rejected."""
        # Given non-gitignored .env files with unquoted PASSWORD= and TOKEN=
        pw_env = tmp_path / "pw" / ".env"
        pw_env.parent.mkdir(parents=True)
        pw_env.write_text("DB_PASSWORD=mysecretpassword\n")

        tok_env = tmp_path / "tok" / ".env"
        tok_env.parent.mkdir(parents=True)
        tok_env.write_text("AUTH_TOKEN=mysecrettokenvalue\n")

        # When scanning both .env files
        pw_violations = scan_file_for_secrets(pw_env)
        tok_violations = scan_file_for_secrets(tok_env)

        # Then both are rejected
        assert len(pw_violations) == 1
        assert ".env files with credentials are strictly forbidden" in pw_violations[0]
        assert len(tok_violations) == 1
        assert ".env files with credentials are strictly forbidden" in tok_violations[0]


class TestSubrepoFreshness:
    """Tests for subrepo freshness validator."""

    def test_find_subrepos(self, tmp_path):
        subrepo_dir = tmp_path / "test-subrepo"
        subrepo_dir.mkdir(parents=True)
        gitrepo_file = subrepo_dir / ".gitrepo"
        gitrepo_file.write_text(
            "[subrepo]\n"
            "remote = https://github.com/example/test-upstream.git\n"
            "branch = main\n"
            "commit = a1b2c3d4e5f6\n"
            "parent = 112233445566\n"
            "method = merge\n"
            "cmdver = 0.4.9\n"
        )
        subrepos = find_subrepos(tmp_path)
        assert len(subrepos) == 1
        config = subrepos[0]
        assert config.name == "test-subrepo"
        assert config.remote == "https://github.com/example/test-upstream.git"
        assert config.branch == "main"
        assert config.commit == "a1b2c3d4e5f6"
        assert config.parent == "112233445566"

    def test_query_upstream_head_success(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["git", "ls-remote"],
                returncode=0,
                stdout="a1b2c3d4e5f6refs/heads/main\n",
                stderr="",
            )
            head = query_upstream_head("https://github.com/example/repo.git", "main")
            assert head == "a1b2c3d4e5f6refs/heads/main"

    def test_query_upstream_head_failure(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["git", "ls-remote"],
                returncode=128,
                stdout="",
                stderr="fatal: remote not found",
            )
            head = query_upstream_head("https://github.com/example/nonexistent.git", "main")
            assert head is None

    def test_subrepo_fresh_when_commit_matches(self, tmp_path):
        subrepo_dir = tmp_path / "test-subrepo"
        subrepo_dir.mkdir(parents=True)
        (subrepo_dir / ".gitrepo").write_text(
            "[subrepo]\nremote = https://github.com/example/repo.git\nbranch = main\ncommit = a1b2c3d4e5f6\n"
        )
        with (
            patch(
                "context.scripts.validators.subrepo_freshness.query_upstream_head",
                return_value="a1b2c3d4e5f6",
            ),
            patch(
                "context.scripts.validators.subrepo_freshness.get_modified_files",
                return_value={"test-subrepo/some_file.py"},
            ),
        ):
            is_fresh, issues = check_subrepo_freshness(repo_root=tmp_path)
            assert is_fresh is True
            assert len(issues) == 0

    def test_subrepo_stale_with_changes_fails(self, tmp_path):
        subrepo_dir = tmp_path / "test-subrepo"
        subrepo_dir.mkdir(parents=True)
        (subrepo_dir / ".gitrepo").write_text(
            "[subrepo]\nremote = https://github.com/example/repo.git\nbranch = main\ncommit = a1b2c3d4e5f6\n"
        )
        with (
            patch(
                "context.scripts.validators.subrepo_freshness.query_upstream_head",
                return_value="different_new_sha_9999",
            ),
            patch(
                "context.scripts.validators.subrepo_freshness.get_modified_files",
                return_value={"test-subrepo/some_file.py"},
            ),
        ):
            is_fresh, issues = check_subrepo_freshness(repo_root=tmp_path)
            assert is_fresh is False
            assert len(issues) == 1
            assert "out of sync with upstream" in issues[0]
            assert "git subrepo pull test-subrepo" in issues[0]

    def test_subrepo_stale_without_changes_passes(self, tmp_path):
        subrepo_dir = tmp_path / "test-subrepo"
        subrepo_dir.mkdir(parents=True)
        (subrepo_dir / ".gitrepo").write_text(
            "[subrepo]\nremote = https://github.com/example/repo.git\nbranch = main\ncommit = a1b2c3d4e5f6\n"
        )
        with (
            patch(
                "context.scripts.validators.subrepo_freshness.query_upstream_head",
                return_value="different_new_sha_9999",
            ),
            patch(
                "context.scripts.validators.subrepo_freshness.get_modified_files",
                return_value={"other-directory/unrelated.md"},
            ),
        ):
            is_fresh, issues = check_subrepo_freshness(repo_root=tmp_path)
            assert is_fresh is True
            assert len(issues) == 0

    def test_subrepo_check_all_forces_stale_detection(self, tmp_path):
        subrepo_dir = tmp_path / "test-subrepo"
        subrepo_dir.mkdir(parents=True)
        (subrepo_dir / ".gitrepo").write_text(
            "[subrepo]\nremote = https://github.com/example/repo.git\nbranch = main\ncommit = a1b2c3d4e5f6\n"
        )
        with (
            patch(
                "context.scripts.validators.subrepo_freshness.query_upstream_head",
                return_value="different_new_sha_9999",
            ),
            patch(
                "context.scripts.validators.subrepo_freshness.get_modified_files",
                return_value=set(),
            ),
        ):
            is_fresh, issues = check_subrepo_freshness(repo_root=tmp_path, check_all=True)
            assert is_fresh is False
            assert len(issues) == 1

    def test_subrepo_unreachable_network_handling(self, tmp_path):
        subrepo_dir = tmp_path / "test-subrepo"
        subrepo_dir.mkdir(parents=True)
        (subrepo_dir / ".gitrepo").write_text(
            "[subrepo]\nremote = https://github.com/example/repo.git\nbranch = main\ncommit = a1b2c3d4e5f6\n"
        )
        with (
            patch(
                "context.scripts.validators.subrepo_freshness.query_upstream_head",
                return_value=None,
            ),
            patch(
                "context.scripts.validators.subrepo_freshness.get_modified_files",
                return_value={"test-subrepo/file.py"},
            ),
        ):
            is_fresh, issues = check_subrepo_freshness(repo_root=tmp_path, allow_offline=False)
            assert is_fresh is False
            assert "Unable to reach upstream remote" in issues[0]

            is_fresh, issues = check_subrepo_freshness(repo_root=tmp_path, allow_offline=True)
            assert is_fresh is True

    def test_main_cli_success(self, tmp_path, monkeypatch):
        subrepo_dir = tmp_path / "test-subrepo"
        subrepo_dir.mkdir(parents=True)
        (subrepo_dir / ".gitrepo").write_text(
            "[subrepo]\nremote = https://github.com/example/repo.git\nbranch = main\ncommit = a1b2c3d4e5f6\n"
        )
        monkeypatch.chdir(tmp_path)
        with (
            patch(
                "context.scripts.validators.subrepo_freshness.query_upstream_head",
                return_value="a1b2c3d4e5f6",
            ),
            patch(
                "context.scripts.validators.subrepo_freshness.get_modified_files",
                return_value={"test-subrepo/file.py"},
            ),
            patch("sys.argv", ["subrepo_freshness.py"]),
        ):
            exit_code = subrepo_freshness_main()
            assert exit_code == 0


class TestLoggingTemplateDocs:
    """Tests that the canonical logging template matches the enforced schema.

    context/templates/logging-template.md is the single home for both log
    schemas. These tests fail when a validator gains a field or value that the
    template does not document, so the docs cannot silently drift from code.
    """

    TEMPLATES = Path(__file__).resolve().parents[3] / "context" / "templates"

    def test_template_documents_metrics_schema(self):
        """Test that every enforced metrics field and value appears in the template."""
        text = (self.TEMPLATES / "logging-template.md").read_text()
        for token in REQUIRED_METRICS_FIELDS + VALID_METRICS_EVENTS + VALID_TOKEN_SOURCES:
            assert f"`{token}`" in text, f"logging-template.md omits '{token}'"

    def test_template_documents_interruption_schema(self):
        """Test that every enforced interruption field and value appears in the template."""
        text = (self.TEMPLATES / "logging-template.md").read_text()
        tokens = (
            INTERRUPTION_BASE_FIELDS
            + VALID_INTERRUPTION_TYPES
            + VALID_INTERRUPTION_IMPACTS
            + VALID_INTERRUPTION_DECISIONS
        )
        for fields in INTERRUPTION_TYPE_FIELDS.values():
            tokens += fields
        for token in tokens:
            assert f"`{token}`" in text, f"logging-template.md omits '{token}'"

    def test_agent_template_references_logging_template(self):
        """Test that the agent template points at the schema instead of restating it."""
        text = (self.TEMPLATES / "agent-template.md").read_text()
        assert "context/templates/logging-template.md" in text


class TestDecisionsTrailer:
    """Tests for Agent-Session decisions= trailer validation (SYS1-010 / REQ-TEL-003)."""

    @staticmethod
    def _commit_msg(agent_session_line: str) -> str:
        return (
            "feat(decisions): record decision telemetry\n\n"
            "Implements Sys1 decision telemetry trailer validation.\n\n"
            "Tasks: SYS1-010\n"
            f"{agent_session_line}\n"
            "Co-Authored-By: Cursor <cursor@cursor.com>\n"
        )

    def test_decisions_trailer_should_accept_canonical_and_omitted_when_commit_msg_valid(self):
        """Canonical Agent-Session trailers accept optional decisions= and remain backwards-compatible."""
        # Given canonical Agent-Session lines with healthy, degraded, and omitted decisions= fields
        valid_trailers = [
            "Agent-Session: tool=cursor model=sonnet agents=python-coder duration=32m dispatch=orchestrator interactions=0 approvals=1 tokens=8.2K/5.1K decisions=14/5.6K/840/$0.004",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder tokens=8.2K/5.1K decisions=3/1.2K/180/$0.001/degraded",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=14/$0.0003",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder tokens=8.2K/5.1K",
        ]

        # When validating each commit message
        results = [validate_commit_message(self._commit_msg(line)) for line in valid_trailers]

        # Then every valid canonical trailer passes with no error
        for trailer, (is_valid, error) in zip(valid_trailers, results, strict=True):
            assert is_valid, f"Expected valid canonical trailer '{trailer}' to pass: {error}"
            assert error == ""

    def test_decisions_trailer_should_accept_hook_appended_form_when_decisions_present(self):
        """Hook-appended Agent-Session trailers accept optional decisions= with or without /degraded."""
        # Given hook-appended Agent-Session lines with healthy, degraded, and omitted decisions=
        hook_trailers = [
            "Agent-Session: agents=python-coder dispatch=human interactions=2 approvals=0 tool=cursor model=sonnet tokens=35.01M/47.2K decisions=14/5.6K/840/$0.004",
            "Agent-Session: agents=python-coder tool=cursor model=sonnet decisions=3/1.2K/180/$0.001/degraded",
            "Agent-Session: agents=python-coder tool=cursor model=sonnet decisions=3/$0.001/degraded",
            "Agent-Session: agents=python-coder tool=cursor model=sonnet tokens=35.01M/47.2K",
        ]

        # When validating each hook-appended commit message
        results = [validate_commit_message(self._commit_msg(line)) for line in hook_trailers]

        # Then every hook-appended trailer passes with no error
        for trailer, (is_valid, error) in zip(hook_trailers, results, strict=True):
            assert is_valid, f"Expected valid hook-appended trailer '{trailer}' to pass: {error}"
            assert error == ""

    def test_decisions_trailer_should_accept_valid_and_reject_malformed_when_run_via_cli(
        self, tmp_path, monkeypatch, capsys
    ):
        """CLI commit-msg subcommand accepts valid/omitted decisions= and rejects malformed tokens."""
        # Given commit message files with valid, omitted, and malformed decisions= tokens
        valid_cases = [
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=14/5.6K/840/$0.004",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=3/1.2K/180/$0.001/degraded",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=14/$0.004",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder tokens=8.2K/5.1K",
        ]
        malformed_cases = [
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=bad",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=14/0.004",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=14/1.2K/$0.004",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=abc/$0.004",
            "Agent-Session: tool=cursor model=sonnet agents=python-coder decisions=14/$0.004/other",
            "Agent-Session: agents=python-coder tool=cursor model=sonnet decisions=bad",
        ]
        monkeypatch.chdir(tmp_path)

        # When validating valid and malformed commit messages via workspace_conventions.py commit-msg
        for idx, trailer in enumerate(valid_cases):
            msg_file = tmp_path / f"valid_{idx}.txt"
            msg_file.write_text(self._commit_msg(trailer))
            monkeypatch.setattr(sys, "argv", ["workspace_conventions.py", "commit-msg", str(msg_file)])
            exit_code = workspace_conventions_main()
            capsys.readouterr()
            # Then valid and omitted decisions= trailers exit 0
            assert exit_code == 0, f"Expected exit 0 for valid trailer: {trailer}"

        for idx, trailer in enumerate(malformed_cases):
            msg_file = tmp_path / f"invalid_{idx}.txt"
            msg_file.write_text(self._commit_msg(trailer))
            monkeypatch.setattr(sys, "argv", ["workspace_conventions.py", "commit-msg", str(msg_file)])
            exit_code = workspace_conventions_main()
            stderr = capsys.readouterr().err
            # Then malformed decisions= trailers exit 1 with format error
            assert exit_code == 1, f"Expected exit 1 for malformed trailer: {trailer}"
            assert "Invalid Agent-Session format" in stderr


class TestDecisionLogValidation:
    """Tests for decision-log.jsonl validation in workspace_conventions (SYS1-010 / REQ-TEL-001)."""

    @staticmethod
    def _decision_record(**overrides):
        record = {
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
            "outcome": "short-circuit",
        }
        record.update(overrides)
        return record

    def test_decision_log_should_pass_all_valid_outcomes_when_kebab_case_schema_complete(self, tmp_path):
        """decision-log.jsonl accepts all 6 valid outcomes while preserving session-log.jsonl validation."""
        # Given artefacts/build/metrics/decision-log.jsonl covering every valid outcome and a session-log.jsonl
        metrics_dir = tmp_path / "artefacts" / "build" / "metrics"
        metrics_dir.mkdir(parents=True)
        decision_log = metrics_dir / "decision-log.jsonl"
        records = [
            self._decision_record(outcome="short-circuit", confidence=0.94, **{"http-status": 200}),
            self._decision_record(outcome="narrow", confidence=0.82, **{"http-status": None}),
            self._decision_record(outcome="escalate", confidence=0.45, **{"http-status": 200}),
            self._decision_record(outcome="pass", confidence=1.0, **{"http-status": 200}),
            self._decision_record(outcome="block", confidence=0.0, **{"http-status": 200}),
            self._decision_record(
                outcome="degraded",
                confidence=None,
                **{"spend-usd": 0.0, "http-status": 402},
            ),
        ]
        decision_log.write_text("\n".join(json.dumps(r) for r in records) + "\n")

        session_log = metrics_dir / "session-log.jsonl"
        session_log.write_text(
            json.dumps(
                {
                    "ts": "2026-12-02T12:00:00Z",
                    "task": "SYS1-010",
                    "agent": "harness-analyst",
                    "event": "start",
                    "tokens": {"in": 100, "out": 20, "source": "api_response"},
                }
            )
            + "\n"
        )

        # When validating both metrics files
        decision_errors = validate_metrics_file(decision_log)
        session_errors = validate_metrics_file(session_log)

        # Then both decision-log.jsonl and session-log.jsonl pass with zero errors
        assert decision_errors == [], f"Expected no decision-log errors, got: {decision_errors}"
        assert session_errors == [], f"Expected no session-log errors, got: {session_errors}"

    def test_decision_log_should_pass_via_cli_metrics_and_autodetect_when_valid(self, tmp_path, monkeypatch, capsys):
        """CLI metrics subcommand and bare path auto-detection accept valid decision-log.jsonl."""
        # Given a valid decision-log.jsonl under artefacts/build/metrics/
        metrics_dir = tmp_path / "artefacts" / "build" / "metrics"
        metrics_dir.mkdir(parents=True)
        decision_log = metrics_dir / "decision-log.jsonl"
        decision_log.write_text(json.dumps(self._decision_record()) + "\n")
        monkeypatch.chdir(tmp_path)

        # When validating via explicit 'metrics' subcommand and bare path auto-detect
        monkeypatch.setattr(sys, "argv", ["workspace_conventions.py", "metrics", str(decision_log)])
        explicit_code = workspace_conventions_main()
        capsys.readouterr()

        monkeypatch.setattr(sys, "argv", ["workspace_conventions.py", str(decision_log)])
        autodetect_code = workspace_conventions_main()
        capsys.readouterr()

        # Then both CLI invocations exit 0
        assert explicit_code == 0
        assert autodetect_code == 0

    def test_decision_log_should_reject_missing_required_field_when_kebab_case_field_omitted(self, tmp_path):
        """Missing any required 14-field kebab-case property fails with the field named."""
        # Given decision-log.jsonl files each missing one required kebab-case field
        metrics_dir = tmp_path / "artefacts" / "build" / "metrics"
        metrics_dir.mkdir(parents=True)
        decision_log = metrics_dir / "decision-log.jsonl"

        for omitted in ("spend-usd", "task-id", "outcome"):
            record = self._decision_record()
            del record[omitted]
            decision_log.write_text(json.dumps(record) + "\n")

            # When validating the incomplete decision-log.jsonl
            errors = validate_metrics_file(decision_log)

            # Then validation fails and reports the missing kebab-case field
            assert any(omitted in e for e in errors), (
                f"Expected error mentioning missing field '{omitted}', got: {errors}"
            )

    def test_decision_log_should_reject_invalid_outcome_when_not_in_allowed_enum(self, tmp_path):
        """An outcome outside short-circuit/narrow/escalate/pass/block/degraded is rejected."""
        # Given a decision-log.jsonl record with an invalid outcome value
        metrics_dir = tmp_path / "artefacts" / "build" / "metrics"
        metrics_dir.mkdir(parents=True)
        decision_log = metrics_dir / "decision-log.jsonl"
        decision_log.write_text(json.dumps(self._decision_record(outcome="approved")) + "\n")

        # When validating decision-log.jsonl
        errors = validate_metrics_file(decision_log)

        # Then validation fails mentioning 'outcome'
        assert any("outcome" in e.lower() for e in errors), f"Expected error mentioning invalid outcome, got: {errors}"

    def test_decision_log_should_reject_invalid_confidence_when_out_of_range_or_null_non_degraded(self, tmp_path):
        """Confidence must be within [0.0, 1.0], or null only when outcome is degraded."""
        # Given records with out-of-range confidence and null confidence on a non-degraded record
        metrics_dir = tmp_path / "artefacts" / "build" / "metrics"
        metrics_dir.mkdir(parents=True)
        decision_log = metrics_dir / "decision-log.jsonl"

        for bad_record in (
            self._decision_record(confidence=1.5),
            self._decision_record(confidence=-0.1),
            self._decision_record(outcome="pass", confidence=None),
        ):
            decision_log.write_text(json.dumps(bad_record) + "\n")

            # When validating decision-log.jsonl
            errors = validate_metrics_file(decision_log)

            # Then validation fails mentioning 'confidence'
            assert any("confidence" in e.lower() for e in errors), (
                f"Expected error mentioning confidence for {bad_record}, got: {errors}"
            )

    def test_decision_log_should_reject_invalid_timestamp_and_non_numeric_counts_when_malformed(self, tmp_path):
        """Malformed ISO 8601 UTC timestamps and non-numeric token/spend fields are rejected."""
        # Given records with a non-UTC timestamp and non-numeric tokens-in / spend-usd values
        metrics_dir = tmp_path / "artefacts" / "build" / "metrics"
        metrics_dir.mkdir(parents=True)
        decision_log = metrics_dir / "decision-log.jsonl"

        decision_log.write_text(json.dumps(self._decision_record(ts="2026-12-02 12:05:12")) + "\n")
        # When validating the bad timestamp record
        ts_errors = validate_metrics_file(decision_log)
        # Then an error mentioning timestamp / ts is returned
        assert any("timestamp" in e.lower() or "'ts'" in e for e in ts_errors), (
            f"Expected timestamp error, got: {ts_errors}"
        )

        decision_log.write_text(json.dumps(self._decision_record(**{"tokens-in": "many", "spend-usd": "free"})) + "\n")
        # When validating non-numeric token/spend fields
        num_errors = validate_metrics_file(decision_log)
        # Then errors mention the non-numeric fields
        assert any("tokens-in" in e for e in num_errors), f"Expected tokens-in error, got: {num_errors}"
        assert any("spend-usd" in e for e in num_errors), f"Expected spend-usd error, got: {num_errors}"
