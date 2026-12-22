"""Unit tests for System-One Phase 1 co-located gates and rubrics (SYS1-012 RED).

Covers:
1. 1:1 co-location, kebab-case YAML schema, <= 16,000 input token ceiling, and <= 250 output cap.
2. prune.py + prune-rubric.yaml: context pruning, < 2,500 token overhead,
   and implementer-reviewer rubric parity.
3. fitness.py + fitness-rubric.yaml: small-task.yaml H1-H8 heuristics and
   R1-R7 rubric pre-scoring into GREEN/AMBER/RED without bypassing human sign-off.
4. triage.py + triage-rubric.yaml: consecutive failure same_root_failure
   detection, multi-agent-workflows.md escalation classification
   (resolve_dispatch, resolve_document, forward_to_human), and < 300 token summary.
"""

from __future__ import annotations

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
SMALL_TASK_YAML = WORKFLOWS_DIR / "small-task.yaml"
KEBAB_CASE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
P1_GATES = ("prune", "fitness", "triage")


@pytest.fixture(autouse=True)
def isolated_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate working directory per test so telemetry logs never pollute the repo."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "artefacts" / "build").mkdir(parents=True)
    (repo / "context").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "context" / "models.yaml", repo / "context" / "models.yaml")
    monkeypatch.chdir(repo)
    return repo


def _estimate_tokens(text: str) -> int:
    """Estimate token count conservatively from word and character lengths."""
    if not text.strip():
        return 0
    return max(len(text.split()), math.ceil(len(text) / 4))


class FakeGateProvider:  # io-boundary
    """In-memory DecisionProvider fake at the external SDK I/O boundary."""

    def __init__(
        self,
        outcomes: list[DecisionResponse | BaseException],
        *,
        name: str = "openrouter",
    ) -> None:
        self.name = name
        self._outcomes = list(outcomes)
        self.requests: list[Any] = []

    def invoke(self, request: Any) -> DecisionResponse:
        self.requests.append(request)
        if not self._outcomes:
            raise AssertionError("FakeGateProvider invoked more times than configured")
        outcome = self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def preflight(self, timeout_seconds: float = 5.0) -> PreflightResult:
        return PreflightResult(ok=True, http_status=200, message="Fake provider ready")


def _make_response(
    verdict: dict[str, Any],
    *,
    confidence: float = 0.92,
    tokens_in: int = 380,
    tokens_out: int = 75,
) -> DecisionResponse:
    return DecisionResponse(
        verdict=verdict,
        confidence=confidence,
        provider="openrouter",
        model="typesafe/jev-latest",
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        spend_usd=0.0002,
        latency_ms=140,
        http_status=200,
    )


def _sample_candidates() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    standards = [
        {
            "path": "context/standards/testing-standards.md",
            "section": "TDD Cycle",
            "tokens": 380,
            "summary": "Detroit-school RED-GREEN-REFACTOR and outcome assertions.",
            "rubric": True,
        },
        {
            "path": "context/standards/tech-standards.md",
            "section": "Python Tooling",
            "tokens": 340,
            "summary": "Use uv, pytest, ruff, and snake_case Python identifiers.",
            "rubric": True,
        },
        {
            "path": "context/standards/testing-standards.md",
            "section": "Visual Testing",
            "tokens": 920,
            "summary": "Playwright screenshot regression thresholds for browser UI.",
            "rubric": False,
        },
        {
            "path": "context/standards/doc-standards.md",
            "section": "Typst Book Formatting",
            "tokens": 880,
            "summary": "Typography rules for long-form Typst book manuscripts.",
            "rubric": False,
        },
        {
            "path": "context/standards/ui-standards.md",
            "section": "Responsive Breakpoints",
            "tokens": 860,
            "summary": "Mobile viewport grids, CSS tokens, and accessible tap targets.",
            "rubric": False,
        },
    ]
    rules = [
        {
            "path": "context/rules/testing.md",
            "tokens": 180,
            "summary": "Assert on outcomes, never interactions; mark I/O mocks.",
        },
        {
            "path": "context/rules/typescript-environment.md",
            "tokens": 410,
            "summary": "Use yarn and biome for TypeScript workspace packages.",
        },
    ]
    skills = [
        {
            "path": "context/skills/tdd-workflow.md",
            "tokens": 220,
            "summary": "Write failing tests first before implementation.",
        },
        {
            "path": "context/skills/supabase-operations.md",
            "tokens": 540,
            "summary": "Local Supabase migrations and RLS policy verification.",
        },
    ]
    return standards, rules, skills


def _assert_kebab_keys(mapping: dict[str, Any], location: str) -> None:
    for key in mapping:
        assert isinstance(key, str) and KEBAB_CASE_RE.match(key), (
            f"Expected kebab-case key in {location}, got {key!r}"
        )


# ---------------------------------------------------------------------------
# 1. 1:1 Co-location, Naming & Rubric Schema
# ---------------------------------------------------------------------------


def test_p1_gates_should_co_locate_scripts_and_rubrics_1_to_1_when_inspected() -> None:
    # Given the canonical Phase 1 gates directory and workflows directory
    assert GATES_DIR.is_dir(), f"Missing gates package directory: {GATES_DIR}"
    assert (GATES_DIR / "__init__.py").is_file(), "Missing gates/__init__.py"

    # When inspecting each Phase 1 gate script, co-located rubric, and workflow files
    jev_workflows = list(WORKFLOWS_DIR.glob("*-jev.yaml"))

    # Then every Phase 1 gate has a 1:1 script + kebab-case rubric and zero *-jev.yaml forks exist
    for gate_name in P1_GATES:
        assert (GATES_DIR / f"{gate_name}.py").is_file(), f"Missing {gate_name}.py"
        assert (GATES_DIR / f"{gate_name}-rubric.yaml").is_file(), (
            f"Missing {gate_name}-rubric.yaml"
        )
    assert jev_workflows == []


def test_p1_rubrics_should_load_with_kebab_case_and_token_ceiling_when_validated() -> None:
    # Given the three Phase 1 co-located rubric YAML files
    for gate_name in P1_GATES:
        rubric_path = GATES_DIR / f"{gate_name}-rubric.yaml"

        # When loading each rubric via rubric_loader and decide._load_gate_rubric
        rubric = load_rubric(rubric_path)
        decide_rubric = decide._load_gate_rubric(gate_name, REPO_ROOT)
        raw_yaml = yaml.safe_load(rubric_path.read_text(encoding="utf-8"))

        # Then schema, kebab-case keys, <= 16,000 input token ceiling, and <= 250 output cap hold
        assert rubric.id == gate_name
        assert rubric.gate == gate_name
        assert 1 <= rubric.max_input_tokens <= 16000
        assert 1 <= rubric.max_output_tokens <= 250
        assert decide_rubric == rubric
        assert isinstance(raw_yaml, dict)
        _assert_kebab_keys(raw_yaml, rubric_path.name)
        _assert_kebab_keys(raw_yaml["required-output-fields"], f"{rubric_path.name}.required-output-fields")


# ---------------------------------------------------------------------------
# 2. prune.py + prune-rubric.yaml (REQ-UC1-001)
# ---------------------------------------------------------------------------


def test_prune_should_select_relevant_sections_and_keep_overhead_under_2500_tokens_when_scoped() -> None:
    # Given a Python unit-testing task with relevant and irrelevant context candidates (> 3,000 tokens total)
    from context.scripts.decisions.gates.prune import prune_context

    standards, rules, skills = _sample_candidates()
    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.93,
                    "selected-standards": [
                        "context/standards/testing-standards.md§TDD Cycle",
                        "context/standards/tech-standards.md§Python Tooling",
                    ],
                    "selected-rules": ["context/rules/testing.md"],
                    "selected-skills": ["context/skills/tdd-workflow.md"],
                    "rationale": "Selected Python TDD standards, testing rule, and TDD skill.",
                }
            )
        ]
    )

    # When pruning context for the task prompt via System-One
    result = prune_context(
        task_prompt="Implement and test Python decision gate modules with pytest.",
        standards=standards,
        rules=rules,
        skills=skills,
        role="implementer",
        provider=fake_provider,
    )

    # Then irrelevant UI/Typst/Supabase sections are pruned and injected overhead stays < 2,500 tokens
    assert "context/standards/testing-standards.md§TDD Cycle" in result.standard_citations
    assert "context/standards/tech-standards.md§Python Tooling" in result.standard_citations
    assert "context/standards/ui-standards.md§Responsive Breakpoints" not in result.standard_citations
    assert "context/standards/doc-standards.md§Typst Book Formatting" not in result.standard_citations
    assert "context/rules/testing.md" in result.selected_rules
    assert "context/rules/typescript-environment.md" not in result.selected_rules
    assert "context/skills/tdd-workflow.md" in result.selected_skills
    assert "context/skills/supabase-operations.md" not in result.selected_skills
    assert 0 < result.overhead_tokens < 2500
    assert result.degraded is False
    assert len(fake_provider.requests) == 1
    assert _estimate_tokens(json.dumps(fake_provider.requests[0].user_payload)) <= 16000


def test_prune_should_cap_injected_overhead_below_2500_tokens_when_selected_sections_exceed_budget() -> None:
    # Given a provider response selecting oversized optional sections totalling > 2,500 tokens
    from context.scripts.decisions.gates.prune import prune_context

    standards, rules, skills = _sample_candidates()
    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.91,
                    "selected-standards": [
                        f"{item['path']}§{item['section']}" for item in standards
                    ],
                    "selected-rules": [item["path"] for item in rules],
                    "selected-skills": [item["path"] for item in skills],
                    "rationale": "Selected all candidates.",
                }
            )
        ]
    )

    # When prune_context enforces the 2,500 token overhead ceiling
    result = prune_context(
        task_prompt="Implement Python unit tests for gate helpers.",
        standards=standards,
        rules=rules,
        skills=skills,
        role="implementer",
        provider=fake_provider,
        token_budget=2500,
    )

    # Then total injected overhead is strictly bounded below 2,500 tokens while keeping rubric sections
    assert result.overhead_tokens < 2500
    assert "context/standards/testing-standards.md§TDD Cycle" in result.standard_citations
    assert "context/standards/tech-standards.md§Python Tooling" in result.standard_citations


def test_prune_should_preserve_implementer_reviewer_rubric_parity_when_paired() -> None:
    # Given a paired implementer and reviewer compilation where the provider omits a citation for the reviewer
    from context.scripts.decisions.gates.prune import prune_context

    standards, rules, skills = _sample_candidates()
    implementer_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.94,
                    "selected-standards": [
                        "context/standards/testing-standards.md§TDD Cycle",
                        "context/standards/tech-standards.md§Python Tooling",
                    ],
                    "selected-rules": ["context/rules/testing.md"],
                    "selected-skills": ["context/skills/tdd-workflow.md"],
                    "rationale": "Implementer standard citations.",
                }
            )
        ]
    )
    reviewer_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.89,
                    "selected-standards": [
                        "context/standards/testing-standards.md§TDD Cycle",
                    ],
                    "selected-rules": ["context/rules/testing.md"],
                    "selected-skills": [],
                    "rationale": "Reviewer selection dropped one standard.",
                }
            )
        ]
    )

    # When pruning for implementer first and then reviewer with parity baseline citations
    imp_result = prune_context(
        task_prompt="Build Phase 1 gate scripts and rubrics.",
        standards=standards,
        rules=rules,
        skills=skills,
        role="implementer",
        provider=implementer_provider,
    )
    rev_result = prune_context(
        task_prompt="Review Phase 1 gate scripts and rubrics.",
        standards=standards,
        rules=rules,
        skills=skills,
        role="reviewer",
        baseline_citations=imp_result.standard_citations,
        provider=reviewer_provider,
    )

    # Then reviewer receives identical standard rubric citations as implementer within budget
    assert rev_result.standard_citations == imp_result.standard_citations
    assert rev_result.overhead_tokens < 2500


def test_prune_should_degrade_safely_within_budget_when_mode_off_or_provider_fails() -> None:
    # Given decision-mode=off and a hard HTTP 402 provider fault
    from context.scripts.decisions.gates.prune import prune_context

    standards, rules, skills = _sample_candidates()
    failing_provider = FakeGateProvider(  # io-boundary
        [
            ProviderFaultError(
                "Insufficient credits on OpenRouter account",
                http_status=402,
                fault_code="billing-error",
                transient=False,
            )
        ]
    )

    # When pruning under decision_mode="off" and under provider failure
    off_result = prune_context(
        task_prompt="Update Python module.",
        standards=standards,
        rules=rules,
        skills=skills,
        role="reviewer",
        baseline_citations=["context/standards/testing-standards.md§TDD Cycle"],
        decision_mode="off",
    )
    degraded_result = prune_context(
        task_prompt="Update Python module.",
        standards=standards,
        rules=rules,
        skills=skills,
        role="reviewer",
        baseline_citations=["context/standards/testing-standards.md§TDD Cycle"],
        provider=failing_provider,
        decision_mode="system-one",
    )

    # Then neither mode crashes, parity baseline is preserved, and overhead stays < 2,500 tokens
    assert off_result.degraded is False
    assert "context/standards/testing-standards.md§TDD Cycle" in off_result.standard_citations
    assert off_result.overhead_tokens < 2500

    assert degraded_result.degraded is True
    assert "context/standards/testing-standards.md§TDD Cycle" in degraded_result.standard_citations
    assert degraded_result.overhead_tokens < 2500


# ---------------------------------------------------------------------------
# 3. fitness.py + fitness-rubric.yaml (REQ-UC1-002)
# ---------------------------------------------------------------------------


def test_fitness_should_return_green_verdict_and_require_human_approval_when_small_task_fits() -> None:
    # Given small-task numeric metrics within H1-H8 GREEN bounds and R1-R7 aligned
    from context.scripts.decisions.gates.fitness import screen_fitness

    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "green",
                    "confidence": 0.94,
                    "lean-away-items": [],
                    "recommended-workflow": "small-task",
                    "rationale": "Single coherent Python tweak covered by python-scripting.",
                }
            )
        ]
    )

    # When screening fitness for small-task.yaml
    result = screen_fitness(
        task_summary="Fix typo and add helper docstring in single validator.",
        metrics={
            "estimated_primary_files": 1,
            "estimated_changed_lines": 18,
            "needs_task_decomposition": False,
            "requires_evidence_gate": False,
            "output_consumed_by_later_phase": False,
            "requires_multi_role_parallel": False,
            "touches_irreversible_surface": False,
            "framework_improvement_needing_measurement": False,
            "bundled_logical_units": 1,
        },
        provider=fake_provider,
        workflow_path=SMALL_TASK_YAML,
    )

    # Then overall verdict is GREEN, all H1-H8 and R1-R7 are GREEN, and human sign-off remains required
    assert result.verdict == "GREEN"
    assert set(result.heuristics.keys()) == {f"H{i}" for i in range(1, 9)}
    assert all(val == "GREEN" for val in result.heuristics.values())
    assert set(result.rubric_scores.keys()) == {f"R{i}" for i in range(1, 8)}
    assert all(val == "GREEN" for val in result.rubric_scores.values())
    assert result.recommended_workflow == "small-task"
    assert result.requires_human_approval is True
    assert result.human_approved is False
    assert result.degraded is False
    assert len(fake_provider.requests) == 1
    assert _estimate_tokens(json.dumps(fake_provider.requests[0].user_payload)) <= 16000


def test_fitness_should_return_amber_verdict_when_h1_or_h7_thresholds_crossed() -> None:
    # Given H1 AMBER (> 3 files / > 100 lines, <= 5 files / <= 200 lines) and H7 AMBER
    from context.scripts.decisions.gates.fitness import screen_fitness

    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "amber",
                    "confidence": 0.88,
                    "lean-away-items": [],
                    "recommended-workflow": "small-task",
                    "rationale": "Moderate sizing warrants human confirmation before hitl.",
                }
            )
        ]
    )

    # When screening fitness
    result = screen_fitness(
        task_summary="Tune validator messaging across 4 harness scripts.",
        metrics={
            "estimated_primary_files": 4,
            "estimated_changed_lines": 120,
            "needs_task_decomposition": False,
            "requires_evidence_gate": False,
            "output_consumed_by_later_phase": False,
            "requires_multi_role_parallel": False,
            "touches_irreversible_surface": False,
            "framework_improvement_needing_measurement": True,
            "bundled_logical_units": 1,
        },
        provider=fake_provider,
        workflow_path=SMALL_TASK_YAML,
    )

    # Then H1 and H7 report AMBER, overall verdict is AMBER, and human approval stays mandatory
    assert result.heuristics["H1"] == "AMBER"
    assert result.heuristics["H7"] == "AMBER"
    assert result.verdict == "AMBER"
    assert result.requires_human_approval is True
    assert result.human_approved is False


def test_fitness_should_force_red_verdict_when_any_h1_to_h8_red_heuristic_triggers() -> None:
    # Given RED numeric heuristics (H1-red, H6 irreversible surface, H8 > 1 logical unit)
    # even when the Sys1 model optimistically returns green
    from context.scripts.decisions.gates.fitness import screen_fitness

    optimistic_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "green",
                    "confidence": 0.95,
                    "lean-away-items": [],
                    "recommended-workflow": "small-task",
                    "rationale": "Looks straightforward.",
                }
            )
        ]
    )

    # When screening fitness
    result = screen_fitness(
        task_summary="Modify auth migration, security rules, and 2 unrelated CLI scripts.",
        metrics={
            "estimated_primary_files": 6,
            "estimated_changed_lines": 240,
            "needs_task_decomposition": True,
            "requires_evidence_gate": True,
            "output_consumed_by_later_phase": False,
            "requires_multi_role_parallel": True,
            "touches_irreversible_surface": True,
            "framework_improvement_needing_measurement": False,
            "bundled_logical_units": 2,
        },
        provider=optimistic_provider,
        workflow_path=SMALL_TASK_YAML,
    )

    # Then deterministic RED heuristics cannot be overridden to GREEN and re-route off small-task
    assert result.heuristics["H1"] == "RED"
    assert result.heuristics["H2"] == "RED"
    assert result.heuristics["H3"] == "RED"
    assert result.heuristics["H5"] == "RED"
    assert result.heuristics["H6"] == "RED"
    assert result.heuristics["H8"] == "RED"
    assert result.verdict == "RED"
    assert result.recommended_workflow != "small-task"
    assert result.requires_human_approval is True
    assert result.human_approved is False


def test_fitness_should_mark_lean_away_rubric_items_and_escalate_when_r1_to_r7_lean_away() -> None:
    # Given GREEN numeric heuristics H1-H8, but Sys1 detects lean-away on R2 and R6
    from context.scripts.decisions.gates.fitness import screen_fitness

    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "red",
                    "confidence": 0.90,
                    "lean-away-items": ["R2", "R6"],
                    "recommended-workflow": "build",
                    "rationale": "Independent reviewer adds value and rebuild requires task doc.",
                }
            )
        ]
    )

    # When screening fitness
    result = screen_fitness(
        task_summary="Implement new cache invalidation policy in decision core.",
        metrics={
            "estimated_primary_files": 2,
            "estimated_changed_lines": 60,
            "bundled_logical_units": 1,
        },
        provider=fake_provider,
        workflow_path=SMALL_TASK_YAML,
    )

    # Then R2 and R6 reflect lean-away non-GREEN status and overall verdict escalates to RED -> build
    assert all(val == "GREEN" for val in result.heuristics.values())
    assert result.rubric_scores["R2"] != "GREEN"
    assert result.rubric_scores["R6"] != "GREEN"
    assert result.rubric_scores["R1"] == "GREEN"
    assert result.verdict == "RED"
    assert result.recommended_workflow == "build"
    assert result.requires_human_approval is True
    assert result.human_approved is False


def test_fitness_should_preserve_deterministic_h1_h8_and_escalate_when_provider_degrades() -> None:
    # Given a transient provider failure and a RED H2 heuristic
    from context.scripts.decisions.gates.fitness import screen_fitness

    failing_provider = FakeGateProvider(  # io-boundary
        [ProviderFaultError("Upstream timeout", fault_code="timeout", transient=True)]
    )

    # When screening fitness under provider failure
    result = screen_fitness(
        task_summary="Split epic into subtasks.",
        metrics={
            "estimated_primary_files": 2,
            "estimated_changed_lines": 40,
            "needs_task_decomposition": True,
            "bundled_logical_units": 1,
        },
        provider=failing_provider,
        workflow_path=SMALL_TASK_YAML,
    )

    # Then deterministic H2 RED is still enforced, degraded=True, and human sign-off remains required
    assert result.heuristics["H2"] == "RED"
    assert result.verdict == "RED"
    assert result.degraded is True
    assert result.requires_human_approval is True
    assert result.human_approved is False


# ---------------------------------------------------------------------------
# 4. triage.py + triage-rubric.yaml (REQ-UC1-003)
# ---------------------------------------------------------------------------


def test_triage_should_detect_same_root_failure_and_keep_summary_under_300_tokens() -> None:
    # Given two consecutive multi-line stack traces ending in the same root exception
    from context.scripts.decisions.gates.triage import triage_failure

    padding_frames = "\n".join(
        f'  File "context/scripts/service_{i}.py", line {10 + i}, in step_{i}\n    run_step({i})'
        for i in range(45)
    )
    trace_1 = (
        "2026-12-02T15:00:01Z Traceback (most recent call last):\n"
        f"{padding_frames}\n"
        "sqlite3.OperationalError: database is locked"
    )
    trace_2 = (
        "2026-12-02T15:01:14Z Traceback (most recent call last):\n"
        f"{padding_frames}\n"
        "sqlite3.OperationalError: database is locked"
    )
    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "resolve-dispatch",
                    "confidence": 0.92,
                    "same-root-failure": "true",
                    "root-cause": "sqlite3.OperationalError: database is locked",
                    "summary": (
                        "Repeated sqlite3.OperationalError (database is locked) across 2 "
                        "subtask retries. Dispatch a focused fix to configure busy_timeout."
                    ),
                    "rationale": "Single obvious remediation with no architectural trade-offs.",
                }
            )
        ]
    )

    # When triaging the consecutive failure outputs off-context
    result = triage_failure(
        failure_outputs=[trace_1, trace_2],
        escalation_context="Subtask failed twice writing telemetry rows concurrently.",
        provider=fake_provider,
    )

    # Then same_root_failure is True, action is resolve_dispatch, summary < 300 tokens, and Sys1 input <= 16000 tokens
    assert result.same_root_failure is True
    assert result.escalation_action == "resolve_dispatch"
    assert result.summary_tokens < 300
    assert _estimate_tokens(result.summary) < 300
    assert result.degraded is False
    assert len(fake_provider.requests) == 1
    assert _estimate_tokens(json.dumps(fake_provider.requests[0].user_payload)) <= 16000
    assert len(fake_provider.requests[0].questions) == 3
    assert {q.to_dict()["type"] for q in fake_provider.requests[0].questions} == {
        "choice",
        "noul",
        "score",
    }


def test_triage_should_return_false_same_root_failure_when_consecutive_errors_differ() -> None:
    # Given two consecutive failure logs with different root exceptions
    from context.scripts.decisions.gates.triage import triage_failure

    trace_1 = (
        "Traceback (most recent call last):\n"
        '  File "context/scripts/a.py", line 12, in run\n'
        "ModuleNotFoundError: No module named 'missing_dep'"
    )
    trace_2 = (
        "Traceback (most recent call last):\n"
        '  File "context/scripts/b.py", line 44, in fetch\n'
        "TimeoutError: timed out waiting for local endpoint"
    )
    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "resolve-document",
                    "confidence": 0.89,
                    "same-root-failure": "false",
                    "root-cause": "TimeoutError after ModuleNotFoundError",
                    "summary": "Failure shifted from missing dependency to endpoint timeout.",
                    "rationale": "Distinct root exceptions; document timeout config within architecture.",
                }
            )
        ]
    )

    # When triaging the two distinct failure logs
    result = triage_failure(
        failure_outputs=[trace_1, trace_2],
        escalation_context="Second attempt failed during endpoint call.",
        provider=fake_provider,
    )

    # Then same_root_failure is False and summary stays < 300 tokens
    assert result.same_root_failure is False
    assert result.escalation_action == "resolve_document"
    assert result.summary_tokens < 300
    assert _estimate_tokens(result.summary) < 300


@pytest.mark.parametrize(
    ("raw_verdict", "expected_action", "situation"),
    [
        (
            "resolve-dispatch",
            "resolve_dispatch",
            "Single obvious remediation: add TTL sweep to growing table.",
        ),
        (
            "resolve-document",
            "resolve_document",
            "Implementation detail within agreed architecture: cron vs lazy cleanup.",
        ),
        (
            "forward-to-human",
            "forward_to_human",
            "Multiple viable architectures with cost and timeline trade-offs.",
        ),
    ],
)
def test_triage_should_classify_all_multi_agent_workflow_escalation_actions(
    raw_verdict: str,
    expected_action: str,
    situation: str,
) -> None:
    # Given a subagent escalation matching a multi-agent-workflows.md §1 triage row
    from context.scripts.decisions.gates.triage import triage_failure

    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": raw_verdict,
                    "confidence": 0.91,
                    "same-root-failure": "false",
                    "root-cause": "Escalation triage",
                    "summary": situation,
                    "rationale": "Classified per multi-agent-workflows.md §1 matrix.",
                }
            )
        ]
    )

    # When triaging the escalation
    result = triage_failure(
        failure_outputs=["Escalation: design decision needed."],
        escalation_context=situation,
        provider=fake_provider,
    )

    # Then escalation_action maps cleanly to the normalized Python action constant
    assert result.escalation_action == expected_action
    assert result.summary_tokens < 300


def test_triage_should_truncate_overlong_summary_and_fallback_safely_when_degraded() -> None:
    # Given a verbose > 400-token summary from a provider, and a subsequent provider failure
    from context.scripts.decisions.gates.triage import triage_failure

    verbose_summary = " ".join(f"token{i}" for i in range(420))
    verbose_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "forward-to-human",
                    "confidence": 0.87,
                    "same-root-failure": "true",
                    "root-cause": "ValueError: invalid config",
                    "summary": verbose_summary,
                    "rationale": "Repeated config failure.",
                }
            )
        ]
    )
    failing_provider = FakeGateProvider(  # io-boundary
        [ProviderFaultError("HTTP 401 invalid key", http_status=401, fault_code="auth-error")]
    )
    repeated_logs = [
        "Traceback:\n  line 10\nValueError: invalid config",
        "Traceback:\n  line 22\nValueError: invalid config",
    ]

    # When triaging both the overlong response and the degraded provider call
    bounded_result = triage_failure(
        failure_outputs=repeated_logs,
        provider=verbose_provider,
    )
    degraded_result = triage_failure(
        failure_outputs=repeated_logs,
        provider=failing_provider,
    )

    # Then summaries stay strictly < 300 tokens and degraded triage still detects repeated root failure
    assert bounded_result.summary_tokens < 300
    assert len(bounded_result.summary.split()) < 300

    assert degraded_result.degraded is True
    assert degraded_result.same_root_failure is True
    assert degraded_result.escalation_action == "forward_to_human"
    assert degraded_result.summary_tokens < 300
    assert _estimate_tokens(degraded_result.summary) < 300


# ---------------------------------------------------------------------------
# 5. Unified invoke_gate_rubric + decide.py routing & verdict mapping (BLK-001)
# ---------------------------------------------------------------------------


def test_invoke_gate_rubric_should_load_dotenv_retry_transient_and_log_telemetry(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a repo .env file setting OPENROUTER_API_KEY and DECISION_MODE=system-one
    from context.scripts.decisions.gates import invoke_gate_rubric, load_gate_rubric

    secret = "sk-or-v1-dotenv-p1-secret-123"
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("DECISION_MODE", raising=False)
    (isolated_repo / ".env").write_text(
        f"OPENROUTER_API_KEY={secret}\nDECISION_MODE=system-one\n",
        encoding="utf-8",
    )

    fake_provider = FakeGateProvider(  # io-boundary
        [
            ProviderFaultError("HTTP 429 rate limit", http_status=429, fault_code="rate-limit", transient=True),
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.91,
                    "selected-standards": [],
                    "selected-rules": [],
                    "selected-skills": [],
                    "rationale": "Recovered after transient backoff.",
                },
                confidence=0.91,
            ),
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake_provider)  # io-boundary
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When invoke_gate_rubric runs without an explicit provider argument
    outcome = invoke_gate_rubric(
        rubric=load_gate_rubric("prune"),
        user_payload={"task-prompt": "Verify .env loading and retry telemetry."},
    )

    # Then .env was loaded, transient fault retried with backoff, and REQ-TEL-001 telemetry appended
    assert os.environ.get("OPENROUTER_API_KEY") == secret
    assert outcome.degraded is False
    assert outcome.mode == "system-one"
    assert outcome.confidence == pytest.approx(0.91)
    assert len(fake_provider.requests) == 2
    assert len(sleep_delays) == 1
    assert 0.0 < sleep_delays[0] <= 10.0

    log_path = isolated_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["gate"] == "prune"
    assert rec["outcome"] == "pass"
    assert rec["confidence"] == pytest.approx(0.91)


def test_python_gate_caller_should_redact_secrets_and_log_degraded_on_hard_fault(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a secret in .env and a hard HTTP 401 fault embedding that secret
    from context.scripts.decisions.gates.fitness import screen_fitness

    secret = "sk-or-v1-hard-401-secret-xyz"
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    (isolated_repo / ".env").write_text(f"OPENROUTER_API_KEY={secret}\n", encoding="utf-8")

    failing_provider = FakeGateProvider(  # io-boundary
        [
            ProviderFaultError(
                f"Invalid API key provided: {secret}",
                http_status=401,
                fault_code="auth-error",
                transient=False,
            )
        ]
    )
    sleep_delays: list[float] = []
    monkeypatch.setattr("time.sleep", lambda secs: sleep_delays.append(secs))  # io-boundary

    # When screen_fitness runs with injected FakeGateProvider
    result = screen_fitness(
        task_summary="Check secret redaction in Python gate call.",
        metrics={"estimated_primary_files": 1, "estimated_changed_lines": 10},
        provider=failing_provider,
        workflow_path=SMALL_TASK_YAML,
    )

    # Then zero retries happen, secret is redacted in result and decision-log.jsonl, and outcome=degraded
    assert len(failing_provider.requests) == 1
    assert sleep_delays == []
    assert result.degraded is True
    assert result.error_message is not None
    assert secret not in result.error_message
    assert "[REDACTED]" in result.error_message
    assert secret not in result.rationale

    log_path = isolated_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    raw_log = log_path.read_text(encoding="utf-8")
    assert secret not in raw_log
    rec = json.loads(raw_log.strip())
    assert rec["gate"] == "fitness"
    assert rec["outcome"] == "degraded"
    assert rec["http-status"] == 401
    assert rec["fault-code"] == "auth-error"


@pytest.mark.parametrize(
    ("raw_verdict", "expected_action", "expected_outcome"),
    [
        ("red", "block", "block"),
        ("amber", "narrow", "narrow"),
        ("green", "pass", "pass"),
        ("block", "block", "block"),
        ("escalate", "escalate-ide", "escalate"),
        ("forward-to-human", "escalate-ide", "escalate"),
        ("resolve-dispatch", "pass", "pass"),
        ("resolve-document", "pass", "pass"),
        ("unexpected-verdict", "escalate-ide", "escalate"),
    ],
)
def test_decide_map_verdict_to_action_should_map_phase1_and_fail_safe_verdicts(
    raw_verdict: str,
    expected_action: str,
    expected_outcome: str,
) -> None:
    # Given high confidence above threshold and each Phase 1 / fail-safe verdict token
    action, outcome, _reason = decide._map_verdict_to_action(
        gate="fitness",
        build_gate=None,
        verdict={"verdict": raw_verdict},
        confidence=0.95,
        threshold=0.85,
        allow_zero_reviewer=False,
        narrow_only=False,
    )

    # Then negative/escalation/unknown verdicts never map to pass
    assert action == expected_action
    assert outcome == expected_outcome


def test_cli_evaluate_fitness_should_route_through_screen_fitness_and_map_red_amber_green(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a fitness CLI payload with RED H1 (> 5 files) even when the model returns green
    payload_path = isolated_repo / "fitness-red.json"
    payload_path.write_text(
        json.dumps(
            {
                "task-id": "BLK-001-FIT",
                "task-summary": "Touch 7 files across multiple subsystems.",
                "metrics": {
                    "estimated_primary_files": 7,
                    "estimated_changed_lines": 250,
                    "bundled_logical_units": 1,
                },
            }
        ),
        encoding="utf-8",
    )
    optimistic_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "green",
                    "confidence": 0.95,
                    "lean-away-items": [],
                    "recommended-workflow": "small-task",
                    "rationale": "Looks fine.",
                },
                confidence=0.95,
            )
        ]
    )
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: optimistic_provider)  # io-boundary

    # When decide.py evaluate runs --gate fitness
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "fitness",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then H1 RED heuristic overrides green -> action=block, outcome=block, and human approval stays required
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "block"
    assert out["payload"]["verdict"] == "RED"
    assert out["payload"]["heuristics"]["H1"] == "RED"
    assert out["payload"]["requires-human-approval"] is True

    log_lines = (
        isolated_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    ).read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == 1
    assert json.loads(log_lines[0])["outcome"] == "block"


@pytest.mark.parametrize(
    ("raw_verdict", "expected_cli_action", "expected_outcome", "expected_escalation_action"),
    [
        ("forward-to-human", "escalate-ide", "escalate", "forward_to_human"),
        ("resolve-dispatch", "pass", "pass", "resolve_dispatch"),
        ("resolve-document", "pass", "pass", "resolve_document"),
    ],
)
def test_cli_evaluate_triage_should_route_through_triage_failure_and_map_verdicts(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    raw_verdict: str,
    expected_cli_action: str,
    expected_outcome: str,
    expected_escalation_action: str,
) -> None:
    # Given consecutive identical failure traces piped via CLI payload
    payload_path = isolated_repo / "triage.json"
    payload_path.write_text(
        json.dumps(
            {
                "task-id": "BLK-001-TRI",
                "failure-outputs": [
                    "Traceback:\n  line 10\nValueError: bad input",
                    "Traceback:\n  line 22\nValueError: bad input",
                ],
                "escalation-context": "Subtask failed twice on validation.",
            }
        ),
        encoding="utf-8",
    )
    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": raw_verdict,
                    "confidence": 0.91,
                    "same-root-failure": "true",
                    "root-cause": "ValueError: bad input",
                    "summary": "Repeated ValueError across two attempts.",
                    "rationale": "Classified triage verdict.",
                },
                confidence=0.91,
            )
        ]
    )
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake_provider)  # io-boundary

    # When decide.py evaluate runs --gate triage
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "triage",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then CLI routes through triage_failure (same-root-failure + bounded summary) and maps verdict cleanly
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == expected_cli_action
    assert out["payload"]["same-root-failure"] is True
    assert out["payload"]["escalation-action"] == expected_escalation_action
    assert out["payload"]["summary-tokens"] < 300

    log_lines = (
        isolated_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    ).read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == 1
    assert json.loads(log_lines[0])["outcome"] == expected_outcome


def test_cli_evaluate_prune_should_route_through_prune_context_and_enforce_budget(
    isolated_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Given a prune CLI payload with oversized selected sections and a baseline parity citation
    standards, rules, skills = _sample_candidates()
    payload_path = isolated_repo / "prune.json"
    payload_path.write_text(
        json.dumps(
            {
                "task-id": "BLK-001-PRU",
                "task-prompt": "Implement Python tests.",
                "role": "reviewer",
                "baseline-citations": ["context/standards/testing-standards.md§TDD Cycle"],
                "standards": standards,
                "rules": rules,
                "skills": skills,
            }
        ),
        encoding="utf-8",
    )
    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.92,
                    "selected-standards": [f"{item['path']}§{item['section']}" for item in standards],
                    "selected-rules": [item["path"] for item in rules],
                    "selected-skills": [item["path"] for item in skills],
                    "rationale": "Selected all candidates.",
                },
                confidence=0.92,
            )
        ]
    )
    monkeypatch.setattr(decide, "get_provider", lambda *_args, **_kwargs: fake_provider)  # io-boundary

    # When decide.py evaluate runs --gate prune
    rc = decide.main(
        [
            "evaluate",
            "--gate",
            "prune",
            "--input",
            str(payload_path),
            "--decision-mode",
            "system-one",
            "--provider",
            "openrouter",
        ]
    )

    # Then prune_context enforces < 2,500 token budget and baseline parity while logging telemetry
    captured = capsys.readouterr()
    assert rc == 0
    out = json.loads(captured.out)
    assert out["action"] == "pass"
    assert out["payload"]["overhead-tokens"] < 2500
    assert "context/standards/testing-standards.md§TDD Cycle" in out["payload"]["standard-citations"]

    log_lines = (
        isolated_repo / "artefacts" / "build" / "metrics" / "decision-log.jsonl"
    ).read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == 1
    assert json.loads(log_lines[0])["gate"] == "prune"


# ---------------------------------------------------------------------------
# 6. Shared payload compaction & fitness edge branches
# ---------------------------------------------------------------------------


def test_token_estimation_and_truncation_should_handle_empty_zero_budget_and_single_long_token() -> None:
    # Given empty/whitespace text and an unbreakable single token exceeding a tight budget
    from context.scripts.decisions.gates import estimate_tokens, truncate_to_token_budget

    long_token = "x" * 80

    # When estimating tokens and truncating with zero or tight token budgets
    # Then empty inputs return 0 / "", and long single tokens are char-truncated within budget
    assert estimate_tokens("") == 0
    assert estimate_tokens("   \n\t  ") == 0
    assert truncate_to_token_budget("hello world", 0) == ""
    assert truncate_to_token_budget("hello world", -5) == ""

    truncated = truncate_to_token_budget(long_token, 3)
    assert truncated.endswith("...")
    assert estimate_tokens(truncated) <= 3


def test_fit_payload_to_budget_should_compact_text_keys_list_keys_and_remaining_fields() -> None:
    # Given a payload exceeding budget across text_keys, list_keys, and fallback fields
    from context.scripts.decisions.gates import (
        _payload_tokens,
        fit_payload_to_budget,
    )

    long_text = " ".join(f"word{i}" for i in range(180))
    payload_text_heavy = {
        "missing-check": 123,
        "empty-str": "",
        "summary": long_text,
        "meta": "short",
    }

    # When compacting primarily via text_keys
    compacted_text = fit_payload_to_budget(
        payload_text_heavy,
        max_tokens=80,
        text_keys=("nonexistent", "missing-check", "empty-str", "summary"),
    )

    # Then text compaction brings the serialized payload within the 80-token ceiling
    assert _payload_tokens(compacted_text) <= 80
    assert compacted_text["summary"].endswith("...")
    assert compacted_text["meta"] == "short"

    # Given a payload whose list_keys also exceed a tight ceiling after text_keys floor at 8 tokens
    payload_list_heavy = {
        "summary": long_text,
        "items": [f"item-{i}-payload" for i in range(30)],
    }
    compacted_list = fit_payload_to_budget(
        payload_list_heavy,
        max_tokens=45,
        text_keys=("summary",),
        list_keys=("absent-list", "items"),
    )

    # Then list_keys are popped until the payload fits within 45 tokens
    assert _payload_tokens(compacted_list) <= 45
    assert len(compacted_list["items"]) < 30

    # Given an oversized payload with unlisted str and list keys requiring the fallback pass
    payload_fallback = {
        "notes": " ".join(f"note{i}" for i in range(120)),
        "extra-list": [f"entry-{i}-long-value" for i in range(25)],
        "tail": "short",
    }
    compacted_fallback = fit_payload_to_budget(payload_fallback, max_tokens=55)

    # Then the generic fallback pass compacts unlisted strings/lists within the 55-token ceiling
    assert _payload_tokens(compacted_fallback) <= 55
    assert len(compacted_fallback["extra-list"]) < 25


def test_fitness_should_fallback_to_default_rubric_questions_when_workflow_yaml_malformed(
    isolated_repo: Path,
) -> None:
    # Given workflow YAML files that are malformed, non-dict, non-list questions, or contain non-dict items
    from context.scripts.decisions.gates.fitness import screen_fitness

    bad_yaml = isolated_repo / "bad.yaml"
    bad_yaml.write_text("key: [unclosed\n", encoding="utf-8")

    non_dict_yaml = isolated_repo / "list.yaml"
    non_dict_yaml.write_text("- item1\n- item2\n", encoding="utf-8")

    bad_questions_yaml = isolated_repo / "bad-questions.yaml"
    bad_questions_yaml.write_text("fitness:\n  rubric:\n    questions: not-a-list\n", encoding="utf-8")

    mixed_questions_yaml = isolated_repo / "mixed-questions.yaml"
    mixed_questions_yaml.write_text(
        "fitness:\n  rubric:\n    questions:\n      - not-a-dict\n      - id: R1\n        question: Custom R1?\n",
        encoding="utf-8",
    )

    responses = [
        _make_response(
            {
                "verdict": "green",
                "confidence": 0.92,
                "lean-away-items": [],
                "recommended-workflow": "small-task",
                "rationale": "Fallback prompts worked.",
            }
        )
        for _ in range(4)
    ]
    fake_provider = FakeGateProvider(responses)  # io-boundary

    # When screen_fitness runs against each malformed/partial workflow file
    results = [
        screen_fitness(
            task_summary="Small change.",
            metrics={"estimated_primary_files": 1, "estimated_changed_lines": 10},
            provider=fake_provider,
            workflow_path=wf_path,
        )
        for wf_path in (bad_yaml, non_dict_yaml, bad_questions_yaml, mixed_questions_yaml)
    ]

    # Then all four evaluations succeed with default/partial R1-R7 prompts and GREEN verdict
    assert all(res.verdict == "GREEN" for res in results)
    assert fake_provider.requests[3].user_payload["rubric-questions"]["R1"] == "Custom R1?"


def test_fitness_should_coerce_unknown_verdict_and_upgrade_green_with_lean_away_items() -> None:
    # Given Sys1 returning an out-of-severity verdict ('pass') and a 'green' verdict with lean-away items
    from context.scripts.decisions.gates.fitness import screen_fitness

    fake_provider = FakeGateProvider(  # io-boundary
        [
            _make_response(
                {
                    "verdict": "pass",
                    "confidence": 0.90,
                    "lean-away-items": [],
                    "recommended-workflow": "small-task",
                    "rationale": "Non-color verdict coerced to AMBER.",
                }
            ),
            _make_response(
                {
                    "verdict": "green",
                    "confidence": 0.91,
                    "lean-away-items": ["R2"],
                    "recommended-workflow": "small-task",
                    "rationale": "R2 leaned away despite green label.",
                }
            ),
        ]
    )

    # When screening fitness for both responses
    coerced_res = screen_fitness(
        task_summary="Minor refactor.",
        metrics={"estimated_primary_files": 1, "estimated_changed_lines": 15},
        provider=fake_provider,
    )
    lean_away_res = screen_fitness(
        task_summary="Minor refactor with R2 lean-away.",
        metrics={"estimated_primary_files": 1, "estimated_changed_lines": 15},
        provider=fake_provider,
    )

    # Then unknown verdict becomes AMBER and green+lean-away upgrades to AMBER
    assert coerced_res.verdict == "AMBER"
    assert lean_away_res.verdict == "AMBER"
    assert lean_away_res.rubric_scores["R2"] == "AMBER"
    assert lean_away_res.lean_away_items == ["R2"]
