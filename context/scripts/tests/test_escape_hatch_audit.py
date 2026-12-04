from __future__ import annotations

from pathlib import Path

from context.scripts.validators.escape_hatch_audit import (
    EscapeHatchReport,
    format_markdown_report,
    main,
    run_audit,
    scan_io_boundary_markers,
)


def test_scan_io_boundary_markers_detects_exemptions(tmp_path: Path) -> None:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    test_file = tests_dir / "test_api.py"
    test_file.write_text(
        "def test_ok():\n"
        "    provider = FakeProvider()  # io-boundary\n"
        "    assert provider is not None\n"
    )
    non_test = tmp_path / "app.py"
    non_test.write_text("# io-boundary comment in non-test file\n")

    hits = scan_io_boundary_markers([test_file, non_test])
    assert len(hits) == 1
    assert f"{test_file}:2:" in hits[0]
    assert "io-boundary" in hits[0]


def test_run_audit_and_fail_on_hits_exit_code(tmp_path: Path) -> None:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    test_file = tests_dir / "test_service.py"
    test_file.write_text("mock_client = object()  # mock-allowed\n")

    report = run_audit(repo_root=tmp_path, files=[test_file], skip_git=True)
    assert report.total_hits == 1
    assert main([str(test_file), "--skip-git", "--fail-on-hits"]) == 1
    assert main([str(test_file), "--skip-git"]) == 0


def test_format_markdown_report_clean_and_populated() -> None:
    empty = EscapeHatchReport(docs_ok_commits=[], io_boundary_hits=[])
    assert "No `[docs-ok]` or `# io-boundary` escape hatches detected." in format_markdown_report(
        empty
    )

    populated = EscapeHatchReport(
        docs_ok_commits=["abc1234 chore: quick fix [docs-ok]"],
        io_boundary_hits=["tests/test_a.py:10: client = Fake()  # io-boundary"],
    )
    rendered = format_markdown_report(populated)
    assert "### `[docs-ok]` Commits (1)" in rendered
    assert "### `# io-boundary` Exemptions (1)" in rendered
    assert "HANDOFF.md" in rendered
