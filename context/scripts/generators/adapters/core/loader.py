from pathlib import Path
from typing import Any

import yaml

from context.scripts.generators.adapters.core.models import (
    CanonicalAgent,
    CanonicalPersona,
    CanonicalRule,
    CanonicalSkill,
    Phase,
    WorkflowDAG,
)


def extract_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    if content.startswith("---\n"):
        parts = content.split("---\n", 2)
        if len(parts) >= 3:
            return yaml.safe_load(parts[1]) or {}, parts[2]
    return {}, content


def normalise_tools(raw: Any) -> list[str]:
    """Normalise a `tools:` / `mcp_tools:` frontmatter value to tool names.

    `context/templates/agent-template.md` documents the annotated form
    (``- {tool-name}: {purpose/runtime-scope}``), which YAML parses as a
    single-key mapping. Older definitions use a plain list of strings, and a
    top-level mapping is also tolerated. All three collapse to names here so
    `CanonicalAgent.mcp_tools` stays `list[str]` for every adapter.
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        return [raw.strip()] if raw.strip() else []
    if isinstance(raw, dict):
        return [str(name).strip() for name in raw if str(name).strip()]
    if isinstance(raw, (list, tuple)):
        names: list[str] = []
        for item in raw:
            if isinstance(item, str):
                if item.strip():
                    names.append(item.strip())
            elif isinstance(item, dict):
                names.extend(str(name).strip() for name in item if str(name).strip())
        return names
    return [str(raw).strip()]


def load_canonical_context(context_dir_path: str) -> dict[str, Any]:
    """
    Scans the context directory and parses the canonical representation
    of agents, rules, standards, and workflows.
    """
    context_path = Path(context_dir_path)
    if not context_path.exists():
        raise FileNotFoundError(f"Context directory not found: {context_dir_path}")

    agents: dict[str, CanonicalAgent] = {}
    workflows: dict[str, WorkflowDAG] = {}
    skills: dict[str, CanonicalSkill] = {}
    rules: dict[str, CanonicalRule] = {}
    personas: dict[str, CanonicalPersona] = {}

    # Parse agents
    agents_dir = context_path / "agents"
    if agents_dir.exists():
        for file_path in agents_dir.glob("*.md"):
            content = file_path.read_text()
            frontmatter, _ = extract_frontmatter(content)
            if "name" in frontmatter:
                agents[frontmatter["name"]] = CanonicalAgent(
                    name=frontmatter["name"],
                    description=frontmatter.get("description", ""),
                    model=frontmatter.get("model", ""),
                    mcp_tools=normalise_tools(
                        frontmatter.get("tools", frontmatter.get("mcp_tools", []))
                    ),
                    standards=frontmatter.get("standards", []),
                    rules=frontmatter.get("rules", []),
                    skills=frontmatter.get("skills", []),
                )

    # Parse skills
    skills_dir = context_path / "skills"
    if skills_dir.exists():
        for file_path in sorted(skills_dir.glob("*.md")):
            content = file_path.read_text()
            frontmatter, body = extract_frontmatter(content)
            if "name" in frontmatter:
                skills[frontmatter["name"]] = CanonicalSkill(
                    name=frontmatter["name"],
                    description=frontmatter.get("description", ""),
                    globs=frontmatter.get("globs", []),
                    body=body.strip(),
                )

    # Parse rules
    rules_dir = context_path / "rules"
    if rules_dir.exists():
        for file_path in sorted(rules_dir.glob("*.md")):
            content = file_path.read_text()
            frontmatter, body = extract_frontmatter(content)
            rules[file_path.stem] = CanonicalRule(
                name=file_path.stem,
                key_points=frontmatter.get("key_points", ""),
                description=frontmatter.get("description", ""),
                globs=frontmatter.get("globs", []),
                alwaysApply=frontmatter.get("alwaysApply", False),
                body=body.strip(),
            )

    # Parse personas
    persona_dir = context_path / "persona"
    if persona_dir.exists():
        for file_path in sorted(persona_dir.glob("*.md")):
            content = file_path.read_text()
            frontmatter, _ = extract_frontmatter(content)
            if "name" in frontmatter:
                raw_applies = frontmatter.get("applies_to")
                applies_to = list(raw_applies) if raw_applies is not None else ["*"]
                personas[frontmatter["name"]] = CanonicalPersona(
                    name=frontmatter["name"],
                    description=frontmatter.get("description", ""),
                    traits=list(frontmatter.get("traits", [])),
                    applies_to=applies_to,
                )

    # Parse workflows
    workflows_dir = context_path / "workflows"
    if workflows_dir.exists():
        for file_path in workflows_dir.glob("*.yaml"):
            data = yaml.safe_load(file_path.read_text()) or {}
            if "name" in data:
                phases = []
                for p_data in data.get("phases", []):
                    phase_agents = p_data.get("agents", [])
                    # Validate cross-references
                    for agent_name in phase_agents:
                        if agent_name not in agents:
                            raise ValueError(
                                f"Workflow '{data['name']}' references unmapped agent: '{agent_name}'"
                            )
                    phase_persona: str | list[str] | None = p_data.get("persona")
                    if phase_persona is not None and phase_persona not in ("none", "auto"):
                        persona_names = (
                            [phase_persona] if isinstance(phase_persona, str) else list(phase_persona)
                        )
                        for p_name in persona_names:
                            if p_name not in personas:
                                raise ValueError(
                                    f"Workflow '{data['name']}' phase '{p_data.get('id', '')}' references unknown persona: '{p_name}'"
                                )
                            allowed = personas[p_name].applies_to
                            if "*" not in allowed:
                                for agent_name in phase_agents:
                                    if agent_name not in allowed:
                                        raise ValueError(
                                            f"Workflow '{data['name']}' phase '{p_data.get('id', '')}' persona '{p_name}' applies_to {allowed} excludes agent '{agent_name}'"
                                        )
                    phases.append(
                        Phase(
                            id=p_data.get("id", ""),
                            name=p_data.get("name", ""),
                            agents=phase_agents,
                            validation=p_data.get("validation", []),
                            persona=phase_persona,
                        )
                    )
                workflows[data["name"]] = WorkflowDAG(
                    name=data["name"],
                    description=data.get("description", ""),
                    phases=phases,
                )

    return {
        "agents": agents,
        "workflows": workflows,
        "skills": skills,
        "rules": rules,
        "personas": personas,
    }
