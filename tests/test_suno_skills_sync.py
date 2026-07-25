"""Skills ↔ server sync tests for the suno integration.

The whole point of composer is that skills teach an agent to drive the MCP
servers — so every tool name, parameter, model value, and example call in the
skill files must match the server's actual tool registry. These tests enforce
that.
"""
import json
import os
import re
import unittest

from helpers import REPO_ROOT, load_server

SKILL_DIR = os.path.join(REPO_ROOT, "skills", "suno")
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
REFERENCES = os.path.join(SKILL_DIR, "references")
STYLES_DIR = os.path.join(REFERENCES, "styles")

REQUIRED_SECTIONS = [
    "## Sound signature", "## Style field", "## Parameters",
    "## Lyric blueprint", "## Ready-to-run calls", "## Failure modes",
]
REQUIRED_REFERENCES = ["style-field.md", "lyrics-and-tags.md",
                       "models-and-limits.md"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def json_blocks(text):
    return [m.group(1) for m in
            re.finditer(r"```json\s*\n(.*?)```", text, re.DOTALL)]


class SunoSkillsSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = load_server("suno")
        cls.server = server
        cls.tools = {t["name"]: set(t["inputSchema"]["properties"])
                     for t in server.TOOLS}
        cls.packs = sorted(f for f in os.listdir(STYLES_DIR)
                           if f.endswith(".md"))
        cls.skill_text = read(SKILL_MD)

    def all_skill_files(self):
        paths = [SKILL_MD] + [os.path.join(REFERENCES, r)
                              for r in REQUIRED_REFERENCES]
        return paths + [os.path.join(STYLES_DIR, p) for p in self.packs]

    def infer_tool(self, args):
        if "idea" in args:
            return "generate_song_auto"
        if "clip_id" in args:
            return "extend_song"
        return "generate_song"

    def test_frontmatter(self):
        m = re.match(r"---\n(.*?)\n---\n", self.skill_text, re.DOTALL)
        self.assertIsNotNone(m, "SKILL.md missing frontmatter")
        self.assertIn("name: suno", m.group(1))
        self.assertIn("description:", m.group(1))

    def test_references_exist(self):
        for name in REQUIRED_REFERENCES:
            self.assertTrue(os.path.isfile(os.path.join(REFERENCES, name)),
                            "missing reference %s" % name)

    def test_packs_exist(self):
        self.assertGreaterEqual(len(self.packs), 6,
                                "expected the full style-pack library")

    def test_skill_table_matches_pack_files(self):
        listed = {os.path.basename(m) for m in
                  re.findall(r"`([\w./-]+\.md)`", self.skill_text)}
        on_disk = set(self.packs) | set(REQUIRED_REFERENCES)
        self.assertEqual(listed, on_disk,
                         "SKILL.md file table out of sync with disk")

    def test_every_tool_is_documented(self):
        for name in self.tools:
            self.assertIn(name, self.skill_text,
                          "SKILL.md never mentions the %s tool" % name)

    def test_no_invented_tool_names_anywhere(self):
        valid = set(self.tools)
        pattern = re.compile(r"`(\w+)`")
        # names that look like tools but belong to the other integration or to
        # prose are filtered by requiring the verb_noun shape we actually ship
        toolish = re.compile(r"^(generate|extend|write|get|check|list|play|stop)_\w+$")
        for path in self.all_skill_files():
            for token in pattern.findall(read(path)):
                if toolish.match(token):
                    self.assertIn(token, valid,
                                  "%s mentions unknown tool %r"
                                  % (os.path.basename(path), token))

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
                self.check_values(pack, i, tool, args)

    def check_values(self, pack, i, tool, args):
        where = "%s block %d" % (pack, i)
        model = args.get("model")
        if model is not None:
            self.assertIn(model, self.server.MODEL_LIMITS,
                          "%s uses unknown model %r" % (where, model))
        model = self.server._normalize_model(model)
        limits = self.server.MODEL_LIMITS[model]

        for field, kind in (("style", "style"), ("lyrics", "lyrics"),
                            ("title", "title")):
            value = args.get(field)
            if isinstance(value, str):
                self.assertLessEqual(
                    len(value), limits[kind],
                    "%s: %s is %d chars, over the %s budget of %d"
                    % (where, field, len(value), model, limits[kind]))
        if isinstance(args.get("idea"), str):
            self.assertLessEqual(len(args["idea"]),
                                 self.server.AUTO_PROMPT_LIMIT, where)
        for weight in ("style_weight", "weirdness", "audio_weight"):
            if weight in args:
                self.assertTrue(0 <= args[weight] <= 1,
                                "%s: %s out of range" % (where, weight))
        if "vocal_gender" in args:
            self.assertIn(args["vocal_gender"], ("m", "f"), where)
        if "max_takes" in args:
            self.assertTrue(1 <= args["max_takes"] <= 4, where)
        if tool == "generate_song":
            self.assertIn("style", args, "%s: generate_song needs a style" % where)
            if args.get("instrumental") is True:
                self.assertNotIn("lyrics", args,
                                 "%s: instrumental call carries lyrics" % where)
        if tool == "extend_song":
            self.assertIn("clip_id", args, where)
            steering = {"style", "lyrics", "title", "continue_at"} & set(args)
            if steering:
                # the server rejects partial overrides — examples must not
                # teach a shape that always errors
                for required in ("continue_at", "style", "title"):
                    self.assertIn(required, args,
                                  "%s: a steered extend needs %s"
                                  % (where, required))

    def test_documented_models_match_the_server(self):
        text = read(os.path.join(REFERENCES, "models-and-limits.md"))
        documented = set(re.findall(r"`(V[\w_]+)`", text))
        self.assertEqual(documented, set(self.server.MODEL_LIMITS),
                         "models-and-limits.md out of sync with MODEL_LIMITS")

    def test_documented_budgets_match_the_server(self):
        text = read(os.path.join(REFERENCES, "models-and-limits.md"))
        for model, limits in self.server.MODEL_LIMITS.items():
            row = re.search(r"\| `%s` \| ([\d/ ]+) \|" % re.escape(model), text)
            self.assertIsNotNone(row, "no budget row for %s" % model)
            numbers = [int(n) for n in row.group(1).split("/")]
            self.assertEqual(numbers, [limits["lyrics"], limits["style"],
                                       limits["title"]],
                             "%s budgets disagree with the server" % model)
        self.assertIn(str(self.server.AUTO_PROMPT_LIMIT), text)

    def test_env_names_documented_in_example(self):
        example = read(os.path.join(REPO_ROOT, ".env.example"))
        for name in ("suno_api_key", "suno_base_url"):
            self.assertIn(name, example, "%s missing from .env.example" % name)

    def test_server_registered_in_mcp_json(self):
        config = json.loads(read(os.path.join(REPO_ROOT, ".mcp.json")))
        entry = config["mcpServers"]["suno"]
        path = entry["args"][0].replace("${workspaceFolder}/", "")
        self.assertTrue(os.path.isfile(os.path.join(REPO_ROOT, path)),
                        "the .mcp.json path for suno does not exist: %s" % path)


if __name__ == "__main__":
    unittest.main()
