"""Detroit-school unit tests for context/scripts/setup/init_repo.py (INIT-001)."""

from __future__ import annotations

import importlib
import io
import json
import os
import stat
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from context.scripts.decisions.providers.openrouter import _evaluate_openrouter_auth_body


def _load_init_repo() -> ModuleType:
    """Import context.scripts.setup.init_repo at test runtime so RED fails per-test."""
    return importlib.import_module("context.scripts.setup.init_repo")


def _seed_template_repo(
    root: Path,
    *,
    with_agent_targets: bool = False,
    with_git_dir: bool = True,
    with_mcp_json: bool = False,
) -> Path:
    """Create a minimal isolated repository tree in tmp_path."""
    (root / "pyproject.toml").write_text(
        '[project]\nname = "start-here"\nversion = "0.1.0"\ndescription = "Seed template"\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "# Start Here\n\nSeed template\n\n## Overview\n\nDemo project.\n",
        encoding="utf-8",
    )
    (root / ".env.template").write_text(
        'OPENROUTER_API_KEY=""\nANTHROPIC_API_KEY=""\nOPENAI_API_KEY=""\nGEMINI_API_KEY=""\n',
        encoding="utf-8",
    )

    context_dir = root / "context"
    (context_dir / "scripts" / "generators").mkdir(parents=True)
    (context_dir / "scripts" / "validators").mkdir(parents=True)
    (context_dir / "scripts" / "setup").mkdir(parents=True)
    (context_dir / "scripts" / "tests").mkdir(parents=True)

    (context_dir / "README.md").write_text(
        "# Agentic Framework\n\n### Quickstart\n\nRun `./init.sh -y` to bootstrap.\n\n## Other\n",
        encoding="utf-8",
    )
    (context_dir / "models.yaml").write_text(
        """\
tiers:
  decision:
    default-provider: "openrouter"
    providers:
      openrouter:
        base-url: "https://openrouter.ai/api/v1"
        preflight-endpoint: "https://openrouter.ai/api/v1/auth/key"
        api-key-env: "OPENROUTER_API_KEY"
      typesafe:
        base-url: "https://api.typesafe.ai/v1"
        api-key-env: "TYPESAFE_API_KEY"
      local:
        base-url: "http://127.0.0.1:11434/v1"
        api-key-env: ""
""",
        encoding="utf-8",
    )
    (context_dir / "scripts" / "pre-commit-config-template.yaml").write_text(
        "repos: []\n",
        encoding="utf-8",
    )
    (context_dir / "scripts" / "generators" / "generate_adapters.py").write_text(
        "import sys\nsys.exit(0)\n",
        encoding="utf-8",
    )
    (context_dir / "scripts" / "setup" / "install_system_deps.py").write_text(
        "import sys\nsys.exit(0)\n",
        encoding="utf-8",
    )

    if with_mcp_json:
        (context_dir / "mcp").mkdir(parents=True)
        (context_dir / "mcp" / "mcp.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "firecrawl": {
                            "command": "npx",
                            "env": {"FIRECRAWL_API_KEY": ""},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

    if with_agent_targets:
        (root / ".agent-targets").write_text(
            "runtimes=cline,gemini\ndecision-engine=openrouter\ndecision-mode=off\n",
            encoding="utf-8",
        )

    if with_git_dir:
        hooks_dir = root / ".git" / "hooks"
        hooks_dir.mkdir(parents=True)
        for hook_name in ("pre-commit", "prepare-commit-msg", "commit-msg"):
            hook_path = hooks_dir / hook_name
            hook_path.write_text("#!/usr/bin/env sh\nexit 0\n", encoding="utf-8")
            hook_path.chmod(hook_path.stat().st_mode | stat.S_IXUSR)

    return root


# ── Hierarchical CLI Argument Parsing ─────────────────────────────────────────


def test_cli_parser_should_parse_long_and_short_project_flags_when_repeatable() -> None:
    # Given
    init_repo = _load_init_repo()

    # When
    long_args = init_repo.parse_args(
        ["--project", "name", "my-app", "--project", "desc", "My awesome app"]
    )
    short_args = init_repo.parse_args(["-p", "n", "short-app", "-p", "d", "Short desc"])

    # Then
    assert long_args.project_name == "my-app"
    assert long_args.project_desc == "My awesome app"
    assert short_args.project_name == "short-app"
    assert short_args.project_desc == "Short desc"


def test_cli_parser_should_parse_decision_engine_and_mode_when_repeatable() -> None:
    # Given
    init_repo = _load_init_repo()

    # When
    long_args = init_repo.parse_args(
        ["--decision", "engine", "openrouter", "--decision", "mode", "system-one"]
    )
    short_args = init_repo.parse_args(["-d", "e", "local", "-d", "m", "off"])

    # Then
    assert long_args.decision_engine == "openrouter"
    assert long_args.decision_mode == "system-one"
    assert short_args.decision_engine == "local"
    assert short_args.decision_mode == "off"


def test_cli_parser_should_parse_subrepo_actions_and_names_when_provided() -> None:
    # Given
    init_repo = _load_init_repo()

    # When
    args = init_repo.parse_args(
        [
            "--subrepo",
            "context",
            "-s",
            "p",
            "typst",
            "--subrepo",
            "down",
            "context",
            "-s",
            "u",
        ]
    )

    # Then
    assert "context" in args.subrepo_include
    assert "typst" in args.subrepo_prune
    assert "context" in args.subrepo_down
    assert args.subrepo_up is not None


def test_cli_parser_should_apply_yolo_defaults_when_non_interactive_flag_set() -> None:
    # Given
    init_repo = _load_init_repo()

    # When
    args = init_repo.parse_args(["-y"])

    # Then
    assert args.yolo is True
    assert set(args.resolved_runtimes) == {"cline", "gemini"}
    assert set(args.resolved_subrepos) == {"context", "typst"}


def test_cli_parser_should_accept_runtime_remote_dry_run_and_help_flags() -> None:
    # Given
    init_repo = _load_init_repo()

    # When
    args = init_repo.parse_args(
        ["-r", "claude,gemini", "-u", "https://github.com/acme/demo.git", "-n"]
    )

    # Then
    assert args.runtime == "claude,gemini"
    assert args.git_remote == "https://github.com/acme/demo.git"
    assert args.dry_run is True

    with pytest.raises(SystemExit) as help_exc:
        init_repo.parse_args(["--help"])
    assert help_exc.value.code == 0


@pytest.mark.parametrize(
    "bad_argv",
    [
        ["-p", "foo", "bar"],
        ["--project", "unknown", "val"],
        ["-d", "foo", "bar"],
        ["-s", "a", "b", "c"],
    ],
)
def test_cli_parser_should_exit_2_when_invalid_sub_keys_provided(
    bad_argv: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    init_repo = _load_init_repo()

    # When / Then
    with pytest.raises(SystemExit) as exc_info:
        init_repo.parse_args(bad_argv)

    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert captured.err.strip() != ""


# ── .agent-targets Persistence & Runtime Pruning ──────────────────────────────


def test_init_repo_should_persist_kebab_case_agent_targets_when_configured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path)
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    # io-boundary: stub external git/uv/yarn subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-y", "-r", "claude,gemini", "-d", "e", "local", "-d", "m", "off"])

    # Then
    assert rc == 0
    targets_text = (repo / ".agent-targets").read_text(encoding="utf-8")
    assert "runtimes=claude,gemini" in targets_text
    assert "decision-engine=local" in targets_text
    assert "decision-mode=off" in targets_text


def test_init_repo_should_prune_unselected_runtimes_when_subset_selected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / "CLAUDE.md").write_text("# Claude", encoding="utf-8")
    (repo / ".agents" / "skills").mkdir(parents=True)
    (repo / "GEMINI.md").write_text("# Gemini", encoding="utf-8")
    (repo / ".clinerules").mkdir()
    (repo / "CLINE.md").write_text("# Cline", encoding="utf-8")
    (repo / ".github" / "instructions").mkdir(parents=True)
    (repo / ".github" / "copilot-instructions.md").write_text("# Copilot", encoding="utf-8")
    (repo / ".openai").mkdir()
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    # io-boundary: stub external subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-y", "-r", "claude", "-d", "m", "off"])

    # Then
    assert rc == 0
    assert (repo / ".claude").exists()
    assert (repo / "CLAUDE.md").exists()
    assert not (repo / ".agents" / "skills").exists()
    assert not (repo / "GEMINI.md").exists()
    assert not (repo / ".clinerules").exists()
    assert not (repo / "CLINE.md").exists()
    assert not (repo / ".github" / "copilot-instructions.md").exists()
    assert not (repo / ".openai").exists()


# ── Metadata Updates ──────────────────────────────────────────────────────────


def test_init_repo_should_update_pyproject_and_readme_when_project_flags_given(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path)
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    # io-boundary: stub external subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(
        [
            "-y",
            "-p",
            "n",
            "billing-api",
            "-p",
            "d",
            "Serverless billing service",
            "-d",
            "m",
            "off",
        ]
    )

    # Then
    assert rc == 0
    pyproject_text = (repo / "pyproject.toml").read_text(encoding="utf-8")
    readme_text = (repo / "README.md").read_text(encoding="utf-8")
    assert 'name = "billing-api"' in pyproject_text
    assert 'description = "Serverless billing service"' in pyproject_text
    assert "# Billing Api" in readme_text
    assert "Serverless billing service" in readme_text
    assert "## Agent Harness" in readme_text
    assert "### Quickstart" in readme_text


# ── Interactive Existing-Repo Guidance ────────────────────────────────────────


def test_init_repo_should_guide_existing_repo_action_when_interactive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    executed_cmds: list[list[str]] = []

    # io-boundary: stub external subprocesses and stdin
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr("sys.stdin", io.StringIO("1\n"))

    # When
    rc = init_repo.main([])

    # Then
    assert rc == 0
    assert any("subrepo" in cmd and "pull" in cmd for cmd in executed_cmds)


# ── Subrepo Sync (-s d / -s u) & Dirty-Tree Guard ─────────────────────────────


def test_subrepo_down_should_pull_and_regenerate_adapters_when_clean(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    executed_cmds: list[list[str]] = []

    # io-boundary: stub git/uv subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-s", "d", "context"])

    # Then
    assert rc == 0
    assert any("subrepo" in cmd and "pull" in cmd and "context" in cmd for cmd in executed_cmds)
    assert any("generate_adapters.py" in " ".join(cmd) for cmd in executed_cmds)


def test_subrepo_up_should_abort_without_push_when_drift_or_tests_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    executed_cmds: list[list[str]] = []

    # io-boundary: simulate clean git status but failing pytest/drift gate
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        cmd_str = " ".join(cmd)
        if "pytest" in cmd_str or "adapter_drift.py" in cmd_str:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="gate failed")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-s", "u", "context"])

    # Then
    assert rc != 0
    assert not any("subrepo" in cmd and "push" in cmd for cmd in executed_cmds)


def test_subrepo_up_should_push_when_drift_and_tests_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    executed_cmds: list[list[str]] = []

    # io-boundary: stub passing git status, drift, pytest, and subrepo push
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-s", "u", "context"])

    # Then
    assert rc == 0
    assert any("subrepo" in cmd and "push" in cmd and "context" in cmd for cmd in executed_cmds)


@pytest.mark.parametrize("subrepo_flag", [["-s", "d", "context"], ["-s", "u", "context"]])
def test_subrepo_sync_should_reject_dirty_working_tree_before_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    subrepo_flag: list[str],
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    executed_cmds: list[list[str]] = []

    # io-boundary: simulate dirty git working tree
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        if "status" in cmd and "--porcelain" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout=" M README.md\n", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(subrepo_flag)

    # Then
    assert rc != 0
    assert not any("subrepo" in cmd for cmd in executed_cmds)


# ── Dry-Run & Artefacts Reset Guard ───────────────────────────────────────────


def test_dry_run_should_print_inventory_without_mutating_disk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path)
    (repo / ".openai").mkdir()
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    executed_cmds: list[list[str]] = []

    # io-boundary: stub external subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-n", "-y", "-p", "n", "changed-name", "-r", "claude", "-d", "m", "off"])

    # Then
    assert rc == 0
    assert not (repo / ".agent-targets").exists()
    assert 'name = "start-here"' in (repo / "pyproject.toml").read_text(encoding="utf-8")
    assert (repo / ".openai").exists()
    assert any(
        "generate_adapters.py" in " ".join(cmd) and "--dry-run" in cmd for cmd in executed_cmds
    )
    out = capsys.readouterr().out
    assert "dry-run" in out.lower() or "Dry run" in out


def test_artefacts_reset_should_run_only_on_fresh_init_not_existing_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    existing_task = repo / "artefacts" / "build" / "tasks-feature-x.md"
    existing_task.parent.mkdir(parents=True)
    existing_task.write_text("# Keep me\n", encoding="utf-8")
    legacy_file = repo / "artefacts" / "build" / "tasks-align-framework.md"
    legacy_file.write_text("# Legacy\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    # io-boundary: stub external subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-y", "-d", "m", "off"])

    # Then
    assert rc == 0
    assert existing_task.exists()
    assert legacy_file.exists()


# ── System Dependencies & Hook Verification ───────────────────────────────────


def test_init_repo_should_invoke_install_system_deps_and_verify_executable_hooks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_git_dir=True)
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    executed_cmds: list[list[str]] = []

    # io-boundary: stub external subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-y", "-d", "m", "off"])

    # Then
    assert rc == 0
    assert any("install_system_deps.py" in " ".join(cmd) for cmd in executed_cmds)
    for hook in ("pre-commit", "prepare-commit-msg", "commit-msg"):
        hook_path = repo / ".git" / "hooks" / hook
        assert hook_path.is_file()
        assert os.access(hook_path, os.X_OK)


# ── Derived API Pre-flight & Rich Status Metadata ─────────────────────────────


def test_derived_preflight_should_surface_verbatim_error_without_mutating_agent_targets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_mcp_json=True)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-invalid")
    init_repo = _load_init_repo()

    # io-boundary: stub subprocesses and simulate HTTP 401 verbatim error from decide.py/preflight
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if "preflight" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                1,
                stdout="",
                stderr='HTTP 401: {"error":{"message":"Invalid credentials","code":401}}',
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-y", "-d", "e", "openrouter", "-d", "m", "system-one"])

    # Then
    assert rc == 0
    targets_text = (repo / ".agent-targets").read_text(encoding="utf-8")
    assert "decision-mode=system-one" in targets_text
    combined = capsys.readouterr().out + capsys.readouterr().err
    assert "Invalid credentials" in combined


def test_openrouter_auth_body_should_include_balance_details_when_credits_available() -> None:
    # Given
    payload = {
        "data": {
            "limit": 10.0,
            "usage": 2.5,
            "limit_remaining": 7.5,
        }
    }

    # When
    result = _evaluate_openrouter_auth_body(payload)

    # Then
    assert result.ok is True
    assert result.http_status == 200
    assert "7.50" in result.message
    assert "2.50" in result.message
    assert "10.00" in result.message
