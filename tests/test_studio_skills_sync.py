"""Cross-integration sync tests for the studio skill.

studio has no server of its own — it orchestrates the others. So the thing to
enforce is that every tool, model, and parameter it names actually exists in
*some* composer server, and that its example calls validate against the real
schema of whichever server owns them.
"""
import json
import os
import re
import unittest

from helpers import REPO_ROOT, load_server

SKILL_MD = os.path.join(REPO_ROOT, "skills", "studio", "SKILL.md")
SERVER_DIRS = {"suno": "suno", "ace-music": "ace_music",
               "elevenlabs-music": "elevenlabs_music",
               "replicate": "replicate", "mixdesk": "mixdesk"}


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def json_blocks(text):
    return [m.group(1) for m in
            re.finditer(r"```json\s*\n(.*?)```", text, re.DOTALL)]


class StudioSkillsSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servers = {name: load_server(d) for name, d in SERVER_DIRS.items()}
        cls.text = read(SKILL_MD)
        # tool name -> (server name, inputSchema); a name shared by two servers
        # resolves to the first, which is fine for existence checks
        cls.tools = {}
        cls.params = set()
        for name, server in cls.servers.items():
            for tool in server.TOOLS:
                cls.tools.setdefault(tool["name"], (name, tool["inputSchema"]))
                cls.params.update(tool["inputSchema"]["properties"])
                for spec in tool["inputSchema"]["properties"].values():
                    items = spec.get("items") or {}
                    cls.params.update(items.get("properties", {}))

    def test_frontmatter(self):
        m = re.match(r"---\n(.*?)\n---\n", self.text, re.DOTALL)
        self.assertIsNotNone(m)
        self.assertIn("name: studio", m.group(1))
        self.assertIn("description:", m.group(1))

    def test_every_named_server_exists(self):
        for name in SERVER_DIRS:
            self.assertIn("`%s`" % name, self.text,
                          "studio never mentions the %s server" % name)
        config = json.loads(read(os.path.join(REPO_ROOT, ".mcp.json")))
        for name in SERVER_DIRS:
            self.assertIn(name, config["mcpServers"],
                          "%s is not registered in .mcp.json" % name)

    def test_every_tool_it_names_exists_somewhere(self):
        """The whole risk of a cross-integration skill: inventing a tool."""
        valid = set(self.tools) | self.params
        toolish = re.compile(
            r"^(generate|analyze|match|mix|crossfade|loop|master|convert|list|"
            r"play|stop|extend|separate|continue|run|get|plan|write)_\w+$")
        found = set()
        for token in re.findall(r"`(\w+)`", self.text):
            if toolish.match(token):
                self.assertIn(token, valid,
                              "studio names %r, which no server provides"
                              % token)
                if token in self.tools:
                    found.add(token)
        # a pipeline skill that names no real tools would pass vacuously
        self.assertGreater(len(found), 8, "suspiciously few real tools cited")

    def test_replicate_models_it_names_are_real(self):
        registry = self.servers["replicate"].MODELS
        for token in re.findall(r"`([a-z][\w-]*)`", self.text):
            if token in ("ace-step", "yue", "stable-audio", "musicgen",
                         "riffusion", "minimax-music"):
                self.assertIn(token, registry,
                              "studio names Replicate model %r, which is not "
                              "in the registry" % token)

    def test_example_calls_validate_against_the_owning_server(self):
        for i, block in enumerate(json_blocks(self.text)):
            try:
                args = json.loads(block)
            except ValueError as e:
                self.fail("block %d invalid JSON: %s" % (i, e))
            # every example in studio is a mixdesk mix or a loop
            tool = "mix_tracks" if "layers" in args else "loop_section"
            owner, schema = self.tools[tool]
            self.assertEqual(owner, "mixdesk")
            unknown = set(args) - set(schema["properties"])
            self.assertFalse(unknown, "block %d uses %s not in %s"
                             % (i, sorted(unknown), tool))
            for required in schema["required"]:
                self.assertIn(required, args)
            if tool == "mix_tracks":
                layer_schema = schema["properties"]["layers"]["items"][
                    "properties"]
                for layer in args["layers"]:
                    unknown = set(layer) - set(layer_schema)
                    self.assertFalse(unknown, "block %d layer uses %s"
                                     % (i, sorted(unknown)))
                    self.assertIn("path", layer)
                if "target_key" in args:
                    # must parse with mixdesk's own key parser
                    self.servers["mixdesk"].parse_key(args["target_key"])

    def test_licence_claims_match_the_replicate_registry(self):
        registry = self.servers["replicate"].MODELS
        self.assertIn("CC BY-NC", registry["musicgen"]["license"])
        self.assertIn("CC BY-NC", self.text,
                      "studio must warn that MusicGen weights are "
                      "non-commercial")
        for name in ("ace-step", "yue"):
            self.assertIn("Apache 2.0", registry[name]["license"])
        self.assertIn("Apache 2.0", self.text)

    def test_stem_alignment_guidance_is_stated_both_ways(self):
        """Getting align backwards silently ruins a stem mix."""
        self.assertIn("align: false", self.text)
        self.assertIn("align: true", self.text)

    def test_dependency_and_speed_caveats_are_stated(self):
        for needle in ("ffmpeg", "WAV", "wait: false"):
            self.assertIn(needle, self.text, needle)

    def test_every_skill_directory_has_frontmatter(self):
        """Cheap guard over the whole skills tree."""
        skills_dir = os.path.join(REPO_ROOT, "skills")
        for name in sorted(os.listdir(skills_dir)):
            path = os.path.join(skills_dir, name, "SKILL.md")
            if not os.path.isfile(path):
                continue
            m = re.match(r"---\n(.*?)\n---\n", read(path), re.DOTALL)
            self.assertIsNotNone(m, "%s has no frontmatter" % name)
            self.assertIn("name: %s" % name, m.group(1),
                          "%s frontmatter name does not match its directory"
                          % name)


if __name__ == "__main__":
    unittest.main()
