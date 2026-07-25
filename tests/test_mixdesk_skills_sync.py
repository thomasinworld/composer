"""Skills ↔ server sync tests for the mixdesk integration."""
import json
import os
import re
import unittest

from helpers import REPO_ROOT, load_server

SKILL_DIR = os.path.join(REPO_ROOT, "skills", "mixdesk")
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
REFERENCES = os.path.join(SKILL_DIR, "references")
REQUIRED_REFERENCES = ["mixing-math.md"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def json_blocks(text):
    return [m.group(1) for m in
            re.finditer(r"```json\s*\n(.*?)```", text, re.DOTALL)]


class MixdeskSkillsSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server("mixdesk")
        cls.tools = {t["name"]: t["inputSchema"] for t in cls.server.TOOLS}
        cls.skill_text = read(SKILL_MD)

    def skill_files(self):
        return [SKILL_MD] + [os.path.join(REFERENCES, r)
                             for r in REQUIRED_REFERENCES]

    def infer_tool(self, args):
        if "layers" in args:
            return "mix_tracks"
        if "from_path" in args:
            return "crossfade_tracks"
        if "repeats" in args:
            return "loop_section"
        if "paths" in args:
            return "match_tracks"
        return "analyze_track"

    def test_frontmatter(self):
        m = re.match(r"---\n(.*?)\n---\n", self.skill_text, re.DOTALL)
        self.assertIsNotNone(m, "SKILL.md missing frontmatter")
        self.assertIn("name: mixdesk", m.group(1))
        self.assertIn("description:", m.group(1))

    def test_references_exist_and_are_linked(self):
        listed = {os.path.basename(x) for x in
                  re.findall(r"`([\w./-]+\.md)`", self.skill_text)}
        for name in REQUIRED_REFERENCES:
            self.assertTrue(os.path.isfile(os.path.join(REFERENCES, name)),
                            "missing reference %s" % name)
            self.assertIn(name, listed,
                          "SKILL.md never points at %s" % name)

    def test_every_tool_is_documented(self):
        for name in self.tools:
            self.assertIn(name, self.skill_text,
                          "SKILL.md never mentions the %s tool" % name)

    def env_names(self):
        """Config names the server actually reads, straight from the source."""
        source = read(os.path.join(REPO_ROOT, "src", "mixdesk", "server.py"))
        return set(re.findall(r'_env\("(\w+)"', source))

    def known_names(self):
        """Every tool name, parameter name (nested included), and env name."""
        names = set(self.tools) | self.env_names()
        for schema in self.tools.values():
            for param, spec in schema["properties"].items():
                names.add(param)
                items = spec.get("items") or {}
                names.update(items.get("properties", {}))
        return names

    def test_no_invented_tool_names(self):
        # `crossfade_ms` is a parameter, not a tool, so match against the union
        # rather than tool names alone — the point is to catch a skill that
        # invents `separate_stems`, not to ban legitimate parameter mentions
        valid = self.known_names()
        toolish = re.compile(r"^(analyze|match|mix|crossfade|loop|master|"
                             r"convert|list|separate|extract)_\w+$")
        for path in self.skill_files():
            for token in re.findall(r"`(\w+)`", read(path)):
                if toolish.match(token):
                    self.assertIn(token, valid,
                                  "%s mentions unknown tool or parameter %r"
                                  % (os.path.basename(path), token))

    def test_json_examples_match_the_schemas(self):
        blocks = json_blocks(self.skill_text)
        self.assertGreaterEqual(len(blocks), 4,
                                "SKILL.md should carry ready-to-run recipes")
        for i, block in enumerate(blocks):
            try:
                args = json.loads(block)
            except ValueError as e:
                self.fail("SKILL.md JSON block %d invalid: %s" % (i, e))
            tool = self.infer_tool(args)
            schema = self.tools[tool]
            unknown = set(args) - set(schema["properties"])
            self.assertFalse(unknown, "block %d uses params %s not in %s"
                             % (i, sorted(unknown), tool))
            for required in schema["required"]:
                self.assertIn(required, args,
                              "block %d omits required %s of %s"
                              % (i, required, tool))
            if tool == "mix_tracks":
                self.check_layers(i, args["layers"], schema)

    def check_layers(self, i, layers, schema):
        layer_schema = schema["properties"]["layers"]["items"]["properties"]
        for layer in layers:
            self.assertIsInstance(layer, dict)
            unknown = set(layer) - set(layer_schema)
            self.assertFalse(unknown, "block %d layer uses %s not in the "
                                      "layer schema" % (i, sorted(unknown)))
            self.assertIn("path", layer)

    def test_documented_ranges_match_the_validators(self):
        """The skill quotes concrete limits; they have to be the real ones."""
        text = read(os.path.join(REFERENCES, "mixing-math.md")) + self.skill_text
        # WSOLA's usable stretch window, quoted in both files
        self.assertIn("0.75", text)
        self.assertIn("1.34", text)
        for value in ("-14", "-9", "-23"):
            self.assertIn(value, self.skill_text,
                          "%s LUFS reference target missing" % value)
        # the +/-3 semitone formant warning is generated by the server
        self.assertIn("formant", text)
        source = read(os.path.join(REPO_ROOT, "src", "mixdesk", "server.py"))
        self.assertIn("0.75 <= candidate <= 1.34", source)
        self.assertIn("formant", source)

    def test_default_loudness_target_agrees(self):
        """-14 LUFS is quoted in the skill; it must be the server default."""
        self.assertIn("-14 is the streaming", self.tools["mix_tracks"]
                      ["properties"]["target_lufs"]["description"])
        self.assertIn("-14", self.skill_text)

    def test_dependency_story_is_stated(self):
        """Users must not be told mp3 works with no dependencies."""
        self.assertIn("ffmpeg", self.skill_text)
        self.assertIn("WAV", self.skill_text)

    def test_server_registered_in_mcp_json(self):
        config = json.loads(read(os.path.join(REPO_ROOT, ".mcp.json")))
        entry = config["mcpServers"]["mixdesk"]
        path = entry["args"][0].replace("${workspaceFolder}/", "")
        self.assertTrue(os.path.isfile(os.path.join(REPO_ROOT, path)),
                        "the .mcp.json path for mixdesk does not exist: %s"
                        % path)


if __name__ == "__main__":
    unittest.main()
