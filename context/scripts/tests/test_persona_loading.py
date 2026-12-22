from __future__ import annotations

from pathlib import Path

import pytest

from context.scripts.generators.adapters.core.loader import load_canonical_context


def _write_agent(context_dir: Path, name: str) -> None:
    agents_dir = context_dir / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    (agents_dir / f"{name}.md").write_text(
        f"---\nname: {name}\ndescription: {name} agent\nmodel: medium\n---\n\n# {name}\n",
        encoding="utf-8",
    )


def _write_persona(
    context_dir: Path,
    name: str,
    applies_to: list[str] | None = None,
) -> None:
    persona_dir = context_dir / "persona"
    persona_dir.mkdir(parents=True, exist_ok=True)
    applies_line = f"applies_to: {applies_to}\n" if applies_to is not None else ""
    (persona_dir / f"{name}.md").write_text(
        f"---\nname: {name}\ndescription: {name} persona\ntraits: [concise]\n{applies_line}---\n\n# {name}\n",
        encoding="utf-8",
    )


def _write_workflow(context_dir: Path, name: str, phase_block: str) -> None:
    wf_dir = context_dir / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    (wf_dir / f"{name}.yaml").write_text(
        f"name: {name}\ndescription: test workflow\nphases:\n{phase_block}\n",
        encoding="utf-8",
    )


def test_loads_personas_with_applies_to(tmp_path: Path) -> None:
    _write_agent(tmp_path, "documentation")
    _write_agent(tmp_path, "python-coder")
    _write_persona(tmp_path, "technical-writer", applies_to=["documentation"])
    _write_persona(tmp_path, "universal-voice")

    ctx = load_canonical_context(str(tmp_path))

    assert "personas" in ctx
    assert set(ctx["personas"].keys()) == {"technical-writer", "universal-voice"}
    assert ctx["personas"]["technical-writer"].applies_to == ["documentation"]
    assert ctx["personas"]["universal-voice"].applies_to == ["*"]


@pytest.mark.parametrize(
    ("persona_yaml", "expected"),
    [
        ("", None),
        ("    persona: none\n", "none"),
        ("    persona: technical-writer\n", "technical-writer"),
        ("    persona: auto\n", "auto"),
        ("    persona: [technical-writer, opinionated-blogger]\n", ["technical-writer", "opinionated-blogger"]),
    ],
)
def test_phase_persona_parsing_all_d3_forms(
    tmp_path: Path,
    persona_yaml: str,
    expected: str | list[str] | None,
) -> None:
    _write_agent(tmp_path, "documentation")
    _write_persona(tmp_path, "technical-writer", applies_to=["documentation"])
    _write_persona(tmp_path, "opinionated-blogger", applies_to=["documentation"])
    _write_workflow(
        tmp_path,
        "sample",
        f"  - id: draft\n    name: Draft\n    agents: [documentation]\n{persona_yaml}",
    )

    ctx = load_canonical_context(str(tmp_path))
    phase = ctx["workflows"]["sample"].phases[0]

    assert phase.persona == expected


def test_rejects_unknown_persona_name(tmp_path: Path) -> None:
    _write_agent(tmp_path, "documentation")
    _write_workflow(
        tmp_path,
        "sample",
        "  - id: draft\n    name: Draft\n    agents: [documentation]\n    persona: nonexistent\n",
    )

    with pytest.raises(ValueError, match="unknown persona"):
        load_canonical_context(str(tmp_path))


def test_rejects_pinned_persona_incompatible_with_phase_agent(tmp_path: Path) -> None:
    _write_agent(tmp_path, "python-coder")
    _write_persona(tmp_path, "technical-writer", applies_to=["documentation"])
    _write_workflow(
        tmp_path,
        "sample",
        "  - id: impl\n    name: Impl\n    agents: [python-coder]\n    persona: technical-writer\n",
    )

    with pytest.raises(ValueError, match="applies_to"):
        load_canonical_context(str(tmp_path))


def test_rejects_candidate_list_persona_incompatible_with_phase_agent(tmp_path: Path) -> None:
    _write_agent(tmp_path, "python-coder")
    _write_persona(tmp_path, "ponytail", applies_to=["python-coder"])
    _write_persona(tmp_path, "technical-writer", applies_to=["documentation"])
    _write_workflow(
        tmp_path,
        "sample",
        "  - id: impl\n    name: Impl\n    agents: [python-coder]\n    persona: [ponytail, technical-writer]\n",
    )

    with pytest.raises(ValueError, match="applies_to"):
        load_canonical_context(str(tmp_path))


def test_universal_persona_applies_to_any_agent(tmp_path: Path) -> None:
    _write_agent(tmp_path, "python-coder")
    _write_persona(tmp_path, "universal-voice", applies_to=["*"])
    _write_workflow(
        tmp_path,
        "sample",
        "  - id: impl\n    name: Impl\n    agents: [python-coder]\n    persona: universal-voice\n",
    )

    ctx = load_canonical_context(str(tmp_path))

    assert ctx["workflows"]["sample"].phases[0].persona == "universal-voice"
