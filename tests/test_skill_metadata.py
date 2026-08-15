import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SkillMetadataTests(unittest.TestCase):
    def test_frontmatter_has_only_supported_keys(self) -> None:
        content = (ROOT / "skills/codex-upkeep/SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---\n"))
        frontmatter = content.split("---\n", 2)[1]
        keys = {
            line.split(":", 1)[0].strip()
            for line in frontmatter.splitlines()
            if line.strip() and not line.startswith(" ")
        }
        self.assertEqual(keys, {"name", "description"})
        self.assertIn("name: codex-upkeep", frontmatter)

    def test_openai_prompt_mentions_skill(self) -> None:
        content = (ROOT / "skills/codex-upkeep/agents/openai.yaml").read_text(encoding="utf-8")
        self.assertIn("$codex-upkeep", content)


if __name__ == "__main__":
    unittest.main()
