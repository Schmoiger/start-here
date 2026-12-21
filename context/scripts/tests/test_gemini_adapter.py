import re
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from context.scripts.generators.adapters.core.loader import load_canonical_context
from context.scripts.generators.adapters.core.models import CanonicalAgent, CanonicalRule
from context.scripts.generators.adapters.gemini.generator import (
    generate_gemini_md,
    generate_rules,
    generate_skills,
)


class TestGeminiAdapter(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.context = {
            "agents": {
                "test-agent": CanonicalAgent(
                    name="test-agent",
                    description="A test agent",
                    model="gemini-test",
                    mcp_tools=["test-tool"],
                    standards=["test-standard"],
                    rules=["test-rule"],
                )
            },
            "workflows": {},
        }
        self.output_dir = Path(self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_generate_skills(self):
        generate_skills(self.context, self.output_dir)

        skill_dir = self.output_dir / ".agents" / "skills" / "test-agent"
        self.assertTrue(skill_dir.exists())

        skill_file = skill_dir / "SKILL.md"
        self.assertTrue(skill_file.exists())

        content = skill_file.read_text()
        self.assertTrue(content.startswith("---\n"))

        frontmatter = yaml.safe_load(content.split("---", 2)[1])
        self.assertEqual(frontmatter["name"], "test-agent")
        self.assertEqual(frontmatter["description"], "A test agent")
        self.assertIn("Auto-generated", content)

    def test_generate_skills_escapes_colon_in_description(self):
        """Descriptions containing ': ' must stay a single YAML scalar."""
        self.context["agents"][
            "test-agent"
        ].description = "Two modes — (1) staging: deploy; (2) production: validate"

        generate_skills(self.context, self.output_dir)

        skill_file = self.output_dir / ".agents" / "skills" / "test-agent" / "SKILL.md"
        frontmatter = yaml.safe_load(skill_file.read_text().split("---", 2)[1])
        self.assertEqual(
            frontmatter["description"],
            "Two modes — (1) staging: deploy; (2) production: validate",
        )

    def test_generate_gemini_md(self):
        generate_gemini_md(self.context, self.output_dir)

        gemini_md_path = self.output_dir / "GEMINI.md"
        self.assertTrue(gemini_md_path.exists())

        content = gemini_md_path.read_text()
        self.assertIn("Auto-generated", content)
        self.assertIn("@AGENTS.md", content)
        self.assertIn("replace_file_content", content)

    def test_generate_gemini_md_includes_always_apply_rules(self):
        self.context["rules"] = {
            "always-on": CanonicalRule(name="always-on", alwaysApply=True, body="- X"),
            "scoped-only": CanonicalRule(name="scoped-only", alwaysApply=False, body="- Y"),
        }
        generate_gemini_md(self.context, self.output_dir)

        content = (self.output_dir / "GEMINI.md").read_text()
        self.assertIn("## Always-Apply Rules", content)
        self.assertIn("@context/rules/always-on.md", content)
        self.assertNotIn("scoped-only.md", content)

    def test_models_yaml_should_map_google_tiers_to_cost_conscious_models_when_loaded(self):
        # Given the canonical context/models.yaml configuration
        repo_root = Path(__file__).resolve().parents[3]
        models_yaml_path = repo_root / "context" / "models.yaml"

        # When the Google provider mappings for small, medium, and large tiers are loaded
        models_config = yaml.safe_load(models_yaml_path.read_text())
        tiers = models_config["tiers"]
        actual_google_tiers = {
            tier_name: (
                tiers[tier_name]["providers"]["google"]["family"],
                tiers[tier_name]["providers"]["google"]["runtime_alias"],
                tiers[tier_name].get("effort"),
            )
            for tier_name in ("small", "medium", "large", "max")
        }

        # Then small/medium/large map to hydrogen (low/medium/high) and max maps to neon (medium)
        self.assertEqual(
            actual_google_tiers,
            {
                "small": ("hydrogen", "gemini-hydrogen", "low"),
                "medium": ("hydrogen", "gemini-hydrogen", "medium"),
                "large": ("hydrogen", "gemini-hydrogen", "high"),
                "max": ("neon", "gemini-neon", "medium"),
            },
        )

    def test_gemini_projection_should_reflect_updated_google_tier_mappings_and_remain_valid_when_generated(
        self,
    ):
        # Given a workspace seeded with canonical context and models.yaml
        repo_root = Path(__file__).resolve().parents[3]
        canonical_context_dir = repo_root / "context"
        staged_context_dir = self.output_dir / "context"
        staged_context_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            canonical_context_dir / "models.yaml",
            staged_context_dir / "models.yaml",
        )
        canonical_context = load_canonical_context(str(canonical_context_dir))

        # When GEMINI.md and .agents/skills/ are generated for Antigravity
        generate_gemini_md(canonical_context, self.output_dir)
        generate_skills(canonical_context, self.output_dir)

        # Then GEMINI.md preserves @AGENTS.md and projects the updated Google tier aliases
        gemini_md_path = self.output_dir / "GEMINI.md"
        self.assertTrue(gemini_md_path.is_file())
        gemini_content = gemini_md_path.read_text()
        self.assertIn("@AGENTS.md", gemini_content)
        self.assertIn("## Model Mappings", gemini_content)

        projected_tiers = {
            tier: (alias, effort)
            for tier, alias, effort in re.findall(
                r"^- `(\w+)` -> `([^`]+)` \(effort: (\w+)\)$",
                gemini_content,
                flags=re.MULTILINE,
            )
        }
        self.assertEqual(
            {tier: projected_tiers.get(tier) for tier in ("small", "medium", "large", "max")},
            {
                "small": ("gemini-hydrogen", "low"),
                "medium": ("gemini-hydrogen", "medium"),
                "large": ("gemini-hydrogen", "high"),
                "max": ("gemini-neon", "medium"),
            },
        )
        self.assertNotIn("- `medium` -> `gemini-pro`", gemini_content)
        self.assertNotIn("- `large` -> `gemini-pro`", gemini_content)

        # And every generated .agents/skills/*/SKILL.md has valid frontmatter and no stale gemini-pro
        skill_files = sorted((self.output_dir / ".agents" / "skills").glob("*/SKILL.md"))
        self.assertGreaterEqual(len(skill_files), len(canonical_context["agents"]))
        for skill_file in skill_files:
            skill_text = skill_file.read_text()
            self.assertTrue(
                skill_text.startswith("---\n"),
                f"Missing YAML frontmatter start in {skill_file}",
            )
            frontmatter = yaml.safe_load(skill_text.split("---", 2)[1])
            self.assertIsInstance(frontmatter, dict)
            self.assertTrue(frontmatter.get("name"), f"Missing name in {skill_file}")
            self.assertTrue(
                frontmatter.get("description"),
                f"Missing description in {skill_file}",
            )
            self.assertIsNone(
                re.search(r"\bgemini-pro\b(?!-thinking)", skill_text),
                f"Stale gemini-pro reference found in {skill_file}",
            )

    def test_generate_rules_sets_antigravity_triggers_and_preserves_body(self):
        self.context["rules"] = {
            "bash-environment": CanonicalRule(
                name="bash-environment",
                description="Shell safety rules",
                alwaysApply=True,
                globs=[],
                body="# Bash Environment\n\nNever chain git commands.",
            ),
            "python-environment": CanonicalRule(
                name="python-environment",
                description="Python tooling rules",
                alwaysApply=False,
                globs=["**/*.py"],
                body="# Python Environment\n\nUse uv run.",
            ),
        }

        generate_rules(self.context, self.output_dir)

        always_path = self.output_dir / ".agents" / "rules" / "bash-environment.md"
        scoped_path = self.output_dir / ".agents" / "rules" / "python-environment.md"
        self.assertTrue(always_path.is_file())
        self.assertTrue(scoped_path.is_file())

        always_text = always_path.read_text()
        always_fm = yaml.safe_load(always_text.split("---", 2)[1])
        self.assertEqual(always_fm["trigger"], "always_on")
        self.assertEqual(always_fm["description"], "Shell safety rules")
        self.assertNotIn("globs", always_fm)
        self.assertIn("Auto-generated", always_text)
        self.assertIn("Never chain git commands.", always_text)

        scoped_text = scoped_path.read_text()
        scoped_fm = yaml.safe_load(scoped_text.split("---", 2)[1])
        self.assertEqual(scoped_fm["trigger"], "model_decision")
        self.assertNotIn("globs", scoped_fm)
        self.assertIn("Use uv run.", scoped_text)


if __name__ == "__main__":
    unittest.main()
