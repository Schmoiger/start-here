#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pyyaml>=6.0",
#   "httpx>=0.27.0",
# ]
# ///
"""Repository initialisation, subrepo synchronisation, and refresh utility."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

YOLO_DEFAULT_RUNTIMES: tuple[str, ...] = ("cline", "gemini")
YOLO_DEFAULT_SUBREPOS: tuple[str, ...] = ("context", "typst")
ALL_RUNTIMES: tuple[str, ...] = ("gemini", "claude", "cline", "github", "openai")
DECISION_ENGINE_DEFAULT_MODELS: dict[str, str] = {
    "openrouter": "jev",
    "agy": "gemini",
}
DECISION_ENGINE_MODELS: dict[str, frozenset[str]] = {
    "openrouter": frozenset({"jev", "gemini", "haiku"}),
    "agy": frozenset({"gemini"}),
}
VALID_DECISION_ENGINES: tuple[str, ...] = (
    "openrouter:jev",
    "openrouter:gemini",
    "openrouter:haiku",
    "agy:gemini",
    "typesafe",
    "local",
    "off",
)
VALID_DECISION_MODES: tuple[str, ...] = ("system-one", "off")
REQUIRED_HOOKS: tuple[str, ...] = ("pre-commit", "prepare-commit-msg", "commit-msg")

RUNTIME_ALIASES: dict[str, str] = {
    "gemini": "gemini",
    "g": "gemini",
    "claude": "claude",
    "c": "claude",
    "cline": "cline",
    "l": "cline",
    "github": "github",
    "gh": "github",
    "copilot": "github",
    "p": "github",
    "openai": "openai",
    "codex": "openai",
    "o": "openai",
}

RUNTIME_ENV_KEYS: dict[str, str] = {
    "claude": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
}

RUNTIME_PRUNE_PATHS: dict[str, tuple[str, ...]] = {
    "gemini": (".agents/skills", ".agents/rules", "GEMINI.md"),
    "claude": (".claude", "CLAUDE.md"),
    "github": (".github/copilot-instructions.md", ".github/instructions", ".github/prompts"),
    "openai": (".openai",),
    "cline": (".clinerules", "CLINE.md", ".cline/skills"),
}

SUBREPO_URLS: dict[str, str] = {
    "typst": "https://github.com/Schmoiger/typst-engine.git",
}

LEGACY_ARTEFACT_PATHS: tuple[str, ...] = (
    "artefacts/build/tasks-align-framework.md",
    "artefacts/build/tasks-context-framework.md",
    "artefacts/build/agent-incidents.md",
    "artefacts/build/fixtures-directory.md",
    "artefacts/build/mocks-directory.md",
    "artefacts/build/new-devx",
    "artefacts/build/archive",
    "output.log",
)

CANONICAL_ARTEFACT_DIRS: tuple[str, ...] = (
    "artefacts/shared/handoffs",
    "artefacts/shared/fixtures",
    "artefacts/shared/mocks",
    "artefacts/product",
    "artefacts/architecture",
    "artefacts/design",
    "artefacts/api",
    "artefacts/build",
    "artefacts/test-results",
)


@dataclass(frozen=True)
class InitConfig:
    """Resolved repository configuration for an init or refresh run."""

    project_name: str
    project_desc: str
    runtimes: str
    decision_engine: str
    decision_mode: str
    subrepos: tuple[str, ...]
    git_remote: str
    dry_run: bool
    yolo: bool


@dataclass(frozen=True)
class CredentialCheck:
    """A derived API/credential check discovered from repository configuration."""

    env_var: str
    source: str
    present: bool
    endpoint: str = ""


def _log_info(msg: str) -> None:
    print(f"ℹ {msg}")


def _log_success(msg: str) -> None:
    print(f"✓ {msg}")


def _log_warn(msg: str) -> None:
    print(f"⚠ {msg}")


def _log_error(msg: str) -> None:
    print(f"✗ {msg}", file=sys.stderr)


def _log_step(title: str) -> None:
    print(f"\n==> {title}")


def _run(
    cmd: Sequence[str],
    *,
    cwd: Path | None = None,
    capture: bool = False,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess command without shell interpolation."""
    try:
        return subprocess.run(
            list(cmd),
            cwd=str(cwd) if cwd else None,
            env=env,
            text=True,
            capture_output=capture,
            check=False,
        )
    except OSError as exc:
        return subprocess.CompletedProcess(list(cmd), 127, stdout="", stderr=str(exc))


def _subrepo_env() -> dict[str, str]:
    """Return environment allowing pre-commit to skip worktrees lacking a config."""
    env = dict(os.environ)
    env["PRE_COMMIT_ALLOW_NO_CONFIG"] = "1"
    return env


def _normalize_decision_engine(raw_runtime: str, raw_model: str | None = None) -> str | None:
    """Normalize ``<runtime> [model]`` or ``<runtime>:<model>`` to canonical form.

    Returns ``None`` if the runtime or model combination is not supported.
    """
    runtime = raw_runtime.strip().lower()
    model = raw_model.strip().lower() if raw_model is not None else None
    if not runtime:
        return None

    if ":" in runtime:
        if model is not None:
            return None
        rt_part, _, model_part = runtime.partition(":")
        runtime = rt_part.strip()
        model = model_part.strip() or None

    if runtime in DECISION_ENGINE_MODELS:
        resolved_model = model if model is not None else DECISION_ENGINE_DEFAULT_MODELS[runtime]
        if resolved_model not in DECISION_ENGINE_MODELS[runtime]:
            return None
        return f"{runtime}:{resolved_model}"

    if model is None and runtime in ("typesafe", "local", "off"):
        return runtime

    return None


def build_parser() -> argparse.ArgumentParser:
    """Create the hierarchical CLI argument parser for ``init_repo.py``."""
    parser = argparse.ArgumentParser(
        prog="init_repo.py",
        description="Initialise or refresh a repository seeded from start-here.",
    )
    parser.add_argument(
        "-p",
        "--project",
        action="append",
        nargs=2,
        metavar=("KEY", "VALUE"),
        default=[],
        help="Project metadata: name|n <name> or desc|d <description> (repeatable).",
    )
    parser.add_argument(
        "-d",
        "--decision",
        action="append",
        nargs="+",
        metavar="ARG",
        default=[],
        help=(
            "Decision config: engine|e <openrouter|agy|typesafe|local|off> [model] "
            "or mode|m <system-one|off>."
        ),
    )
    parser.add_argument(
        "-s",
        "--subrepo",
        action="append",
        nargs="+",
        metavar="ARG",
        default=[],
        help="Subrepo action: <name>, prune|p <name>, down|d [name], or up|u [name].",
    )
    parser.add_argument(
        "-r",
        "--runtime",
        default=None,
        help="Target runtimes: 'all' or comma-separated list (gemini,claude,cline,github,openai).",
    )
    parser.add_argument(
        "-u",
        "--git-remote",
        default=None,
        help="Set upstream git remote origin URL.",
    )
    parser.add_argument(
        "-y",
        "--yolo",
        action="store_true",
        help="Non-interactive mode using defaults (subrepos: context,typst; runtimes: cline,gemini).",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Print planned actions and run read-only checks without mutating disk.",
    )
    return parser


def _resolve_runtime_list(runtime_arg: str | None) -> list[str]:
    """Expand a runtime flag string into canonical runtime names."""
    if not runtime_arg:
        return list(YOLO_DEFAULT_RUNTIMES)
    if runtime_arg.strip().lower() == "all":
        return list(ALL_RUNTIMES)
    resolved: list[str] = []
    for raw in runtime_arg.split(","):
        key = raw.strip().lower()
        if key == "all":
            return list(ALL_RUNTIMES)
        mapped = RUNTIME_ALIASES.get(key)
        if mapped and mapped not in resolved:
            resolved.append(mapped)
    return resolved


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse and validate hierarchical CLI arguments."""
    parser = build_parser()
    ns = parser.parse_args(list(argv) if argv is not None else None)

    project_name: str | None = None
    project_desc: str | None = None
    for raw_key, value in ns.project:
        key = raw_key.strip().lower()
        if key in ("name", "n"):
            project_name = value
        elif key in ("desc", "d"):
            project_desc = value
        else:
            parser.error(f"Invalid --project key '{raw_key}'. Expected name|n or desc|d.")

    decision_engine: str | None = None
    decision_mode: str | None = None
    for group in ns.decision:
        if len(group) < 2 or len(group) > 3:
            parser.error(
                f"Invalid --decision arguments {' '.join(group)!r}: expected 2 or 3 arguments."
            )
        key = group[0].strip().lower()
        if key in ("engine", "e"):
            raw_runtime = group[1]
            raw_model = group[2] if len(group) == 3 else None
            normalized = _normalize_decision_engine(raw_runtime, raw_model)
            if normalized is None:
                provided = " ".join(group[1:])
                parser.error(
                    f"Invalid decision engine '{provided}'. "
                    f"Expected: {', '.join(VALID_DECISION_ENGINES)}."
                )
            decision_engine = normalized
        elif key in ("mode", "m"):
            if len(group) != 2:
                parser.error(
                    f"Invalid --decision mode arguments {' '.join(group)!r}: expected 2 arguments."
                )
            val = group[1].strip().lower()
            if val not in VALID_DECISION_MODES:
                parser.error(
                    f"Invalid decision mode '{group[1]}'. Expected: {', '.join(VALID_DECISION_MODES)}."
                )
            decision_mode = val
        else:
            parser.error(f"Invalid --decision key '{group[0]}'. Expected engine|e or mode|m.")

    subrepo_include: list[str] = []
    subrepo_prune: list[str] = []
    subrepo_down: list[str] | None = None
    subrepo_up: list[str] | None = None

    for group in ns.subrepo:
        if len(group) > 2:
            parser.error(
                f"Invalid --subrepo arguments {' '.join(group)!r}: expected 1 or 2 arguments."
            )
        head = group[0].strip().lower()
        tail = group[1].strip() if len(group) == 2 else None
        if head in ("prune", "p"):
            if not tail:
                parser.error("--subrepo prune|p requires a subrepo name.")
            subrepo_prune.append(tail)
        elif head in ("down", "d"):
            if subrepo_down is None:
                subrepo_down = []
            if tail:
                subrepo_down.append(tail)
        elif head in ("up", "u"):
            if subrepo_up is None:
                subrepo_up = []
            if tail:
                subrepo_up.append(tail)
        else:
            if tail is not None:
                parser.error(
                    f"Invalid --subrepo action '{group[0]}'. Expected prune|p, down|d, up|u, or <name>."
                )
            subrepo_include.append(group[0].strip())

    resolved_subrepos = list(YOLO_DEFAULT_SUBREPOS)
    for name in subrepo_include:
        if name not in resolved_subrepos:
            resolved_subrepos.append(name)
    resolved_subrepos = [name for name in resolved_subrepos if name not in subrepo_prune]

    ns.project_name = project_name
    ns.project_desc = project_desc
    ns.decision_engine = decision_engine
    ns.decision_mode = decision_mode
    ns.subrepo_include = subrepo_include
    ns.subrepo_prune = subrepo_prune
    ns.subrepo_down = subrepo_down
    ns.subrepo_up = subrepo_up
    ns.resolved_runtimes = _resolve_runtime_list(ns.runtime)
    ns.resolved_subrepos = resolved_subrepos
    return ns


def _read_agent_targets(repo_root: Path) -> tuple[str, str, str]:
    """Read runtimes, decision-engine, and decision-mode from ``.agent-targets``."""
    targets_path = repo_root / ".agent-targets"
    if not targets_path.is_file():
        return "", "", ""

    runtimes = ""
    engine = ""
    mode = ""
    bare_runtimes: list[str] = []

    for raw_line in targets_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            k = key.strip().lower()
            v = val.strip()
            if k == "runtimes":
                runtimes = v
            elif k == "decision-engine":
                engine = v
            elif k == "decision-mode":
                mode = v
        else:
            bare_runtimes.append(line)

    if not runtimes and bare_runtimes:
        runtimes = ",".join(bare_runtimes)
    return runtimes, engine, mode


def _write_agent_targets(repo_root: Path, runtimes: str, engine: str, mode: str) -> None:
    """Persist target runtimes and decision settings to ``.agent-targets``."""
    parts = engine.split()
    normalized = (
        _normalize_decision_engine(parts[0], parts[1] if len(parts) > 1 else None)
        if len(parts) in (1, 2)
        else None
    )
    persisted_engine = normalized if normalized is not None else engine.strip().lower()
    content = (
        "# Target AI coding runtimes and decision engine configured by init_repo.py\n"
        f"runtimes={runtimes}\n"
        f"decision-engine={persisted_engine}\n"
        f"decision-mode={mode}\n"
    )
    (repo_root / ".agent-targets").write_text(content, encoding="utf-8")


def _read_pyproject_metadata(repo_root: Path) -> tuple[str, str]:
    """Read project name and description from ``pyproject.toml``."""
    pyproject_path = repo_root / "pyproject.toml"
    default_name = repo_root.name
    default_desc = "A new project seeded from start-here"
    if not pyproject_path.is_file():
        return default_name, default_desc
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        project = data.get("project", {})
        if isinstance(project, dict):
            name = str(project.get("name") or default_name)
            desc = str(project.get("description") or default_desc)
            return name, desc
    except tomllib.TOMLDecodeError:
        pass
    return default_name, default_desc


def _update_pyproject_metadata(repo_root: Path, name: str, desc: str) -> None:
    """Update ``name`` and ``description`` fields in ``pyproject.toml``."""
    pyproject_path = repo_root / "pyproject.toml"
    if not pyproject_path.is_file():
        return
    lines = pyproject_path.read_text(encoding="utf-8").splitlines(keepends=True)
    updated: list[str] = []
    for line in lines:
        if line.startswith("name = "):
            updated.append(f'name = "{name}"\n')
        elif line.startswith("description = "):
            updated.append(f'description = "{desc}"\n')
        else:
            updated.append(line)
    pyproject_path.write_text("".join(updated), encoding="utf-8")


def _extract_quickstart(content: str) -> str:
    """Extract the ``### Quickstart`` subsection from ``context/README.md``."""
    lines = content.split("\n")
    in_section = False
    result: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("### Quickstart"):
            in_section = True
            result.append(line)
            continue
        if in_section:
            if stripped.startswith("### ") or stripped.startswith("## "):
                break
            result.append(line)
    while result and result[-1].strip() == "":
        result.pop()
    return "\n".join(result)


def _update_readme_content(readme_content: str, quickstart_content: str) -> str:
    """Insert or replace the ``## Agent Harness`` section in ``README.md``."""
    lines = readme_content.split("\n")
    ah_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.strip() == "## Agent Harness":
            ah_idx = idx
            break

    if ah_idx is not None:
        end_idx = len(lines)
        for idx in range(ah_idx + 1, len(lines)):
            if lines[idx].startswith("## "):
                end_idx = idx
                break
        new_lines = lines[: ah_idx + 1]
        new_lines.append("")
        new_lines.extend(quickstart_content.split("\n"))
        if end_idx < len(lines):
            new_lines.extend(lines[end_idx:])
        return "\n".join(new_lines)

    new_lines = list(lines)
    while new_lines and new_lines[-1].strip() == "":
        new_lines.pop()
    new_lines.extend(["", "## Agent Harness", ""])
    new_lines.extend(quickstart_content.split("\n"))
    return "\n".join(new_lines)


def _sync_readme_quickstart(repo_root: Path) -> None:
    """Sync the ``## Agent Harness`` section in ``README.md`` from ``context/README.md``."""
    readme_path = repo_root / "README.md"
    context_readme = repo_root / "context" / "README.md"
    if not readme_path.is_file() or not context_readme.is_file():
        return
    quickstart = _extract_quickstart(context_readme.read_text(encoding="utf-8"))
    if not quickstart:
        return
    readme_text = readme_path.read_text(encoding="utf-8")
    updated = _update_readme_content(readme_text, quickstart)
    if updated != readme_text:
        readme_path.write_text(updated, encoding="utf-8")
        _log_success("Updated README.md Agent Harness section")


def _update_readme_metadata(repo_root: Path, name: str, desc: str) -> None:
    """Update title, description, and Agent Harness Quickstart in ``README.md``."""
    readme_path = repo_root / "README.md"
    if not readme_path.is_file():
        return

    lines = readme_path.read_text(encoding="utf-8").splitlines(keepends=True)
    if lines:
        title = name.replace("-", " ").title()
        lines[0] = f"# {title}\n"
        if len(lines) > 2 and lines[1] == "\n":
            lines[2] = f"{desc}\n"
    readme_text = "".join(lines)

    context_readme = repo_root / "context" / "README.md"
    if context_readme.is_file():
        quickstart = _extract_quickstart(context_readme.read_text(encoding="utf-8"))
        if quickstart:
            readme_text = _update_readme_content(readme_text, quickstart)

    readme_path.write_text(readme_text, encoding="utf-8")


def _is_dirty_working_tree(repo_root: Path) -> bool:
    """Return True if ``git status --porcelain`` reports uncommitted changes."""
    res = _run(["git", "status", "--porcelain"], cwd=repo_root, capture=True)
    return bool(res.stdout.strip())


def _discover_subrepos(repo_root: Path) -> list[str]:
    """Discover configured subrepos by scanning for ``<name>/.gitrepo``."""
    found: list[str] = []
    for child in sorted(repo_root.iterdir()):
        if child.is_dir() and (child / ".gitrepo").is_file():
            found.append(child.name)
    return found


def _install_pre_commit_hooks(repo_root: Path) -> None:
    """Install pre-commit and commit-msg hooks with missing-config tolerance for subrepo worktrees."""
    _run(
        ["uv", "run", "pre-commit", "install", "--allow-missing-config"],
        cwd=repo_root,
        capture=True,
    )
    _run(
        ["uv", "run", "pre-commit", "install", "--hook-type", "commit-msg", "--allow-missing-config"],
        cwd=repo_root,
        capture=True,
    )


def _subrepo_commit_msg(action: str, name: str) -> str:
    """Return a Conventional Commits message with body for git-subrepo operations."""
    verb = action.capitalize()
    suffix = " [docs-ok]" if action == "pull" else ""
    return f"chore(subrepo): {action} {name}\n\n{verb} upstream {name} subrepo.{suffix}"


def _sync_subrepo_down(
    repo_root: Path,
    targets: Sequence[str],
    *,
    dry_run: bool = False,
) -> int:
    """Pull configured subrepos downstream and regenerate runtime adapters."""
    resolved_targets = list(targets) if targets else _discover_subrepos(repo_root)
    if not resolved_targets:
        _log_warn("No configured subrepos found to pull.")
        return 0

    if dry_run:
        _log_info(
            f"[dry-run] Would check clean working tree and pull subrepos: {', '.join(resolved_targets)}"
        )
        _run(
            [
                "uv",
                "run",
                "python",
                "context/scripts/generators/generate_adapters.py",
                "-a",
                "--dry-run",
            ],
            cwd=repo_root,
        )
        return 0

    if _is_dirty_working_tree(repo_root):
        _log_error("Working tree has uncommitted changes. Commit or stash before syncing subrepos.")
        return 1

    for name in resolved_targets:
        _log_info(f"Pulling downstream subrepo '{name}'...")
        res = _run(
            ["git", "subrepo", "pull", name, "-m", _subrepo_commit_msg("pull", name)],
            cwd=repo_root,
            env=_subrepo_env(),
        )
        if res.returncode != 0:
            _log_error(f"git subrepo pull {name} failed (exit {res.returncode}).")
            return res.returncode
        _log_success(f"{name}/ synchronised")

    gen_script = repo_root / "context" / "scripts" / "generators" / "generate_adapters.py"
    if gen_script.is_file():
        _log_info("Regenerating runtime adapter projections...")
        res = _run(
            ["uv", "run", "python", "context/scripts/generators/generate_adapters.py", "-a"],
            cwd=repo_root,
        )
        if res.returncode != 0:
            _log_error("Adapter regeneration failed.")
            return res.returncode
        _log_success("Runtime projections regenerated")

    pre_commit_cfg = repo_root / ".pre-commit-config.yaml"
    template_cfg = repo_root / "context" / "scripts" / "hooks" / "pre-commit-config-template.yaml"
    if not pre_commit_cfg.is_file() and template_cfg.is_file():
        shutil.copyfile(template_cfg, pre_commit_cfg)
        _log_success("Installed .pre-commit-config.yaml from template")
        _install_pre_commit_hooks(repo_root)

    _sync_readme_quickstart(repo_root)
    return 0


def _sync_subrepo_up(
    repo_root: Path,
    targets: Sequence[str],
    *,
    dry_run: bool = False,
) -> int:
    """Verify adapter drift and tests before pushing subrepos upstream."""
    resolved_targets = list(targets) if targets else _discover_subrepos(repo_root)
    if not resolved_targets:
        _log_warn("No configured subrepos found to push.")
        return 0

    if dry_run:
        _log_info(
            f"[dry-run] Would verify drift/tests and push subrepos: {', '.join(resolved_targets)}"
        )
        return 0

    if _is_dirty_working_tree(repo_root):
        _log_error("Working tree has uncommitted changes. Commit or stash before pushing subrepos.")
        return 1

    drift_script = repo_root / "context" / "scripts" / "validators" / "adapter_drift.py"
    if drift_script.is_file():
        _log_info("Running adapter drift check...")
        drift_res = _run(
            ["uv", "run", "python", "context/scripts/validators/adapter_drift.py"],
            cwd=repo_root,
        )
        if drift_res.returncode != 0:
            _log_error("Adapter drift check failed. Aborting subrepo push.")
            return drift_res.returncode

    if (repo_root / "context" / "scripts" / "tests").is_dir():
        _log_info("Running context/scripts/tests suite...")
        test_res = _run(["uv", "run", "pytest", "context/scripts/tests"], cwd=repo_root)
        if test_res.returncode != 0:
            _log_error("Test suite failed. Aborting subrepo push.")
            return test_res.returncode

    for name in resolved_targets:
        _log_info(f"Pushing upstream subrepo '{name}'...")
        res = _run(["git", "subrepo", "push", name], cwd=repo_root, env=_subrepo_env())
        if res.returncode != 0:
            _log_error(f"git subrepo push {name} failed (exit {res.returncode}).")
            return res.returncode
        _log_success(f"{name}/ pushed upstream")
    return 0


def _load_dotenv(repo_root: Path) -> dict[str, str]:
    """Parse key=value pairs from ``.env`` if present."""
    env_path = repo_root / ".env"
    if not env_path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        cleaned = val.strip().strip('"').strip("'")
        values[key.strip()] = cleaned
    return values


def _load_env_template_keys(repo_root: Path) -> set[str]:
    """Return environment variable names declared in ``.env.template``."""
    template_path = repo_root / ".env.template"
    if not template_path.is_file():
        return set()
    keys: set[str] = set()
    for raw_line in template_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _ = line.split("=", 1)
        keys.add(key.strip())
    return keys


def _load_decision_provider_meta(repo_root: Path, engine: str) -> tuple[str, str]:
    """Return ``(api_key_env, preflight_endpoint)`` from ``context/models.yaml``."""
    models_path = repo_root / "context" / "models.yaml"
    if not models_path.is_file():
        return "", ""
    try:
        data = yaml.safe_load(models_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    providers = data.get("tiers", {}).get("decision", {}).get("providers", {})
    if not isinstance(providers, dict):
        return "", ""
    runtime_key = engine.split(":", 1)[0].strip().lower()
    cfg = providers.get(runtime_key, {})
    if not isinstance(cfg, dict):
        return "", ""
    api_key_env = str(cfg.get("api-key-env") or "")
    endpoint = str(cfg.get("preflight-endpoint") or cfg.get("base-url") or "")
    return api_key_env, endpoint


def _derive_credential_checks(
    repo_root: Path,
    runtimes: Sequence[str],
    decision_engine: str,
    decision_mode: str,
) -> list[CredentialCheck]:
    """Derive required credential checks from models.yaml, runtimes, .env.template, and mcp.json."""
    dotenv = _load_dotenv(repo_root)
    template_keys = _load_env_template_keys(repo_root)
    checks: list[CredentialCheck] = []
    seen_vars: set[str] = set()

    def _is_set(var_name: str) -> bool:
        return bool(os.environ.get(var_name, "").strip() or dotenv.get(var_name, "").strip())

    if decision_mode == "system-one" and decision_engine not in ("", "off", "noop"):
        api_key_env, endpoint = _load_decision_provider_meta(repo_root, decision_engine)
        if api_key_env:
            seen_vars.add(api_key_env)
            checks.append(
                CredentialCheck(
                    env_var=api_key_env,
                    source=f"models.yaml:{decision_engine}",
                    present=_is_set(api_key_env),
                    endpoint=endpoint,
                )
            )

    for rt in runtimes:
        env_var = RUNTIME_ENV_KEYS.get(rt)
        if env_var and env_var not in seen_vars and (not template_keys or env_var in template_keys):
            seen_vars.add(env_var)
            checks.append(
                CredentialCheck(
                    env_var=env_var,
                    source=f"runtime:{rt}",
                    present=_is_set(env_var),
                )
            )

    mcp_path = repo_root / "context" / "mcp" / "mcp.json"
    if mcp_path.is_file():
        try:
            mcp_data = json.loads(mcp_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            mcp_data = {}
        servers = mcp_data.get("mcpServers", {}) if isinstance(mcp_data, dict) else {}
        if isinstance(servers, dict):
            for server_name, server_cfg in servers.items():
                if not isinstance(server_cfg, dict):
                    continue
                env_map = server_cfg.get("env", {})
                if isinstance(env_map, dict):
                    for env_var in env_map:
                        if env_var not in seen_vars:
                            seen_vars.add(env_var)
                            checks.append(
                                CredentialCheck(
                                    env_var=str(env_var),
                                    source=f"mcp:{server_name}",
                                    present=_is_set(str(env_var)),
                                )
                            )
    return checks


def _run_derived_preflight(
    repo_root: Path,
    runtimes: Sequence[str],
    decision_engine: str,
    decision_mode: str,
) -> None:
    """Run derived credential & endpoint pre-flight checks without mutating .agent-targets."""
    checks = _derive_credential_checks(repo_root, runtimes, decision_engine, decision_mode)
    for check in checks:
        if check.present:
            _log_success(f"Credential {check.env_var} ({check.source}) is set")
        else:
            _log_warn(f"Credential {check.env_var} ({check.source}) is not set")

    if decision_mode != "system-one" or decision_engine in ("", "off", "noop"):
        return

    provider_runtime = decision_engine.split(":", 1)[0].strip().lower()
    _log_info(f"Running decision-engine pre-flight check ({decision_engine})...")
    res = _run(
        [
            "uv",
            "run",
            "python",
            "context/scripts/decisions/decide.py",
            "preflight",
            "--provider",
            provider_runtime,
        ],
        cwd=repo_root,
        capture=True,
    )
    if res.returncode == 0:
        detail = ""
        if res.stdout.strip():
            try:
                payload = json.loads(res.stdout.strip().splitlines()[-1])
                if isinstance(payload, dict) and payload.get("message"):
                    detail = f" — {payload['message']}"
            except json.JSONDecodeError:
                detail = f" — {res.stdout.strip()}"
        _log_success(f"Decision engine pre-flight passed ({decision_engine}){detail}")
        return

    _log_warn(
        f"Decision engine pre-flight failed for '{decision_engine}' "
        "(keeping .agent-targets unchanged):"
    )
    if res.stderr.strip():
        print(res.stderr.strip())
    if res.stdout.strip():
        print(res.stdout.strip())


def _resolve_active_runtimes(runtimes_str: str) -> set[str]:
    """Return the set of canonical active runtime names from a config string."""
    if not runtimes_str or runtimes_str.strip().lower() == "all":
        return set(ALL_RUNTIMES)
    active: set[str] = set()
    for part in runtimes_str.split(","):
        cleaned = part.strip().lower()
        if cleaned == "all":
            return set(ALL_RUNTIMES)
        mapped = RUNTIME_ALIASES.get(cleaned)
        if mapped:
            active.add(mapped)
    return active


def _remove_path(path: Path) -> None:
    """Remove a file or directory tree if it exists."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _prune_unselected_runtimes(repo_root: Path, active: set[str]) -> None:
    """Remove runtime projection files/directories for unselected runtimes."""
    for runtime, rel_paths in RUNTIME_PRUNE_PATHS.items():
        if runtime in active:
            continue
        _log_info(f"Pruning unselected {runtime} projections...")
        for rel in rel_paths:
            _remove_path(repo_root / rel)
        if runtime == "gemini":
            agents_dir = repo_root / ".agents"
            if agents_dir.is_dir() and not any(agents_dir.iterdir()):
                agents_dir.rmdir()


def _resolve_hooks_dir(repo_root: Path) -> tuple[Path, str]:
    """Resolve the active git hooks directory, honouring core.hooksPath."""
    try:
        res = subprocess.run(
            ["git", "config", "--get", "core.hooksPath"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        res = None
    if res is not None and res.returncode == 0:
        configured = res.stdout.strip()
        if configured:
            path = Path(configured)
            if not path.is_absolute():
                path = repo_root / path
            return path, configured
    return repo_root / ".git" / "hooks", ".git/hooks"


def _verify_hooks(repo_root: Path) -> None:
    """Verify required git hooks exist and are executable."""
    hooks_dir, hooks_label = _resolve_hooks_dir(repo_root)
    if not hooks_dir.is_dir():
        _log_warn(f"{hooks_label} directory not found; skipping hook verification.")
        return
    for hook in REQUIRED_HOOKS:
        hook_path = hooks_dir / hook
        if not hook_path.is_file():
            _log_warn(f"Git hook missing: {hooks_label}/{hook}")
        elif not os.access(hook_path, os.X_OK):
            _log_warn(f"Git hook is not executable: {hooks_label}/{hook}")
        else:
            _log_success(f"Verified executable git hook: {hook}")


def _reset_artefacts(repo_root: Path, *, is_fresh_init: bool) -> None:
    """Reset legacy template artefacts only on fresh init; ensure canonical dirs exist."""
    if is_fresh_init:
        _log_info("Resetting legacy template artefacts for fresh repository...")
        for rel in LEGACY_ARTEFACT_PATHS:
            _remove_path(repo_root / rel)
    else:
        _log_info("Existing repository detected; preserving existing artefacts/.")

    for rel_dir in CANONICAL_ARTEFACT_DIRS:
        (repo_root / rel_dir).mkdir(parents=True, exist_ok=True)
    for keep_dir in (
        "artefacts/shared/handoffs",
        "artefacts/shared/fixtures",
        "artefacts/shared/mocks",
    ):
        (repo_root / keep_dir / ".gitkeep").touch()
    _log_success("Artefacts folder structure ready")


def _preflight_tools(repo_root: Path) -> bool:
    """Verify repository root and required CLI tools (git, git-subrepo, uv)."""
    if not (repo_root / "context").is_dir() or not (repo_root / "pyproject.toml").is_file():
        _log_error(
            "init_repo.py must be executed from the repository root (containing 'context/' and 'pyproject.toml')."
        )
        return False

    if _run(["git", "--version"], cwd=repo_root, capture=True).returncode != 0:
        _log_error("git is not installed or not in PATH.")
        return False

    has_subrepo = (
        shutil.which("git-subrepo") is not None
        or _run(["git", "subrepo", "--version"], cwd=repo_root, capture=True).returncode == 0
    )
    if not has_subrepo:
        _log_error("git-subrepo is not installed (brew install git-subrepo).")
        return False
    _log_success("git and git-subrepo found")

    uv_res = _run(["uv", "--version"], cwd=repo_root, capture=True)
    if uv_res.returncode != 0:
        _log_error("uv is not installed.")
        return False
    _log_success(f"uv found ({uv_res.stdout.strip() or 'ok'})")

    py_ver_file = repo_root / ".python-version"
    py_ver = (
        py_ver_file.read_text(encoding="utf-8").strip().splitlines()[0]
        if py_ver_file.is_file()
        else "3.14"
    )
    _log_info(f"Configured Python version: {py_ver}")
    return True


def _prompt(prompt_text: str, default: str = "") -> str:
    """Prompt the user on stdin, returning default on empty input or EOF."""
    try:
        raw = input(prompt_text).strip()
    except EOFError:
        return default
    return raw or default


def _prompt_existing_repo_action(repo_root: Path) -> str | None:
    """Prompt for action when running interactively in an existing repository."""
    print(
        "\nExisting repository detected. Choose an action:\n"
        "  1) Pull downstream subrepos & refresh adapters (-s d)\n"
        "  2) Push subrepo changes upstream (-s u)\n"
        "  3) Reconfigure repository settings"
    )
    choice = _prompt("Select action [1-3] (default: 1): ", default="1").lower()
    if choice in ("1", "d", "down"):
        return "down"
    if choice in ("2", "u", "up"):
        return "up"
    return "reconfigure"


def _resolve_config(args: argparse.Namespace, repo_root: Path) -> InitConfig:
    """Resolve final repository configuration from CLI flags, existing files, or prompts."""
    current_name, current_desc = _read_pyproject_metadata(repo_root)
    existing_rt, existing_de, existing_dm = _read_agent_targets(repo_root)

    if args.yolo or args.dry_run:
        project_name = args.project_name or current_name
        project_desc = args.project_desc or current_desc
        if args.runtime:
            runtimes = ",".join(args.resolved_runtimes)
        elif existing_rt:
            runtimes = existing_rt
        else:
            runtimes = ",".join(YOLO_DEFAULT_RUNTIMES)

        decision_engine = args.decision_engine or existing_de or "off"
        if args.decision_mode:
            decision_mode = args.decision_mode
        elif args.decision_engine == "off":
            decision_mode = "off"
        elif existing_dm:
            decision_mode = existing_dm
        else:
            decision_mode = "off"

        if decision_mode == "system-one" and decision_engine in ("", "off"):
            decision_engine = "openrouter:jev"

        return InitConfig(
            project_name=project_name,
            project_desc=project_desc,
            runtimes=runtimes,
            decision_engine=decision_engine,
            decision_mode=decision_mode,
            subrepos=tuple(args.resolved_subrepos),
            git_remote=args.git_remote or "",
            dry_run=args.dry_run,
            yolo=args.yolo,
        )

    default_rt = existing_rt or "all"
    project_name = args.project_name or _prompt(f"  Project Name [{current_name}]: ", current_name)
    project_desc = args.project_desc or _prompt(
        f"  Project Description [{current_desc}]: ", current_desc
    )

    if args.runtime:
        runtimes = ",".join(args.resolved_runtimes)
    else:
        rt_in = _prompt(
            f"  Target runtimes (gemini,claude,cline,github,openai,all) [{default_rt}]: ",
            default_rt,
        )
        runtimes = "all" if rt_in.lower() == "all" else ",".join(_resolve_runtime_list(rt_in))

    default_de = existing_de or "openrouter:jev"
    if args.decision_engine:
        decision_engine = args.decision_engine
    else:
        raw_de = _prompt(
            "  Decision engine "
            f"(openrouter:jev,openrouter:gemini,openrouter:haiku,agy:gemini,typesafe,local,off) [{default_de}]: ",
            default_de,
        )
        parts = raw_de.split()
        normalized_de = (
            _normalize_decision_engine(parts[0], parts[1] if len(parts) > 1 else None)
            if len(parts) in (1, 2)
            else None
        )
        decision_engine = normalized_de if normalized_de is not None else default_de

    if args.decision_mode:
        decision_mode = args.decision_mode
    elif decision_engine == "off":
        decision_mode = "off"
    elif existing_dm:
        decision_mode = existing_dm
    else:
        decision_mode = "system-one"

    subrepos = list(args.resolved_subrepos)
    if "typst" in subrepos and not args.subrepo_include and "typst" not in args.subrepo_prune:
        default_typst = "y" if (repo_root / "typst").is_dir() else "n"
        typst_resp = _prompt(
            f"  Include Typst subrepo (typst/)? [y/N] (default: {default_typst}): ", default_typst
        )
        if not typst_resp.lower().startswith("y"):
            subrepos = [s for s in subrepos if s != "typst"]

    git_remote = args.git_remote or ""
    if not git_remote:
        origin_res = _run(["git", "remote", "get-url", "origin"], cwd=repo_root, capture=True)
        origin = origin_res.stdout.strip()
        if not origin or "Schmoiger/start-here" in origin:
            git_remote = _prompt("  Enter new Git remote origin URL (blank to keep): ", "")

    return InitConfig(
        project_name=project_name,
        project_desc=project_desc,
        runtimes=runtimes,
        decision_engine=decision_engine,
        decision_mode=decision_mode,
        subrepos=tuple(subrepos),
        git_remote=git_remote,
        dry_run=False,
        yolo=False,
    )


def _print_dry_run_inventory(repo_root: Path, config: InitConfig, is_fresh_init: bool) -> None:
    """Print planned actions and execute read-only checks without mutating disk."""
    _log_step("Dry run inventory (no files will be modified)")
    print(f"  • Project Name:     {config.project_name}")
    print(f"  • Project Desc:     {config.project_desc}")
    print(f"  • Target Runtimes:  {config.runtimes}")
    print(f"  • Decision Engine:  {config.decision_engine}")
    print(f"  • Decision Mode:    {config.decision_mode}")
    print(f"  • Subrepos:         {', '.join(config.subrepos)}")
    print(f"  • Artefacts Reset:  {'yes (fresh init)' if is_fresh_init else 'no (existing repo)'}")

    _run_derived_preflight(
        repo_root,
        _resolve_runtime_list(config.runtimes),
        config.decision_engine,
        config.decision_mode,
    )

    gen_script = repo_root / "context" / "scripts" / "generators" / "generate_adapters.py"
    if gen_script.is_file():
        _run(
            [
                "uv",
                "run",
                "python",
                "context/scripts/generators/generate_adapters.py",
                "-a",
                "--dry-run",
            ],
            cwd=repo_root,
        )


def _sync_subrepos_for_init(repo_root: Path, subrepos: Sequence[str]) -> None:
    """Synchronise configured subrepos during repository init/refresh."""
    if (repo_root / "context" / ".gitrepo").is_file():
        _log_info("Pulling latest upstream context...")
        if (
            _run(
                ["git", "subrepo", "pull", "context", "-m", _subrepo_commit_msg("pull", "context")],
                cwd=repo_root,
                env=_subrepo_env(),
            ).returncode
            == 0
        ):
            _log_success("context/ successfully synchronised")
        else:
            _log_warn("git subrepo pull context encountered an issue. Skipping.")

    if "typst" in subrepos:
        if (repo_root / "typst" / ".gitrepo").is_file():
            _log_info("Pulling latest upstream typst-engine...")
            if (
                _run(
                    ["git", "subrepo", "pull", "typst", "-m", _subrepo_commit_msg("pull", "typst")],
                    cwd=repo_root,
                    env=_subrepo_env(),
                ).returncode
                == 0
            ):
                _log_success("typst/ successfully synchronised")
            else:
                _log_warn("git subrepo pull typst encountered an issue.")
        elif not (repo_root / "typst").is_dir():
            _log_info("Cloning typst-engine subrepo...")
            res = _run(
                [
                    "git",
                    "subrepo",
                    "clone",
                    SUBREPO_URLS["typst"],
                    "typst",
                    "-b",
                    "main",
                    "-m",
                    _subrepo_commit_msg("clone", "typst"),
                ],
                cwd=repo_root,
            )
            if res.returncode == 0:
                _log_success("typst-engine cloned into typst/")
            else:
                _log_warn("Failed to clone typst-engine subrepo. Continuing.")
    elif (repo_root / "typst").is_dir():
        _log_info("Pruning typst/ subrepo...")
        _remove_path(repo_root / "typst")
        _log_success("typst/ removed")


def _sync_dependencies(repo_root: Path) -> None:
    """Run uv lock/sync, install_system_deps.py, and yarn install when applicable."""
    _log_info("Upgrading uv lockfile and syncing Python environment...")
    _run(["uv", "lock", "--upgrade"], cwd=repo_root)
    _run(["uv", "sync"], cwd=repo_root)
    _log_success("Python dependencies synchronised")

    sys_deps_script = repo_root / "context" / "scripts" / "setup" / "install_system_deps.py"
    if sys_deps_script.is_file():
        _log_info("Checking system dependencies...")
        _run(["uv", "run", "python", "context/scripts/setup/install_system_deps.py"], cwd=repo_root)

    if (repo_root / "package.json").is_file() and shutil.which("yarn"):
        _log_info("Synchronising Yarn dependencies...")
        _run(["yarn", "install"], cwd=repo_root)


def _setup_hooks_and_artefacts(repo_root: Path, *, is_fresh_init: bool) -> None:
    """Install pre-commit config/hooks, verify executable hooks, and prepare artefacts."""
    template_cfg = repo_root / "context" / "scripts" / "hooks" / "pre-commit-config-template.yaml"
    if template_cfg.is_file():
        shutil.copyfile(template_cfg, repo_root / ".pre-commit-config.yaml")
        _log_success("Installed .pre-commit-config.yaml from template")

    _install_pre_commit_hooks(repo_root)
    _verify_hooks(repo_root)
    _reset_artefacts(repo_root, is_fresh_init=is_fresh_init)


def _update_git_remote(repo_root: Path, git_remote: str) -> None:
    """Set or add git remote ``origin`` when a URL is provided."""
    if not git_remote:
        return
    check = _run(["git", "remote", "get-url", "origin"], cwd=repo_root, capture=True)
    if check.returncode == 0:
        _run(["git", "remote", "set-url", "origin", git_remote], cwd=repo_root)
    else:
        _run(["git", "remote", "add", "origin", git_remote], cwd=repo_root)
    _log_success(f"Updated git remote origin to: {git_remote}")


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for repository initialisation and subrepo synchronisation."""
    args = parse_args(argv)
    repo_root = Path.cwd()

    _log_step("Step 1: Pre-flight Verification")
    if not _preflight_tools(repo_root):
        return 1

    if args.subrepo_down is not None:
        return _sync_subrepo_down(repo_root, args.subrepo_down, dry_run=args.dry_run)

    if args.subrepo_up is not None:
        return _sync_subrepo_up(repo_root, args.subrepo_up, dry_run=args.dry_run)

    is_fresh_init = not (repo_root / ".agent-targets").is_file()
    has_existing_repo = not is_fresh_init or bool(_discover_subrepos(repo_root))
    has_config_overrides = any(
        [
            args.project_name,
            args.project_desc,
            args.decision_engine,
            args.decision_mode,
            args.runtime,
            args.git_remote,
            args.subrepo_include,
            args.subrepo_prune,
        ]
    )

    if not args.yolo and not args.dry_run and has_existing_repo and not has_config_overrides:
        action = _prompt_existing_repo_action(repo_root)
        if action == "down":
            return _sync_subrepo_down(repo_root, [])
        if action == "up":
            return _sync_subrepo_up(repo_root, [])

    _log_step("Step 2: Configuration & Option Selection")
    config = _resolve_config(args, repo_root)

    if config.dry_run:
        _print_dry_run_inventory(repo_root, config, is_fresh_init)
        return 0

    _log_step("Step 3: Synchronising Subrepos")
    _sync_subrepos_for_init(repo_root, config.subrepos)

    _log_step("Step 4: Runtime Projections & Option C Pruning")
    _write_agent_targets(repo_root, config.runtimes, config.decision_engine, config.decision_mode)
    _log_success("Saved target configuration to .agent-targets")

    _run_derived_preflight(
        repo_root,
        _resolve_runtime_list(config.runtimes),
        config.decision_engine,
        config.decision_mode,
    )

    _prune_unselected_runtimes(repo_root, _resolve_active_runtimes(config.runtimes))
    gen_script = repo_root / "context" / "scripts" / "generators" / "generate_adapters.py"
    if gen_script.is_file():
        _run(
            ["uv", "run", "python", "context/scripts/generators/generate_adapters.py", "-a"],
            cwd=repo_root,
        )
        _log_success("Runtime projections generated and synchronised")

    _log_step("Step 5: Updating Lockfiles & Dependencies")
    _sync_dependencies(repo_root)

    _log_step("Step 6: Workflows, Pre-commit Hooks & Artefacts Reset")
    _setup_hooks_and_artefacts(repo_root, is_fresh_init=is_fresh_init)

    _log_step("Step 7: Updating Project Metadata & Remote")
    _update_pyproject_metadata(repo_root, config.project_name, config.project_desc)
    _update_readme_metadata(repo_root, config.project_name, config.project_desc)
    _update_git_remote(repo_root, config.git_remote)
    _log_success("Project initialisation and freshening complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
