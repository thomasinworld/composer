"""Protocol tests: spawn the real replicate server over stdio and speak MCP to it.

These run without an API key on purpose — they verify framing, handshake, error
contracts, and stdout purity, and every case fails before any network I/O.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from helpers import REPO_ROOT

SERVER = os.path.join(REPO_ROOT, "src", 'replicate', "server.py")
TOOL_NAMES = {"generate_music", "separate_stems", "continue_melody",
              "run_model", "get_prediction", "list_models",
              "list_songs", "play_song", "stop_playback"}
KEY_ENV = 'replicate_api_token'


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def talk(self, messages):
        """Send raw lines to a fresh server; return parsed stdout lines."""
        env = dict(os.environ)
        env[KEY_ENV] = ""            # present-but-empty beats any local .env
        env[KEY_ENV.upper()] = ""
        proc = subprocess.run(
            ["python3", SERVER],
            input="\n".join(messages) + "\n",
            capture_output=True, text=True, cwd=self.tmp, env=env, timeout=60,
        )
        lines = [l for l in proc.stdout.splitlines() if l.strip()]
        return [json.loads(l) for l in lines], proc

    def initialize_msgs(self):
        return [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05",
                                   "capabilities": {},
                                   "clientInfo": {"name": "t", "version": "0"}}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        ]

    def call(self, name, arguments, msg_id=2):
        return json.dumps({"jsonrpc": "2.0", "id": msg_id, "method": "tools/call",
                           "params": {"name": name, "arguments": arguments}})

    def test_stdout_is_pure_jsonrpc(self):
        _, proc = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})])
        for line in proc.stdout.splitlines():
            if line.strip():
                json.loads(line)
        self.assertEqual(proc.returncode, 0)

    def test_initialize_shape(self):
        replies, _ = self.talk(self.initialize_msgs())
        self.assertEqual(len(replies), 1)   # the notification gets no reply
        result = replies[0]["result"]
        self.assertEqual(result["serverInfo"]["name"], 'replicate')
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertIn("tools", result["capabilities"])
        self.assertTrue(result["instructions"])

    def test_tools_list(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})])
        tools = replies[-1]["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, TOOL_NAMES)
        for t in tools:
            self.assertIn("description", t)
            self.assertEqual(t["inputSchema"]["type"], "object")
            for name, prop in t["inputSchema"]["properties"].items():
                self.assertIn("description", prop, "%s.%s" % (t["name"], name))
            for required in t["inputSchema"]["required"]:
                self.assertIn(required, t["inputSchema"]["properties"])

    def test_generate_without_key_is_a_tool_error_not_a_crash(self):
        replies, proc = self.talk(self.initialize_msgs() + [
            self.call('generate_music', {"prompt": "lofi hiphop"})])
        result = replies[-1]["result"]
        self.assertTrue(result["isError"])
        self.assertIn(KEY_ENV, result["content"][0]["text"])
        self.assertEqual(proc.returncode, 0)

    def test_validation_errors_come_back_before_any_network(self):
        """Every one of these must fail on its arguments, not on the key."""
        cases = [
            ("generate_music", {}, "prompt"),
            ("generate_music", {"prompt": "x", "model": "bogus"}, "ace-step"),
            ("generate_music",
             {"prompt": "x", "lyrics": "la", "model": "stable-audio"},
             "does not take lyrics"),
            ("generate_music", {"prompt": "x", "seconds": 9999}, "seconds"),
            ("separate_stems", {"path": "missing.wav"}, "No such audio file"),
            ("separate_stems",
             {"path": "https://e.com/a.mp3", "stems": ["kazoo"]}, "kazoo"),
            ("separate_stems",
             {"path": "https://e.com/a.mp3", "format": "ogg"}, "format"),
            ("continue_melody", {"prompt": "x"}, "melody_path"),
            ("run_model", {"model": "not a slug", "inputs": {"a": 1}},
             "owner/name"),
            ("run_model", {"model": "owner/thing"}, "inputs"),
            ("get_prediction", {}, "prediction_id"),
        ]
        messages = self.initialize_msgs()
        for i, (name, args, _) in enumerate(cases):
            messages.append(self.call(name, args, msg_id=100 + i))
        replies, proc = self.talk(messages)
        by_id = {r["id"]: r for r in replies if "id" in r}
        for i, (name, _, needle) in enumerate(cases):
            reply = by_id[100 + i]["result"]
            self.assertTrue(reply["isError"], name)
            text = reply["content"][0]["text"]
            self.assertIn(needle, text, "%s: %s" % (name, text))
            self.assertNotIn(KEY_ENV, text, name)
        self.assertEqual(proc.returncode, 0)

    def test_list_models_needs_no_key(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("list_models", {})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"])
        self.assertIn("ace-step", result["structuredContent"]["models"])
        self.assertIn("CC BY-NC", result["content"][0]["text"])


    def test_list_songs_on_a_fresh_project_is_graceful(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("list_songs", {})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["songs"], [])

    def test_unknown_method_and_tool(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "bogus/method"}),
            self.call("bogus_tool", {}, msg_id=3)])
        by_id = {r["id"]: r for r in replies if "id" in r}
        self.assertEqual(by_id[2]["error"]["code"], -32601)
        self.assertEqual(by_id[3]["error"]["code"], -32602)

    def test_malformed_line_returns_parse_error(self):
        replies, proc = self.talk(["this is not json"])
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(proc.returncode, 0)

    def test_non_object_json_does_not_kill_the_server(self):
        replies, proc = self.talk([
            "[]", '"just a string"',
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"})])
        self.assertEqual(proc.returncode, 0)
        errors = [r for r in replies if r.get("error")]
        self.assertEqual([e["error"]["code"] for e in errors], [-32600, -32600])
        self.assertIn({"jsonrpc": "2.0", "id": 2, "result": {}}, replies)

    def test_notifications_and_responses_never_get_replies(self):
        replies, _ = self.talk([
            json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled"}),
            json.dumps({"jsonrpc": "2.0", "method": "ping"}),
            json.dumps({"jsonrpc": "2.0", "method": "tools/list"}),
            json.dumps({"jsonrpc": "2.0", "id": 7, "result": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"})])
        self.assertEqual(replies, [{"jsonrpc": "2.0", "id": 2, "result": {}}])

    def test_protocol_version_negotiation(self):
        replies, _ = self.talk([json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2099-01-01", "capabilities": {},
                        "clientInfo": {"name": "t", "version": "0"}}})])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")

    def test_play_missing_file_is_a_tool_error(self):
        # Linux fails on the missing afplay, macOS on the missing file — either
        # way it must be a tool error, not a crash
        replies, proc = self.talk(self.initialize_msgs() + [
            self.call("play_song", {"path": "/does/not/exist.mp3"})])
        self.assertTrue(replies[-1]["result"]["isError"])
        self.assertEqual(proc.returncode, 0)

    def test_stop_playback_with_nothing_playing(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("stop_playback", {})])
        self.assertFalse(replies[-1]["result"]["structuredContent"]["stopped"])

    def test_ping_answered_alongside_a_tool_call(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call('generate_music', {"prompt": "lofi hiphop"}, msg_id=2),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"})])
        ids = [r.get("id") for r in replies]
        self.assertIn(3, ids)
        self.assertIn(2, ids)


if __name__ == "__main__":
    unittest.main()
