"""Skills ↔ server sync tests for the elevenlabs-music integration."""
import json
import os
import re
import unittest

from helpers import REPO_ROOT, load_server

SKILL_MD = os.path.join(REPO_ROOT, "skills", "elevenlabs-music", "SKILL.md")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def json_blocks(text):
    return [m.group(1) for m in
            re.finditer(r"```json\s*\n(.*?)```", text, re.DOTALL)]


class ElevenSkillsSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server("elevenlabs_music")
        cls.tools = {t["name"]: t["inputSchema"] for t in cls.server.TOOLS}
        cls.text = read(SKILL_MD)

    def infer_tool(self, args):
        if "composition_plan" in args:
            return "generate_from_plan"
        if "prompt_influence" in args or "loop" in args:
            return "generate_sound"
        if "filename" not in args and "prompt" in args:
            return "plan_song"
        return "generate_song"

    def test_frontmatter(self):
        m = re.match(r"---\n(.*?)\n---\n", self.text, re.DOTALL)
        self.assertIsNotNone(m)
        self.assertIn("name: elevenlabs-music", m.group(1))
        self.assertIn("description:", m.group(1))

    def test_every_tool_is_documented(self):
        for name in self.tools:
            self.assertIn(name, self.text,
                          "SKILL.md never mentions %s" % name)

    def test_no_invented_tool_names(self):
        valid = set(self.tools)
        for schema in self.tools.values():
            valid.update(schema["properties"])
        valid.update(re.findall(r'_env\("(\w+)"',
                                read(os.path.join(REPO_ROOT, "src",
                                                  "elevenlabs_music",
                                                  "server.py"))))
        toolish = re.compile(r"^(generate|plan|list|play|stop)_\w+$")
        for token in re.findall(r"`(\w+)`", self.text):
            if toolish.match(token):
                self.assertIn(token, valid,
                              "SKILL.md mentions unknown %r" % token)

    def test_json_examples_match_the_schemas(self):
        blocks = json_blocks(self.text)
        self.assertGreaterEqual(len(blocks), 3)
        for i, block in enumerate(blocks):
            try:
                args = json.loads(block)
            except ValueError as e:
                self.fail("block %d invalid JSON: %s" % (i, e))
            tool = self.infer_tool(args)
            schema = self.tools[tool]
            unknown = set(args) - set(schema["properties"])
            self.assertFalse(unknown, "block %d uses %s not in %s"
                             % (i, sorted(unknown), tool))
            for required in schema["required"]:
                self.assertIn(required, args, "block %d omits %s of %s"
                              % (i, required, tool))
            self.check_ranges(i, args)

    def check_ranges(self, i, args):
        where = "block %d" % i
        if "seconds" in args:
            # generate_sound caps at 30s; music at 600
            limit = 30 if "prompt_influence" in args or "loop" in args else 600
            self.assertTrue(0.5 <= args["seconds"] <= limit, where)
        if "length_ms" in args:
            self.assertTrue(self.server.MIN_MS <= args["length_ms"]
                            <= self.server.MAX_MS, where)
        if "prompt_influence" in args:
            self.assertTrue(0 <= args["prompt_influence"] <= 1, where)
        if "filename" in args:
            ext = os.path.splitext(args["filename"])[1].lstrip(".").lower()
            self.assertIn(ext, self.server.SUPPORTED_FORMATS, where)

    def test_documented_bounds_match_the_server(self):
        self.assertIn(str(int(self.server.MIN_MS / 1000)), self.text)
        self.assertIn(str(int(self.server.MAX_MS / 1000)), self.text)
        self.assertIn(str(self.server.MIN_MS), self.text)
        self.assertIn(str(self.server.MAX_MS), self.text)

    def test_prose_not_tags_is_stated(self):
        """The single most important prompting fact for this model."""
        self.assertIn("prose", self.text.lower())
        self.assertIn("not tags", self.text.lower())

    def test_commercial_licensing_is_stated(self):
        self.assertIn("commercial", self.text.lower())

    def test_env_names_documented_in_example(self):
        example = read(os.path.join(REPO_ROOT, ".env.example"))
        for name in ("elevenlabs_api_key", "elevenlabs_base_url"):
            self.assertIn(name, example)

    def test_server_registered_in_mcp_json(self):
        config = json.loads(read(os.path.join(REPO_ROOT, ".mcp.json")))
        entry = config["mcpServers"]["elevenlabs-music"]
        path = entry["args"][0].replace("${workspaceFolder}/", "")
        self.assertTrue(os.path.isfile(os.path.join(REPO_ROOT, path)))


if __name__ == "__main__":
    unittest.main()
