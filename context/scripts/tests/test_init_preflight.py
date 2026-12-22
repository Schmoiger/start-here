"""Integration tests for .env.template and ./init.sh pre-flight contract (INIT-004)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from context.scripts.validators import secrets as secrets_validator

REPO_ROOT = Path(__file__).resolve().parents[3]
INIT_SCRIPT = REPO_ROOT / "init.sh"
INIT_REPO_SCRIPT = REPO_ROOT / "context" / "scripts" / "setup" / "init_repo.py"
MODELS_YAML = REPO_ROOT / "context" / "models.yaml"
ENV_TEMPLATE = REPO_ROOT / ".env.template"

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

STUB_GENERATE_ADAPTERS = """\
import sys

if __name__ == "__main__":
    sys.exit(0)
"""

STUB_DECIDE_PY = """\
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def _read_dotenv_key(cwd: Path, key_name: str) -> str:
    dotenv = cwd / ".env"
    if not dotenv.is_file():
        return ""
    for line in dotenv.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        if k.strip() == key_name:
            return v.strip().strip('"').strip("'")
    return ""


def _format_openrouter_message(raw_body: str) -> str:
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return "OpenRouter key verified"
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return "OpenRouter key verified"
    parts: list[str] = []
    for label, field in (("remaining", "limit_remaining"), ("usage", "usage"), ("limit", "limit")):
        val = data.get(field)
        if isinstance(val, (int, float)):
            parts.append(f"{label}=${float(val):.2f}")
    if parts:
        return f"OpenRouter key verified ({', '.join(parts)})"
    return "OpenRouter key verified"


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    pf = sub.add_parser("preflight")
    pf.add_argument("--provider", default="openrouter")
    pf.add_argument("--timeout", type=float, default=5.0)
    args, _ = parser.parse_known_args()

    invocations_path = Path.cwd() / ".preflight-invocations.json"
    existing = []
    if invocations_path.is_file():
        existing = json.loads(invocations_path.read_text(encoding="utf-8"))
    existing.append(sys.argv[1:])
    invocations_path.write_text(json.dumps(existing), encoding="utf-8")

    if args.command != "preflight":
        return 0

    provider = args.provider
    if provider == "openrouter":
        api_key = os.environ.get("OPENROUTER_API_KEY", "").strip() or _read_dotenv_key(
            Path.cwd(), "OPENROUTER_API_KEY"
        )
        if not api_key:
            msg = "Missing OPENROUTER_API_KEY for provider openrouter"
            print(msg, file=sys.stderr)
            print(json.dumps({"ok": False, "provider": provider, "error-message": msg}))
            return 1

        preflight_url = os.environ.get("OPENROUTER_PREFLIGHT_URL", "").strip()
        if preflight_url:
            req = urllib.request.Request(
                preflight_url,
                headers={"Authorization": f"Bearer {api_key}"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=args.timeout) as resp:
                    body = resp.read().decode("utf-8", errors="replace")
                    message = _format_openrouter_message(body)
                    print(
                        json.dumps(
                            {
                                "ok": True,
                                "provider": provider,
                                "status": resp.status,
                                "message": message,
                                "body": body,
                            }
                        )
                    )
                    return 0
            except urllib.error.HTTPError as exc:
                raw_body = exc.read().decode("utf-8", errors="replace")
                print(f"HTTP {exc.code}: {raw_body}", file=sys.stderr)
                print(
                    json.dumps(
                        {
                            "ok": False,
                            "provider": provider,
                            "http-status": exc.code,
                            "error-message": raw_body,
                        }
                    )
                )
                return 1

    print(json.dumps({"ok": True, "provider": provider}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
"""


@contextmanager
def _mock_openrouter_server(status_code: int, payload: dict[str, object]) -> Iterator[str]:
    """Serve a local /api/v1/auth/key endpoint returning a fixed HTTP status and JSON body."""
    body_bytes = json.dumps(payload).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/api/v1/auth/key":
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body_bytes)))
                self.end_headers()
                self.wfile.write(body_bytes)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}/api/v1/auth/key"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _create_isolated_workspace(
    tmp_path: Path,
    *,
    existing_agent_targets: str | None = None,
) -> Path:
    """Create a minimal isolated repository root for running init.sh."""
    shutil.copy2(INIT_SCRIPT, tmp_path / "init.sh")
    (tmp_path / "init.sh").chmod(0o755)
    (tmp_path / ".python-version").write_text("3.14\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "sample-project"\nversion = "0.1.0"\n'
        'description = "Sample description"\nrequires-python = ">=3.12"\n'
        'dependencies = ["pyyaml>=6.0"]\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Sample Project\n\nSample description\n", encoding="utf-8"
    )

    setup_dir = tmp_path / "context" / "scripts" / "setup"
    setup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(INIT_REPO_SCRIPT, setup_dir / "init_repo.py")
    if MODELS_YAML.is_file():
        shutil.copy2(MODELS_YAML, tmp_path / "context" / "models.yaml")

    gen_dir = tmp_path / "context" / "scripts" / "generators"
    gen_dir.mkdir(parents=True, exist_ok=True)
    (gen_dir / "generate_adapters.py").write_text(STUB_GENERATE_ADAPTERS, encoding="utf-8")

    dec_dir = tmp_path / "context" / "scripts" / "decisions"
    dec_dir.mkdir(parents=True, exist_ok=True)
    (dec_dir / "decide.py").write_text(STUB_DECIDE_PY, encoding="utf-8")

    # Stub git-subrepo on PATH so CI runners without git-subrepo installed pass Step 1 pre-flight
    stub_bin = tmp_path / ".test-bin"
    stub_bin.mkdir(parents=True, exist_ok=True)
    git_subrepo_stub = stub_bin / "git-subrepo"
    git_subrepo_stub.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    git_subrepo_stub.chmod(0o755)

    if existing_agent_targets is not None:
        (tmp_path / ".agent-targets").write_text(existing_agent_targets, encoding="utf-8")

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://example.com/example/sample.git"],
        cwd=tmp_path,
        check=True,
    )
    return tmp_path


def _clean_env(
    overrides: dict[str, str] | None = None,
    *,
    stub_bin: Path | None = None,
) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("OPENROUTER_API_KEY", None)
    env.pop("OPENROUTER_PREFLIGHT_URL", None)
    env.pop("VIRTUAL_ENV", None)
    env.setdefault("UV_PROJECT_ENVIRONMENT", sys.prefix)
    env.setdefault("UV_NO_SYNC", "1")
    env.setdefault("UV_OFFLINE", "1")
    if stub_bin is not None:
        env["PATH"] = f"{stub_bin}{os.pathsep}{env.get('PATH', '')}"
    if overrides:
        env.update(overrides)
    return env


def _run_init(
    workspace: Path,
    args: list[str],
    *,
    env_overrides: dict[str, str] | None = None,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(workspace / "init.sh"), *args],
        cwd=workspace,
        env=_clean_env(env_overrides, stub_bin=workspace / ".test-bin"),
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _parse_agent_targets(path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            parsed[key.strip()] = value.strip()
    return parsed


def test_env_template_should_declare_empty_openrouter_api_key_when_read() -> None:
    # Given the repository .env.template file
    content = ENV_TEMPLATE.read_text(encoding="utf-8")
    non_comment_lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    # When validating .env.template declarations and scanning for secret leaks
    violations = secrets_validator.scan_file_for_secrets(ENV_TEMPLATE)

    # Then OPENROUTER_API_KEY="" is declared cleanly without secret violations
    assert 'OPENROUTER_API_KEY=""' in non_comment_lines
    assert violations == []


def test_init_help_should_document_hierarchical_cli_flags_when_invoked() -> None:
    # Given the repository init.sh script
    # When invoking init.sh --help
    result = subprocess.run(
        ["bash", str(INIT_SCRIPT), "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )

    # Then help exits 0 and documents hierarchical flags without legacy --offline-ok
    assert result.returncode == 0
    normalized = re.sub(r"\s+", " ", re.sub(r"-\n\s+", "-", result.stdout))
    for flag in ("--decision", "--subrepo", "--project", "--runtime", "--yolo", "--dry-run"):
        assert flag in normalized
    for choice in ("openrouter", "typesafe", "local", "off", "system-one"):
        assert choice in normalized
    assert "--offline-ok" not in normalized
    assert "--decision-engine" not in normalized
    assert "--decision-mode" not in normalized


def test_init_should_persist_kebab_case_agent_targets_and_display_balance_when_system_one_selected(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace with a valid OPENROUTER_API_KEY and a healthy /api/v1/auth/key mock
    workspace = _create_isolated_workspace(tmp_path)
    with _mock_openrouter_server(
        200,
        {"data": {"label": "test", "usage": 0.1, "limit": 5.0, "limit_remaining": 4.9}},
    ) as preflight_url:
        # When running init.sh non-interactively with hierarchical decision & subrepo flags
        result = _run_init(
            workspace,
            [
                "-y",
                "-r",
                "cline",
                "--decision",
                "engine",
                "openrouter",
                "--decision",
                "mode",
                "system-one",
                "--subrepo",
                "prune",
                "typst",
            ],
            env_overrides={
                "OPENROUTER_API_KEY": "placeholder-openrouter-key",
                "OPENROUTER_PREFLIGHT_URL": preflight_url,
            },
        )

    # Then init.sh succeeds, persists kebab-case .agent-targets, invokes decide.py, and displays balance
    assert result.returncode == 0, result.stderr
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "cline"
    assert targets.get("decision-engine") == "openrouter:jev"
    assert targets.get("decision-mode") == "system-one"

    invocations = json.loads(
        (workspace / ".preflight-invocations.json").read_text(encoding="utf-8")
    )
    assert ["preflight", "--provider", "openrouter"] in invocations
    assert "remaining=$4.90" in result.stdout


def test_init_should_default_decision_mode_to_off_when_non_interactive_without_prior_config(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace with no existing .agent-targets file
    workspace = _create_isolated_workspace(tmp_path)

    # When running init.sh -y with only runtime selection and typst pruned
    result = _run_init(workspace, ["-y", "-r", "cline", "--subrepo", "prune", "typst"])

    # Then .agent-targets uses kebab-case keys and defaults decision-mode to off
    assert result.returncode == 0, result.stderr
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "cline"
    assert "decision-engine" in targets
    assert targets.get("decision-mode") == "off"


def test_init_should_preserve_existing_agent_targets_decision_config_when_re_run_with_yolo(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace with pre-existing kebab-case .agent-targets configuration
    workspace = _create_isolated_workspace(
        tmp_path,
        existing_agent_targets=(
            "# Target AI coding runtimes and decision engine configured by init.sh\n"
            "runtimes=claude\n"
            "decision-engine=local\n"
            "decision-mode=system-one\n"
        ),
    )

    # When re-running init.sh --yolo without overriding flags
    result = _run_init(workspace, ["--yolo", "--subrepo", "prune", "typst"])

    # Then existing runtimes, decision-engine, and decision-mode values are preserved
    assert result.returncode == 0, result.stderr
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "claude"
    assert targets.get("decision-engine") == "local"
    assert targets.get("decision-mode") == "system-one"


def test_init_preflight_should_surface_missing_key_warning_without_overwriting_targets_when_non_interactive(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace without OPENROUTER_API_KEY in env or .env
    workspace = _create_isolated_workspace(tmp_path)

    # When running init.sh -y requesting openrouter system-one
    result = _run_init(
        workspace,
        [
            "-y",
            "-r",
            "cline",
            "--decision",
            "engine",
            "openrouter",
            "--decision",
            "mode",
            "system-one",
            "--subrepo",
            "prune",
            "typst",
        ],
    )

    # Then init.sh surfaces the missing key warning and keeps .agent-targets unchanged
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, combined
    assert "OPENROUTER_API_KEY" in combined
    assert "keeping .agent-targets unchanged" in combined
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "cline"
    assert targets.get("decision-engine") == "openrouter:jev"
    assert targets.get("decision-mode") == "system-one"


def test_init_preflight_should_surface_verbatim_http_402_error_without_overwriting_targets_when_non_interactive(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace and a mocked OpenRouter /api/v1/auth/key returning HTTP 402
    workspace = _create_isolated_workspace(tmp_path)
    error_message = "Insufficient credits: balance is $0.00"
    with _mock_openrouter_server(
        402,
        {"error": {"message": error_message, "code": 402}},
    ) as preflight_url:
        # When running init.sh -y with openrouter system-one
        result = _run_init(
            workspace,
            [
                "-y",
                "-r",
                "cline",
                "--decision",
                "engine",
                "openrouter",
                "--decision",
                "mode",
                "system-one",
                "--subrepo",
                "prune",
                "typst",
            ],
            env_overrides={
                "OPENROUTER_API_KEY": "placeholder-openrouter-key",
                "OPENROUTER_PREFLIGHT_URL": preflight_url,
            },
        )

    # Then init.sh prints the verbatim upstream error and keeps .agent-targets unchanged
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, combined
    assert error_message in combined
    assert "keeping .agent-targets unchanged" in combined
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("decision-engine") == "openrouter:jev"
    assert targets.get("decision-mode") == "system-one"


def test_init_dry_run_should_surface_preflight_status_without_mutating_disk_when_invoked(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace and a healthy mocked OpenRouter /api/v1/auth/key endpoint
    workspace = _create_isolated_workspace(tmp_path)
    with _mock_openrouter_server(
        200,
        {"data": {"label": "test", "usage": 1.25, "limit": 10.0, "limit_remaining": 8.75}},
    ) as preflight_url:
        # When running init.sh with --dry-run
        result = _run_init(
            workspace,
            [
                "--dry-run",
                "-r",
                "cline",
                "--decision",
                "engine",
                "openrouter",
                "--decision",
                "mode",
                "system-one",
                "--subrepo",
                "prune",
                "typst",
            ],
            env_overrides={
                "OPENROUTER_API_KEY": "placeholder-openrouter-key",
                "OPENROUTER_PREFLIGHT_URL": preflight_url,
            },
        )

    # Then init.sh surfaces rich preflight status and does not write .agent-targets
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, combined
    assert "remaining=$8.75" in combined
    assert not (workspace / ".agent-targets").exists()


def test_init_subrepo_prune_should_remove_typst_directory_when_invoked(tmp_path: Path) -> None:
    # Given an isolated workspace containing an existing typst/ directory
    workspace = _create_isolated_workspace(tmp_path)
    typst_dir = workspace / "typst"
    typst_dir.mkdir()
    (typst_dir / "README.md").write_text("# Typst\n", encoding="utf-8")

    # When running init.sh -y with --subrepo prune typst
    result = _run_init(workspace, ["-y", "-r", "cline", "--subrepo", "prune", "typst"])

    # Then init.sh succeeds and removes typst/
    assert result.returncode == 0, result.stderr
    assert not typst_dir.exists()


def test_init_fallback_should_abort_without_pulling_when_user_declines(tmp_path: Path) -> None:
    # Given an older context/ subrepo missing context/scripts/setup/init_repo.py
    workspace = _create_isolated_workspace(tmp_path)
    (workspace / "context" / "scripts" / "setup" / "init_repo.py").unlink()
    (workspace / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    pull_log = workspace / ".subrepo-pull.log"
    git_subrepo_stub = workspace / ".test-bin" / "git-subrepo"
    git_subrepo_stub.write_text(
        f'#!/usr/bin/env bash\necho "$@" >> "{pull_log}"\nexit 0\n',
        encoding="utf-8",
    )
    git_subrepo_stub.chmod(0o755)

    # When running init.sh and declining the context/ pull prompt
    result = _run_init(workspace, ["--help"], stdin_text="n\n")

    # Then init.sh exits non-zero with guidance and does not invoke git subrepo pull
    assert result.returncode != 0
    assert "Skipped pulling context/" in result.stderr
    assert not pull_log.exists()


def test_init_fallback_should_reject_dirty_working_tree_when_user_accepts_pull(
    tmp_path: Path,
) -> None:
    # Given an older context/ subrepo missing init_repo.py in a dirty working tree
    workspace = _create_isolated_workspace(tmp_path)
    (workspace / "context" / "scripts" / "setup" / "init_repo.py").unlink()
    (workspace / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")

    # When running init.sh and accepting the context/ pull prompt with uncommitted files
    result = _run_init(workspace, ["--help"], stdin_text="y\n")

    # Then init.sh aborts with a clear dirty-working-tree error
    assert result.returncode != 0
    assert "Working tree has uncommitted changes" in result.stderr


def test_init_fallback_should_pull_context_subrepo_when_clean_and_user_accepts(
    tmp_path: Path,
) -> None:
    # Given a clean repo with an older context/ subrepo missing init_repo.py
    workspace = _create_isolated_workspace(tmp_path)
    init_repo_path = workspace / "context" / "scripts" / "setup" / "init_repo.py"
    init_repo_path.unlink()
    (workspace / "context" / ".gitrepo").write_text("[subrepo]\n", encoding="utf-8")
    (workspace / ".gitignore").write_text(".test-bin/\n.subrepo-pull.log\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=workspace, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=workspace, check=True)

    pull_log = workspace / ".subrepo-pull.log"
    git_subrepo_stub = workspace / ".test-bin" / "git-subrepo"
    git_subrepo_stub.write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$@" >> "{pull_log}"\n'
        'if [[ "$1" == "pull" && "$2" == "context" ]]; then\n'
        f'  cp "{INIT_REPO_SCRIPT}" "{init_repo_path}"\n'
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    git_subrepo_stub.chmod(0o755)

    # When running init.sh --help and accepting the context/ pull prompt
    result = _run_init(workspace, ["--help"], stdin_text="y\n")

    # Then init.sh pulls context/ and delegates cleanly to init_repo.py
    assert result.returncode == 0, result.stderr
    assert "pull context" in pull_log.read_text(encoding="utf-8")
    assert "--project" in result.stdout
