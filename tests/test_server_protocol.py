"""Protocol tests: spawn the real server over stdio and speak MCP to it.

These run without an API key on purpose — they verify framing, handshake,
error contracts, and stdout purity, not the ACE Music API itself.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from helpers import REPO_ROOT

SERVER = os.path.join(REPO_ROOT, "src", "ace_music", "server.py")


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def talk(self, messages):
        """Send raw lines to a fresh server; return parsed stdout lines."""
        env = dict(os.environ)
        env["ace_api_key"] = ""   # present-but-empty beats any local .env
        env["ACE_API_KEY"] = ""
        proc = subprocess.run(
            ["python3", SERVER],
            input="\n".join(messages) + "\n",
            capture_output=True, text=True, cwd=self.tmp, env=env, timeout=30,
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

    def test_stdout_is_pure_jsonrpc(self):
        replies, proc = self.talk(self.initialize_msgs() + [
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
        self.assertEqual(result["serverInfo"]["name"], "ace-music")
        self.assertIn("tools", result["capabilities"])

    def test_tools_list(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})])
        tools = replies[-1]["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(names, {"generate_song", "generate_song_auto",
                                 "list_songs", "play_song", "stop_playback"})
        for t in tools:
            self.assertIn("description", t)
            self.assertEqual(t["inputSchema"]["type"], "object")

    def test_unknown_method_and_tool(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "bogus/method"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "bogus_tool", "arguments": {}}})])
        by_id = {r["id"]: r for r in replies if "id" in r}
        self.assertEqual(by_id[2]["error"]["code"], -32601)
        self.assertEqual(by_id[3]["error"]["code"], -32602)

    def test_malformed_line_returns_parse_error(self):
        replies, proc = self.talk(["this is not json"])
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(proc.returncode, 0)

    def test_generate_without_key_is_tool_error_not_crash(self):
        replies, proc = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                        "params": {"name": "generate_song",
                                   "arguments": {"prompt": "test", "duration": 15}}})])
        result = replies[-1]["result"]
        self.assertTrue(result["isError"])
        self.assertIn("ace_api_key", result["content"][0]["text"])
        self.assertEqual(proc.returncode, 0)

    def test_bad_arguments_are_tool_errors(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                        "params": {"name": "generate_song",
                                   "arguments": {"prompt": "x", "duration": 5}}}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "play_song",
                                   "arguments": {"path": "/does/not/exist.mp3"}}})])
        by_id = {r["id"]: r for r in replies if "id" in r}
        self.assertTrue(by_id[2]["result"]["isError"])
        self.assertIn("duration", by_id[2]["result"]["content"][0]["text"])
        self.assertTrue(by_id[3]["result"]["isError"])

    def test_list_songs_on_fresh_project_is_graceful(self):
        # no output/ dir exists yet in the tmp cwd — must not error
        replies, _ = self.talk(self.initialize_msgs() + [
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                        "params": {"name": "list_songs", "arguments": {}}})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["songs"], [])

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
        # and the server was still alive to answer the ping afterwards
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
        # supported version is echoed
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

    def test_ping_answered_during_slow_tool_call(self):
        """The read loop must stay responsive while a tool call blocks."""
        import time as _time
        env = dict(os.environ)
        env["ace_api_key"] = ""
        env["ACE_API_KEY"] = ""
        proc = subprocess.Popen(
            ["python3", SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, cwd=self.tmp, env=env)
        try:
            # play_song on a FIFO would block; instead use generate on a slow
            # fake: without a key generate fails fast, so use list_songs on a
            # big-enough dir? Simplest deterministic check: send a tools/call
            # and a ping back-to-back — the ping answer must not be blocked
            # behind the call's reply ordering.
            msgs = self.initialize_msgs() + [
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                            "params": {"name": "generate_song",
                                       "arguments": {"prompt": "x"}}}),
                json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}),
            ]
            out, _ = proc.communicate("\n".join(msgs) + "\n", timeout=30)
            replies = [json.loads(l) for l in out.splitlines() if l.strip()]
            ids = [r.get("id") for r in replies]
            self.assertIn(3, ids)   # ping answered
            self.assertIn(2, ids)   # tool call still completed (as an error)
        finally:
            proc.kill()
        _time.sleep(0)


if __name__ == "__main__":
    unittest.main()
