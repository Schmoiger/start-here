from __future__ import annotations

from pathlib import Path

from context.scripts.validators.file_scope import (
    check_file_scope,
    main,
    resolve_subtask_scope,
    resolve_workflow_phase_scope,
)


def test_check_file_scope_allows_exact_dir_and_recursive_globs() -> None:
    scopes = [
        "artefacts/build/tech-review.md",
        "tests/",
        "services/auth/**/*.py",
    ]
    paths = [
        "./artefacts/build/tech-review.md",
        "tests/unit/test_login.py",
        "services/auth/handlers/token.py",
    ]
    assert check_file_scope(paths, scopes) == []


def test_check_file_scope_flags_out_of_scope_paths() -> None:
    scopes = ["services/auth/**"]
    paths = ["services/auth/main.py", "services/billing/invoice.py", "AGENTS.md"]
    assert check_file_scope(paths, scopes) == ["services/billing/invoice.py", "AGENTS.md"]


def test_check_file_scope_handles_all_and_read_only() -> None:
    assert check_file_scope(["any/file.py"], ["all"]) == []
    assert check_file_scope(["any/file.py"], ["read-only"]) == ["any/file.py"]
    assert check_file_scope([], ["read-only"]) == []


def test_resolve_workflow_phase_scope(tmp_path: Path) -> None:
    wf = tmp_path / "build.yaml"
    wf.write_text(
        "phases:\n"
        "  - id: hitl\n"
        "    scope: all\n"
        "  - id: review\n"
        "    scope:\n"
        "      - artefacts/build/tech-review.md\n"
    )
    assert resolve_workflow_phase_scope(wf, "hitl") == ["all"]
    assert resolve_workflow_phase_scope(wf, "review") == ["artefacts/build/tech-review.md"]


def test_resolve_subtask_scope(tmp_path: Path) -> None:
    plan = tmp_path / "subtask-plan.yaml"
    plan.write_text(
        "sprints:\n"
        "  - id: sprint-1\n"
        "    subtasks:\n"
        "      - id: ST-001\n"
        "        file_scope:\n"
        "          - context/scripts/validators/**\n"
        "          - context/scripts/tests/test_file_scope.py\n"
    )
    assert resolve_subtask_scope(plan, "ST-001") == [
        "context/scripts/validators/**",
        "context/scripts/tests/test_file_scope.py",
    ]


def test_cli_exit_codes(tmp_path: Path) -> None:
    plan = tmp_path / "subtask-plan.yaml"
    plan.write_text("subtasks:\n  - id: ST-002\n    file_scope: ['services/api/**']\n")
    assert (
        main(
            [
                "--paths",
                "services/api/app.py",
                "--subtask-plan",
                str(plan),
                "--subtask-id",
                "ST-002",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--paths",
                "services/api/app.py",
                "README.md",
                "--subtask-plan",
                str(plan),
                "--subtask-id",
                "ST-002",
            ]
        )
        == 1
    )
