"""Tests for .env.template and init.sh pre-flight decision-engine contract (SYS1-003)."""

from __future__ import annotations

import json
import os
import pty
import re
import select
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from context.scripts.validators import secrets as secrets_validator

REPO_ROOT = Path(__file__).resolve().parents[3]
INIT_SCRIPT = REPO_ROOT / "init.sh"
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


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    pf = sub.add_parser("preflight")
    pf.add_argument("--provider", default="openrouter")
    pf.add_argument("--timeout", type=float, default=5.0)
    pf.add_argument("--offline-ok", action="store_true")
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
                    print(json.dumps({"ok": True, "provider": provider, "status": resp.status, "body": body}))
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
        'description = "Sample description"\nrequires-python = ">=3.12"\ndependencies = []\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# Sample Project\n\nSample description\n", encoding="utf-8")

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
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(workspace / "init.sh"), *args],
        cwd=workspace,
        env=_clean_env(env_overrides, stub_bin=workspace / ".test-bin"),
        capture_output=True,
        text=True,
        timeout=30,
    )


def _run_init_interactive(
    workspace: Path,
    args: list[str],
    *,
    env_overrides: dict[str, str] | None = None,
    recovery_choice: str = "o",
) -> tuple[int, str]:
    """Run init.sh attached to a PTY and answer interactive prompts."""
    master_fd, slave_fd = pty.openpty()
    proc = subprocess.Popen(
        ["bash", str(workspace / "init.sh"), *args],
        cwd=workspace,
        env=_clean_env(env_overrides, stub_bin=workspace / ".test-bin"),
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        close_fds=True,
    )
    os.close(slave_fd)

    output_chunks: list[str] = []
    pending_prompt = ""
    deadline = time.monotonic() + 25.0

    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master_fd], [], [], 0.2)
            if ready:
                try:
                    data = os.read(master_fd, 4096)
                except OSError:
                    break
                if not data:
                    break
                text = data.decode("utf-8", errors="replace")
                output_chunks.append(text)
                pending_prompt += ANSI_RE.sub("", text)
                lower_prompt = pending_prompt.lower()

                if "switch to off" in lower_prompt or "[r] retry" in lower_prompt:
                    os.write(master_fd, f"{recovery_choice}\n".encode("utf-8"))
                    pending_prompt = ""
                elif "decision engine" in lower_prompt and lower_prompt.rstrip().endswith((":", "]")):
                    os.write(master_fd, b"1\n")
                    pending_prompt = ""
                elif pending_prompt.endswith((": ", "]: ", "? ")):
                    os.write(master_fd, b"\n")
                    pending_prompt = ""
            elif proc.poll() is not None:
                break
        rc = proc.wait(timeout=5)
    finally:
        os.close(master_fd)
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)

    return rc, ANSI_RE.sub("", "".join(output_chunks))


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


def test_init_help_should_document_decision_flags_when_invoked() -> None:
    # Given the repository init.sh script
    # When invoking init.sh --help
    result = subprocess.run(
        ["bash", str(INIT_SCRIPT), "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )

    # Then help exits 0 and documents --decision-engine, --decision-mode, and --offline-ok
    assert result.returncode == 0
    assert "--decision-engine" in result.stdout
    assert "--decision-mode" in result.stdout
    assert "--offline-ok" in result.stdout
    for choice in ("openrouter", "typesafe", "local", "off", "system-one"):
        assert choice in result.stdout


def test_init_should_persist_kebab_case_agent_targets_and_run_preflight_when_system_one_selected(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace with a valid OPENROUTER_API_KEY and a healthy /api/v1/auth/key mock
    workspace = _create_isolated_workspace(tmp_path)
    with _mock_openrouter_server(200, {"data": {"label": "test", "usage": 0.1}}) as preflight_url:
        # When running init.sh non-interactively with --decision-engine openrouter --decision-mode system-one
        result = _run_init(
            workspace,
            [
                "-y",
                "-r",
                "cline",
                "--decision-engine",
                "openrouter",
                "--decision-mode",
                "system-one",
            ],
            env_overrides={
                "OPENROUTER_API_KEY": "placeholder-openrouter-key",
                "OPENROUTER_PREFLIGHT_URL": preflight_url,
            },
        )

    # Then init.sh succeeds, persists kebab-case .agent-targets entries, and invokes decide.py preflight
    assert result.returncode == 0, result.stderr
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "cline"
    assert targets.get("decision-engine") == "openrouter"
    assert targets.get("decision-mode") == "system-one"

    invocations = json.loads((workspace / ".preflight-invocations.json").read_text(encoding="utf-8"))
    assert ["preflight", "--provider", "openrouter"] in invocations


def test_init_should_default_decision_mode_to_off_when_non_interactive_without_prior_config(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace with no existing .agent-targets file
    workspace = _create_isolated_workspace(tmp_path)

    # When running init.sh -y with only runtime selection
    result = _run_init(workspace, ["-y", "-r", "cline"])

    # Then .agent-targets uses kebab-case keys and defaults decision-mode to off
    assert result.returncode == 0, result.stderr
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "cline"
    assert "decision-engine" in targets
    assert targets.get("decision-mode") == "off"


def test_init_should_preserve_existing_agent_targets_decision_config_when_re_run_with_yes(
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

    # When re-running init.sh -y without overriding flags
    result = _run_init(workspace, ["-y"])

    # Then existing runtimes, decision-engine, and decision-mode values are preserved
    assert result.returncode == 0, result.stderr
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "claude"
    assert targets.get("decision-engine") == "local"
    assert targets.get("decision-mode") == "system-one"


def test_init_preflight_should_surface_missing_key_error_and_fallback_to_off_when_non_interactive(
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
            "--decision-engine",
            "openrouter",
            "--decision-mode",
            "system-one",
        ],
    )

    # Then init.sh surfaces the missing key diagnostic and falls back cleanly to decision-mode=off
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, combined
    assert "OPENROUTER_API_KEY" in combined
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("runtimes") == "cline"
    assert targets.get("decision-mode") == "off"


def test_init_preflight_should_surface_verbatim_http_402_error_and_fallback_to_off_when_non_interactive(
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
                "--decision-engine",
                "openrouter",
                "--decision-mode",
                "system-one",
            ],
            env_overrides={
                "OPENROUTER_API_KEY": "placeholder-openrouter-key",
                "OPENROUTER_PREFLIGHT_URL": preflight_url,
            },
        )

    # Then init.sh prints the verbatim upstream error and falls back cleanly to decision-mode=off
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, combined
    assert error_message in combined
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("decision-mode") == "off"


def test_init_preflight_should_keep_system_one_and_surface_error_when_offline_ok_is_passed(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace where /api/v1/auth/key returns HTTP 402
    workspace = _create_isolated_workspace(tmp_path)
    error_message = "Insufficient credits: balance is $0.00"
    with _mock_openrouter_server(
        402,
        {"error": {"message": error_message, "code": 402}},
    ) as preflight_url:
        # When running init.sh -y with --offline-ok
        result = _run_init(
            workspace,
            [
                "-y",
                "-r",
                "cline",
                "--decision-engine",
                "openrouter",
                "--decision-mode",
                "system-one",
                "--offline-ok",
            ],
            env_overrides={
                "OPENROUTER_API_KEY": "placeholder-openrouter-key",
                "OPENROUTER_PREFLIGHT_URL": preflight_url,
            },
        )

    # Then init.sh surfaces the error, keeps decision-mode=system-one, and exits 0
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, combined
    assert error_message in combined
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("decision-engine") == "openrouter"
    assert targets.get("decision-mode") == "system-one"


def test_init_preflight_should_offer_interactive_recovery_and_switch_to_off_when_operator_chooses_o(
    tmp_path: Path,
) -> None:
    # Given an isolated workspace where /api/v1/auth/key returns HTTP 402
    workspace = _create_isolated_workspace(tmp_path)
    error_message = "Insufficient credits: balance is $0.00"
    with _mock_openrouter_server(
        402,
        {"error": {"message": error_message, "code": 402}},
    ) as preflight_url:
        # When running init.sh interactively and selecting [o] Switch to off at the recovery prompt
        rc, output = _run_init_interactive(
            workspace,
            [
                "-r",
                "cline",
                "--no-typst",
                "--decision-engine",
                "openrouter",
                "--decision-mode",
                "system-one",
            ],
            env_overrides={
                "OPENROUTER_API_KEY": "placeholder-openrouter-key",
                "OPENROUTER_PREFLIGHT_URL": preflight_url,
            },
            recovery_choice="o",
        )

    # Then init.sh displays the verbatim error, offers recovery choices, and persists decision-mode=off
    assert rc == 0, output
    assert error_message in output
    assert "Switch to off" in output
    targets = _parse_agent_targets(workspace / ".agent-targets")
    assert targets.get("decision-mode") == "off"
