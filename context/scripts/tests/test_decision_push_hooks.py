"""RED unit tests for Sprint 3 push-based Sys1 scripts (`SYS1-007`).

Covers:
1. `context/scripts/decisions/run_hook_gates.py`
2. `context/scripts/decisions/run_checked.py`
3. `context/scripts/git/ship.py`

All tests mock I/O boundaries (`subprocess.run`, `shutil.which`) so there are zero
live network calls and zero real git pushes.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from context.scripts.decisions import run_checked, run_hook_gates
from context.scripts.git import ship


def _completed(
    args: list[str] | str,
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess[str]:
    """Build a synthetic `subprocess.CompletedProcess` result."""
    return subprocess.CompletedProcess(
        args=args,
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _cmd_text(cmd: Any) -> str:
    """Normalize a subprocess command arg (list or str) into a single string."""
    if isinstance(cmd, (list, tuple)):
        return " ".join(str(part) for part in cmd)
    return str(cmd)


# ---------------------------------------------------------------------------
# 1. context/scripts/decisions/run_hook_gates.py
# ---------------------------------------------------------------------------


def test_run_hook_gates_should_skip_inapplicable_gates_when_staged_diff_is_docs_only(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = run_hook_gates
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        calls.append(text)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="README.md\nartefacts/notes.md\n")
        return _completed(cmd, stdout="diff --git a/README.md b/README.md\n+hello\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = mod.main(["--staged"])

    # Then
    assert exit_code == 0
    decide_calls = [c for c in calls if "decide.py" in c]
    assert decide_calls == []
    out = capsys.readouterr().out
    assert "skip" in out.lower() or json.loads(out).get("gates-run", []) == []


def test_run_hook_gates_should_skip_test_intent_when_no_tests_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    mod = run_hook_gates
    decide_calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="context/scripts/decisions/config.py\n")
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout="diff --git a/config.py b/config.py\n+x = 1\n")
        if "decide.py" in text:
            decide_calls.append(text)
            payload = {"action": "pass", "confidence": 0.95, "degraded": False}
            return _completed(cmd, stdout=json.dumps(payload))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = mod.main(["--staged"])

    # Then
    assert exit_code == 0
    assert any("safety" in c for c in decide_calls)
    assert any("compliance" in c for c in decide_calls)
    assert not any("test-intent" in c for c in decide_calls)


def test_run_hook_gates_should_run_safety_compliance_and_test_intent_when_tests_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    mod = run_hook_gates
    decide_calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(
                cmd,
                stdout=(
                    "context/scripts/decisions/config.py\n"
                    "context/scripts/tests/test_decision_config.py\n"
                ),
            )
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout="diff --git a/a.py b/a.py\n+assert True\n")
        if "decide.py" in text:
            decide_calls.append(text)
            payload = {"action": "pass", "confidence": 0.94, "degraded": False}
            return _completed(cmd, stdout=json.dumps(payload))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = mod.main(["--staged"])

    # Then
    assert exit_code == 0
    assert any("safety" in c for c in decide_calls)
    assert any("compliance" in c for c in decide_calls)
    assert any("test-intent" in c for c in decide_calls)


def test_run_hook_gates_should_exit_zero_on_warnings_in_advisory_warn_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = run_hook_gates

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="context/scripts/decisions/config.py\n")
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout="diff --git a/config.py b/config.py\n+x = 1\n")
        if "decide.py" in text:
            payload = {
                "action": "advisory-warn",
                "confidence": 0.65,
                "reason": "low-confidence-warning",
                "degraded": False,
            }
            return _completed(cmd, stdout=json.dumps(payload))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = mod.main(["--staged", "--mode", "advisory-warn"])

    # Then
    assert exit_code == 0
    captured = capsys.readouterr()
    combined = f"{captured.out}\n{captured.err}".lower()
    assert "warn" in combined


def test_run_hook_gates_should_exit_nonzero_on_block_in_block_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    mod = run_hook_gates

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="context/scripts/decisions/config.py\n")
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout="diff --git a/config.py b/config.py\n+secret = 'x'\n")
        if "decide.py" in text:
            payload = {
                "action": "block",
                "confidence": 0.98,
                "reason": "policy-blocked",
                "degraded": False,
            }
            return _completed(cmd, stdout=json.dumps(payload))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = mod.main(["--staged", "--mode", "block"])

    # Then
    assert exit_code != 0


def test_run_hook_gates_should_noop_when_decision_mode_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    mod = run_hook_gates
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(_cmd_text(cmd))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "off")

    # When
    exit_code = mod.main(["--staged", "--decision-mode", "off"])

    # Then
    assert exit_code == 0
    assert calls == []


def test_run_hook_gates_should_gracefully_skip_when_agy_absent_in_headless_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = run_hook_gates
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        calls.append(text)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="context/scripts/decisions/config.py\n")
        return _completed(cmd, stdout="diff --git a/config.py b/config.py\n+x = 1\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setenv("DECISION_MODE", "system-one")
    monkeypatch.setenv("DECISION_ENGINE", "agy:gemini")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    # When
    exit_code = mod.main(["--staged", "--decision-engine", "agy:gemini"])

    # Then
    assert exit_code == 0
    assert not any("openrouter" in c.lower() for c in calls)
    assert not any("decide.py" in c for c in calls)
    captured = capsys.readouterr()
    combined = f"{captured.out}\n{captured.err}"
    assert "advisory-warn" in combined
    assert "headless-runtime-unavailable" in combined
    assert "openrouter:gemini" in combined or "openrouter:jev" in combined


# ---------------------------------------------------------------------------
# 2. context/scripts/decisions/run_checked.py
# ---------------------------------------------------------------------------


def test_run_checked_should_pass_through_stdout_and_exit_zero_on_success(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = run_checked
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        calls.append(text)
        return _completed(cmd, returncode=0, stdout="12 passed in 0.42s\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    state_file = tmp_path / "run_checked_state.json"

    # When
    exit_code = mod.main(["--state-file", str(state_file), "--", "pytest", "-q"])

    # Then
    assert exit_code == 0
    assert "12 passed in 0.42s" in capsys.readouterr().out
    assert not any("triage" in c for c in calls)


def test_run_checked_should_truncate_noisy_failing_output_preserving_tail(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = run_checked
    noisy_lines = [f"INFO noise line {idx}" for idx in range(1, 145)]
    noisy_lines.extend(
        [
            "Traceback (most recent call last):",
            "  File 'test_app.py', line 42, in test_boom",
            "AssertionError: expected 200 got 500",
        ]
    )
    noisy_output = "\n".join(noisy_lines) + "\n"

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "decide.py" in text and "triage" in text:
            triage_payload = {
                "action": "escalate-ide",
                "confidence": 0.91,
                "payload": {
                    "same-root-failure": False,
                    "escalation-action": "retry-once",
                },
            }
            return _completed(cmd, returncode=0, stdout=json.dumps(triage_payload))
        return _completed(cmd, returncode=1, stdout=noisy_output)

    monkeypatch.setattr(subprocess, "run", fake_run)
    state_file = tmp_path / "run_checked_state.json"

    # When
    exit_code = mod.main(["--state-file", str(state_file), "--", "pytest", "-q"])

    # Then
    assert exit_code != 0
    captured = capsys.readouterr()
    combined = f"{captured.out}\n{captured.err}"
    assert "AssertionError: expected 200 got 500" in combined
    output_lines = [line for line in captured.out.splitlines() if line.strip()]
    assert len(output_lines) <= 105


def test_run_checked_should_trigger_circuit_breaker_after_two_identical_root_failures(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = run_checked
    triage_responses = iter(
        [
            {
                "action": "pass",
                "confidence": 0.90,
                "payload": {
                    "same-root-failure": False,
                    "escalation-action": "retry",
                },
            },
            {
                "action": "escalate-ide",
                "confidence": 0.93,
                "payload": {
                    "same-root-failure": True,
                    "escalation-action": "escalate-ide",
                },
            },
        ]
    )

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "decide.py" in text and "triage" in text:
            return _completed(cmd, returncode=0, stdout=json.dumps(next(triage_responses)))
        return _completed(cmd, returncode=1, stdout="AssertionError: same root failure\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    state_file = tmp_path / "run_checked_state.json"

    # When
    first_exit = mod.main(["--state-file", str(state_file), "--", "pytest", "-q"])
    first_out = capsys.readouterr()
    second_exit = mod.main(["--state-file", str(state_file), "--", "pytest", "-q"])
    second_out = capsys.readouterr()

    # Then
    assert first_exit != 0
    assert "circuit-breaker" not in f"{first_out.out}\n{first_out.err}".lower()
    assert second_exit != 0
    combined_second = f"{second_out.out}\n{second_out.err}".lower()
    assert "circuit-breaker" in combined_second or "circuit breaker" in combined_second


def test_run_checked_should_reset_failure_streak_when_command_succeeds(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Given
    mod = run_checked
    state_file = tmp_path / "run_checked_state.json"
    state_file.write_text(
        json.dumps({"consecutive_same_root_failures": 1, "last_failure": "AssertionError: old"}),
        encoding="utf-8",
    )

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return _completed(cmd, returncode=0, stdout="ok\n")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    exit_code = mod.main(["--state-file", str(state_file), "--", "pytest", "-q"])

    # Then
    assert exit_code == 0
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved.get("consecutive_same_root_failures", 0) == 0


# ---------------------------------------------------------------------------
# 3. context/scripts/git/ship.py
# ---------------------------------------------------------------------------


def test_ship_should_escalate_immediately_when_commit_message_file_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = ship
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(_cmd_text(cmd))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    missing_msg = tmp_path / "does_not_exist_commit_msg.txt"

    # When
    exit_code = mod.main(["--commit-msg", str(missing_msg), "--files", "README.md"])

    # Then
    assert exit_code != 0
    assert not any("git commit" in c for c in calls)
    assert not any("git push" in c for c in calls)
    assert not any("gh pr create" in c for c in calls)
    captured = capsys.readouterr()
    assert "@orchestrator" in f"{captured.out}\n{captured.err}"


def test_ship_should_escalate_immediately_when_pr_body_file_is_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = ship
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(_cmd_text(cmd))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "feat(sys1): wire hooks\n\nBody text.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )
    missing_pr_body = tmp_path / "missing_pr_body.md"

    # When
    exit_code = mod.main(
        [
            "--commit-msg",
            str(commit_msg),
            "--files",
            "README.md",
            "--create-pr",
            "--pr-title",
            "feat(sys1): wire hooks",
            "--pr-body",
            str(missing_pr_body),
        ]
    )

    # Then
    assert exit_code != 0
    assert not any("git push" in c for c in calls)
    assert not any("gh pr create" in c for c in calls)
    captured = capsys.readouterr()
    assert "@orchestrator" in f"{captured.out}\n{captured.err}"


def test_ship_should_run_full_happy_path_for_commit_and_pr(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Given
    mod = ship
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        calls.append(text)
        if "decide.py" in text:
            return _completed(
                cmd,
                returncode=0,
                stdout=json.dumps({"action": "pass", "confidence": 0.96, "degraded": False}),
            )
        if "gh pr create" in text:
            return _completed(cmd, returncode=0, stdout="https://github.com/org/repo/pull/42\n")
        return _completed(cmd, returncode=0, stdout="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "feat(sys1): wire push hooks\n\nAdds runners.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )
    pr_body = tmp_path / "pr_body.md"
    pr_body.write_text("## Summary\nAdds push-based Sys1 hooks.\n", encoding="utf-8")

    # When
    exit_code = mod.main(
        [
            "--commit-msg",
            str(commit_msg),
            "--files",
            "README.md",
            "--scope",
            "README.md",
            "--create-pr",
            "--pr-title",
            "feat(sys1): wire push hooks",
            "--pr-body",
            str(pr_body),
        ]
    )

    # Then
    assert exit_code == 0
    scope_idx = next(i for i, c in enumerate(calls) if "file_scope.py" in c)
    add_idx = next(i for i, c in enumerate(calls) if "git add" in c)
    commit_idx = next(
        i for i, c in enumerate(calls) if "git commit" in c and "--only" in c and "-F" in c
    )
    push_idx = next(i for i, c in enumerate(calls) if "git push" in c)
    pr_idx = next(i for i, c in enumerate(calls) if "gh pr create" in c and "--body-file" in c)
    metrics_idx = next(
        i for i, c in enumerate(calls) if "pr_metrics.py" in c and "--pr" in c and "42" in c
    )
    cleanup_idx = next(i for i, c in enumerate(calls) if "cleanup_tmp.sh" in c)
    assert scope_idx < add_idx < commit_idx < push_idx < pr_idx < metrics_idx < cleanup_idx


def test_ship_should_escalate_without_pushing_when_protected_path_matched(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = ship
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(_cmd_text(cmd))
        return _completed(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "chore(models): tweak tier config\n\nBody.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )

    # When
    exit_code = mod.main(["--commit-msg", str(commit_msg), "--files", "context/models.yaml"])

    # Then
    assert exit_code != 0
    assert not any("git push" in c for c in calls)
    captured = capsys.readouterr()
    assert "@orchestrator" in f"{captured.out}\n{captured.err}"


def test_ship_should_escalate_without_pushing_when_gate_blocks_or_low_confidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = ship
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        calls.append(text)
        if "decide.py" in text and "safety" in text:
            return _completed(
                cmd,
                returncode=0,
                stdout=json.dumps({"action": "block", "confidence": 0.99, "degraded": False}),
            )
        return _completed(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "feat(sys1): update script\n\nBody.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )

    # When
    exit_code = mod.main(
        ["--commit-msg", str(commit_msg), "--files", "README.md", "--scope", "README.md"]
    )

    # Then
    assert exit_code != 0
    assert not any("git push" in c for c in calls)
    captured = capsys.readouterr()
    assert "@orchestrator" in f"{captured.out}\n{captured.err}"


def test_ship_should_escalate_without_pushing_when_git_commit_hook_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = ship
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        calls.append(text)
        if "decide.py" in text:
            return _completed(
                cmd,
                returncode=0,
                stdout=json.dumps({"action": "pass", "confidence": 0.95, "degraded": False}),
            )
        if "git commit" in text:
            return _completed(cmd, returncode=1, stderr="pre-commit hook failed")
        return _completed(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "feat(sys1): update script\n\nBody.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )

    # When
    exit_code = mod.main(
        ["--commit-msg", str(commit_msg), "--files", "README.md", "--scope", "README.md"]
    )

    # Then
    assert exit_code != 0
    assert not any("git push" in c for c in calls)
    captured = capsys.readouterr()
    assert "@orchestrator" in f"{captured.out}\n{captured.err}"


def test_ship_should_escalate_without_pushing_when_file_scope_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    mod = ship
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        calls.append(text)
        if "file_scope.py" in text:
            return _completed(cmd, returncode=1, stderr="Out-of-scope file modified")
        return _completed(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "feat(sys1): update script\n\nBody.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )

    # When
    exit_code = mod.main(
        ["--commit-msg", str(commit_msg), "--files", "README.md", "--scope", "README.md"]
    )

    # Then
    assert exit_code != 0
    assert not any("git commit" in c for c in calls)
    assert not any("git push" in c for c in calls)
    captured = capsys.readouterr()
    assert "@orchestrator" in f"{captured.out}\n{captured.err}"


# ---------------------------------------------------------------------------
# 4. Sprint 3 review & security regression tests
# ---------------------------------------------------------------------------


def test_run_hook_gates_should_exit_nonzero_on_escalate_ide_in_block_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="context/scripts/decisions/config.py\n")
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout="diff --git a/config.py b/config.py\n+x = 1\n")
        if "decide.py" in text:
            payload = {
                "action": "escalate-ide",
                "confidence": 0.40,
                "reason": "low-confidence",
                "degraded": True,
            }
            return _completed(cmd, stdout=json.dumps(payload))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = run_hook_gates.main(["--staged", "--mode", "block"])

    # Then
    assert exit_code != 0
    err = capsys.readouterr().err
    assert json.loads(err)["status"] == "block"


def test_run_hook_gates_should_warn_on_escalate_ide_in_advisory_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="context/scripts/decisions/config.py\n")
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout="diff --git a/config.py b/config.py\n+x = 1\n")
        if "decide.py" in text:
            payload = {"action": "escalate-ide", "confidence": 0.50, "degraded": True}
            return _completed(cmd, stdout=json.dumps(payload))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = run_hook_gates.main(["--staged", "--mode", "advisory-warn"])

    # Then
    assert exit_code == 0
    out = capsys.readouterr().out
    assert json.loads(out)["status"] == "advisory-warn"


def test_run_hook_gates_should_reject_range_starting_with_dash(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(_cmd_text(cmd))
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = run_hook_gates.main(["--range=-foo"])

    # Then
    assert exit_code != 0
    assert calls == []
    err = capsys.readouterr().err
    assert "invalid --range" in err.lower()


def test_run_hook_gates_should_fail_closed_when_git_diff_fails_in_block_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return _completed(cmd, returncode=128, stderr="fatal: bad revision")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = run_hook_gates.main(["--range", "bad..range", "--mode", "block"])

    # Then
    assert exit_code != 0
    err = capsys.readouterr().err
    assert "git diff" in err.lower()


@pytest.mark.parametrize(
    "path",
    [
        "AGENTS.md",
        "GEMINI.md",
        "context/rules/secrets.md",
        "sub/../context/rules/testing.md",
    ],
)
def test_run_hook_gates_should_not_skip_governance_markdown_as_docs_only(
    monkeypatch: pytest.MonkeyPatch,
    path: str,
) -> None:
    # Given
    decide_calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout=f"{path}\n")
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout=f"diff --git a/{path} b/{path}\n+rule\n")
        if "decide.py" in text:
            decide_calls.append(text)
            return _completed(
                cmd,
                stdout=json.dumps({"action": "pass", "confidence": 0.95, "degraded": False}),
            )
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("DECISION_MODE", "system-one")

    # When
    exit_code = run_hook_gates.main(["--staged"])

    # Then
    assert exit_code == 0
    assert any("safety" in c for c in decide_calls)
    assert any("compliance" in c for c in decide_calls)


@pytest.mark.parametrize(
    "path",
    [
        "a/../context/models.yaml",
        "context//models.yaml",
        ".github/workflows/pr-sys1-checks.yml",
        "context/scripts/decisions/run_hook_gates.py",
        "context/scripts/git/ship.py",
    ],
)
def test_ship_should_block_normalised_and_default_protected_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    path: str,
) -> None:
    # Given
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(_cmd_text(cmd))
        return _completed(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "chore: test\n\nBody.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )

    # When
    exit_code = ship.main(["--commit-msg", str(commit_msg), "--files", path, "--scope", path])

    # Then
    assert exit_code != 0
    assert not any("git push" in c for c in calls)
    assert "@orchestrator" in capsys.readouterr().err


def test_ship_should_escalate_when_no_explicit_scope_flags_provided(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    calls: list[str] = []

    def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(_cmd_text(cmd))
        return _completed(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text(
        "feat: readme\n\nBody.\n\nAgent-Session: agents=python-coder dispatch=orchestrator\n",
        encoding="utf-8",
    )

    # When
    exit_code = ship.main(["--commit-msg", str(commit_msg), "--files", "README.md"])

    # Then
    assert exit_code != 0
    assert not any("file_scope.py" in c for c in calls)
    assert not any("git commit" in c for c in calls)
    assert not any("git push" in c for c in calls)
    assert "explicit scope required" in capsys.readouterr().err.lower()


def test_ship_should_fail_closed_when_models_yaml_is_corrupted(tmp_path: Path) -> None:
    # Given
    bad_yaml = tmp_path / "models.yaml"
    bad_yaml.write_text("tiers: [unclosed\n", encoding="utf-8")

    # When / Then
    with pytest.raises(RuntimeError, match="Failed to load"):
        ship.find_protected_paths(["README.md"], models_path=bad_yaml)


def test_run_hook_gates_edge_branches(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Empty diff / no files -> skipped
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: _completed(cmd, returncode=0, stdout=""),
    )
    monkeypatch.setenv("DECISION_MODE", "system-one")
    assert run_hook_gates.main([]) == 0
    assert json.loads(capsys.readouterr().out)["reason"] == "no-applicable-gates"

    # --range happy path + non-JSON decide.py output + branch & engine forwarding
    seen_decide: list[str] = []

    def fake_range_run(cmd: Any, **kw: Any) -> subprocess.CompletedProcess[str]:
        text = _cmd_text(cmd)
        if "git" in text and "--name-only" in text:
            return _completed(cmd, stdout="services/api/app.py\n")
        if "git" in text and "diff" in text:
            return _completed(cmd, stdout="+x = 1\n")
        if "decide.py" in text:
            seen_decide.append(text)
            return _completed(cmd, returncode=0, stdout="not-json")
        return _completed(cmd)

    monkeypatch.setattr(subprocess, "run", fake_range_run)
    assert (
        run_hook_gates.main(
            ["--range", "HEAD~1...HEAD", "--decision-engine", "openrouter:jev", "--branch", "feat"]
        )
        == 0
    )
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "advisory-warn"
    assert any("--provider openrouter:jev" in c and "--branch feat" in c for c in seen_decide)

    # _collect_diff rejects leading dash and second git diff failure
    assert run_hook_gates._collect_diff(False, "-ext-diff")[2] is not None

    call_idx = 0

    def fake_second_fail(cmd: Any, **kw: Any) -> subprocess.CompletedProcess[str]:
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            return _completed(cmd, returncode=0, stdout="a.py\n")
        return _completed(cmd, returncode=128, stderr="boom")

    monkeypatch.setattr(subprocess, "run", fake_second_fail)
    assert "git diff failed" in (run_hook_gates._collect_diff(False, "a..b")[2] or "")

    # advisory-warn on first git diff failure exits 0 with warning
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: _completed(cmd, returncode=128, stderr="bad rev"),
    )
    assert run_hook_gates.main(["--range", "a..b", "--mode", "advisory-warn"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "advisory-warn"


def test_run_checked_edge_branches(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Missing command returns 2
    assert run_checked.main(["--"]) == 2
    assert "missing command" in capsys.readouterr().err

    # Corrupt / non-dict state files return defaults
    bad_state = tmp_path / "bad.json"
    bad_state.write_text("{corrupt", encoding="utf-8")
    assert run_checked._load_state(bad_state)["consecutive_same_root_failures"] == 0
    bad_state.write_text("[]", encoding="utf-8")
    assert run_checked._load_state(bad_state)["consecutive_same_root_failures"] == 0

    # truncate_output edge cases
    assert run_checked.truncate_output("a\nb\nc\n", max_lines=1) == "c\n"
    assert run_checked.truncate_output("", max_lines=5) == ""
    assert run_checked._extract_failure_signature("   \n\n") == ""

    # _parse_triage_verdict edge cases
    assert run_checked._parse_triage_verdict("not json") == (False, "")
    assert run_checked._parse_triage_verdict("[]") == (False, "")
    assert run_checked._parse_triage_verdict(
        json.dumps({"same_root_failure": True})
    ) == (True, "")
    assert run_checked._parse_triage_verdict(
        json.dumps({"same-root-failure": True, "action": "block"})
    ) == (True, "block")

    # _invoke_triage non-zero exit returns (False, "")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: _completed(cmd, returncode=1, stdout=""),
    )
    assert (
        run_checked._invoke_triage(
            command=["pytest"], returncode=1, truncated_output="err", last_failure=""
        )
        == (False, "")
    )

    # _invoke_triage OSError returns (False, "")
    def raise_os_error(cmd: Any, **kw: Any) -> subprocess.CompletedProcess[str]:
        raise OSError("no decide")

    monkeypatch.setattr(subprocess, "run", raise_os_error)
    assert (
        run_checked._invoke_triage(
            command=["pytest"], returncode=1, truncated_output="err", last_failure=""
        )
        == (False, "")
    )

    # Success with stderr forwards stderr
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: _completed(cmd, returncode=0, stdout="ok\n", stderr="warn\n"),
    )
    state_file = tmp_path / "ok_state.json"
    assert run_checked.main(["--state-file", str(state_file), "--", "cmd"]) == 0
    assert "warn" in capsys.readouterr().err


def test_ship_edge_branches(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # _normalise_path edge cases
    assert ship._normalise_path("   ") == ""
    assert ship._normalise_path(".") == ""
    assert ship._normalise_path("./a/../b//c.py") == "b/c.py"

    # _load_decision_yaml empty / missing / non-dict root
    missing = tmp_path / "missing.yaml"
    assert ship._load_decision_yaml(missing) == {}
    empty = tmp_path / "empty.yaml"
    empty.write_text("", encoding="utf-8")
    assert ship._load_decision_yaml(empty) == {}
    non_dict = tmp_path / "list.yaml"
    non_dict.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Invalid YAML root"):
        ship._load_decision_yaml(non_dict)

    # _matches_protected_pattern edge cases
    assert ship._matches_protected_pattern("", "context/models.yaml") is False
    assert ship._matches_protected_pattern("context/models.yaml", "") is False
    assert ship._matches_protected_pattern("context/validators/a.py", "context/validators") is True

    # _parse_pr_number edge cases
    assert ship._parse_pr_number("42\n") == "42"
    assert ship._parse_pr_number("no pr here") is None

    # Empty commit message & empty --files
    empty_msg = tmp_path / "empty_msg.txt"
    empty_msg.write_text("   \n", encoding="utf-8")
    assert ship.main(["--commit-msg", str(empty_msg), "--files", "README.md"]) != 0
    assert ship.main(["--commit-msg", str(empty_msg), "--files", "."]) != 0

    commit_msg = tmp_path / "commit_msg.txt"
    commit_msg.write_text("feat: x\n\nBody.\n", encoding="utf-8")
    pr_body = tmp_path / "pr_body.md"
    pr_body.write_text("## Summary\nOk.\n", encoding="utf-8")

    # Missing --pr-body and missing --pr-title
    assert ship.main(["--commit-msg", str(commit_msg), "--files", "README.md", "--create-pr"]) != 0
    assert (
        ship.main(
            [
                "--commit-msg",
                str(commit_msg),
                "--files",
                "README.md",
                "--create-pr",
                "--pr-body",
                str(pr_body),
            ]
        )
        != 0
    )

    # _run_gate failure modes: non-zero exit, bad JSON, non-dict, degraded, missing confidence, low confidence
    gate_responses = [
        _completed("decide", returncode=2, stderr="boom"),
        _completed("decide", returncode=0, stdout="{bad"),
        _completed("decide", returncode=0, stdout="[]"),
        _completed("decide", returncode=0, stdout=json.dumps({"degraded": True, "reason": "fault"})),
        _completed("decide", returncode=0, stdout=json.dumps({"action": "pass"})),
        _completed("decide", returncode=0, stdout=json.dumps({"action": "pass", "confidence": 0.1})),
    ]
    for resp in gate_responses:
        monkeypatch.setattr(subprocess, "run", lambda cmd, _r=resp, **kw: _r)
        assert ship._run_gate("safety", ["README.md"], "msg", "system-one") is not None

    # Optional scope flags forwarded
    seen_scope: list[str] = []

    def fake_scope_ok(cmd: Any, **kw: Any) -> subprocess.CompletedProcess[str]:
        seen_scope.append(_cmd_text(cmd))
        return _completed(cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_scope_ok)
    ns = ship._build_parser().parse_args(
        [
            "--commit-msg",
            str(commit_msg),
            "--files",
            "README.md",
            "--workflow",
            "w.yaml",
            "--phase",
            "1",
            "--subtask-plan",
            "s.yaml",
            "--subtask-id",
            "T1",
        ]
    )
    assert ship._run_file_scope(["README.md"], ns) is None
    assert "--workflow" in seen_scope[0] and "--subtask-plan" in seen_scope[0]

    # git add / git push / gh pr create / parse pr / pr_metrics / cleanup failures
    def make_ship_runner(fail_on: str):
        def runner(cmd: Any, **kw: Any) -> subprocess.CompletedProcess[str]:
            text = _cmd_text(cmd)
            if "decide.py" in text:
                return _completed(
                    cmd,
                    stdout=json.dumps({"action": "pass", "confidence": 0.99, "degraded": False}),
                )
            if fail_on in text:
                return _completed(cmd, returncode=1, stderr=f"{fail_on} failed")
            if "gh pr create" in text:
                if fail_on == "bad_pr_url":
                    return _completed(cmd, returncode=0, stdout="no-url\n")
                return _completed(cmd, returncode=0, stdout="https://github.com/o/r/pull/9\n")
            return _completed(cmd, returncode=0)

        return runner

    base_args = [
        "--commit-msg",
        str(commit_msg),
        "--files",
        "README.md",
        "--scope",
        "README.md",
        "--create-pr",
        "--pr-title",
        "feat: x",
        "--pr-body",
        str(pr_body),
        "--pr-base",
        "main",
        "--draft",
        "--decision-mode",
        "system-one",
    ]
    for marker in ("git add", "git push", "gh pr create", "bad_pr_url", "pr_metrics.py", "cleanup_tmp.sh"):
        monkeypatch.setattr(subprocess, "run", make_ship_runner(marker))
        assert ship.main(base_args) != 0
    _ = capsys.readouterr()
