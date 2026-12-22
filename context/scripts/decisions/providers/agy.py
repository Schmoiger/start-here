"""Lean Antigravity (`agy:gemini`) decision provider adapter.

Resolution order (D2 / SYS1-003):
1. Local CLI/hooks: when `agy` is on `PATH` and accessible, invoke
   `agy --print --model gemini-4-hydrogen-low --effort none --output-format json
   --json-schema <schema> --disable-slash-commands --print-timeout 15s --server`.
2. Sandboxed agent shell: when `agy` raises `PermissionError` or reports that it
   cannot read `~/.gemini/antigravity-cli`, raise `RuntimeDelegationRequired`
   (non-degraded signal so `decide.py` emits `action: "delegate-runtime"`).
3. Headless CI without `agy`: raise `ProviderFaultError` with
   `fault_code="headless-runtime-unavailable"`, non-retryable, and an actionable
   hint — no bespoke `GEMINI_API_KEY` REST client and never billing
   `OPENROUTER_API_KEY`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from context.scripts.decisions.config import get_provider_config
from context.scripts.decisions.env_loader import redact_secrets
from context.scripts.decisions.providers.base import (
    HEADLESS_RUNTIME_UNAVAILABLE_FAULT,
    DecisionProvider,
    DecisionRequest,
    DecisionResponse,
    PreflightResult,
    RuntimeDelegationRequired,
    validate_decision_payload,
)
from context.scripts.decisions.rubric_loader import ProviderFaultError

DEFAULT_AGY_MODEL = "gemini-4-hydrogen-low"
AGY_PRINT_TIMEOUT = "15s"
_SUBPROCESS_TIMEOUT_FLOOR_SECONDS = 15.0
_SUBPROCESS_TIMEOUT_GRACE_SECONDS = 5.0

_SANDBOX_ERROR_MARKERS = (
    "permissionerror",
    "permission denied",
    "operation not permitted",
    "eacces",
    "eperm",
)

_ALLOWED_ENV_KEYS = (
    "PATH",
    "HOME",
    "USER",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "TERM",
)
_EXCLUDED_ENV_KEYS = frozenset({"OPENROUTER_API_KEY", "TYPESAFE_API_KEY"})

_HEADLESS_UNAVAILABLE_HINT = (
    "agy CLI is not available on PATH in this environment "
    "(headless-runtime-unavailable). Switch decision-engine to "
    "`openrouter:gemini` or `openrouter:jev` for headless CI; "
    "agy:gemini never falls back to OPENROUTER_API_KEY."
)


def _is_sandbox_error(output: str) -> bool:
    """Return True when CLI output indicates sandbox or credential-dir denial."""
    lowered = output.lower()
    return any(marker in lowered for marker in _SANDBOX_ERROR_MARKERS)


class AgyProvider(DecisionProvider):
    """Decision provider backed by the local Antigravity (`agy`) CLI."""

    name = "agy"

    def __init__(
        self,
        *,
        models_path: Path | None = None,
        model_alias: str | None = None,
    ) -> None:
        spec = f"agy:{model_alias}" if model_alias else "agy"
        cfg = get_provider_config(spec, models_path=models_path)
        self.model_alias = model_alias or "gemini"
        self.model_slug = str(cfg.get("model-slug") or DEFAULT_AGY_MODEL)
        self.api_key_env = str(cfg.get("api-key-env") or "GEMINI_API_KEY")

    def _collect_secrets(self) -> tuple[str, ...]:
        """Collect configured Gemini secret values for error-message redaction."""
        values: list[str] = []
        for env_name in (self.api_key_env, "GEMINI_API_KEY"):
            if not env_name:
                continue
            val = os.environ.get(env_name, "")
            if val and val not in values:
                values.append(val)
        return tuple(values)

    def _build_subprocess_env(self) -> dict[str, str]:
        """Return a minimal allow-listed environment excluding unrelated API keys."""
        env: dict[str, str] = {}
        for key in _ALLOWED_ENV_KEYS:
            val = os.environ.get(key)
            if val is not None:
                env[key] = val
        for key, val in os.environ.items():
            if key.startswith("XDG_"):
                env[key] = val
        if self.api_key_env and self.api_key_env not in _EXCLUDED_ENV_KEYS:
            val = os.environ.get(self.api_key_env)
            if val is not None:
                env[self.api_key_env] = val
        return env

    def _build_prompt(self, request: DecisionRequest) -> str:
        """Build the stdin prompt text for `agy --print`."""
        payload = json.dumps(request.user_payload, separators=(",", ":"))
        return f"{request.system_prompt}\n\nInput payload (JSON):\n{payload}\n"

    def _build_command(self, agy_bin: str, request: DecisionRequest) -> list[str]:
        """Construct the deterministic `agy --print` invocation command."""
        schema_json = json.dumps(request.response_schema, separators=(",", ":"))
        return [
            agy_bin,
            "--print",
            "--model",
            self.model_slug,
            "--effort",
            "none",
            "--output-format",
            "json",
            "--json-schema",
            schema_json,
            "--disable-slash-commands",
            "--print-timeout",
            AGY_PRINT_TIMEOUT,
            "--server",
        ]

    def invoke(self, request: DecisionRequest) -> DecisionResponse:
        """Execute a decision request via `agy --print`, or signal delegation/headless skip."""
        secrets = self._collect_secrets()
        agy_bin = shutil.which("agy")
        if agy_bin is None:
            raise ProviderFaultError(
                redact_secrets(_HEADLESS_UNAVAILABLE_HINT, secrets),
                fault_code=HEADLESS_RUNTIME_UNAVAILABLE_FAULT,
                transient=False,
            )

        cmd = self._build_command(agy_bin, request)
        prompt = self._build_prompt(request)
        proc_timeout = (
            max(request.timeout_seconds, _SUBPROCESS_TIMEOUT_FLOOR_SECONDS)
            + _SUBPROCESS_TIMEOUT_GRACE_SECONDS
        )

        started = time.perf_counter()
        try:
            completed = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                check=False,
                timeout=proc_timeout,
                env=self._build_subprocess_env(),
            )
        except PermissionError as exc:
            sanitized = redact_secrets(str(exc), secrets)
            raise RuntimeDelegationRequired(
                f"agy CLI blocked by sandbox permissions: {sanitized}",
                provider=self.name,
                reason="sandbox-permission-denied",
            ) from exc
        except FileNotFoundError as exc:
            raise ProviderFaultError(
                redact_secrets(_HEADLESS_UNAVAILABLE_HINT, secrets),
                fault_code=HEADLESS_RUNTIME_UNAVAILABLE_FAULT,
                transient=False,
            ) from exc
        except subprocess.TimeoutExpired as exc:
            sanitized = redact_secrets(str(exc), secrets)
            raise ProviderFaultError(
                f"agy CLI timed out after {proc_timeout:.1f}s: {sanitized}",
                fault_code="timeout",
                transient=True,
            ) from exc

        latency_ms = max(0, int((time.perf_counter() - started) * 1000))
        if completed.returncode != 0:
            raw_error = (completed.stderr or completed.stdout or "").strip()
            sanitized_error = redact_secrets(
                raw_error or f"agy exited with status {completed.returncode}",
                secrets,
            )
            if _is_sandbox_error(raw_error):
                raise RuntimeDelegationRequired(
                    sanitized_error,
                    provider=self.name,
                    reason="sandbox-permission-denied",
                )
            raise ProviderFaultError(
                f"agy CLI failed (exit {completed.returncode}): {sanitized_error}",
                fault_code="transport-error",
                transient=False,
            )

        verdict, confidence = validate_decision_payload(request, completed.stdout)
        return DecisionResponse(
            verdict=verdict,
            confidence=confidence,
            provider=self.name,
            model=self.model_slug,
            tokens_in=0,
            tokens_out=0,
            spend_usd=0.0,
            latency_ms=latency_ms,
            http_status=200,
        )

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        """Check whether the local `agy` CLI is present on `PATH`."""
        del timeout_seconds
        agy_bin = shutil.which("agy")
        if agy_bin is None:
            return PreflightResult(
                ok=False,
                http_status=None,
                message=_HEADLESS_UNAVAILABLE_HINT,
            )
        return PreflightResult(
            ok=True,
            http_status=200,
            message=f"agy CLI available at {agy_bin} (model={self.model_slug})",
        )


__all__ = ["AGY_PRINT_TIMEOUT", "AgyProvider", "DEFAULT_AGY_MODEL"]
