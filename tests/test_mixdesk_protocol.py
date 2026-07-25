"""Protocol tests: spawn the real mixdesk server over stdio and speak MCP.

mixdesk needs no API key, so unlike the other integrations these can drive a
real tool call end to end — a small synthesised WAV goes in and a real analysis
comes back out over the wire.
"""
import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
import wave
from array import array

from helpers import REPO_ROOT

SERVER = os.path.join(REPO_ROOT, "src", "mixdesk", "server.py")
TOOL_NAMES = {"analyze_track", "match_tracks", "mix_tracks",
              "crossfade_tracks", "loop_section", "master_track",
              "convert_audio", "list_audio"}
RATE = 22050


def write_click_wav(path, bpm=120.0, seconds=4.0, root_midi=57):
    n = int(seconds * RATE)
    chan = array("f", [0.0]) * n
    for semi in (0, 3, 7):
        freq = 440.0 * 2 ** ((root_midi + semi - 69) / 12.0)
        step = 2 * math.pi * freq / RATE
        for i in range(n):
            chan[i] += 0.12 * math.sin(step * i)
    beat = 0.0
    while beat < seconds:
        start = int(beat * RATE)
        for i in range(min(1200, n - start)):
            chan[start + i] += 0.55 * math.exp(-i / 260.0) * math.sin(
                2 * math.pi * 62.0 * i / RATE)
        beat += 60.0 / bpm
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        flat = array("h", [max(-32768, min(32767, int(v * 32767)))
                           for v in chan])
        w.writeframes(flat.tobytes())
    return path


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def talk(self, messages, timeout=180):
        proc = subprocess.run(
            ["python3", SERVER],
            input="\n".join(messages) + "\n",
            capture_output=True, text=True, cwd=self.tmp, timeout=timeout,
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
        self.assertEqual(len(replies), 1)
        result = replies[0]["result"]
        self.assertEqual(result["serverInfo"]["name"], "mixdesk")
        self.assertEqual(result["protocolVersion"], "2024-11-05")
        self.assertIn("tools", result["capabilities"])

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

    def test_analyze_a_real_file_over_the_wire(self):
        write_click_wav(os.path.join(self.tmp, "click.wav"))
        replies, proc = self.talk(self.initialize_msgs() + [
            self.call("analyze_track", {"path": "click.wav"})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"], result["content"][0]["text"])
        report = result["structuredContent"]
        self.assertAlmostEqual(report["bpm"], 120.0, delta=3.0)
        self.assertEqual(report["key"], "A minor")
        self.assertEqual(proc.returncode, 0)

    def test_mix_two_files_over_the_wire(self):
        write_click_wav(os.path.join(self.tmp, "one.wav"), bpm=120.0)
        write_click_wav(os.path.join(self.tmp, "two.wav"), bpm=126.0,
                        root_midi=60)
        replies, proc = self.talk(self.initialize_msgs() + [
            self.call("mix_tracks", {
                "layers": [{"path": "one.wav"},
                           {"path": "two.wav", "gain_db": -3}],
                "out": "mixed.wav"})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"], result["content"][0]["text"])
        # a bare output name lands in the configured output dir, which defaults
        # to <project>/output
        self.assertTrue(os.path.isfile(
            os.path.join(self.tmp, "output", "mixed.wav")))
        self.assertEqual(len(result["structuredContent"]["layers"]), 2)

    def test_validation_errors_are_tool_errors(self):
        # a real file, so the missing-argument cases fail on the argument
        # rather than on an unrelated missing path
        write_click_wav(os.path.join(self.tmp, "real.wav"), seconds=2.0)
        cases = [
            ("analyze_track", {"path": "missing.wav"}, "No such audio file"),
            ("mix_tracks", {}, "layers"),
            ("match_tracks", {"paths": ["real.wav"]}, "at least two"),
            ("crossfade_tracks", {"from_path": "real.wav"}, "to_path"),
            ("loop_section", {}, "path"),
            ("master_track", {}, "path"),
            # absolute, so it really is the same file — a bare `out` name
            # would resolve into the output dir and be a legitimate copy
            ("convert_audio", {"path": "real.wav",
                               "out": os.path.join(self.tmp, "real.wav")},
             "same file"),
        ]
        messages = self.initialize_msgs()
        for i, (name, args, _) in enumerate(cases):
            messages.append(self.call(name, args, msg_id=100 + i))
        replies, proc = self.talk(messages)
        by_id = {r["id"]: r for r in replies if "id" in r}
        for i, (name, _, needle) in enumerate(cases):
            reply = by_id[100 + i]["result"]
            self.assertTrue(reply["isError"], name)
            self.assertIn(needle, reply["content"][0]["text"], name)
        self.assertEqual(proc.returncode, 0)

    def test_list_audio_on_a_fresh_project_is_graceful(self):
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("list_audio", {})])
        result = replies[-1]["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["files"], [])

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

    def test_ping_answered_alongside_a_tool_call(self):
        write_click_wav(os.path.join(self.tmp, "p.wav"), seconds=3.0)
        replies, _ = self.talk(self.initialize_msgs() + [
            self.call("analyze_track", {"path": "p.wav"}, msg_id=2),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"})])
        ids = [r.get("id") for r in replies]
        self.assertIn(3, ids)
        self.assertIn(2, ids)


if __name__ == "__main__":
    unittest.main()
