"""Wrap noisy CLI commands with deterministic tail truncation and Sys1 triage.

Executes a target command and passes output through untouched when it succeeds.
On failure, truncates oversized output deterministically while preserving the
trailing error/traceback lines, invokes `decide.py evaluate --gate triage`,
persists failure-streak state, and trips a circuit breaker after consecutive
identical root failures.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

_DEFAULT_MAX_LINES = 100
_DEFAULT_BREAKER_THRESHOLD = 2
_DEFAULT_STATE_FILE = Path(".tmp") / "run_checked_state.json"
_DECIDE_SCRIPT = Path(__file__).resolve().parent / "decide.py"
_MAX_TRIAGE_CHARS = 8000


def _load_state(state_file: Path) -> dict[str, Any]:
    """Load persisted failure-streak state, returning defaults if absent or invalid."""
    if not state_file.is_file():
        return {"consecutive_same_root_failures": 0, "last_failure": ""}
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"consecutive_same_root_failures": 0, "last_failure": ""}
    if not isinstance(data, dict):
        return {"consecutive_same_root_failures": 0, "last_failure": ""}
    raw_count = data.get("consecutive_same_root_failures", 0)
    count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) else 0
    last_failure = str(data.get("last_failure") or "")
    return {
        "consecutive_same_root_failures": max(0, count),
        "last_failure": last_failure,
    }


def _save_state(state_file: Path, state: dict[str, Any]) -> None:
    """Persist failure-streak state as formatted JSON."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def truncate_output(text: str, max_lines: int = _DEFAULT_MAX_LINES) -> str:
    """Deterministically truncate output to at most `max_lines`, preserving the tail."""
    if max_lines <= 0 or not text:
        return ""
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    if max_lines == 1:
        return lines[-1] + "\n"
    omitted = len(lines) - (max_lines - 1)
    marker = f"... [{omitted} earlier lines truncated; preserving tail] ..."
    tail = lines[-(max_lines - 1) :]
    return "\n".join([marker, *tail]) + "\n"


def _extract_failure_signature(output: str) -> str:
    """Return the last non-empty line of output as a compact failure signature."""
    for line in reversed(output.splitlines()):
        stripped = line.strip()
        if stripped:
            return stripped[:240]
    return ""


def _parse_triage_verdict(raw_stdout: str) -> tuple[bool, str]:
    """Extract `(same_root_failure, escalation_action)` from `decide.py` JSON output."""
    try:
        parsed = json.loads(raw_stdout)
    except json.JSONDecodeError:
        return (False, "")
    if not isinstance(parsed, dict):
        return (False, "")
    payload = parsed.get("payload")
    source: dict[str, Any] = payload if isinstance(payload, dict) else parsed

    same_raw = source.get("same-root-failure")
    if same_raw is None:
        same_raw = source.get("same_root_failure")
    if same_raw is None:
        same_raw = parsed.get("same-root-failure")
    if same_raw is None:
        same_raw = parsed.get("same_root_failure")
    same_root = bool(same_raw) if isinstance(same_raw, bool) else False

    action_raw = source.get("escalation-action") or source.get("escalation_action")
    if not action_raw:
        action_raw = parsed.get("action") or ""
    return (same_root, str(action_raw))


def _invoke_triage(
    *,
    command: Sequence[str],
    returncode: int,
    truncated_output: str,
    last_failure: str,
) -> tuple[bool, str]:
    """Invoke `decide.py evaluate --gate triage` on a failing command output."""
    triage_input = {
        "command": " ".join(command),
        "exit-code": returncode,
        "failure-log": truncated_output[-_MAX_TRIAGE_CHARS:],
        "previous-failure": last_failure,
    }
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            prefix="run_checked_triage_",
            encoding="utf-8",
            delete=False,
        ) as handle:
            json.dump(triage_input, handle)
            tmp_path = Path(handle.name)

        proc = subprocess.run(
            [
                sys.executable,
                str(_DECIDE_SCRIPT),
                "evaluate",
                "--gate",
                "triage",
                "--input",
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return (False, "")
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    if proc.returncode != 0 or not proc.stdout:
        return (False, "")
    return _parse_triage_verdict(proc.stdout)


def _build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for `run_checked.py`."""
    parser = argparse.ArgumentParser(
        prog="run_checked.py",
        description=(
            "Run a command with pass-through on success, deterministic tail truncation "
            "on failure, Sys1 triage, and a repeated-root-failure circuit breaker."
        ),
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=_DEFAULT_STATE_FILE,
        help="Path to JSON state file tracking consecutive identical root failures.",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=_DEFAULT_MAX_LINES,
        help="Maximum lines to emit when a command fails (default: 100).",
    )
    parser.add_argument(
        "--breaker-threshold",
        type=int,
        default=_DEFAULT_BREAKER_THRESHOLD,
        help="Consecutive identical root failures before tripping circuit breaker.",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Command to execute (prefix with `--`).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Execute the wrapped command and return its exit code."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("run_checked.py: missing command after `--`", file=sys.stderr)
        return 2

    state_file: Path = args.state_file
    state = _load_state(state_file)

    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )

    if proc.returncode == 0:
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        state["consecutive_same_root_failures"] = 0
        state["last_failure"] = ""
        _save_state(state_file, state)
        return 0

    stdout_truncated = truncate_output(proc.stdout or "", max_lines=args.max_lines)
    stderr_truncated = truncate_output(proc.stderr or "", max_lines=args.max_lines)
    if stdout_truncated:
        sys.stdout.write(stdout_truncated)
    if stderr_truncated:
        sys.stderr.write(stderr_truncated)

    combined_output = "\n".join(part for part in (stdout_truncated, stderr_truncated) if part)
    same_root_failure, escalation_action = _invoke_triage(
        command=command,
        returncode=proc.returncode,
        truncated_output=combined_output,
        last_failure=state["last_failure"],
    )

    previous_streak = int(state["consecutive_same_root_failures"])
    new_streak = previous_streak + 1 if same_root_failure else 1
    state["consecutive_same_root_failures"] = new_streak
    state["last_failure"] = _extract_failure_signature(combined_output)
    _save_state(state_file, state)

    if same_root_failure and new_streak >= args.breaker_threshold:
        action_label = escalation_action or "escalate-ide"
        print(
            f"circuit-breaker triggered: {new_streak} consecutive identical root failures "
            f"(escalation-action={action_label})",
            file=sys.stderr,
        )

    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
