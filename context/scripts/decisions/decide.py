"""System-One decision CLI entry point (`evaluate`, `preflight`, `status`)."""

from __future__ import annotations

import argparse
import fnmatch
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from context.scripts.decisions import telemetry
from context.scripts.decisions.config import (
    DEFAULT_DECISION_LUT,
    get_gate_config,
    get_provider_config,
    load_decision_config,
)
from context.scripts.decisions.env_loader import load_dotenv, redact_secrets
from context.scripts.decisions.mode import _resolve_branch, resolve_mode
from context.scripts.decisions.providers.base import (
    DecisionRequest,
    DecisionResponse,
    PreflightResult,
    ProviderFaultError,
    get_provider,
)
from context.scripts.decisions.rubric_loader import Rubric, load_rubric

_GATES = (
    "prune",
    "fitness",
    "triage",
    "review-gate",
    "derive-drift",
    "compliance",
    "safety",
)

_BASE_BACKOFF_SECONDS = 0.5
_MAX_BACKOFF_SECONDS = 10.0
_DEFAULT_GATE_THRESHOLD = 0.85
_PATH_PAYLOAD_KEYS = (
    "files",
    "paths",
    "changed-files",
    "changed_files",
    "touched-files",
    "touched_files",
    "file",
    "path",
)


def _resolve_repo_root() -> Path:
    """Resolve the active repository root from the current working directory."""
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / ".git").exists():
            return candidate
    return cwd


def _resolve_models_path(repo_root: Path) -> Path | None:
    """Return `repo_root/context/models.yaml` when present, otherwise None."""
    candidate = repo_root / "context" / "models.yaml"
    return candidate if candidate.is_file() else None


def _collect_secrets(cfg: dict[str, Any]) -> tuple[str, ...]:
    """Collect configured non-empty provider API keys from the active environment."""
    import os

    secrets: list[str] = []
    providers = cfg.get("providers", {})
    if isinstance(providers, dict):
        for provider_cfg in providers.values():
            if not isinstance(provider_cfg, dict):
                continue
            env_name = str(provider_cfg.get("api-key-env") or "").strip()
            if env_name:
                val = os.environ.get(env_name, "").strip()
                if val:
                    secrets.append(val)
    return tuple(secrets)


def _default_rubric(gate_name: str) -> Rubric:
    """Return a fallback Rubric when a co-located `*-rubric.yaml` file is not present."""
    return Rubric(
        id=gate_name,
        version="1.0.0",
        gate=gate_name,
        max_input_tokens=700,
        max_output_tokens=256,
        system_prompt=(
            "You are a calibrated software engineering classifier. "
            "Return JSON only matching the schema."
        ),
        required_output_fields={
            "verdict": ["pass", "narrow", "escalate", "block"],
            "confidence": "float(0.0..1.0)",
            "recommended-agents": "list[str]",
            "rationale": "str(max-chars=240)",
        },
    )


def _load_gate_rubric(gate_name: str, repo_root: Path) -> Rubric:
    """Load the co-located `*-rubric.yaml` for `gate_name` or return its fallback rubric."""
    candidates = (
        repo_root / "context" / "scripts" / "decisions" / "gates" / f"{gate_name}-rubric.yaml",
        Path(__file__).resolve().parent / "gates" / f"{gate_name}-rubric.yaml",
    )
    for rubric_path in candidates:
        if rubric_path.is_file():
            return load_rubric(rubric_path)
    return _default_rubric(gate_name)


def _extract_payload_paths(payload: dict[str, Any]) -> list[str]:
    """Extract normalized POSIX-style file paths from known payload keys."""
    extracted: list[str] = []
    for key in _PATH_PAYLOAD_KEYS:
        raw = payload.get(key)
        if isinstance(raw, str) and raw.strip():
            extracted.append(raw.strip())
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    extracted.append(item.strip())
    return extracted


def _matches_glob(rel_path: str, pattern: str) -> bool:
    """Return True if `rel_path` matches a `protected-paths` glob pattern."""
    normalized = rel_path.replace("\\", "/").lstrip("./")
    posix_path = PurePosixPath(normalized)
    if hasattr(posix_path, "full_match"):
        return bool(posix_path.full_match(pattern))
    if fnmatch.fnmatch(normalized, pattern):
        return True
    if pattern.startswith("**/"):
        return fnmatch.fnmatch(normalized, pattern[3:])
    return False


def _find_protected_matches(payload: dict[str, Any], patterns: Sequence[str]) -> list[str]:
    """Return payload paths matching any `Sys0` protected-path glob."""
    matched: list[str] = []
    for path in _extract_payload_paths(payload):
        if any(_matches_glob(path, pattern) for pattern in patterns):
            matched.append(path)
    return matched


def _resolve_gate_policy(
    *,
    gate: str,
    build_gate: str | None,
    cfg: dict[str, Any],
    models_path: Path | None,
) -> tuple[float, bool, bool]:
    """Resolve `(threshold, allow_zero_reviewer, narrow_only)` for the active gate."""
    policy_key = build_gate or gate
    gates = cfg.get("gates", {})
    if isinstance(gates, dict) and policy_key in gates:
        gate_cfg = get_gate_config(policy_key, models_path=models_path)
        threshold = float(gate_cfg.get("threshold", _DEFAULT_GATE_THRESHOLD))
        allow_zero = bool(gate_cfg.get("allow-zero-reviewer", False))
        narrow_only = bool(gate_cfg.get("narrow-only", False))
        return threshold, allow_zero, narrow_only
    return _DEFAULT_GATE_THRESHOLD, False, False


def _read_input_payload(input_arg: str) -> tuple[dict[str, Any] | None, str | None]:
    """Read and parse the JSON input payload from `--input` path or stdin (`-`)."""
    if input_arg == "-":
        raw_text = sys.stdin.read()
    else:
        input_path = Path(input_arg)
        if not input_path.is_file():
            return None, f"Input file not found: {input_arg}"
        try:
            raw_text = input_path.read_text(encoding="utf-8")
        except OSError as exc:
            return None, f"Failed to read input file {input_arg}: {exc}"

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON input payload: {exc}"

    if not isinstance(parsed, dict):
        return None, "Input JSON payload must be a JSON object"

    return parsed, None


def _provider_model_slug(provider_name: str, models_path: Path | None) -> str:
    """Resolve the configured model slug for `provider_name`, falling back safely."""
    try:
        cfg = get_provider_config(provider_name, models_path=models_path)
    except KeyError:
        default_providers = DEFAULT_DECISION_LUT.get("providers", {})
        entry = default_providers.get(provider_name, {}) if isinstance(default_providers, dict) else {}
        return str(entry.get("model-slug") or provider_name)
    return str(cfg.get("model-slug") or provider_name)


def _invoke_with_retry(
    *,
    provider: Any,
    request: DecisionRequest,
    max_attempts: int,
    secrets: tuple[str, ...],
) -> tuple[DecisionResponse | None, ProviderFaultError | None, int]:
    """Invoke provider with bounded exponential backoff on transient faults only."""
    started = time.perf_counter()
    for attempt in range(max_attempts):
        try:
            response = provider.invoke(request)
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            return response, None, elapsed_ms
        except ProviderFaultError as exc:
            if exc.transient and attempt < max_attempts - 1:
                delay = min(_MAX_BACKOFF_SECONDS, _BASE_BACKOFF_SECONDS * ((2 ** (attempt + 1)) - 1))
                time.sleep(delay)
                continue
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            return None, exc, elapsed_ms
        except Exception as exc:
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            fault = ProviderFaultError(
                redact_secrets(str(exc), secrets),
                fault_code="transport-error",
                transient=False,
            )
            return None, fault, elapsed_ms

    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
    return None, ProviderFaultError("Decision retry budget exhausted", fault_code="transport-error"), elapsed_ms


def _map_verdict_to_action(
    *,
    gate: str,
    build_gate: str | None,
    verdict: dict[str, Any],
    confidence: float,
    threshold: float,
    allow_zero_reviewer: bool,
    narrow_only: bool,
) -> tuple[str, str, str]:
    """Map model verdict and confidence against gate policy into `(action, outcome, reason)`."""
    if confidence < threshold:
        return "escalate-ide", "escalate", "confidence-below-threshold"

    raw_verdict = str(verdict.get("verdict") or verdict.get("action") or "pass").strip().lower()
    if raw_verdict in {"escalate", "escalate-ide"}:
        return "escalate-ide", "escalate", "model-escalated"
    if raw_verdict == "block":
        return "block", "block", "policy-blocked"
    if raw_verdict == "advisory-warn":
        return "advisory-warn", "pass", "advisory-warning"

    if gate == "review-gate" or build_gate is not None:
        if narrow_only or not allow_zero_reviewer or raw_verdict == "narrow":
            return "narrow", "narrow", "confidence-met-narrow"
        return "short-circuit", "short-circuit", "confidence-met"

    if raw_verdict == "narrow":
        return "narrow", "narrow", "confidence-met-narrow"
    if raw_verdict == "short-circuit":
        return "short-circuit", "short-circuit", "confidence-met"
    return "pass", "pass", "confidence-met"


def _emit_json(payload: dict[str, Any]) -> None:
    """Write a single JSON object line to stdout."""
    print(json.dumps(payload))


def _record_and_emit_degraded(
    *,
    repo_root: Path,
    branch_name: str,
    task_id: str,
    workflow: str,
    gate_label: str,
    resolved_mode: str,
    provider_name: str,
    model_slug: str,
    threshold: float,
    latency_ms: int,
    http_status: int | None,
    fault_code: str,
    error_message: str,
    secrets: tuple[str, ...],
) -> None:
    """Print redacted fault diagnostic, append degraded telemetry, and emit escalate-ide JSON."""
    redacted_msg = redact_secrets(error_message, secrets)
    print(redacted_msg, file=sys.stderr)
    telemetry.append_record(
        repo_root=repo_root,
        branch=branch_name,
        task_id=task_id,
        workflow=workflow,
        gate=gate_label,
        provider=provider_name,
        model=model_slug,
        tokens_in=0,
        tokens_out=0,
        spend_usd=0.0,
        latency_ms=latency_ms,
        confidence=None,
        outcome="degraded",
        http_status=http_status,
        fault_code=fault_code,
        error=redacted_msg,
        secrets=secrets,
    )
    _emit_json(
        {
            "action": "escalate-ide",
            "decision-mode": resolved_mode,
            "provider": provider_name,
            "model": model_slug,
            "confidence": None,
            "threshold": threshold,
            "degraded": True,
            "http-status": http_status,
            "error-message": redacted_msg,
            "reason": fault_code,
            "payload": {},
            "tokens-in": 0,
            "tokens-out": 0,
            "spend-usd": 0.0,
            "latency-ms": latency_ms,
        }
    )


def _handle_evaluate(args: argparse.Namespace) -> int:
    """Execute the `evaluate` subcommand."""
    repo_root = _resolve_repo_root()
    load_dotenv(repo_root / ".env")
    models_path = _resolve_models_path(repo_root)
    cfg = load_decision_config(models_path=models_path)
    secrets = _collect_secrets(cfg)

    user_payload, read_error = _read_input_payload(args.input)
    if read_error is not None or user_payload is None:
        print(redact_secrets(read_error or "Invalid input", secrets), file=sys.stderr)
        return 2

    resolved = resolve_mode(
        decision_mode=args.decision_mode,
        provider=args.provider,
        branch=args.branch,
        repo_root=repo_root,
    )
    threshold, allow_zero_reviewer, narrow_only = _resolve_gate_policy(
        gate=args.gate,
        build_gate=args.build_gate,
        cfg=cfg,
        models_path=models_path,
    )

    if resolved.decision_mode == "off":
        model_slug = _provider_model_slug("noop", models_path)
        _emit_json(
            {
                "action": "escalate-ide",
                "decision-mode": "off",
                "provider": "noop",
                "model": model_slug,
                "confidence": 0.0,
                "threshold": threshold,
                "degraded": False,
                "http-status": None,
                "error-message": None,
                "reason": "decision-mode-off",
                "payload": {},
                "tokens-in": 0,
                "tokens-out": 0,
                "spend-usd": 0.0,
                "latency-ms": 0,
            }
        )
        return 0

    model_slug = _provider_model_slug(resolved.provider, models_path)
    protected_patterns = tuple(str(p) for p in cfg.get("protected-paths", []))
    matched_protected = _find_protected_matches(user_payload, protected_patterns)
    if matched_protected:
        _emit_json(
            {
                "action": "escalate-ide",
                "decision-mode": resolved.decision_mode,
                "provider": resolved.provider,
                "model": model_slug,
                "confidence": 0.0,
                "threshold": threshold,
                "degraded": False,
                "http-status": None,
                "error-message": None,
                "reason": "protected-path",
                "payload": {"matched-protected-paths": matched_protected},
                "tokens-in": 0,
                "tokens-out": 0,
                "spend-usd": 0.0,
                "latency-ms": 0,
            }
        )
        return 0

    branch_name = args.branch or _resolve_branch(None, repo_root) or "unknown"
    task_id = args.task_id or str(user_payload.get("task-id") or "UNSPECIFIED")
    workflow = args.workflow or str(user_payload.get("workflow") or "build")
    gate_label = args.build_gate or args.gate

    try:
        rubric = _load_gate_rubric(args.gate, repo_root)
        provider_instance = get_provider(resolved.provider, models_path=models_path)
    except (ProviderFaultError, ValueError, KeyError) as exc:
        fault_code = exc.fault_code if isinstance(exc, ProviderFaultError) else "configuration-error"
        http_status = exc.http_status if isinstance(exc, ProviderFaultError) else None
        _record_and_emit_degraded(
            repo_root=repo_root,
            branch_name=branch_name,
            task_id=task_id,
            workflow=workflow,
            gate_label=gate_label,
            resolved_mode=resolved.decision_mode,
            provider_name=resolved.provider,
            model_slug=model_slug,
            threshold=threshold,
            latency_ms=0,
            http_status=http_status,
            fault_code=fault_code,
            error_message=str(exc),
            secrets=secrets,
        )
        return 0

    request = DecisionRequest(
        rubric_id=rubric.id,
        system_prompt=rubric.system_prompt,
        user_payload=user_payload,
        response_schema=rubric.required_output_fields,
        max_tokens=rubric.max_output_tokens,
    )
    max_attempts = max(1, int(cfg.get("retry-max-attempts", 3)))
    response, fault, elapsed_ms = _invoke_with_retry(
        provider=provider_instance,
        request=request,
        max_attempts=max_attempts,
        secrets=secrets,
    )

    if fault is not None or response is None:
        fault_obj = fault or ProviderFaultError("Unknown decision fault", fault_code="transport-error")
        _record_and_emit_degraded(
            repo_root=repo_root,
            branch_name=branch_name,
            task_id=task_id,
            workflow=workflow,
            gate_label=gate_label,
            resolved_mode=resolved.decision_mode,
            provider_name=resolved.provider,
            model_slug=model_slug,
            threshold=threshold,
            latency_ms=elapsed_ms,
            http_status=fault_obj.http_status,
            fault_code=fault_obj.fault_code,
            error_message=str(fault_obj),
            secrets=secrets,
        )
        return 0

    action, outcome, reason = _map_verdict_to_action(
        gate=args.gate,
        build_gate=args.build_gate,
        verdict=response.verdict,
        confidence=response.confidence,
        threshold=threshold,
        allow_zero_reviewer=allow_zero_reviewer,
        narrow_only=narrow_only,
    )
    latency_ms = response.latency_ms if response.latency_ms > 0 else elapsed_ms
    telemetry.append_record(
        repo_root=repo_root,
        branch=branch_name,
        task_id=task_id,
        workflow=workflow,
        gate=gate_label,
        provider=response.provider,
        model=response.model,
        tokens_in=response.tokens_in,
        tokens_out=response.tokens_out,
        spend_usd=response.spend_usd,
        latency_ms=latency_ms,
        confidence=response.confidence,
        outcome=outcome,
        http_status=response.http_status,
        secrets=secrets,
    )
    _emit_json(
        {
            "action": action,
            "decision-mode": resolved.decision_mode,
            "provider": response.provider,
            "model": response.model,
            "confidence": response.confidence,
            "threshold": threshold,
            "degraded": False,
            "http-status": response.http_status,
            "error-message": None,
            "reason": reason,
            "payload": response.verdict,
            "tokens-in": response.tokens_in,
            "tokens-out": response.tokens_out,
            "spend-usd": response.spend_usd,
            "latency-ms": latency_ms,
        }
    )
    return 0


def _normalize_preflight_result(raw: PreflightResult | tuple[bool, int | None, str]) -> PreflightResult:
    """Normalize either a `PreflightResult` or `(ok, http_status, message)` tuple."""
    if isinstance(raw, tuple):
        ok, http_status, message = raw
        return PreflightResult(ok=bool(ok), http_status=http_status, message=str(message))
    return raw


def _handle_preflight(args: argparse.Namespace) -> int:
    """Execute the `preflight` subcommand."""
    repo_root = _resolve_repo_root()
    load_dotenv(repo_root / ".env")
    models_path = _resolve_models_path(repo_root)
    cfg = load_decision_config(models_path=models_path)
    secrets = _collect_secrets(cfg)

    provider_name = args.provider or str(cfg.get("default-provider") or "openrouter")
    try:
        provider_instance = get_provider(provider_name, models_path=models_path)
        result = _normalize_preflight_result(
            provider_instance.preflight(timeout_seconds=float(args.timeout))
        )
    except Exception as exc:
        redacted_msg = redact_secrets(str(exc), secrets)
        print(redacted_msg, file=sys.stderr)
        _emit_json(
            {
                "ready": False,
                "provider": provider_name,
                "http-status": None,
                "error-message": redacted_msg,
            }
        )
        return 0 if args.offline_ok else 1

    redacted_msg = redact_secrets(result.message, secrets)
    if not result.ok:
        print(redacted_msg, file=sys.stderr)
        _emit_json(
            {
                "ready": False,
                "provider": provider_name,
                "http-status": result.http_status,
                "error-message": redacted_msg,
            }
        )
        return 0 if args.offline_ok else 1

    _emit_json(
        {
            "ready": True,
            "provider": provider_name,
            "http-status": result.http_status,
            "error-message": None,
            "message": redacted_msg,
        }
    )
    return 0


def _handle_status(args: argparse.Namespace) -> int:
    """Execute the `status` subcommand."""
    repo_root = _resolve_repo_root()
    load_dotenv(repo_root / ".env")
    models_path = _resolve_models_path(repo_root)
    resolved = resolve_mode(branch=args.branch, repo_root=repo_root)
    model_slug = _provider_model_slug(resolved.provider, models_path)
    _emit_json(
        {
            "decision-mode": resolved.decision_mode,
            "source": resolved.source,
            "decision-engine": resolved.provider,
            "provider": resolved.provider,
            "model": model_slug,
        }
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for `decide.py`."""
    parser = argparse.ArgumentParser(
        prog="decide.py",
        description="System-One calibrated decision CLI (evaluate, preflight, status).",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    eval_parser = subparsers.add_parser("evaluate", help="Evaluate a System-One gate rubric.")
    eval_parser.add_argument("--gate", required=True, choices=_GATES)
    eval_parser.add_argument("--build-gate", default=None)
    eval_parser.add_argument("--input", required=True)
    eval_parser.add_argument("--decision-mode", default=None, choices=("system-one", "off"))
    eval_parser.add_argument("--provider", default=None)
    eval_parser.add_argument("--task-id", default=None)
    eval_parser.add_argument("--workflow", default=None)
    eval_parser.add_argument("--branch", default=None)

    preflight_parser = subparsers.add_parser(
        "preflight",
        help="Validate provider credentials, endpoint reachability, and credit balance.",
    )
    preflight_parser.add_argument("--provider", default=None)
    preflight_parser.add_argument("--timeout", type=float, default=5.0)
    preflight_parser.add_argument("--offline-ok", action="store_true")

    status_parser = subparsers.add_parser(
        "status",
        help="Print resolved decision-mode, precedence source, provider, and model slug.",
    )
    status_parser.add_argument("--branch", default=None)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return int(code) if isinstance(code, int) else 1

    if args.subcommand == "evaluate":
        return _handle_evaluate(args)
    if args.subcommand == "preflight":
        return _handle_preflight(args)
    if args.subcommand == "status":
        return _handle_status(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
