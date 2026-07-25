"""Protocol tests: spawn the real suno server over stdio and speak MCP to it.

These run without an API key on purpose — they verify framing, handshake,
error contracts, and stdout purity, and every call here fails before any
network I/O happens.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from helpers import REPO_ROOT

SERVER = os.path.join(REPO_ROOT, "src", "suno", "server.py")
TOOL_NAMES = {"generate_song", "generate_song_auto", "extend_song",
              "write_lyrics", "get_song_task", "check_credits", "list_songs",
              "play_song", "stop_playback"}


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def talk(self, messages):
        """Send raw lines to a fresh server; return parsed stdout lines."""
        env = dict(os.environ)
        env["suno_api_key"] = ""   # present-but-empty beats any local .env
        env["SUNO_API_KEY"] = ""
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
                json.loads(line)  # raises if any stray print corrupted the stream
        self.assertEqual(proc.returncode, 0)

    def test_initialize_shape(self):
        replies, _ = self.talk(self.initialize_msgs())
        self.assertEqual(len(replies), 1)  # the notification gets no reply
        result = replies[0]["result"]
        self.assertEqual(replies[0]["id"], 1)
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertEqual(result["serverInfo"]["name"], "suno")
        self.assertIn("tools", result["capabilities"])
        self.assertIn("style", result["instructions"])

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

    def test_generate_without_key_is_tool_error_not_crash(self):
        replies, proc = self.talk(self.initialize_msgs() + [
            self.call("generate_song", {"style": "dark synthwave, 110 BPM"})])
        result = replies[-1]["result"]
        self.assertTrue(result["isError"])
        self.assertIn("suno_api_key", result["content"][0]["text"])
        self.assertEqual(proc.returncode, 0)

    def test_validation_errors_come_back_before_any_network(self):
        """Every one of these must fail on its arguments, not on the key."""
        cases = [
            ("generate_song", {}, "style"),
            ("generate_song", {"style": "pop", "model": "V9"}, "V9"),
            ("generate_song", {"style": "pop", "filename": "t.wav"}, "mp3"),
            ("generate_song", {"style": "pop", "style_weight": 3}, "style_weight"),
            ("generate_song", {"style": "pop", "instrumental": False}, "lyrics"),
            ("generate_song_auto", {}, "idea"),
            ("generate_song_auto", {"idea": "x" * 501}, "500"),
            ("extend_song", {}, "clip_id"),
            ("extend_song", {"clip_id": "c", "style": "pop"}, "continue_at"),
            ("get_song_task", {}, "task_id"),
            ("write_lyrics", {}, "lyrics"),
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
            self.assertNotIn("suno_api_key", text, name)
        self.assertEqual(proc.returncode, 0)

    def test_play_missing_file_is_a_tool_error(self):
        # on Linux this fails on the missing afplay, on macOS on the missing
        # file — either way it must be a tool error, not a crash
        replies, proc = self.talk(self.initialize_msgs() + [
            self.call("play_song", {"path": "/does/not/exist.mp3"})])
        self.assertTrue(replies[-1]["result"]["isError"])
        self.assertEqual(proc.returncode, 0)

    def test_list_songs_on_fresh_project_is_graceful(self):
        # no output/ dir exists yet in the tmp cwd — must not error
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("list_songs", {})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["songs"], [])

    def test_stop_playback_with_nothing_playing(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("stop_playback", {})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"])
        self.assertFalse(result["structuredContent"]["stopped"])

    def test_ping(self):
        replies, _ = self.talk([
            json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"})])
        self.assertEqual(replies[0], {"jsonrpc": "2.0", "id": 9, "result": {}})

    def test_non_object_json_does_not_kill_the_server(self):
        replies, proc = self.talk([
            "[]",
            '"just a string"',
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"})])
        self.assertEqual(proc.returncode, 0)
        errors = [r for r in replies if r.get("error")]
        self.assertEqual([e["error"]["code"] for e in errors], [-32600, -32600])
        self.assertIn({"jsonrpc": "2.0", "id": 2, "result": {}}, replies)

    def test_notifications_and_responses_never_get_replies(self):
        replies, _ = self.talk([
            json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled"}),
            json.dumps({"jsonrpc": "2.0", "method": "ping"}),          # id-less
            json.dumps({"jsonrpc": "2.0", "method": "tools/list"}),    # id-less
            json.dumps({"jsonrpc": "2.0", "id": 7, "result": {}}),     # response
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"})])
        self.assertEqual(replies, [{"jsonrpc": "2.0", "id": 2, "result": {}}])

    def test_protocol_version_negotiation(self):
        replies, _ = self.talk([json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "t", "version": "0"}}})])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        # unknown version falls back to the latest supported, not a blind echo
        replies, _ = self.talk([json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2099-01-01", "capabilities": {},
                        "clientInfo": {"name": "t", "version": "0"}}})])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")

    def test_ping_answered_alongside_a_tool_call(self):
        """The read loop must stay responsive while a tool call is running."""
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("generate_song", {"style": "x"}, msg_id=2),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"})])
        ids = [r.get("id") for r in replies]
        self.assertIn(3, ids)   # ping answered
        self.assertIn(2, ids)   # tool call still completed (as an error)


if __name__ == "__main__":
    unittest.main()
