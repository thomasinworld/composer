"""Skills ↔ server sync tests for the replicate integration.

The registry is the thing most likely to drift: the skill quotes model names
and licences in a table, and those have to be the ones the server ships.
"""
import json
import os
import re
import unittest

from helpers import REPO_ROOT, load_server

SKILL_MD = os.path.join(REPO_ROOT, "skills", "replicate", "SKILL.md")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def json_blocks(text):
    return [m.group(1) for m in
            re.finditer(r"```json\s*\n(.*?)```", text, re.DOTALL)]


class ReplicateSkillsSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server("replicate")
        cls.tools = {t["name"]: t["inputSchema"] for t in cls.server.TOOLS}
        cls.text = read(SKILL_MD)

    def infer_tool(self, args):
        if "stems" in args or ("path" in args and "format" in args):
            return "separate_stems"
        if "melody_path" in args:
            return "continue_melody"
        if "inputs" in args:
            return "run_model"
        if "path" in args:
            return "separate_stems"
        return "generate_music"

    def test_frontmatter(self):
        m = re.match(r"---\n(.*?)\n---\n", self.text, re.DOTALL)
        self.assertIsNotNone(m)
        self.assertIn("name: replicate", m.group(1))
        self.assertIn("description:", m.group(1))

    def test_every_tool_is_documented(self):
        for name in self.tools:
            self.assertIn(name, self.text,
                          "SKILL.md never mentions %s" % name)

    def test_every_curated_model_is_documented(self):
        for name in self.server.MODELS:
            self.assertIn(name, self.text,
                          "SKILL.md never mentions the %s model" % name)

    def test_no_invented_models(self):
        """A model table entry that isn't in the registry would be a lie."""
        # scope to the model table specifically — the tools table above it also
        # has backticked names in its first column
        section = self.text.split("| Model | Licence |", 1)
        self.assertEqual(len(section), 2, "no model table found in SKILL.md")
        table = re.findall(r"^\| `([\w.-]+)` \|",
                           section[1].split("\n\n", 1)[0], re.MULTILINE)
        self.assertTrue(table, "model table has no rows")
        for name in table:
            self.assertIn(name, self.server.MODELS,
                          "SKILL.md lists unknown model %r" % name)

    def test_licences_agree_with_the_registry(self):
        """MusicGen being non-commercial is the fact that matters most."""
        for name, entry in self.server.MODELS.items():
            if "CC BY-NC" in entry["license"]:
                self.assertIn("CC BY-NC", self.text,
                              "%s is non-commercial but the skill never says "
                              "so" % name)
            if "Apache 2.0" in entry["license"]:
                self.assertIn("Apache 2.0", self.text)

    def test_stem_names_agree(self):
        for stem in ("vocals", "drums", "bass", "other"):
            self.assertIn(stem, self.server.STEM_NAMES)
            self.assertIn(stem, self.text)

    def test_no_invented_tool_names(self):
        valid = set(self.tools)
        for schema in self.tools.values():
            valid.update(schema["properties"])
        valid.update(re.findall(
            r'_env\("(\w+)"',
            read(os.path.join(REPO_ROOT, "src", "replicate", "server.py"))))
        toolish = re.compile(r"^(generate|separate|continue|run|get|list|play|"
                             r"stop)_\w+$")
        for token in re.findall(r"`(\w+)`", self.text):
            if toolish.match(token):
                self.assertIn(token, valid,
                              "SKILL.md mentions unknown %r" % token)

    def test_json_examples_match_the_schemas(self):
        blocks = json_blocks(self.text)
        self.assertGreaterEqual(len(blocks), 5)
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
            if "model" in args and tool == "generate_music":
                self.assertIn(args["model"], self.server.MODELS,
                              "block %d uses unknown model" % i)
            if "stems" in args:
                for stem in args["stems"]:
                    self.assertIn(stem, self.server.STEM_NAMES, i)
            if "format" in args:
                self.assertIn(args["format"], ("mp3", "wav", "flac"), i)
            if "seconds" in args:
                self.assertTrue(1 <= args["seconds"] <= 600, i)

    def test_lyrics_claims_match_the_registry(self):
        """The skill says which models take lyrics; the mapping must agree."""
        for name, entry in self.server.MODELS.items():
            if entry.get("lyrics_field"):
                continue
            # a model without a lyrics field must not be offered lyrics in any
            # example call
            for block in json_blocks(self.text):
                args = json.loads(block)
                if args.get("model") == name:
                    self.assertNotIn("lyrics", args,
                                     "%s takes no lyrics" % name)

    def test_align_false_guidance_is_present(self):
        """Stems share a grid; re-aligning them pulls them apart."""
        self.assertIn("align: false", self.text)

    def test_env_names_documented_in_example(self):
        example = read(os.path.join(REPO_ROOT, ".env.example"))
        for name in ("replicate_api_token",):
            self.assertIn(name, example)

    def test_server_registered_in_mcp_json(self):
        config = json.loads(read(os.path.join(REPO_ROOT, ".mcp.json")))
        entry = config["mcpServers"]["replicate"]
        path = entry["args"][0].replace("${workspaceFolder}/", "")
        self.assertTrue(os.path.isfile(os.path.join(REPO_ROOT, path)))


if __name__ == "__main__":
    unittest.main()
