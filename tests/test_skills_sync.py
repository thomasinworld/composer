"""Skills ↔ server sync tests.

The whole point of composer is that skills teach an agent to drive the MCP
servers — so every tool name, parameter, and example call in the skill files
must match the server's actual tool registry. These tests enforce that.
"""
import json
import os
import re
import unittest

from helpers import REPO_ROOT, load_server

SKILL_DIR = os.path.join(REPO_ROOT, "skills", "ace-music")
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
STYLES_DIR = os.path.join(SKILL_DIR, "references", "styles")

REQUIRED_SECTIONS = [
    "## Sound signature", "## Parameters", "## Caption formula",
    "## Vocabulary bank", "## Lyric blueprint", "## Ready-to-run calls",
    "## Failure modes",
]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def json_blocks(text):
    return [m.group(1) for m in
            re.finditer(r"```json\s*\n(.*?)```", text, re.DOTALL)]


class SkillsSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = load_server()
        cls.tools = {t["name"]: set(t["inputSchema"]["properties"])
                     for t in server.TOOLS}
        cls.packs = sorted(
            f for f in os.listdir(STYLES_DIR) if f.endswith(".md"))
        cls.skill_text = read(SKILL_MD)

    def infer_tool(self, args):
        return "generate_song_auto" if "idea" in args else "generate_song"

    def test_packs_exist(self):
        self.assertGreaterEqual(len(self.packs), 10,
                                "expected the full style-pack library")

    def test_skill_table_matches_pack_files(self):
        listed = set(re.findall(r"`([\w-]+\.md)`", self.skill_text))
        on_disk = set(self.packs)
        self.assertEqual(listed, on_disk,
                         "SKILL.md style-pack table out of sync with disk")

    def test_no_invented_tool_names_anywhere(self):
        valid = set(self.tools)
        for path in [SKILL_MD] + [os.path.join(STYLES_DIR, p) for p in self.packs]:
            for name in re.findall(r"\b(generate_\w+|list_songs|play_song|"
                                   r"stop_playback)\b", read(path)):
                self.assertIn(name, valid,
                              "%s mentions unknown tool %r" % (path, name))

    def test_every_pack_has_required_sections(self):
        for pack in self.packs:
            text = read(os.path.join(STYLES_DIR, pack))
            for section in REQUIRED_SECTIONS:
                self.assertIn(section, text,
                              "%s missing section %r" % (pack, section))

    def test_pack_json_examples_are_valid_and_in_sync(self):
        for pack in self.packs:
            text = read(os.path.join(STYLES_DIR, pack))
            blocks = json_blocks(text)
            self.assertGreaterEqual(
                len(blocks), 3, "%s should have 3 ready-to-run calls" % pack)
            for i, block in enumerate(blocks):
                try:
                    args = json.loads(block)
                except ValueError as e:
                    self.fail("%s JSON block %d invalid: %s" % (pack, i, e))
                self.assertIsInstance(args, dict)
                tool = self.infer_tool(args)
                unknown = set(args) - self.tools[tool]
                self.assertFalse(
                    unknown,
                    "%s block %d uses params %s not in %s schema"
                    % (pack, i, sorted(unknown), tool))
                if isinstance(args.get("duration"), (int, float)):
                    self.assertTrue(10 <= args["duration"] <= 600,
                                    "%s block %d duration out of range" % (pack, i))
                if isinstance(args.get("bpm"), (int, float)):
                    self.assertTrue(30 <= args["bpm"] <= 300,
                                    "%s block %d bpm out of range" % (pack, i))

    def test_skill_frontmatter(self):
        m = re.match(r"---\n(.*?)\n---\n", self.skill_text, re.DOTALL)
        self.assertIsNotNone(m, "SKILL.md missing frontmatter")
        self.assertIn("name: ace-music", m.group(1))
        self.assertIn("description:", m.group(1))

    def test_no_env_values_committed(self):
        """No real-looking secrets in tracked text files."""
        example = read(os.path.join(REPO_ROOT, ".env.example"))
        for line in example.splitlines():
            line = line.strip()
            if line.startswith("#") or not line or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if "key" in key.lower() or "secret" in key.lower():
                self.assertEqual(value.strip(), "",
                                 ".env.example must not contain a real value")
        self.assertFalse(os.path.exists(os.path.join(REPO_ROOT, ".env")) and
                         self._env_is_tracked(), ".env must never be tracked")

    @staticmethod
    def _env_is_tracked():
        import subprocess
        out = subprocess.run(["git", "ls-files", ".env"], cwd=REPO_ROOT,
                             capture_output=True, text=True)
        return bool(out.stdout.strip())


if __name__ == "__main__":
    unittest.main()
