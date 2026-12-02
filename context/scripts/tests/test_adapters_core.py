import unittest
from pathlib import Path

from context.scripts.generators.adapters.core.budget import (
    DeliveryStrategy,
    TokenEstimator,
)
from context.scripts.generators.adapters.core.loader import load_canonical_context

# These imports will fail initially because the modules don't exist yet
from context.scripts.generators.adapters.core.models import (
    CanonicalAgent,
    CanonicalSkill,
    Phase,
    WorkflowDAG,
)
from context.scripts.generators.adapters.core.tools import CapabilityRegistry
from context.scripts.generators.generate_adapters import load_configured_targets


class TestAdaptersCoreModels(unittest.TestCase):
    def test_canonical_agent_dataclass(self):
        agent = CanonicalAgent(
            name="test-agent",
            description="A test agent",
            model="sonnet",
            mcp_tools=["tool1"],
            standards=["std1.md"],
            rules=["rule1.md"],
        )
        self.assertEqual(agent.name, "test-agent")
        self.assertEqual(agent.model, "sonnet")
        self.assertIn("tool1", agent.mcp_tools)

    def test_canonical_skill_dataclass(self):
        skill = CanonicalSkill(
            name="test-skill",
            description="A test skill",
            globs=["**/*.py"],
            body="Skill instructions",
        )
        self.assertEqual(skill.name, "test-skill")
        self.assertEqual(skill.description, "A test skill")
        self.assertEqual(skill.globs, ["**/*.py"])
        self.assertEqual(skill.body, "Skill instructions")


import tempfile

import yaml


class TestAdaptersCoreLoader(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.context_path = Path(self.temp_dir.name)

        # Create agents directory
        agents_dir = self.context_path / "agents"
        agents_dir.mkdir(parents=True)

        agent_content = """---
name: test-agent
description: A mock agent
model: sonnet
mcp_tools:
  - tool1
standards:
  - test-standard.md
rules:
  - test-rule.md
---

This is the body of the markdown.
"""
        (agents_dir / "test-agent.md").write_text(agent_content)

        # Create workflows directory
        workflows_dir = self.context_path / "workflows"
        workflows_dir.mkdir(parents=True)

        workflow_content = {
            "name": "test-build",
            "description": "Mock workflow",
            "phases": [
                {
                    "id": "phase-1",
                    "name": "First Phase",
                    "agents": ["test-agent"],
                    "validation": ["Check something"],
                }
            ],
        }
        (workflows_dir / "test-build.yaml").write_text(yaml.dump(workflow_content))

        # Create rules directory
        rules_dir = self.context_path / "rules"
        rules_dir.mkdir(parents=True)
        (rules_dir / "test-rule.md").write_text("---\nname: test-rule\nkey_points: some rule\n---")

        # Create standards directory
        standards_dir = self.context_path / "standards"
        standards_dir.mkdir(parents=True)
        (standards_dir / "test-standard.md").write_text("# Test Standard")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_load_canonical_context(self):
        context_data = load_canonical_context(str(self.context_path))

        # Verify agents
        self.assertIn("agents", context_data)
        agent = context_data["agents"]["test-agent"]
        self.assertIsInstance(agent, CanonicalAgent)
        self.assertEqual(agent.name, "test-agent")
        self.assertEqual(agent.description, "A mock agent")
        self.assertEqual(agent.rules, ["test-rule.md"])

        # Verify workflows
        self.assertIn("workflows", context_data)
        workflow = context_data["workflows"]["test-build"]
        self.assertIsInstance(workflow, WorkflowDAG)
        self.assertEqual(workflow.name, "test-build")
        self.assertEqual(len(workflow.phases), 1)
        self.assertEqual(workflow.phases[0].id, "phase-1")
        self.assertIsInstance(workflow.phases[0], Phase)

    def test_missing_agent_validation(self):
        # Create a workflow that references a non-existent agent
        workflows_dir = self.context_path / "workflows"
        bad_workflow = {
            "name": "bad",
            "description": "bad",
            "phases": [{"id": "p1", "name": "p1", "agents": ["missing-agent"]}],
        }
        (workflows_dir / "bad.yaml").write_text(yaml.dump(bad_workflow))

        with self.assertRaises(ValueError) as context:
            load_canonical_context(str(self.context_path))
        self.assertIn("references unmapped agent", str(context.exception))


class TestToolNormalisation(unittest.TestCase):
    """The `tools:` frontmatter forms documented in agent-template.md collapse to names."""

    def _load_tools(self, frontmatter: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            context_path = Path(tmp)
            agents_dir = context_path / "agents"
            agents_dir.mkdir(parents=True)
            (agents_dir / "agent.md").write_text(
                f"---\nname: agent\nmodel: medium\n{frontmatter}---\n\nbody\n"
            )
            return load_canonical_context(str(context_path))["agents"]["agent"].mcp_tools

    def test_annotated_mapping_form(self):
        """The template form (`- tool-name: purpose`) yields tool names only."""
        tools = self._load_tools("tools:\n  - bash: run tests\n  - context7 MCP: library docs\n")
        self.assertEqual(tools, ["bash", "context7 MCP"])
        self.assertTrue(all(isinstance(tool, str) for tool in tools))

    def test_plain_string_form(self):
        tools = self._load_tools("tools:\n  - context7 MCP\n  - supabase CLI\n")
        self.assertEqual(tools, ["context7 MCP", "supabase CLI"])

    def test_scalar_string_form(self):
        tools = self._load_tools("tools: context7 MCP\n")
        self.assertEqual(tools, ["context7 MCP"])

    def test_top_level_mapping_form(self):
        tools = self._load_tools("tools:\n  bash: run tests\n  context7 MCP: docs\n")
        self.assertEqual(tools, ["bash", "context7 MCP"])

    def test_legacy_mcp_tools_key(self):
        """Older definitions using `mcp_tools:` still load."""
        tools = self._load_tools("mcp_tools:\n  - context7 MCP\n")
        self.assertEqual(tools, ["context7 MCP"])

    def test_absent_tools(self):
        self.assertEqual(self._load_tools(""), [])


class TestAdaptersCoreTools(unittest.TestCase):
    def test_capability_registry_extensibility(self):
        registry = CapabilityRegistry()

        # Test default capability registration
        registry.register_capability(
            "FILE_WRITE",
            {"claude": "Write", "gemini": "write_to_file", "codex": "custom_write"},
        )

        mapping = registry.get_mapping("FILE_WRITE")
        self.assertEqual(mapping["claude"], "Write")
        self.assertEqual(mapping["gemini"], "write_to_file")


class TestAdaptersCoreBudget(unittest.TestCase):
    def test_token_estimator(self):
        estimator = TokenEstimator()
        # Using a simple chars/4 heuristic
        text = "a" * 400
        tokens = estimator.estimate_tokens(text)
        self.assertEqual(tokens, 100)

        strategy = estimator.recommend_strategy(tokens, budget=50)
        self.assertEqual(strategy, DeliveryStrategy.ON_DEMAND_LINK)

        strategy2 = estimator.recommend_strategy(tokens, budget=200)
        self.assertEqual(strategy2, DeliveryStrategy.INLINE_COMPREHENSIVE)


class TestAgentTargetsParsing(unittest.TestCase):
    """Verify .agent-targets parsing for kebab-case key=value and legacy bare formats."""

    def test_agent_targets_should_parse_kebab_case_runtimes_when_decision_keys_present(self):
        # Given a .agent-targets file using kebab-case key=value entries
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            (repo_root / ".agent-targets").write_text(
                "# Target AI coding runtimes and decision engine configured by init.sh\n"
                "runtimes=cline,gemini\n"
                "decision-engine=openrouter\n"
                "decision-mode=system-one\n"
            )

            # When loading configured runtime targets
            targets = load_configured_targets(repo_root)

            # Then only normalized runtime targets are returned and decision keys are ignored
            self.assertEqual(targets, {"cline", "gemini"})

    def test_agent_targets_should_match_legacy_bare_targets_when_using_runtimes_key(self):
        # Given legacy bare .agent-targets files and equivalent key=value .agent-targets files
        cases = [
            ("cline\n", "runtimes=cline\ndecision-engine=off\ndecision-mode=off\n", {"cline"}),
            (
                "claude, gemini\n",
                "runtimes=claude, gemini\ndecision-engine=openrouter\ndecision-mode=system-one\n",
                {"claude", "gemini"},
            ),
        ]
        for legacy_content, kv_content, expected in cases:
            with tempfile.TemporaryDirectory() as legacy_tmp, tempfile.TemporaryDirectory() as kv_tmp:
                (Path(legacy_tmp) / ".agent-targets").write_text(legacy_content)
                (Path(kv_tmp) / ".agent-targets").write_text(kv_content)

                # When loading configured targets from both formats
                legacy_targets = load_configured_targets(Path(legacy_tmp))
                kv_targets = load_configured_targets(Path(kv_tmp))

                # Then both formats produce identical normalized target sets
                self.assertEqual(legacy_targets, expected)
                self.assertEqual(kv_targets, legacy_targets)

    def test_agent_targets_should_normalize_aliases_when_runtimes_key_uses_shorthand(self):
        # Given a key=value .agent-targets file with runtime aliases
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            (repo_root / ".agent-targets").write_text(
                "runtimes=copilot,codex\n"
                "decision-engine=local\n"
                "decision-mode=system-one\n"
            )

            # When loading configured targets
            targets = load_configured_targets(repo_root)

            # Then aliases resolve to canonical target names
            self.assertEqual(targets, {"github", "openai"})

    def test_agent_targets_should_return_none_when_runtimes_is_all_or_omitted_with_decision_keys(
        self,
    ):
        # Given .agent-targets files specifying runtimes=all or omitting runtimes=
        with tempfile.TemporaryDirectory() as all_tmp, tempfile.TemporaryDirectory() as omitted_tmp:
            (Path(all_tmp) / ".agent-targets").write_text(
                "runtimes=all\ndecision-engine=openrouter\ndecision-mode=system-one\n"
            )
            (Path(omitted_tmp) / ".agent-targets").write_text(
                "decision-engine=openrouter\ndecision-mode=system-one\n"
            )

            # When loading configured targets
            all_targets = load_configured_targets(Path(all_tmp))
            omitted_targets = load_configured_targets(Path(omitted_tmp))

            # Then both default to None (all targets) without error
            self.assertIsNone(all_targets)
            self.assertIsNone(omitted_targets)

    def test_agent_targets_should_raise_value_error_for_unknown_runtime_when_using_runtimes_key(
        self,
    ):
        # Given a key=value .agent-targets file with an invalid runtime name
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp)
            (repo_root / ".agent-targets").write_text(
                "runtimes=cline,bogus_runtime\n"
                "decision-engine=openrouter\n"
                "decision-mode=system-one\n"
            )

            # When loading configured targets
            # Then ValueError is raised naming the unknown runtime (not 'runtimes=cline')
            with self.assertRaises(ValueError) as ctx:
                load_configured_targets(repo_root)
            self.assertIn("bogus_runtime", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
