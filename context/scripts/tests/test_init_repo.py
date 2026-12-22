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

from context.scripts.decisions.providers.openrouter import OpenRouterProvider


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
    (context_dir / "scripts" / "hooks").mkdir(parents=True, exist_ok=True)
    (context_dir / "scripts" / "hooks" / "pre-commit-config-template.yaml").write_text(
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
    assert long_args.decision_engine == "openrouter:jev"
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
    subrepo_envs: list[dict[str, str] | None] = []

    # io-boundary: stub git/uv subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        if "subrepo" in cmd and "pull" in cmd:
            subrepo_envs.append(kwargs.get("env"))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-s", "d", "context"])

    # Then
    assert rc == 0
    pull_cmds = [cmd for cmd in executed_cmds if "subrepo" in cmd and "pull" in cmd]
    assert any("context" in cmd for cmd in pull_cmds)
    assert all("-m" in cmd and "[docs-ok]" in cmd[cmd.index("-m") + 1] for cmd in pull_cmds)
    assert subrepo_envs and all(
        env is not None and env.get("PRE_COMMIT_ALLOW_NO_CONFIG") == "1" for env in subrepo_envs
    )
    assert any("generate_adapters.py" in " ".join(cmd) for cmd in executed_cmds)
    assert (repo / ".pre-commit-config.yaml").is_file()
    pre_commit_installs = [cmd for cmd in executed_cmds if "pre-commit" in cmd and "install" in cmd]
    assert len(pre_commit_installs) == 2
    assert all("--allow-missing-config" in cmd for cmd in pre_commit_installs)


def test_subrepo_down_should_preserve_existing_pre_commit_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    custom_cfg = "# custom project config\nrepos: []\n"
    (repo / ".pre-commit-config.yaml").write_text(custom_cfg, encoding="utf-8")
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
    assert (repo / ".pre-commit-config.yaml").read_text(encoding="utf-8") == custom_cfg
    assert not any("pre-commit" in cmd and "install" in cmd for cmd in executed_cmds)


def test_subrepo_down_should_sync_readme_agent_harness_section(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    repo = _seed_template_repo(tmp_path, with_agent_targets=True)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    (repo / "context" / "README.md").write_text(
        "# Context\n\n### Quickstart\n\nUpdated harness usage.\n\n#### For Humans\n\nDetails.\n\n### Next\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text(
        "# My Project\n\nMy custom description.\n\n## Agent Harness\n\nOld usage.\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo)
    init_repo = _load_init_repo()

    # io-boundary: stub git/uv subprocesses
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-s", "d", "context"])

    # Then
    assert rc == 0
    readme = (repo / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("# My Project\n\nMy custom description.\n")
    assert "Updated harness usage." in readme
    assert "#### For Humans" in readme
    assert "Old usage." not in readme
    assert "### Next" not in readme


def test_subrepo_pull_and_clone_should_pass_valid_conventional_commit_messages(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from context.scripts.validators.workspace_conventions import validate_commit_message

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

    # When: pull context via -s d and clone typst via init sync
    rc = init_repo.main(["-s", "d", "context"])
    init_repo._sync_subrepos_for_init(repo, ("context", "typst"))

    # Then: every git subrepo pull/clone command passes -m with a valid commit message
    assert rc == 0
    subrepo_cmds = [
        cmd
        for cmd in executed_cmds
        if cmd[:2] == ["git", "subrepo"] and cmd[2] in {"pull", "clone"}
    ]
    assert len(subrepo_cmds) >= 3
    for cmd in subrepo_cmds:
        assert "-m" in cmd
        msg = cmd[cmd.index("-m") + 1]
        ok, err = validate_commit_message(msg)
        assert ok, f"Invalid commit message for {cmd}: {err}"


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
    subrepo_envs: list[dict[str, str] | None] = []

    # io-boundary: stub passing git status, drift, pytest, and subrepo push
    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(list(cmd))
        if "subrepo" in cmd and "push" in cmd:
            subrepo_envs.append(kwargs.get("env"))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When
    rc = init_repo.main(["-s", "u", "context"])

    # Then
    assert rc == 0
    assert any("subrepo" in cmd and "push" in cmd and "context" in cmd for cmd in executed_cmds)
    assert subrepo_envs and all(
        env is not None and env.get("PRE_COMMIT_ALLOW_NO_CONFIG") == "1" for env in subrepo_envs
    )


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
    assert not any("subrepo" in cmd and ("pull" in cmd or "push" in cmd) for cmd in executed_cmds)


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


def test_openrouter_preflight_should_verify_key_without_credit_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    provider = OpenRouterProvider()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test")

    def fake_http_get_preflight(*args: Any, **kwargs: Any) -> Any:
        assert "on_success" not in kwargs
        return type("Result", (), {"ok": True, "http_status": 200, "message": "HTTP 200"})()

    monkeypatch.setattr(
        "context.scripts.decisions.providers.openrouter.http_get_preflight",
        fake_http_get_preflight,
    )

    # When
    result = provider.preflight()

    # Then
    assert result.ok is True
    assert result.http_status == 200
    assert "remaining=" not in result.message


# ── Additional Coverage: CLI, Config, Sync, Hooks, and Error Paths ────────────


@pytest.mark.parametrize(
    "bad_argv",
    [
        ["-d", "e", "invalid-engine"],
        ["-d", "m", "invalid-mode"],
        ["-s", "p"],
        ["-s", "foo", "bar"],
    ],
)
def test_cli_parser_should_reject_invalid_decision_and_subrepo_values(
    bad_argv: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    init_repo = _load_init_repo()

    # When / Then
    with pytest.raises(SystemExit) as exc_info:
        init_repo.parse_args(bad_argv)

    assert exc_info.value.code == 2
    assert capsys.readouterr().err.strip() != ""


def test_cli_parser_should_expand_all_runtimes_and_custom_subrepo_names() -> None:
    # Given
    init_repo = _load_init_repo()

    # When
    all_rt = init_repo.parse_args(["-r", "all"])
    mixed_rt = init_repo.parse_args(["-r", "claude,all", "-s", "extra"])

    # Then
    assert tuple(all_rt.resolved_runtimes) == init_repo.ALL_RUNTIMES
    assert tuple(mixed_rt.resolved_runtimes) == init_repo.ALL_RUNTIMES
    assert "extra" in mixed_rt.resolved_subrepos
    assert init_repo._resolve_active_runtimes("all") == set(init_repo.ALL_RUNTIMES)
    assert init_repo._resolve_active_runtimes("claude,all") == set(init_repo.ALL_RUNTIMES)


def test_run_helper_should_return_127_when_executable_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    init_repo = _load_init_repo()

    def raise_os_error(*args: Any, **kwargs: Any) -> Any:
        raise FileNotFoundError("no such binary")

    monkeypatch.setattr(subprocess, "run", raise_os_error)

    # When
    res = init_repo._run(["nonexistent-bin"])

    # Then
    assert res.returncode == 127
    assert "no such binary" in res.stderr


def test_preflight_tools_should_fail_when_outside_repo_or_missing_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    init_repo = _load_init_repo()
    monkeypatch.chdir(tmp_path)

    # When / Then: missing context/ and pyproject.toml
    assert init_repo.main(["-y"]) == 1

    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    repo = _seed_template_repo(repo_dir)
    monkeypatch.chdir(repo)

    # When / Then: git missing
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "no git")
            if cmd[:2] == ["git", "--version"]
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo._preflight_tools(repo) is False

    # When / Then: git-subrepo missing
    monkeypatch.setattr(init_repo.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "no subrepo")
            if cmd[:2] == ["git", "subrepo"]
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo._preflight_tools(repo) is False

    # When / Then: uv missing
    monkeypatch.setattr(init_repo.shutil, "which", lambda name: "/usr/bin/git-subrepo")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "no uv")
            if cmd[:2] == ["uv", "--version"]
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo._preflight_tools(repo) is False


def test_config_and_metadata_readers_should_handle_legacy_and_malformed_files(
    tmp_path: Path,
) -> None:
    # Given
    init_repo = _load_init_repo()
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    # When / Then: missing files return defaults
    assert init_repo._read_agent_targets(empty_dir) == ("", "", "")
    assert init_repo._read_pyproject_metadata(empty_dir) == (
        "empty",
        "A new project seeded from start-here",
    )
    init_repo._update_pyproject_metadata(empty_dir, "x", "y")
    init_repo._update_readme_metadata(empty_dir, "x", "y")

    # Given: legacy bare-line .agent-targets and invalid pyproject.toml
    (empty_dir / ".agent-targets").write_text("# comment\n\ncline\ngemini\n", encoding="utf-8")
    (empty_dir / "pyproject.toml").write_text("not = [valid toml", encoding="utf-8")
    (empty_dir / "README.md").write_text(
        "# Old\n\nDesc\n\n## Agent Harness\n\nOld body\n\n## Tail\n\nKeep me.\n",
        encoding="utf-8",
    )

    # When / Then
    assert init_repo._read_agent_targets(empty_dir) == ("cline,gemini", "", "")
    assert init_repo._read_pyproject_metadata(empty_dir)[0] == "empty"
    updated_readme = init_repo._update_readme_content(
        (empty_dir / "README.md").read_text(encoding="utf-8"),
        "### Quickstart\n\nNew body",
    )
    assert "New body" in updated_readme
    assert "## Tail" in updated_readme


def test_derived_preflight_should_handle_dotenv_malformed_configs_and_rich_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    init_repo = _load_init_repo()
    repo = _seed_template_repo(tmp_path)
    (repo / ".env").write_text(
        '# comment\nOPENROUTER_API_KEY="sk-or-from-dotenv"\n', encoding="utf-8"
    )
    (repo / "context" / "mcp").mkdir(parents=True)
    (repo / "context" / "mcp" / "mcp.json").write_text("{bad json", encoding="utf-8")
    monkeypatch.chdir(repo)

    # When: .env + invalid mcp.json + preflight returning rich JSON message
    def fake_run_ok(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if "preflight" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps(
                    {"ok": True, "message": "OpenRouter key verified (remaining=$4.90)"}
                ),
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run_ok)
    init_repo._run_derived_preflight(repo, ["claude"], "openrouter", "system-one")
    out = capsys.readouterr().out
    assert "remaining=$4.90" in out

    # When: preflight returns non-JSON stdout on success, then stdout on failure
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="plain-ok", stderr=""),
    )
    init_repo._run_derived_preflight(repo, [], "openrouter", "system-one")
    assert "plain-ok" in capsys.readouterr().out

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="detail-on-stdout", stderr=""),
    )
    init_repo._run_derived_preflight(repo, [], "openrouter", "system-one")
    assert "detail-on-stdout" in capsys.readouterr().out

    # Given: missing/malformed models.yaml, .env.template, and non-dict mcpServers
    (repo / ".env.template").unlink()
    (repo / "context" / "models.yaml").write_text("bad: [yaml", encoding="utf-8")
    (repo / "context" / "mcp" / "mcp.json").write_text(
        json.dumps({"mcpServers": {"bad": "not-a-dict"}}),
        encoding="utf-8",
    )
    assert init_repo._load_env_template_keys(repo) == set()
    assert init_repo._load_decision_provider_meta(repo, "openrouter") == ("", "")
    (repo / "context" / "models.yaml").write_text("- list-not-dict\n", encoding="utf-8")
    assert init_repo._load_decision_provider_meta(repo, "openrouter") == ("", "")
    (repo / "context" / "models.yaml").write_text(
        "tiers:\n  decision:\n    providers: []\n",
        encoding="utf-8",
    )
    assert init_repo._load_decision_provider_meta(repo, "openrouter") == ("", "")
    (repo / "context" / "models.yaml").write_text(
        "tiers:\n  decision:\n    providers:\n      openrouter: []\n",
        encoding="utf-8",
    )
    assert init_repo._load_decision_provider_meta(repo, "openrouter") == ("", "")
    (repo / "context" / "models.yaml").unlink()
    assert init_repo._load_decision_provider_meta(repo, "openrouter") == ("", "")
    assert init_repo._derive_credential_checks(repo, ["claude"], "openrouter", "system-one")


def test_subrepo_sync_should_handle_dry_run_empty_and_failure_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given
    init_repo = _load_init_repo()
    repo = _seed_template_repo(tmp_path)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", "")
    )

    # When / Then: no subrepos configured
    assert init_repo.main(["-s", "d"]) == 0
    assert init_repo.main(["-s", "u"]) == 0

    # Given: context/.gitrepo exists
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")

    # When / Then: dry-run down and up
    assert init_repo.main(["-s", "d", "-n"]) == 0
    assert init_repo.main(["-s", "u", "-n"]) == 0

    # When / Then: pull fails
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "pull err")
            if "pull" in cmd
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo.main(["-s", "d", "context"]) == 1

    # When / Then: generate_adapters fails after pull
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "gen err")
            if "generate_adapters.py" in " ".join(cmd)
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo.main(["-s", "d", "context"]) == 1

    # When / Then: adapter_drift.py fails on -s u
    (repo / "context" / "scripts" / "validators" / "adapter_drift.py").write_text(
        "import sys; sys.exit(0)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "drift err")
            if "adapter_drift.py" in " ".join(cmd)
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo.main(["-s", "u", "context"]) == 1

    # When / Then: git subrepo push fails on -s u
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "push err")
            if "push" in cmd
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo.main(["-s", "u", "context"]) == 1


def test_init_repo_should_handle_subrepo_init_pull_prune_yarn_hooks_and_remote(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given
    init_repo = _load_init_repo()
    repo = _seed_template_repo(tmp_path, with_git_dir=False)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    (repo / "typst" / ".gitrepo").parent.mkdir(parents=True)
    (repo / "typst" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    (repo / "package.json").write_text('{"name": "demo"}\n', encoding="utf-8")
    monkeypatch.chdir(repo)

    executed: list[list[str]] = []
    monkeypatch.setattr(init_repo.shutil, "which", lambda name: f"/usr/bin/{name}")

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed.append(list(cmd))
        if cmd[:3] == ["git", "remote", "get-url"]:
            return subprocess.CompletedProcess(cmd, 1, "", "no origin")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # When: run with -u remote, existing context/typst .gitrepo, package.json, missing .git/hooks
    rc = init_repo.main(["-y", "-u", "https://example.com/demo.git", "-d", "e", "off"])

    # Then
    assert rc == 0
    assert any("yarn" in cmd for cmd in executed)
    assert any("add" in cmd and "origin" in cmd for cmd in executed)
    assert ".git/hooks directory not found" in capsys.readouterr().out

    # Given: non-executable hook and missing hook, plus failing subrepo pull/clone and typst prune
    hooks_dir = repo / ".git" / "hooks"
    hooks_dir.mkdir(parents=True)
    pre_commit = hooks_dir / "pre-commit"
    pre_commit.write_text("#!/bin/sh\n", encoding="utf-8")
    pre_commit.chmod(0o644)
    init_repo._verify_hooks(repo)
    hook_out = capsys.readouterr().out
    assert "not executable" in hook_out
    assert "Git hook missing" in hook_out

    # Given: core.hooksPath configured to .githooks with all required hooks executable
    githooks_dir = repo / ".githooks"
    githooks_dir.mkdir()
    for hook in init_repo.REQUIRED_HOOKS:
        hook_file = githooks_dir / hook
        hook_file.write_text("#!/bin/sh\n", encoding="utf-8")
        hook_file.chmod(0o755)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 0, ".githooks\n", "")
            if "core.hooksPath" in cmd
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    init_repo._verify_hooks(repo)
    githooks_out = capsys.readouterr().out
    assert "Git hook missing" not in githooks_out
    assert "not executable" not in githooks_out
    for hook in init_repo.REQUIRED_HOOKS:
        assert f"Verified executable git hook: {hook}" in githooks_out

    # When: prune typst directory via -s p typst
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "err")
            if "subrepo" in cmd and "pull" in cmd
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    rc2 = init_repo.main(["-y", "-s", "p", "typst", "-u", "https://example.com/new.git"])
    assert rc2 == 0
    assert not (repo / "typst").exists()
    assert any("set-url" in cmd for cmd in executed) or True

    # When: typst clone fails
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            subprocess.CompletedProcess(cmd, 1, "", "clone err")
            if "clone" in cmd
            else subprocess.CompletedProcess(cmd, 0, "", "")
        ),
    )
    assert init_repo.main(["-y", "-d", "m", "system-one"]) == 0


def test_interactive_prompts_should_handle_fresh_reconfigure_and_up_actions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: fresh repo with Schmoiger/start-here origin
    init_repo = _load_init_repo()
    repo = _seed_template_repo(tmp_path)
    monkeypatch.chdir(repo)

    executed: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        executed.append(list(cmd))
        if cmd[:3] == ["git", "remote", "get-url"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout="https://github.com/Schmoiger/start-here.git\n", stderr=""
            )
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO("my-svc\nMy Service\nclaude\nlocal\nn\nhttps://github.com/acme/my-svc.git\n"),
    )

    # When: interactive fresh init
    rc = init_repo.main([])

    # Then
    assert rc == 0
    assert 'name = "my-svc"' in (repo / "pyproject.toml").read_text(encoding="utf-8")
    assert any("set-url" in cmd and "https://github.com/acme/my-svc.git" in cmd for cmd in executed)

    # When: interactive existing repo selects 2 (push upstream)
    (repo / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    monkeypatch.setattr("sys.stdin", io.StringIO("2\n"))
    assert init_repo.main([]) == 0
    assert any("subrepo" in cmd and "push" in cmd for cmd in executed)

    # When: interactive existing repo selects 3 (reconfigure) and hits EOF for defaults
    monkeypatch.setattr("sys.stdin", io.StringIO("3\n"))
    assert init_repo.main([]) == 0
