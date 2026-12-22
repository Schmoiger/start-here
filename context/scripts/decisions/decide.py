"""System-One decision CLI entry point (`evaluate`, `finalize`, `preflight`, `status`)."""

from __future__ import annotations

import argparse
import contextvars
import fnmatch
import json
import math
import posixpath
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from context.scripts.decisions import telemetry
from context.scripts.decisions.config import (
    DEFAULT_DECISION_LUT,
    get_gate_config,
    get_provider_config,
    load_decision_config,
    split_engine_spec,
)
from context.scripts.decisions.env_loader import load_dotenv, redact_secrets
from context.scripts.decisions.mode import _resolve_branch, resolve_mode
from context.scripts.decisions.providers.base import (
    HEADLESS_RUNTIME_UNAVAILABLE_FAULT,
    ChoiceQuestion,
    DecisionQuestion,
    DecisionRequest,
    DecisionResponse,
    NoulQuestion,
    PreflightResult,
    ProviderFaultError,
    RuntimeDelegationRequired,
    ScoreQuestion,
    clamp_text_field,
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
    "intent-check",
    "test-intent",
    "route-tier",
    "surface-classify",
)

_BASE_BACKOFF_SECONDS = 0.5
_MAX_BACKOFF_SECONDS = 10.0
_DEFAULT_GATE_THRESHOLD = 0.85
_MAX_VERDICT_TEXT_CHARS = 240
_CLAMPABLE_VERDICT_FIELDS = ("rationale", "remediation")
_PHASE1_GATES = frozenset({"prune", "fitness", "triage"})
_DARK_FACTORY_GATES = frozenset(
    {"intent-check", "test-intent", "route-tier", "surface-classify"}
)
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


@dataclass(frozen=True)
class EvaluationResult:
    """Normalized result of evaluating a System-One gate rubric."""

    action: str
    outcome: str
    reason: str
    decision_mode: str
    provider: str
    model: str
    confidence: float | None
    threshold: float
    degraded: bool
    verdict: dict[str, Any] | None
    http_status: int | None = None
    fault_code: str | None = None
    error_message: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    spend_usd: float = 0.0
    latency_ms: int = 0
    request_id: str | None = None


@dataclass
class _CliEvalContext:
    """Per-call CLI metadata shared across Phase 1 gate dispatch."""

    repo_root: Path
    branch: str
    task_id: str
    workflow: str
    build_gate: str | None
    provider_name: str
    last_result: EvaluationResult | None = None


_CLI_EVAL_CONTEXT: contextvars.ContextVar[_CliEvalContext | None] = contextvars.ContextVar(
    "decide_cli_eval_context",
    default=None,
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


def _build_typed_questions(raw_questions: Sequence[dict[str, Any]]) -> tuple[DecisionQuestion, ...]:
    """Convert rubric question mappings into typed Decisions API question objects."""
    typed: list[DecisionQuestion] = []
    for item in raw_questions:
        if not isinstance(item, dict):
            continue
        q_type = str(item.get("type") or "")
        q_id = str(item.get("id") or "")
        prompt = str(item.get("prompt") or "")
        if q_type == "noul":
            typed.append(NoulQuestion(id=q_id, prompt=prompt))
        elif q_type == "choice":
            options = tuple(str(opt) for opt in item.get("options", ()))
            typed.append(ChoiceQuestion(id=q_id, prompt=prompt, options=options))
        elif q_type == "score":
            min_score = int(item.get("min", item.get("min-score", 0)))
            max_score = int(item.get("max", item.get("max-score", 4)))
            raw_legend = item.get("legend")
            legend = (
                {str(k): str(v) for k, v in raw_legend.items()}
                if isinstance(raw_legend, dict)
                else None
            )
            typed.append(
                ScoreQuestion(
                    id=q_id,
                    prompt=prompt,
                    min_score=min_score,
                    max_score=max_score,
                    legend=legend,
                )
            )
    return tuple(typed)


def _matches_glob(rel_path: str, pattern: str) -> bool:
    """Return True if normalized `rel_path` matches a `protected-paths` glob pattern."""
    raw_posix = rel_path.replace("\\", "/")
    normalized = posixpath.normpath(raw_posix).lstrip("./").lower()
    norm_pattern = pattern.replace("\\", "/").lstrip("./").lower()
    posix_path = PurePosixPath(normalized)
    if hasattr(posix_path, "full_match"):
        return bool(posix_path.full_match(norm_pattern))
    if fnmatch.fnmatch(normalized, norm_pattern):
        return True
    if norm_pattern.startswith("**/"):
        return fnmatch.fnmatch(normalized, norm_pattern[3:])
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
    runtime, model_alias = split_engine_spec(provider_name)
    try:
        cfg = get_provider_config(provider_name, models_path=models_path)
    except KeyError:
        default_providers = DEFAULT_DECISION_LUT.get("providers", {})
        lookup = "noop" if runtime == "off" else runtime
        entry = default_providers.get(lookup, {}) if isinstance(default_providers, dict) else {}
        models = entry.get("models", {}) if isinstance(entry, dict) else {}
        if model_alias and isinstance(models, dict) and model_alias in models:
            return str(models[model_alias])
        return str(entry.get("model-slug") or provider_name)
    return str(cfg.get("model-slug") or provider_name)


def _clamp_verdict_text(
    verdict: dict[str, Any],
    max_chars: int = _MAX_VERDICT_TEXT_CHARS,
) -> dict[str, Any]:
    """Clamp over-length `rationale`/`remediation` strings in a verdict mapping."""
    clamped = dict(verdict)
    for field_name in _CLAMPABLE_VERDICT_FIELDS:
        val = clamped.get(field_name)
        if isinstance(val, str) and len(val) > max_chars:
            clamped[field_name] = clamp_text_field(val, max_chars)
    return clamped


def _invoke_with_retry(
    *,
    provider: Any,
    request: DecisionRequest,
    max_attempts: int,
    secrets: tuple[str, ...],
) -> tuple[DecisionResponse | None, ProviderFaultError | None, RuntimeDelegationRequired | None, int]:
    """Invoke provider with bounded exponential backoff on transient faults only."""
    started = time.perf_counter()
    for attempt in range(max_attempts):
        try:
            response = provider.invoke(request)
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            return response, None, None, elapsed_ms
        except RuntimeDelegationRequired as delegation:
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            return None, None, delegation, elapsed_ms
        except ProviderFaultError as exc:
            if exc.transient and attempt < max_attempts - 1:
                delay = min(_MAX_BACKOFF_SECONDS, _BASE_BACKOFF_SECONDS * ((2 ** (attempt + 1)) - 1))
                time.sleep(delay)
                continue
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            redacted = ProviderFaultError(
                redact_secrets(str(exc), secrets),
                http_status=exc.http_status,
                fault_code=exc.fault_code,
                transient=exc.transient,
            )
            return None, redacted, None, elapsed_ms
        except Exception as exc:
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            fault = ProviderFaultError(
                redact_secrets(str(exc), secrets),
                fault_code="transport-error",
                transient=False,
            )
            return None, fault, None, elapsed_ms

    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
    return (
        None,
        ProviderFaultError("Decision retry budget exhausted", fault_code="transport-error"),
        None,
        elapsed_ms,
    )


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

    raw_verdict = str(verdict.get("verdict") or verdict.get("action") or "").strip().lower()
    if raw_verdict in {"escalate", "escalate-ide", "forward-to-human", "forward_to_human"}:
        return "escalate-ide", "escalate", "model-escalated"
    if raw_verdict in {"block", "red"}:
        return "block", "block", "policy-blocked"
    if raw_verdict == "advisory-warn":
        return "advisory-warn", "pass", "advisory-warning"
    if raw_verdict not in {
        "pass",
        "green",
        "narrow",
        "amber",
        "short-circuit",
        "resolve-dispatch",
        "resolve_dispatch",
        "resolve-document",
        "resolve_document",
    }:
        return "escalate-ide", "escalate", "unknown-verdict"

    if gate == "review-gate" or build_gate is not None:
        if narrow_only or not allow_zero_reviewer or raw_verdict in {"narrow", "amber"}:
            return "narrow", "narrow", "confidence-met-narrow"
        return "short-circuit", "short-circuit", "confidence-met"

    if raw_verdict in {"narrow", "amber"}:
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
    payload: dict[str, Any] | None = None,
    request_id: str | None = None,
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
        request_id=request_id,
        secrets=secrets,
    )
    out: dict[str, Any] = {
        "action": "escalate-ide",
        "decision-mode": resolved_mode,
        "provider": provider_name,
        "model": model_slug,
        "confidence": None,
        "threshold": threshold,
        "degraded": True,
        "http-status": http_status,
        "fault-code": fault_code,
        "error-message": redacted_msg,
        "reason": fault_code,
        "payload": {} if payload is None else payload,
        "tokens-in": 0,
        "tokens-out": 0,
        "spend-usd": 0.0,
        "latency-ms": latency_ms,
    }
    if request_id is not None:
        out["request-id"] = request_id
    _emit_json(out)


def evaluate(
    *,
    gate: str,
    user_payload: dict[str, Any],
    rubric: Rubric | None = None,
    build_gate: str | None = None,
    decision_mode: str | None = None,
    provider_name: str | None = None,
    provider: Any | None = None,
    task_id: str | None = None,
    workflow: str | None = None,
    branch: str | None = None,
    repo_root: Path | None = None,
    record_telemetry: bool = True,
) -> EvaluationResult:
    """Resolve mode/provider, invoke rubric with ADR-003 backoff, and log REQ-TEL-001 telemetry."""
    cli_ctx = _CLI_EVAL_CONTEXT.get()
    active_root = repo_root or (cli_ctx.repo_root if cli_ctx is not None else _resolve_repo_root())
    load_dotenv(active_root / ".env")
    models_path = _resolve_models_path(active_root)
    cfg = load_decision_config(models_path=models_path)
    secrets = _collect_secrets(cfg)

    effective_build_gate = build_gate if build_gate is not None else (cli_ctx.build_gate if cli_ctx is not None else None)
    effective_branch = branch if branch is not None else (cli_ctx.branch if cli_ctx is not None else None)
    effective_task_id = task_id or (cli_ctx.task_id if cli_ctx is not None else None) or str(user_payload.get("task-id") or "UNSPECIFIED")
    effective_workflow = workflow or (cli_ctx.workflow if cli_ctx is not None else None) or str(user_payload.get("workflow") or "build")
    effective_provider_name = provider_name if provider_name is not None else (cli_ctx.provider_name if cli_ctx is not None else None)
    should_record = cli_ctx is None and record_telemetry

    threshold, allow_zero_reviewer, narrow_only = _resolve_gate_policy(
        gate=gate,
        build_gate=effective_build_gate,
        cfg=cfg,
        models_path=models_path,
    )

    explicit_mode = decision_mode.strip().lower() if decision_mode is not None else None
    if explicit_mode == "off":
        resolved_mode = "off"
        resolved_provider = "noop"
    elif explicit_mode is None and provider is not None:
        resolved = resolve_mode(
            decision_mode="system-one",
            provider=effective_provider_name or getattr(provider, "name", None),
            branch=effective_branch,
            repo_root=active_root,
        )
        resolved_mode = resolved.decision_mode
        resolved_provider = resolved.provider
    else:
        resolved = resolve_mode(
            decision_mode=decision_mode,
            provider=effective_provider_name,
            branch=effective_branch,
            repo_root=active_root,
        )
        resolved_mode = resolved.decision_mode
        resolved_provider = resolved.provider

    if resolved_mode == "off":
        result = EvaluationResult(
            action="escalate-ide",
            outcome="escalate",
            reason="decision-mode-off",
            decision_mode="off",
            provider="noop",
            model=_provider_model_slug("noop", models_path),
            confidence=None,
            threshold=threshold,
            degraded=False,
            verdict=None,
        )
        if cli_ctx is not None:
            cli_ctx.last_result = result
        return result

    active_provider_name = (
        str(getattr(provider, "name", None) or resolved_provider)
        if provider is not None
        else resolved_provider
    )
    model_slug = _provider_model_slug(active_provider_name, models_path)
    protected_patterns = tuple(str(p) for p in cfg.get("protected-paths", []))
    matched_protected = _find_protected_matches(user_payload, protected_patterns)
    if matched_protected:
        result = EvaluationResult(
            action="escalate-ide",
            outcome="escalate",
            reason="protected-path",
            decision_mode=resolved_mode,
            provider=active_provider_name,
            model=model_slug,
            confidence=0.0,
            threshold=threshold,
            degraded=False,
            verdict={"matched-protected-paths": matched_protected},
        )
        if cli_ctx is not None:
            cli_ctx.last_result = result
        return result

    branch_name = effective_branch or _resolve_branch(None, active_root) or "unknown"
    gate_label = effective_build_gate or gate

    def _build_fault_result(
        fault_code: str,
        http_status: int | None,
        error_message: str,
        elapsed_ms: int,
    ) -> EvaluationResult:
        redacted_msg = redact_secrets(error_message, secrets)
        is_headless = fault_code == HEADLESS_RUNTIME_UNAVAILABLE_FAULT
        action = "advisory-warn" if is_headless else "escalate-ide"
        outcome = "advisory-warn" if is_headless else "degraded"
        degraded = not is_headless
        if should_record:
            telemetry.append_record(
                repo_root=active_root,
                branch=branch_name,
                task_id=effective_task_id,
                workflow=effective_workflow,
                gate=gate_label,
                provider=active_provider_name,
                model=model_slug,
                tokens_in=0,
                tokens_out=0,
                spend_usd=0.0,
                latency_ms=elapsed_ms,
                confidence=None,
                outcome=outcome,
                http_status=http_status,
                fault_code=fault_code,
                error=redacted_msg,
                secrets=secrets,
            )
        fault_result = EvaluationResult(
            action=action,
            outcome=outcome,
            reason=fault_code,
            decision_mode=resolved_mode,
            provider=active_provider_name,
            model=model_slug,
            confidence=None,
            threshold=threshold,
            degraded=degraded,
            verdict=None,
            http_status=http_status,
            fault_code=fault_code,
            error_message=redacted_msg,
            latency_ms=elapsed_ms,
        )
        if cli_ctx is not None:
            cli_ctx.last_result = fault_result
        return fault_result

    def _build_delegation_result(
        delegation: RuntimeDelegationRequired,
        elapsed_ms: int,
    ) -> EvaluationResult:
        reason = delegation.reason or "sandbox-permission-denied"
        delegation_payload: dict[str, Any] = {
            "delegation-reason": reason,
            "provider": delegation.provider,
        }
        if delegation.request_id is not None:
            delegation_payload["request-id"] = delegation.request_id
        if should_record:
            telemetry.append_record(
                repo_root=active_root,
                branch=branch_name,
                task_id=effective_task_id,
                workflow=effective_workflow,
                gate=gate_label,
                provider=delegation.provider or active_provider_name,
                model=model_slug,
                tokens_in=0,
                tokens_out=0,
                spend_usd=0.0,
                latency_ms=elapsed_ms,
                confidence=None,
                outcome="delegate-runtime",
                request_id=delegation.request_id,
                secrets=secrets,
            )
        delegation_result = EvaluationResult(
            action="delegate-runtime",
            outcome="delegate-runtime",
            reason=reason,
            decision_mode=resolved_mode,
            provider=delegation.provider or active_provider_name,
            model=model_slug,
            confidence=None,
            threshold=threshold,
            degraded=False,
            verdict=delegation_payload,
            latency_ms=elapsed_ms,
            request_id=delegation.request_id,
        )
        if cli_ctx is not None:
            cli_ctx.last_result = delegation_result
        return delegation_result

    try:
        active_rubric = rubric if rubric is not None else _load_gate_rubric(gate, active_root)
        active_provider = (
            provider
            if provider is not None
            else get_provider(resolved_provider, models_path=models_path)
        )
    except RuntimeDelegationRequired as delegation:
        return _build_delegation_result(delegation, 0)
    except (ProviderFaultError, ValueError, KeyError) as exc:
        fault_code = exc.fault_code if isinstance(exc, ProviderFaultError) else "configuration-error"
        http_status = exc.http_status if isinstance(exc, ProviderFaultError) else None
        return _build_fault_result(fault_code, http_status, str(exc), 0)

    request = DecisionRequest(
        rubric_id=active_rubric.id,
        system_prompt=active_rubric.system_prompt,
        user_payload=user_payload,
        response_schema=active_rubric.required_output_fields,
        max_tokens=active_rubric.max_output_tokens,
        questions=_build_typed_questions(active_rubric.questions),
    )
    max_attempts = max(1, int(cfg.get("retry-max-attempts", 3)))
    response, fault, delegation, elapsed_ms = _invoke_with_retry(
        provider=active_provider,
        request=request,
        max_attempts=max_attempts,
        secrets=secrets,
    )

    if delegation is not None:
        return _build_delegation_result(delegation, elapsed_ms)

    if fault is not None or response is None:
        fault_obj = fault or ProviderFaultError("Unknown decision fault", fault_code="transport-error")
        return _build_fault_result(
            fault_obj.fault_code,
            fault_obj.http_status,
            str(fault_obj),
            elapsed_ms,
        )

    raw_confidence = response.confidence
    safe_confidence: float | None = (
        float(raw_confidence)
        if not isinstance(raw_confidence, bool)
        and isinstance(raw_confidence, (int, float))
        and math.isfinite(float(raw_confidence))
        and 0.0 <= float(raw_confidence) <= 1.0
        else None
    )
    clamped_verdict = _clamp_verdict_text(dict(response.verdict))
    action, outcome, reason = _map_verdict_to_action(
        gate=gate,
        build_gate=effective_build_gate,
        verdict=clamped_verdict,
        confidence=0.0 if safe_confidence is None else safe_confidence,
        threshold=threshold,
        allow_zero_reviewer=allow_zero_reviewer,
        narrow_only=narrow_only,
    )
    latency_ms = response.latency_ms if response.latency_ms > 0 else elapsed_ms
    if should_record:
        telemetry.append_record(
            repo_root=active_root,
            branch=branch_name,
            task_id=effective_task_id,
            workflow=effective_workflow,
            gate=gate_label,
            provider=response.provider,
            model=response.model,
            tokens_in=response.tokens_in,
            tokens_out=response.tokens_out,
            spend_usd=response.spend_usd,
            latency_ms=latency_ms,
            confidence=safe_confidence,
            outcome=outcome,
            http_status=response.http_status,
            secrets=secrets,
        )
    result = EvaluationResult(
        action=action,
        outcome=outcome,
        reason=reason,
        decision_mode=resolved_mode,
        provider=response.provider,
        model=response.model,
        confidence=safe_confidence,
        threshold=threshold,
        degraded=False,
        verdict=clamped_verdict,
        http_status=response.http_status,
        tokens_in=response.tokens_in,
        tokens_out=response.tokens_out,
        spend_usd=response.spend_usd,
        latency_ms=latency_ms,
    )
    if cli_ctx is not None:
        cli_ctx.last_result = result
    return result


def _normalize_fitness_metrics(user_payload: dict[str, Any]) -> dict[str, Any]:
    """Extract and normalize H1-H8 fitness metrics from a CLI JSON payload."""
    raw_metrics = user_payload.get("metrics")
    source = raw_metrics if isinstance(raw_metrics, dict) else user_payload
    return {str(key).replace("-", "_"): val for key, val in source.items()}


def _extract_failure_outputs(user_payload: dict[str, Any]) -> list[str]:
    """Extract failure output strings from a CLI JSON payload for triage_failure."""
    raw_failures = (
        user_payload.get("failure-outputs")
        or user_payload.get("failure_outputs")
        or user_payload.get("failures")
    )
    if isinstance(raw_failures, list):
        return [str(item) for item in raw_failures]
    if isinstance(raw_failures, str) and raw_failures.strip():
        return [raw_failures]
    for fallback_key in ("trace", "error"):
        val = user_payload.get(fallback_key)
        if isinstance(val, str) and val.strip():
            return [val]
    return []


def _emit_cli_success(
    *,
    repo_root: Path,
    branch_name: str,
    task_id: str,
    workflow: str,
    gate_label: str,
    eval_result: EvaluationResult,
    action: str,
    outcome: str,
    reason: str,
    payload: dict[str, Any],
    secrets: tuple[str, ...],
) -> None:
    """Append telemetry once and emit the CLI evaluate JSON object."""
    telemetry.append_record(
        repo_root=repo_root,
        branch=branch_name,
        task_id=task_id,
        workflow=workflow,
        gate=gate_label,
        provider=eval_result.provider,
        model=eval_result.model,
        tokens_in=eval_result.tokens_in,
        tokens_out=eval_result.tokens_out,
        spend_usd=eval_result.spend_usd,
        latency_ms=eval_result.latency_ms,
        confidence=eval_result.confidence,
        outcome=outcome,
        http_status=eval_result.http_status,
        fault_code=eval_result.fault_code,
        error=eval_result.error_message,
        request_id=eval_result.request_id,
        secrets=secrets,
    )
    out: dict[str, Any] = {
        "action": action,
        "decision-mode": eval_result.decision_mode,
        "provider": eval_result.provider,
        "model": eval_result.model,
        "confidence": eval_result.confidence,
        "threshold": eval_result.threshold,
        "degraded": False,
        "http-status": eval_result.http_status,
        "error-message": eval_result.error_message,
        "reason": reason,
        "payload": payload,
        "tokens-in": eval_result.tokens_in,
        "tokens-out": eval_result.tokens_out,
        "spend-usd": eval_result.spend_usd,
        "latency-ms": eval_result.latency_ms,
    }
    if eval_result.fault_code is not None:
        out["fault-code"] = eval_result.fault_code
    if eval_result.request_id is not None:
        out["request-id"] = eval_result.request_id
    _emit_json(out)


def _handle_phase1_evaluate(
    *,
    gate: str,
    build_gate: str | None,
    user_payload: dict[str, Any],
    repo_root: Path,
    branch_name: str,
    task_id: str,
    workflow: str,
    gate_label: str,
    resolved_mode: str,
    resolved_provider: str,
    threshold: float,
    allow_zero_reviewer: bool,
    narrow_only: bool,
    secrets: tuple[str, ...],
) -> int:
    """Dispatch `--gate prune|fitness|triage` through its Phase 1 gate module."""
    from context.scripts.decisions.gates.fitness import screen_fitness
    from context.scripts.decisions.gates.prune import prune_context
    from context.scripts.decisions.gates.triage import triage_failure

    cli_ctx = _CliEvalContext(
        repo_root=repo_root,
        branch=branch_name,
        task_id=task_id,
        workflow=workflow,
        build_gate=build_gate,
        provider_name=resolved_provider,
    )
    token = _CLI_EVAL_CONTEXT.set(cli_ctx)
    try:
        if gate == "prune":
            raw_standards = user_payload.get("standards")
            raw_rules = user_payload.get("rules")
            raw_skills = user_payload.get("skills")
            raw_baseline = (
                user_payload.get("baseline-citations")
                or user_payload.get("baseline_citations")
            )
            raw_budget = user_payload.get("token-budget") or user_payload.get("token_budget") or 2500
            prune_res = prune_context(
                task_prompt=str(
                    user_payload.get("task-prompt")
                    or user_payload.get("task_prompt")
                    or user_payload.get("summary")
                    or ""
                ),
                standards=raw_standards if isinstance(raw_standards, list) else (),
                rules=raw_rules if isinstance(raw_rules, list) else (),
                skills=raw_skills if isinstance(raw_skills, list) else (),
                role=str(user_payload.get("role") or "implementer"),
                baseline_citations=raw_baseline if isinstance(raw_baseline, list) else None,
                token_budget=int(raw_budget),
                decision_mode=resolved_mode,
            )
            gate_payload: dict[str, Any] = {
                "verdict": (cli_ctx.last_result.verdict or {}).get("verdict", "pass")
                if cli_ctx.last_result and cli_ctx.last_result.verdict
                else "escalate-ide",
                "standard-citations": prune_res.standard_citations,
                "selected-rules": prune_res.selected_rules,
                "selected-skills": prune_res.selected_skills,
                "overhead-tokens": prune_res.overhead_tokens,
                "rationale": prune_res.rationale,
            }
            override_verdict = None
        elif gate == "fitness":
            raw_wf_path = user_payload.get("workflow-path") or user_payload.get("workflow_path")
            wf_path = (
                Path(raw_wf_path)
                if isinstance(raw_wf_path, str) and raw_wf_path.strip()
                else (repo_root / "context" / "workflows" / "small-task.yaml")
            )
            fitness_res = screen_fitness(
                task_summary=str(
                    user_payload.get("task-summary")
                    or user_payload.get("task_summary")
                    or user_payload.get("summary")
                    or ""
                ),
                metrics=_normalize_fitness_metrics(user_payload),
                workflow_path=wf_path if wf_path.is_file() else None,
                decision_mode=resolved_mode,
            )
            gate_payload = {
                "verdict": fitness_res.verdict,
                "heuristics": fitness_res.heuristics,
                "rubric-scores": fitness_res.rubric_scores,
                "recommended-workflow": fitness_res.recommended_workflow,
                "requires-human-approval": fitness_res.requires_human_approval,
                "human-approved": fitness_res.human_approved,
                "lean-away-items": fitness_res.lean_away_items,
                "rationale": fitness_res.rationale,
            }
            override_verdict = fitness_res.verdict.lower()
        else:
            max_summary_tokens = int(
                user_payload.get("max-summary-tokens")
                or user_payload.get("max_summary_tokens")
                or 300
            )
            triage_res = triage_failure(
                failure_outputs=_extract_failure_outputs(user_payload),
                escalation_context=str(
                    user_payload.get("escalation-context")
                    or user_payload.get("escalation_context")
                    or user_payload.get("summary")
                    or ""
                ),
                decision_mode=resolved_mode,
                max_summary_tokens=max_summary_tokens,
            )
            gate_payload = {
                "verdict": (cli_ctx.last_result.verdict or {}).get("verdict", "forward-to-human")
                if cli_ctx.last_result and cli_ctx.last_result.verdict
                else "forward-to-human",
                "same-root-failure": triage_res.same_root_failure,
                "escalation-action": triage_res.escalation_action,
                "root-cause": triage_res.root_cause,
                "summary": triage_res.summary,
                "summary-tokens": triage_res.summary_tokens,
                "rationale": triage_res.rationale,
            }
            override_verdict = None
    finally:
        _CLI_EVAL_CONTEXT.reset(token)

    eval_res = cli_ctx.last_result
    if eval_res is None:
        raise RuntimeError(f"Phase 1 gate {gate!r} did not invoke shared evaluation path")

    if eval_res.degraded:
        _record_and_emit_degraded(
            repo_root=repo_root,
            branch_name=branch_name,
            task_id=task_id,
            workflow=workflow,
            gate_label=gate_label,
            resolved_mode=eval_res.decision_mode,
            provider_name=eval_res.provider,
            model_slug=eval_res.model,
            threshold=eval_res.threshold,
            latency_ms=eval_res.latency_ms,
            http_status=eval_res.http_status,
            fault_code=eval_res.fault_code or "transport-error",
            error_message=eval_res.error_message or "Unknown decision fault",
            secrets=secrets,
            payload=gate_payload,
        )
        return 0

    if eval_res.action in ("delegate-runtime", "advisory-warn"):
        if eval_res.error_message:
            print(redact_secrets(eval_res.error_message, secrets), file=sys.stderr)
        _emit_cli_success(
            repo_root=repo_root,
            branch_name=branch_name,
            task_id=task_id,
            workflow=workflow,
            gate_label=gate_label,
            eval_result=eval_res,
            action=eval_res.action,
            outcome=eval_res.outcome,
            reason=eval_res.reason,
            payload=eval_res.verdict or gate_payload,
            secrets=secrets,
        )
        return 0

    if override_verdict is not None:
        mapped_verdict = dict(eval_res.verdict or {})
        mapped_verdict["verdict"] = override_verdict
        action, outcome, reason = _map_verdict_to_action(
            gate=gate,
            build_gate=build_gate,
            verdict=mapped_verdict,
            confidence=eval_res.confidence if eval_res.confidence is not None else 0.0,
            threshold=threshold,
            allow_zero_reviewer=allow_zero_reviewer,
            narrow_only=narrow_only,
        )
    else:
        action, outcome, reason = eval_res.action, eval_res.outcome, eval_res.reason

    _emit_cli_success(
        repo_root=repo_root,
        branch_name=branch_name,
        task_id=task_id,
        workflow=workflow,
        gate_label=gate_label,
        eval_result=eval_res,
        action=action,
        outcome=outcome,
        reason=reason,
        payload=gate_payload,
        secrets=secrets,
    )
    return 0


def _handle_dark_factory_evaluate(
    *,
    gate: str,
    user_payload: dict[str, Any],
    repo_root: Path,
    branch_name: str,
    task_id: str,
    workflow: str,
    resolved_mode: str,
) -> int:
    """Dispatch `--gate intent-check|test-intent|route-tier|surface-classify`."""
    from context.scripts.decisions.gates.intent_check import evaluate_intent_check
    from context.scripts.decisions.gates.route_tier import evaluate_route_tier
    from context.scripts.decisions.gates.surface_classify import evaluate_surface_classify
    from context.scripts.decisions.gates.test_intent import evaluate_test_intent

    dispatch = {
        "intent-check": evaluate_intent_check,
        "test-intent": evaluate_test_intent,
        "route-tier": evaluate_route_tier,
        "surface-classify": evaluate_surface_classify,
    }
    handler = dispatch[gate]
    result = handler(
        user_payload,
        decision_mode=resolved_mode,
        task_id=task_id,
        workflow=workflow,
        branch=branch_name,
        repo_root=repo_root,
    )
    _emit_json(result)
    return 0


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
        off_payload: dict[str, Any] = {
            "action": "escalate-ide",
            "decision-mode": "off",
            "provider": "noop",
            "model": model_slug,
            "confidence": 0.0,
            "threshold": threshold,
            "degraded": args.gate in _DARK_FACTORY_GATES,
            "http-status": None,
            "error-message": None,
            "reason": "decision-mode-off",
            "payload": {},
            "tokens-in": 0,
            "tokens-out": 0,
            "spend-usd": 0.0,
            "latency-ms": 0,
        }
        if args.gate in _DARK_FACTORY_GATES:
            off_payload["gate"] = args.gate
        _emit_json(off_payload)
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

    if args.gate in _PHASE1_GATES:
        return _handle_phase1_evaluate(
            gate=args.gate,
            build_gate=args.build_gate,
            user_payload=user_payload,
            repo_root=repo_root,
            branch_name=branch_name,
            task_id=task_id,
            workflow=workflow,
            gate_label=gate_label,
            resolved_mode=resolved.decision_mode,
            resolved_provider=resolved.provider,
            threshold=threshold,
            allow_zero_reviewer=allow_zero_reviewer,
            narrow_only=narrow_only,
            secrets=secrets,
        )

    if args.gate in _DARK_FACTORY_GATES:
        return _handle_dark_factory_evaluate(
            gate=args.gate,
            user_payload=user_payload,
            repo_root=repo_root,
            branch_name=branch_name,
            task_id=task_id,
            workflow=workflow,
            resolved_mode=resolved.decision_mode,
        )

    eval_res = evaluate(
        gate=args.gate,
        build_gate=args.build_gate,
        user_payload=user_payload,
        decision_mode=resolved.decision_mode,
        provider_name=resolved.provider,
        task_id=task_id,
        workflow=workflow,
        branch=branch_name,
        repo_root=repo_root,
        record_telemetry=False,
    )
    if eval_res.degraded:
        _record_and_emit_degraded(
            repo_root=repo_root,
            branch_name=branch_name,
            task_id=task_id,
            workflow=workflow,
            gate_label=gate_label,
            resolved_mode=eval_res.decision_mode,
            provider_name=eval_res.provider,
            model_slug=eval_res.model,
            threshold=eval_res.threshold,
            latency_ms=eval_res.latency_ms,
            http_status=eval_res.http_status,
            fault_code=eval_res.fault_code or "transport-error",
            error_message=eval_res.error_message or "Unknown decision fault",
            secrets=secrets,
        )
        return 0

    if eval_res.error_message and eval_res.action == "advisory-warn":
        print(redact_secrets(eval_res.error_message, secrets), file=sys.stderr)

    _emit_cli_success(
        repo_root=repo_root,
        branch_name=branch_name,
        task_id=task_id,
        workflow=workflow,
        gate_label=gate_label,
        eval_result=eval_res,
        action=eval_res.action,
        outcome=eval_res.outcome,
        reason=eval_res.reason,
        payload=eval_res.verdict or {},
        secrets=secrets,
    )
    return 0


def _handle_finalize(args: argparse.Namespace) -> int:
    """Execute the `finalize` subcommand with single-record telemetry correlation."""
    repo_root = _resolve_repo_root()
    load_dotenv(repo_root / ".env")
    models_path = _resolve_models_path(repo_root)
    cfg = load_decision_config(models_path=models_path)
    secrets = _collect_secrets(cfg)

    user_payload, read_error = _read_input_payload(args.input)
    if read_error is not None or user_payload is None:
        print(redact_secrets(read_error or "Invalid input", secrets), file=sys.stderr)
        return 2

    verdict_payload, verdict_error = _read_input_payload(args.verdict_json)
    if verdict_error is not None or verdict_payload is None:
        print(redact_secrets(verdict_error or "Invalid verdict JSON", secrets), file=sys.stderr)
        return 2

    clamped_verdict = _clamp_verdict_text(verdict_payload)
    raw_verdict_or_action = clamped_verdict.get("verdict")
    if raw_verdict_or_action is None:
        raw_verdict_or_action = clamped_verdict.get("action")
    if not isinstance(raw_verdict_or_action, str) or not raw_verdict_or_action.strip():
        print("Verdict JSON must include non-empty string 'verdict' or 'action'", file=sys.stderr)
        return 2
    raw_confidence = clamped_verdict.get("confidence", 0.0)
    if isinstance(raw_confidence, bool) or not isinstance(raw_confidence, (int, float)):
        print("Verdict field 'confidence' must be a finite float in [0.0, 1.0]", file=sys.stderr)
        return 2
    confidence = float(raw_confidence)
    if not math.isfinite(confidence) or not (0.0 <= confidence <= 1.0):
        print(
            f"Verdict field 'confidence'={confidence} must be within [0.0, 1.0]",
            file=sys.stderr,
        )
        return 2

    resolved = resolve_mode(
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
    action, outcome, reason = _map_verdict_to_action(
        gate=args.gate,
        build_gate=args.build_gate,
        verdict=clamped_verdict,
        confidence=confidence,
        threshold=threshold,
        allow_zero_reviewer=allow_zero_reviewer,
        narrow_only=narrow_only,
    )

    branch_name = args.branch or _resolve_branch(None, repo_root) or "unknown"
    task_id = args.task_id or str(user_payload.get("task-id") or "UNSPECIFIED")
    workflow = args.workflow or str(user_payload.get("workflow") or "build")
    gate_label = args.build_gate or args.gate
    provider_name = args.provider or resolved.provider
    model_slug = _provider_model_slug(provider_name, models_path)
    eval_res = EvaluationResult(
        action=action,
        outcome=outcome,
        reason=reason,
        decision_mode=resolved.decision_mode,
        provider=provider_name,
        model=model_slug,
        confidence=confidence,
        threshold=threshold,
        degraded=False,
        verdict=clamped_verdict,
        http_status=200,
        tokens_in=0,
        tokens_out=0,
        spend_usd=0.0,
        latency_ms=0,
        request_id=args.request_id,
    )
    _emit_cli_success(
        repo_root=repo_root,
        branch_name=branch_name,
        task_id=task_id,
        workflow=workflow,
        gate_label=gate_label,
        eval_result=eval_res,
        action=action,
        outcome=outcome,
        reason=reason,
        payload=clamped_verdict,
        secrets=secrets,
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

    finalize_parser = subparsers.add_parser(
        "finalize",
        help="Finalize a delegated System-One verdict and record correlated telemetry.",
    )
    finalize_parser.add_argument("--gate", required=True, choices=_GATES)
    finalize_parser.add_argument("--build-gate", default=None)
    finalize_parser.add_argument("--input", required=True)
    finalize_parser.add_argument("--verdict-json", required=True)
    finalize_parser.add_argument("--request-id", default=None)
    finalize_parser.add_argument("--provider", default=None)
    finalize_parser.add_argument("--task-id", default=None)
    finalize_parser.add_argument("--workflow", default=None)
    finalize_parser.add_argument("--branch", default=None)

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
    if args.subcommand == "finalize":
        return _handle_finalize(args)
    if args.subcommand == "preflight":
        return _handle_preflight(args)
    if args.subcommand == "status":
        return _handle_status(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
