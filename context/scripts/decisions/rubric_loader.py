"""YAML rubric loader and strict response schema validator."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_KEBAB_CASE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FLOAT_RANGE_RE = re.compile(r"^float\((-?\d+(?:\.\d+)?)\.\.(-?\d+(?:\.\d+)?)\)$")
_STR_MAX_CHARS_RE = re.compile(r"^str\(max-chars=(\d+)\)$")

_REQUIRED_RUBRIC_KEYS = (
    "id",
    "version",
    "gate",
    "max-input-tokens",
    "max-output-tokens",
    "system-prompt",
    "required-output-fields",
)


class ProviderFaultError(Exception):
    """Error raised for rubric schema violations or upstream provider faults."""

    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        fault_code: str = "transport-error",
        transient: bool = False,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.fault_code = fault_code
        self.transient = transient


@dataclass(frozen=True)
class Rubric:
    """Validated System-One gate rubric definition."""

    id: str
    version: str
    gate: str
    max_input_tokens: int
    max_output_tokens: int
    system_prompt: str
    required_output_fields: dict[str, Any]


def _invalid_schema(message: str) -> ProviderFaultError:
    """Construct a non-transient `invalid-schema` ProviderFaultError."""
    return ProviderFaultError(message, fault_code="invalid-schema", transient=False)


def _validate_kebab_keys(mapping: dict[str, Any], section: str) -> None:
    """Verify every key in `mapping` is strict `kebab-case`."""
    for key in mapping:
        if not isinstance(key, str) or not _KEBAB_CASE_RE.match(key):
            raise _invalid_schema(f"Non-kebab-case key {key!r} in {section}")


def _validate_positive_int(value: Any, field_name: str) -> int:
    """Verify `value` is a strictly positive integer (excluding booleans)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _invalid_schema(f"Rubric field '{field_name}' must be a positive integer")
    return value


def _validate_non_empty_str(value: Any, field_name: str) -> str:
    """Verify `value` is a non-empty string."""
    if not isinstance(value, str) or not value.strip():
        raise _invalid_schema(f"Rubric field '{field_name}' must be a non-empty string")
    return value


def load_rubric(path: Path) -> Rubric:
    """Load and strictly validate a kebab-case `*-rubric.yaml` file."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise _invalid_schema(f"Failed to load rubric {path}: {exc}") from exc

    if not isinstance(data, dict) or not data:
        raise _invalid_schema(f"Rubric {path} must decode to a non-empty YAML mapping")

    _validate_kebab_keys(data, "rubric root")

    missing = [key for key in _REQUIRED_RUBRIC_KEYS if key not in data]
    if missing:
        raise _invalid_schema(f"Rubric {path} missing required keys: {', '.join(missing)}")

    required_fields = data["required-output-fields"]
    if not isinstance(required_fields, dict) or not required_fields:
        raise _invalid_schema("Rubric 'required-output-fields' must be a non-empty mapping")

    _validate_kebab_keys(required_fields, "required-output-fields")

    return Rubric(
        id=_validate_non_empty_str(data["id"], "id"),
        version=_validate_non_empty_str(data["version"], "version"),
        gate=_validate_non_empty_str(data["gate"], "gate"),
        max_input_tokens=_validate_positive_int(data["max-input-tokens"], "max-input-tokens"),
        max_output_tokens=_validate_positive_int(data["max-output-tokens"], "max-output-tokens"),
        system_prompt=_validate_non_empty_str(data["system-prompt"], "system-prompt"),
        required_output_fields=dict(required_fields),
    )


def _validate_field_value(field_name: str, spec: Any, value: Any) -> None:
    """Validate a single model output field against its rubric constraint."""
    if isinstance(spec, list):
        if not isinstance(value, str) or value not in spec:
            raise _invalid_schema(f"Field '{field_name}'={value!r} not in {spec!r}")
        return

    if spec == "list[str]":
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise _invalid_schema(f"Field '{field_name}' must be list[str]")
        return

    if isinstance(spec, str) and (match := _FLOAT_RANGE_RE.match(spec)) is not None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _invalid_schema(f"Field '{field_name}' must be float")
        num = float(value)
        lo, hi = float(match.group(1)), float(match.group(2))
        if not math.isfinite(num) or not (lo <= num <= hi):
            raise _invalid_schema(f"Field '{field_name}'={num} outside [{lo}, {hi}]")
        return

    if isinstance(spec, str) and (match := _STR_MAX_CHARS_RE.match(spec)) is not None:
        max_chars = int(match.group(1))
        if not isinstance(value, str) or len(value) > max_chars:
            raise _invalid_schema(f"Field '{field_name}' must be str within {max_chars} chars")
        return

    raise _invalid_schema(f"Unrecognized field spec {spec!r} for '{field_name}'")


def validate_rubric_output(rubric: Rubric, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate `payload` against `rubric.required_output_fields` and return it."""
    if not isinstance(payload, dict):
        raise _invalid_schema("Decision payload must be a JSON object")

    for field_name, spec in rubric.required_output_fields.items():
        if field_name not in payload or payload[field_name] is None:
            raise _invalid_schema(f"Missing required output field: '{field_name}'")
        _validate_field_value(field_name, spec, payload[field_name])

    return payload
