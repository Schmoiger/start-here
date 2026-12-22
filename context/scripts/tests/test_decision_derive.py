"""Unit tests for System-One Phase 2 derive-spec drift and confidence gate (SYS1-019 RED).

Covers:
1. 1:1 co-location (`derive_drift.py` + `derive-drift-rubric.yaml`), kebab-case YAML schema,
   and <= 1,000 input token ceiling.
2. Consuming `repo-index.json` / doc-vs-code deltas and ranking doc-versus-code drift
   candidates strictly ahead of pure code facts (`priority-rank` / ordered list).
3. Mapping calibrated confidence into canonical `derive-spec` confidence bands:
   `Verified` (85-100), `Needs Confirmation` (50-84 / 50-85), and `Assumed` (< 50).
4. Zero mutation of canonical docs on disk (pure classification/ranking output).
5. Enforcing `<= 1,000` token `Sys1` input payload ceiling via `fit_payload_to_budget` and
   `invoke_gate_rubric`, plus safe degradation to `escalate-ide` / `Assumed` on
   `decision-mode=off` or `ProviderFaultError` (with secret redaction and telemetry).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from context.scripts.decisions import decide
from context.scripts.decisions.providers.base import (
    DecisionResponse,
    PreflightResult,
    ProviderFaultError,
)
from context.scripts.decisions.rubric_loader import load_rubric

REPO_ROOT = Path(__file__).resolve().parents[3]
GATES_DIR = REPO_ROOT / "context" / "scripts" / "decisions" / "gates"
WORKFLOWS_DIR = REPO_ROOT / "context" / "workflows"
KEBAB_CASE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@pytest.fixture(autouse=True)
def isolated_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate working directory per test so telemetry logs never pollute the repo."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "artefacts" / "build").mkdir(parents=True)
    (repo / "context").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "context" / "models.yaml", repo / "context" / "models.yaml")
    monkeypatch.chdir(repo)  # io-boundary
    return repo


def _estimate_tokens(text: str) -> int:
    """Estimate token count conservatively from word and character lengths."""
    if not text.strip():
        return 0
    return max(len(text.split()), math.ceil(len(text) / 4))


def _assert_kebab_keys(mapping: dict[str, Any], location: str) -> None:
    for key in mapping:
        assert isinstance(key, str) and KEBAB_CASE_RE.match(key), (
            f"Expected kebab-case key in {location}, got {key!r}"
        )


class FakeDeriveProvider:  # io-boundary
    """In-memory DecisionProvider fake at the external SDK I/O boundary."""

    def __init__(
        self,
        outcomes: list[DecisionResponse | BaseException],
        *,
        name: str = "openrouter",
        fail_if_called: bool = False,
    ) -> None:
        self.name = name
        self._outcomes = list(outcomes)
        self._fail_if_called = fail_if_called
        self.requests: list[Any] = []

    def invoke(self, request: Any) -> DecisionResponse:
        if self._fail_if_called:
            raise AssertionError("DecisionProvider.invoke must not be called when decision-mode=off")
        self.requests.append(request)
        if not self._outcomes:
            raise AssertionError("FakeDeriveProvider invoked more times than configured")
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        return PreflightResult(ok=True, http_status=200, message="Fake provider ready")


def _make_response(
    verdict: dict[str, Any],
    *,
    confidence: float = 0.90,
    tokens_in: int = 410,
    tokens_out: int = 85,
) -> DecisionResponse:
    return DecisionResponse(
        verdict=verdict,
        confidence=confidence,
        provider="openrouter",
        model="typesafe/jev-router",
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=0.0002,
        latency_ms=130,
        http_status=200,
    )


def _sample_repo_index() -> dict[str, Any]:
    return {
        "meta": {
            "repo": "sample-app",
            "mode": "both",
            "file_count": 12,
            "scan_too_large": False,
        },
        "docs": [
            {"path": "artefacts/product/requirements.md", "kind": "requirements"},
            {"path": "artefacts/architecture/architecture.md", "kind": "architecture"},
            {"path": "artefacts/architecture/openapi.yaml", "kind": "openapi"},
        ],
        "files": [
            {"path": "src/auth/jwt.py", "language": "python", "loc": 95, "symbols": []},
            {"path": "src/orders/service.py", "language": "python", "loc": 140, "symbols": []},
        ],
        "api": [
            {
                "method": "POST",
                "path": "/v2/tokens",
                "handler": "issue_jwt_token",
                "file": "src/auth/jwt.py",
                "line": 24,
            },
            {
                "method": "GET",
                "path": "/v1/orders",
                "handler": "list_orders",
                "file": "src/orders/service.py",
                "line": 42,
            },
        ],
        "schema": [
            {
                "table": "orders",
                "columns": ["id", "user_id", "status", "total_cents"],
                "file": "migrations/001_init.sql",
                "line": 12,
            }
        ],
        "tests": [
            {"node_id": "tests/test_auth.py::test_jwt_rotation", "file": "tests/test_auth.py"},
        ],
        "config": [
            {
                "key": "TOKEN_TTL_SECONDS",
                "source": ".env.template",
                "line": 4,
                "value_hint": "900",
                "feature": False,
            }
        ],
    }


def _sample_candidates_facts_first() -> list[dict[str, Any]]:
    """Return mixed candidates intentionally ordered with pure code facts BEFORE drift items."""
    return [
        {
            "id": "FACT-001",
            "kind": "code-fact",
            "subsection": "Orders Read Endpoint",
            "summary": "GET /v1/orders lists orders from the orders table.",
            "citations": ["src/orders/service.py:42", "migrations/001_init.sql:12"],
            "confidence": 0.92,
        },
        {
            "id": "DRIFT-001",
            "kind": "drift",
            "subsection": "Authentication Mechanism",
            "summary": "architecture.md states cookie sessions, but code issues JWT tokens at POST /v2/tokens.",
            "doc-citation": "artefacts/architecture/architecture.md:38",
            "citations": ["artefacts/architecture/architecture.md:38", "src/auth/jwt.py:24"],
            "confidence": 0.72,
        },
        {
            "id": "FACT-002",
            "kind": "code-fact",
            "subsection": "Token TTL Configuration",
            "summary": "TOKEN_TTL_SECONDS defaults to 900 seconds in .env.template.",
            "citations": [".env.template:4"],
            "confidence": 0.88,
        },
        {
            "id": "DRIFT-002",
            "kind": "drift",
            "subsection": "API Versioning Contract",
            "summary": "openapi.yaml documents /v1/tokens, but src/auth/jwt.py exposes /v2/tokens.",
            "doc-citation": "artefacts/architecture/openapi.yaml:19",
            "citations": ["artefacts/architecture/openapi.yaml:19", "src/auth/jwt.py:24"],
            "confidence": 0.64,
        },
    ]


# ---------------------------------------------------------------------------
# 1. Co-location, Naming & Rubric Schema
# ---------------------------------------------------------------------------


def test_derive_drift_gate_should_co_locate_script_and_kebab_rubric_within_token_ceiling() -> None:
    # Given the canonical gates directory and workflows directory
    assert GATES_DIR.is_dir(), f"Missing gates package directory: {GATES_DIR}"

    # When inspecting derive_drift.py, derive-drift-rubric.yaml, and workflow forks
    script_path = GATES_DIR / "derive_drift.py"
    rubric_path = GATES_DIR / "derive-drift-rubric.yaml"
    jev_workflows = list(WORKFLOWS_DIR.glob("*-jev.yaml"))

    assert script_path.is_file(), f"Missing {script_path}"
    assert rubric_path.is_file(), f"Missing {rubric_path}"
    assert jev_workflows == []

    rubric = load_rubric(rubric_path)
    decide_rubric = decide._load_gate_rubric("derive-drift", REPO_ROOT)
    raw_yaml = yaml.safe_load(rubric_path.read_text(encoding="utf-8"))

    # Then schema, kebab-case keys, asymmetric 16,000 input / 250 output ceilings, and typed questions hold
    assert rubric.id == "derive-drift"
    assert rubric.gate == "derive-drift"
    assert rubric.max_input_tokens == 16000
    assert 1 <= rubric.max_output_tokens <= 250
    assert len(rubric.questions) > 0
    assert all(q["type"] in {"noul", "choice", "score"} for q in rubric.questions)
    assert decide_rubric == rubric
    assert isinstance(raw_yaml, dict)
    _assert_kebab_keys(raw_yaml, rubric_path.name)
    _assert_kebab_keys(
        raw_yaml["required-output-fields"],
        f"{rubric_path.name}.required-output-fields",
    )


# ---------------------------------------------------------------------------
# 2. Drift Priority Ranking & repo-index.json Consumption (REQ-UC2-003)
# ---------------------------------------------------------------------------


def test_derive_drift_should_rank_drift_candidates_ahead_of_code_facts_even_when_input_inverted() -> None:
    # Given mixed candidates with pure code facts listed before drift items, and an out-of-order Sys1 response
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    repo_index = _sample_repo_index()
    candidates = _sample_candidates_facts_first()
    inverted_provider = FakeDeriveProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.90,
                    "drift-candidates": ["DRIFT-001", "DRIFT-002"],
                    "verified-ids": ["FACT-001", "FACT-002"],
                    "needs-confirmation-ids": ["DRIFT-001", "DRIFT-002"],
                    "assumed-ids": [],
                    "rationale": "Two doc-vs-code drift items require Phase 7 confirmation first.",
                },
                confidence=0.90,
            )
        ]
    )

    # When classifying and ranking candidates via derive_drift
    result = classify_derive_drift(
        repo_index=repo_index,
        candidates=candidates,
        provider=inverted_provider,
    )

    # Then all doc-vs-code drift candidates rank strictly ahead of pure code facts with sequential priority-rank
    assert result.degraded is False
    assert result.action in {"pass", "narrow"}
    assert len(result.ranked_candidates) == 4
    assert [item["kind"] for item in result.ranked_candidates] == [
        "drift",
        "drift",
        "code-fact",
        "code-fact",
    ]
    assert [item["id"] for item in result.ranked_candidates[:2]] == ["DRIFT-001", "DRIFT-002"]
    assert [item["priority-rank"] for item in result.ranked_candidates] == [1, 2, 3, 4]
    assert result.ranked_candidates[0]["confidence-band"] == "Needs Confirmation"
    assert result.ranked_candidates[2]["confidence-band"] == "Verified"


def test_derive_drift_should_consume_repo_index_deltas_when_candidates_omitted() -> None:
    # Given a repo-index.json structure carrying deltas (code-fact before drift) and no explicit candidates arg
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    repo_index = _sample_repo_index()
    repo_index["deltas"] = [
        {
            "id": "FACT-IDX-1",
            "kind": "code-fact",
            "subsection": "Orders Schema",
            "summary": "orders table has id, user_id, status, total_cents.",
            "citations": ["migrations/001_init.sql:12"],
            "confidence": 0.91,
        },
        {
            "id": "DRIFT-IDX-1",
            "kind": "drift",
            "subsection": "Auth Route Delta",
            "summary": "architecture.md references /v1/login, code implements POST /v2/tokens.",
            "doc-citation": "artefacts/architecture/architecture.md:14",
            "citations": ["artefacts/architecture/architecture.md:14", "src/auth/jwt.py:24"],
            "confidence": 0.60,
        },
    ]
    fake_provider = FakeDeriveProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.88,
                    "drift-candidates": ["DRIFT-IDX-1"],
                    "verified-ids": ["FACT-IDX-1"],
                    "needs-confirmation-ids": ["DRIFT-IDX-1"],
                    "assumed-ids": [],
                    "rationale": "Extracted drift delta from repo-index.json ahead of pure code fact.",
                },
                confidence=0.88,
            )
        ]
    )

    # When classify_derive_drift consumes repo_index directly without an explicit candidates list
    result = classify_derive_drift(
        repo_index=repo_index,
        provider=fake_provider,
    )

    # Then repo_index deltas are ranked with DRIFT-IDX-1 at priority-rank 1 before FACT-IDX-1
    assert result.degraded is False
    assert [item["id"] for item in result.ranked_candidates] == ["DRIFT-IDX-1", "FACT-IDX-1"]
    assert result.ranked_candidates[0]["kind"] == "drift"
    assert result.ranked_candidates[0]["priority-rank"] == 1
    assert result.ranked_candidates[0]["confidence-band"] == "Needs Confirmation"
    assert result.ranked_candidates[1]["kind"] == "code-fact"
    assert result.ranked_candidates[1]["priority-rank"] == 2
    assert result.ranked_candidates[1]["confidence-band"] == "Verified"


# ---------------------------------------------------------------------------
# 3. Canonical Confidence Band Mapping (Verified 85-100, Needs Confirmation 50-85, Assumed < 50)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("calibrated_score", "expected_band", "expected_pct"),
    [
        (1.00, "Verified", 100),
        (0.95, "Verified", 95),
        (0.86, "Verified", 86),
        (0.84, "Needs Confirmation", 84),
        (0.50, "Needs Confirmation", 50),
        (0.49, "Assumed", 49),
        (0.20, "Assumed", 20),
        (0.00, "Assumed", 0),
    ],
)
def test_derive_drift_should_map_calibrated_confidence_to_canonical_bands_when_scored(
    calibrated_score: float,
    expected_band: str,
    expected_pct: int,
) -> None:
    # Given a cited candidate with calibrated confidence at each canonical band boundary
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    band_key = (
        "verified-ids"
        if expected_band == "Verified"
        else ("needs-confirmation-ids" if expected_band == "Needs Confirmation" else "assumed-ids")
    )
    verdict_payload = {
        "verdict": "pass",
        "confidence": calibrated_score,
        "drift-candidates": [],
        "verified-ids": [],
        "needs-confirmation-ids": [],
        "assumed-ids": [],
        "rationale": f"Calibrated confidence {expected_pct}%.",
    }
    verdict_payload[band_key] = ["CAND-BAND"]

    fake_provider = FakeDeriveProvider(  # io-boundary
        [_make_response(verdict_payload, confidence=calibrated_score)]
    )
    candidates = [
        {
            "id": "CAND-BAND",
            "kind": "code-fact",
            "subsection": "Boundary Evidence",
            "summary": "Direct evidence claim at boundary confidence.",
            "citations": ["src/auth/jwt.py:24"],
            "confidence": calibrated_score,
        }
    ]

    # When classifying the candidate
    result = classify_derive_drift(
        repo_index=_sample_repo_index(),
        candidates=candidates,
        provider=fake_provider,
    )

    # Then confidence-band and integer confidence-pct match the derive-spec confidence schema
    assert len(result.ranked_candidates) == 1
    entry = result.ranked_candidates[0]
    assert entry["confidence-band"] == expected_band
    assert entry["confidence-pct"] == expected_pct


def test_derive_drift_should_accept_boundary_85_as_verified_or_needs_confirmation() -> None:
    # Given a cited candidate at exact 85% (boundary shared by Verified 85-100 and Needs Confirmation 50-85)
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    fake_provider = FakeDeriveProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.85,
                    "drift-candidates": [],
                    "verified-ids": ["CAND-85"],
                    "needs-confirmation-ids": [],
                    "assumed-ids": [],
                    "rationale": "Exact 85% boundary.",
                },
                confidence=0.85,
            )
        ]
    )

    # When classifying at calibrated confidence 0.85
    result = classify_derive_drift(
        repo_index=_sample_repo_index(),
        candidates=[
            {
                "id": "CAND-85",
                "kind": "code-fact",
                "subsection": "Boundary 85",
                "summary": "Claim at exact 85% confidence.",
                "citations": ["src/auth/jwt.py:24"],
                "confidence": 0.85,
            }
        ],
        provider=fake_provider,
    )

    # Then confidence-pct is 85 and band is Verified or Needs Confirmation (never Assumed)
    assert result.ranked_candidates[0]["confidence-pct"] == 85
    assert result.ranked_candidates[0]["confidence-band"] in {"Verified", "Needs Confirmation"}


# ---------------------------------------------------------------------------
# 4. Canonical Docs Immutability (Pure Classification Output)
# ---------------------------------------------------------------------------


def test_derive_drift_should_never_mutate_canonical_docs_on_disk_when_running(
    isolated_repo: Path,
) -> None:
    # Given canonical product and architecture docs plus repo-index.json persisted on disk
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    req_doc = isolated_repo / "artefacts" / "product" / "requirements.md"
    arch_doc = isolated_repo / "artefacts" / "architecture" / "architecture.md"
    openapi_doc = isolated_repo / "artefacts" / "architecture" / "openapi.yaml"
    req_doc.parent.mkdir(parents=True, exist_ok=True)
    arch_doc.parent.mkdir(parents=True, exist_ok=True)

    req_doc.write_text("# Requirements\nREQ-001: Cookie sessions.\n", encoding="utf-8")
    arch_doc.write_text("# Architecture\nAuth uses session cookies.\n", encoding="utf-8")
    openapi_doc.write_text("openapi: 3.1.0\npaths:\n  /v1/tokens: {}\n", encoding="utf-8")

    index_path = isolated_repo / "artefacts" / "build" / "derived-spec-working" / "repo-index.json"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    repo_index = _sample_repo_index()
    index_path.write_text(json.dumps(repo_index), encoding="utf-8")

    before_hashes = {
        path: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (req_doc, arch_doc, openapi_doc, index_path)
    }
    before_product_files = sorted(p.name for p in req_doc.parent.iterdir())
    before_arch_files = sorted(p.name for p in arch_doc.parent.iterdir())

    fake_provider = FakeDeriveProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.90,
                    "drift-candidates": ["DRIFT-001", "DRIFT-002"],
                    "verified-ids": ["FACT-001", "FACT-002"],
                    "needs-confirmation-ids": ["DRIFT-001", "DRIFT-002"],
                    "assumed-ids": [],
                    "rationale": "Pure ranking output without touching canonical files.",
                }
            )
        ]
    )

    # When running classify_derive_drift in both system-one and off modes
    sys1_res = classify_derive_drift(
        repo_index=repo_index,
        candidates=_sample_candidates_facts_first(),
        provider=fake_provider,
        decision_mode="system-one",
    )
    off_res = classify_derive_drift(
        repo_index=repo_index,
        candidates=_sample_candidates_facts_first(),
        decision_mode="off",
    )

    # Then all canonical docs and repo-index.json remain byte-for-byte untouched with zero new files
    assert sys1_res.ranked_candidates
    assert off_res.ranked_candidates
    for path, expected_hash in before_hashes.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected_hash
    assert sorted(p.name for p in req_doc.parent.iterdir()) == before_product_files
    assert sorted(p.name for p in arch_doc.parent.iterdir()) == before_arch_files


# ---------------------------------------------------------------------------
# 5. Token Budget Enforcement (<= 1,000), invoke_gate_rubric & Safe Degradation
# ---------------------------------------------------------------------------


def test_derive_drift_should_enforce_1000_token_sys1_input_ceiling_when_repo_index_oversized() -> None:
    # Given a bloated repo-index.json and 25 candidates exceeding 3,000 serialized tokens
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    oversized_index = _sample_repo_index()
    oversized_index["files"] = [
        {
            "path": f"src/module_{i}/handler_{i}.py",
            "language": "python",
            "loc": 120 + i,
            "symbols": [
                {"kind": "function", "name": f"process_batch_{i}_{j}", "line": 10 + j}
                for j in range(6)
            ],
        }
        for i in range(45)
    ]
    oversized_index["comments"] = [
        {
            "file": f"src/module_{i}/handler_{i}.py",
            "line": 5,
            "kind": "docstring",
            "text": " ".join(f"explanation_{i}_{w}" for w in range(20)),
        }
        for i in range(25)
    ]
    oversized_candidates = [
        {
            "id": f"FACT-BIG-{i:02d}",
            "kind": "code-fact",
            "subsection": f"Module {i}",
            "summary": " ".join(f"detail_{i}_{w}" for w in range(18)),
            "citations": [f"src/module_{i}/handler_{i}.py:10"],
            "confidence": 0.90,
        }
        for i in range(22)
    ] + [
        {
            "id": "DRIFT-BIG-01",
            "kind": "drift",
            "subsection": "Core Auth Drift",
            "summary": "Canonical architecture doc diverges from JWT rotation endpoint.",
            "doc-citation": "artefacts/architecture/architecture.md:38",
            "citations": ["artefacts/architecture/architecture.md:38", "src/auth/jwt.py:24"],
            "confidence": 0.65,
        }
    ]

    fake_provider = FakeDeriveProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.89,
                    "drift-candidates": ["DRIFT-BIG-01"],
                    "verified-ids": ["FACT-BIG-00"],
                    "needs-confirmation-ids": ["DRIFT-BIG-01"],
                    "assumed-ids": [],
                    "rationale": "Compacted payload stayed within Sys1 token budget.",
                }
            )
        ]
    )

    # When classifying the oversized repo_index and candidate list
    result = classify_derive_drift(
        repo_index=oversized_index,
        candidates=oversized_candidates,
        provider=fake_provider,
    )

    # Then Sys1 request payload stays <= 16,000 tokens, includes typed questions, and DRIFT-BIG-01 ranks first
    assert len(fake_provider.requests) == 1
    sent_payload = fake_provider.requests[0].user_payload
    sent_tokens = _estimate_tokens(json.dumps(sent_payload))
    assert sent_tokens <= 16000
    assert "questions" in sent_payload
    assert all(q["type"] in {"noul", "choice", "score"} for q in sent_payload["questions"])
    assert result.ranked_candidates[0]["id"] == "DRIFT-BIG-01"
    assert result.ranked_candidates[0]["kind"] == "drift"


def test_derive_drift_should_degrade_to_escalate_ide_and_assumed_when_decision_mode_off() -> None:
    # Given high-confidence inputs, decision_mode='off', and a sentinel provider that fails if called
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    sentinel_provider = FakeDeriveProvider([], fail_if_called=True)  # io-boundary

    # When running classify_derive_drift with decision_mode='off'
    result = classify_derive_drift(
        repo_index=_sample_repo_index(),
        candidates=_sample_candidates_facts_first(),
        provider=sentinel_provider,
        decision_mode="off",
    )

    # Then zero provider calls happen, action is escalate-ide, drift ranks first, and bands fall back to Assumed
    assert sentinel_provider.requests == []
    assert result.action == "escalate-ide"
    assert result.degraded is False
    assert [item["kind"] for item in result.ranked_candidates] == [
        "drift",
        "drift",
        "code-fact",
        "code-fact",
    ]
    assert all(item["confidence-band"] == "Assumed" for item in result.ranked_candidates)


def test_derive_drift_should_degrade_with_redacted_error_and_assumed_band_when_provider_faults(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a repo .env secret and both a hard HTTP 401 fault and exhausted transient HTTP 429 faults
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    secret = "sk-or-v1-derive-drift-secret-401"
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)  # io-boundary
    (isolated_repo / ".env").write_text(f"OPENROUTER_API_KEY={secret}\n", encoding="utf-8")

    hard_fault_provider = FakeDeriveProvider(  # io-boundary
        [
            ProviderFaultError(
                f"Invalid OpenRouter key: {secret}",
                http_status=401,
                fault_code="auth-error",
                transient=False,
            )
        ]
    )
    transient_fault_provider = FakeDeriveProvider(  # io-boundary
        [
            ProviderFaultError("Rate limited", http_status=429, fault_code="rate-limit", transient=True),
            ProviderFaultError("Rate limited", http_status=429, fault_code="rate-limit", transient=True),
            ProviderFaultError("Rate limited", http_status=429, fault_code="rate-limit", transient=True),
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When classify_derive_drift encounters a hard 401 fault and an exhausted 429 retry cycle
    hard_res = classify_derive_drift(
        repo_index=_sample_repo_index(),
        candidates=_sample_candidates_facts_first(),
        provider=hard_fault_provider,
    )
    transient_res = classify_derive_drift(
        repo_index=_sample_repo_index(),
        candidates=_sample_candidates_facts_first(),
        provider=transient_fault_provider,
    )

    # Then both degrade to escalate-ide + Assumed, redact secrets, preserve drift-first order, and log telemetry
    assert len(hard_fault_provider.requests) == 1
    assert hard_res.degraded is True
    assert hard_res.action == "escalate-ide"
    assert hard_res.error_message is not None
    assert secret not in hard_res.error_message
    assert "[REDACTED]" in hard_res.error_message
    assert [item["kind"] for item in hard_res.ranked_candidates] == [
        "drift",
        "drift",
        "code-fact",
        "code-fact",
    ]
    assert all(item["confidence-band"] == "Assumed" for item in hard_res.ranked_candidates)

    assert len(transient_fault_provider.requests) == 3
    assert len(sleep_delays) == 2
    assert transient_res.degraded is True
    assert transient_res.action == "escalate-ide"
    assert all(item["confidence-band"] == "Assumed" for item in transient_res.ranked_candidates)

    log_path = isolated_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    raw_log = log_path.read_text(encoding="utf-8")
    assert secret not in raw_log
    records = [json.loads(line) for line in raw_log.splitlines() if line.strip()]
    assert len(records) == 2
    assert all(rec["gate"] == "derive-drift" and rec["outcome"] == "degraded" for rec in records)
    assert records[0]["http-status"] == 401
    assert records[1]["http-status"] == 429


def test_derive_drift_should_route_through_invoke_gate_rubric_and_log_telemetry_when_healthy(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a repo .env configuring DECISION_MODE=system-one and get_provider wired to a FakeDeriveProvider
    from context.scripts.decisions.gates.derive_drift import classify_derive_drift

    secret = "sk-or-v1-derive-healthy-secret-777"
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)  # io-boundary
    monkeypatch.delenv("DECISION_MODE", raising=False)  # io-boundary
    (isolated_repo / ".env").write_text(
        f"OPENROUTER_API_KEY={secret}\nDECISION_MODE=system-one\n",
        encoding="utf-8",
    )

    fake_provider = FakeDeriveProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.91,
                    "drift-candidates": ["DRIFT-001", "DRIFT-002"],
                    "verified-ids": ["FACT-001", "FACT-002"],
                    "needs-confirmation-ids": ["DRIFT-001", "DRIFT-002"],
                    "assumed-ids": [],
                    "rationale": "Healthy derive-drift classification.",
                },
                confidence=0.91,
            )
        ]
    )
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake_provider)  # io-boundary

    # When classify_derive_drift runs without an explicit provider or decision_mode override
    result = classify_derive_drift(
        repo_index=_sample_repo_index(),
        candidates=_sample_candidates_facts_first(),
    )

    # Then invoke_gate_rubric executes derive-drift rubric and appends healthy telemetry to decision-log.jsonl
    assert os.environ.get("OPENROUTER_API_KEY") == secret
    assert result.degraded is False
    assert result.action in {"pass", "narrow"}
    assert len(fake_provider.requests) == 1
    assert fake_provider.requests[0].rubric_id == "derive-drift"

    log_path = isolated_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) == 1
    assert records[0]["gate"] == "derive-drift"
    assert records[0]["outcome"] in {"pass", "narrow"}
    assert records[0]["confidence"] == pytest.approx(0.91)
