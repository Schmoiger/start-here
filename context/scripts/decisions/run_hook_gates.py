"""Push-based System-One hook gate runner with deterministic Sys0 pre-filtering.

Designed for git hooks and CI jobs. Evaluates staged (or ranged) diffs by:
1. Exiting immediately with code 0 when ``decision-mode`` is ``off``.
2. Skipping inapplicable gates deterministically before any Sys1 call
   (docs-only diffs run zero gates; ``test-intent`` runs only when a
   ``**/tests/**`` path changed).
3. Emitting a single non-blocking ``advisory-warn`` line with
   ``"fault-code": "headless-runtime-unavailable"`` when ``agy:*`` is selected
   in a headless environment without the ``agy`` binary on ``PATH``.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any

_DOCS_EXTENSIONS = frozenset({".md", ".mdx", ".rst", ".txt"})
_GOVERNANCE_MD_NAMES = frozenset({"AGENTS.md", "GEMINI.md"})
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DECIDE_SCRIPT = _REPO_ROOT / "context" / "scripts" / "decisions" / "decide.py"
_DEFAULT_FALLBACK_ENGINES = "openrouter:gemini or openrouter:jev"
_VALID_MODES = ("advisory-warn", "block")
_VALID_DECISION_MODES = ("system-one", "off")


def _resolve_decision_mode(cli_mode: str | None) -> str:
    """Resolve effective decision mode from CLI flag or environment."""
    raw = cli_mode if cli_mode is not None else os.environ.get("DECISION_MODE", "off")
    normalized = raw.strip().lower()
    return normalized if normalized in _VALID_DECISION_MODES else "off"


def _resolve_decision_engine(cli_engine: str | None) -> str:
    """Resolve effective decision engine from CLI flag or environment."""
    raw = cli_engine if cli_engine is not None else os.environ.get("DECISION_ENGINE", "")
    return raw.strip().lower()


def _is_agy_engine(engine: str) -> bool:
    """Return True when the configured engine targets the local ``agy`` runtime."""
    return engine == "agy" or engine.startswith("agy:")


def _is_governance_markdown(path: str) -> bool:
    """Return True for governance markdown files that must never be skipped as docs-only."""
    normalised = posixpath.normpath(path.strip().replace("\\", "/"))
    while normalised.startswith("./"):
        normalised = normalised[2:]
    if PurePosixPath(normalised).name in _GOVERNANCE_MD_NAMES:
        return True
    return normalised.startswith("context/rules/")


def _is_docs_only(files: Sequence[str]) -> bool:
    """Return True when every changed path is a non-governance documentation file."""
    return all(
        PurePosixPath(path).suffix.lower() in _DOCS_EXTENSIONS
        and not _is_governance_markdown(path)
        for path in files
    )


def _has_test_changes(files: Sequence[str]) -> bool:
    """Return True when any changed path lies under a ``tests`` directory."""
    return any("tests" in PurePosixPath(path).parts for path in files)


def _select_gates(files: Sequence[str]) -> list[str]:
    """Deterministically select applicable Sys1 gates for the changed files."""
    if not files or _is_docs_only(files):
        return []
    gates = ["safety", "compliance"]
    if _has_test_changes(files):
        gates.append("test-intent")
    return gates


def _collect_diff(staged: bool, diff_range: str | None) -> tuple[list[str], str, str | None]:
    """Return changed file paths, unified diff text, and optional error message."""
    if staged:
        names_cmd = ["git", "diff", "--cached", "--name-only"]
        diff_cmd = ["git", "diff", "--cached"]
    elif diff_range is not None:
        cleaned_range = diff_range.strip()
        if cleaned_range.startswith("-"):
            return [], "", f"Invalid --range value (must not start with '-'): {cleaned_range}"
        names_cmd = ["git", "diff", "--name-only", cleaned_range]
        diff_cmd = ["git", "diff", cleaned_range]
    else:
        names_cmd = ["git", "diff", "--name-only"]
        diff_cmd = ["git", "diff"]

    names_proc = subprocess.run(names_cmd, capture_output=True, text=True, check=False)
    if names_proc.returncode != 0:
        detail = (names_proc.stderr or names_proc.stdout or "").strip()
        return [], "", f"git diff --name-only failed (exit {names_proc.returncode}): {detail}"

    diff_proc = subprocess.run(diff_cmd, capture_output=True, text=True, check=False)
    if diff_proc.returncode != 0:
        detail = (diff_proc.stderr or diff_proc.stdout or "").strip()
        return [], "", f"git diff failed (exit {diff_proc.returncode}): {detail}"

    files = [line.strip() for line in names_proc.stdout.splitlines() if line.strip()]
    return files, diff_proc.stdout, None


def _build_gate_payload(files: Sequence[str], diff_text: str) -> str:
    """Serialize changed paths and diff text into a JSON payload for ``decide.py``."""
    return json.dumps({"files": list(files), "diff": diff_text})


def _invoke_decide(gate: str, payload_path: Path, engine: str, branch: str | None) -> dict[str, Any]:
    """Invoke ``decide.py evaluate`` for a single gate and parse its JSON verdict."""
    cmd = [
        sys.executable,
        str(_DECIDE_SCRIPT),
        "evaluate",
        "--gate",
        gate,
        "--input",
        str(payload_path),
    ]
    if engine:
        cmd.extend(["--provider", engine])
    if branch:
        cmd.extend(["--branch", branch])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    raw_out = (proc.stdout or "").strip()
    if raw_out:
        try:
            parsed = json.loads(raw_out)
            if isinstance(parsed, dict):
                parsed.setdefault("gate", gate)
                parsed.setdefault("returncode", proc.returncode)
                return parsed
        except json.JSONDecodeError:
            pass

    return {
        "gate": gate,
        "action": "advisory-warn" if proc.returncode == 0 else "block",
        "reason": (proc.stderr or raw_out or f"decide.py exited with {proc.returncode}").strip(),
        "degraded": True,
        "returncode": proc.returncode,
    }


def _emit_json(payload: dict[str, Any], *, to_stderr: bool = False) -> None:
    """Print a compact single-line JSON object."""
    stream = sys.stderr if to_stderr else sys.stdout
    print(json.dumps(payload), file=stream)


def _build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``run_hook_gates.py``."""
    parser = argparse.ArgumentParser(
        prog="run_hook_gates.py",
        description="Run applicable System-One gates for staged or ranged git diffs.",
    )
    parser.add_argument("--staged", action="store_true", help="Inspect the git index diff.")
    parser.add_argument("--range", dest="diff_range", default=None, help="Git diff range.")
    parser.add_argument("--mode", choices=_VALID_MODES, default="advisory-warn")
    parser.add_argument("--decision-mode", choices=_VALID_DECISION_MODES, default=None)
    parser.add_argument("--decision-engine", default=None)
    parser.add_argument("--branch", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.diff_range is not None and args.diff_range.strip().startswith("-"):
        _emit_json(
            {
                "status": "error",
                "reason": f"Invalid --range value (must not start with '-'): {args.diff_range}",
                "gates-run": [],
            },
            to_stderr=True,
        )
        return 1

    decision_mode = _resolve_decision_mode(args.decision_mode)
    if decision_mode == "off":
        _emit_json({"status": "skipped", "reason": "decision-mode-off", "gates-run": []})
        return 0

    files, diff_text, diff_err = _collect_diff(staged=args.staged, diff_range=args.diff_range)
    if diff_err is not None:
        is_block = args.mode == "block"
        _emit_json(
            {
                "mode": args.mode,
                "status": "block" if is_block else "advisory-warn",
                "reason": diff_err,
                "gates-run": [],
            },
            to_stderr=is_block,
        )
        return 1 if is_block else 0

    gates = _select_gates(files)
    if not gates:
        _emit_json({"status": "skipped", "reason": "no-applicable-gates", "gates-run": []})
        return 0

    engine = _resolve_decision_engine(args.decision_engine)
    if _is_agy_engine(engine) and shutil.which("agy") is None:
        _emit_json(
            {
                "action": "advisory-warn",
                "fault-code": "headless-runtime-unavailable",
                "engine": engine,
                "reason": (
                    "agy binary not found on PATH; skipping Sys1 gates cleanly "
                    f"(use {_DEFAULT_FALLBACK_ENGINES} for headless CI)"
                ),
                "gates-run": [],
            },
            to_stderr=True,
        )
        return 0

    payload_text = _build_gate_payload(files, diff_text)
    results: list[dict[str, Any]] = []
    has_block = False
    has_warning = False

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", encoding="utf-8", delete=False
    ) as tmp_file:
        tmp_file.write(payload_text)
        payload_path = Path(tmp_file.name)

    try:
        for gate in gates:
            verdict = _invoke_decide(gate, payload_path, engine=engine, branch=args.branch)
            results.append(verdict)
            action = str(verdict.get("action", "")).lower()
            if action == "block":
                has_block = True
            elif action == "escalate-ide":
                if args.mode == "block":
                    has_block = True
                else:
                    has_warning = True
            elif action in {"advisory-warn", "warn"}:
                has_warning = True
    finally:
        payload_path.unlink(missing_ok=True)

    summary = {
        "mode": args.mode,
        "gates-run": gates,
        "results": results,
        "status": "block" if has_block else ("advisory-warn" if has_warning else "pass"),
    }
    _emit_json(summary, to_stderr=(args.mode == "block" and has_block))

    if args.mode == "block" and has_block:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
