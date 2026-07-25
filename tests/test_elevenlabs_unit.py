"""Unit tests for the elevenlabs-music server: validation, plan handling, and
the exact request bodies it sends, mocked at the urllib layer."""
import base64
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from helpers import load_server

PLAN = {"sections": [
    {"section_name": "Intro", "duration_ms": 8000,
     "positive_local_styles": ["felt piano"], "lines": []},
    {"section_name": "Verse", "duration_ms": 22000,
     "positive_local_styles": ["upright bass"], "lines": ["a line"]},
]}


def _resp(data, content_type="audio/mpeg"):
    resp = io.BytesIO(data)
    resp.__enter__ = lambda *a: resp
    resp.__exit__ = lambda *a: False
    resp.headers = {"Content-Type": content_type}
    return resp


class Gateway(object):
    """Stands in for urllib.request.urlopen and records every call."""

    def __init__(self, audio=b"ID3fake", json_body=None,
                 content_type="audio/mpeg"):
        self.calls = []
        self.audio = audio
        self.json_body = json_body
        self.content_type = content_type

    def __call__(self, req, timeout=None, context=None):
        self.calls.append({
            "url": req.full_url,
            "body": json.loads(req.data.decode()) if req.data else None,
            "headers": {k.lower(): v for k, v in req.headers.items()},
            "timeout": timeout,
        })
        if self.json_body is not None:
            return _resp(json.dumps(self.json_body).encode(),
                         "application/json")
        return _resp(self.audio, self.content_type)


class ElevenTestCase(unittest.TestCase):
    def setUp(self):
        self.server = load_server("elevenlabs_music")
        self.server.API_KEY = "test-key"
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = self.tmp
        self.server.WORK_DIR = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_tool(self, fn, args, gateway=None):
        gateway = gateway or Gateway()
        with mock.patch.object(self.server.urllib.request, "urlopen", gateway):
            return gateway, fn(args)


class GenerateTests(ElevenTestCase):
    def test_prompt_required(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({})
        self.assertIn("prompt", str(ctx.exception))

    def test_payload_and_headers(self):
        gateway, result = self.run_tool(self.server.tool_generate_song, {
            "prompt": "A melancholy indie folk song", "seconds": 45,
            "instrumental": True, "seed": 7, "filename": "t.mp3"})
        call = gateway.calls[0]
        self.assertTrue(call["url"].endswith("/v1/music"))
        self.assertEqual(call["headers"]["xi-api-key"], "test-key")
        self.assertEqual(call["body"], {
            "model_id": "music_v2",
            "force_instrumental": True,
            "seed": 7,
            "prompt": "A melancholy indie folk song",
            "music_length_ms": 45000,
            "output_format": "mp3_44100_128",
        })
        with open(result["structured"]["path"], "rb") as f:
            self.assertEqual(f.read(), b"ID3fake")

    def test_seconds_and_length_ms_agree(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song,
                                   {"prompt": "x", "length_ms": 12000})
        self.assertEqual(gateway.calls[0]["body"]["music_length_ms"], 12000)

    def test_length_bounds_enforced(self):
        for bad in ({"seconds": 2}, {"seconds": 601}, {"length_ms": 100},
                    {"length_ms": 999999}):
            args = dict(bad, prompt="x")
            with self.assertRaises(ValueError, msg=str(bad)):
                self.server.tool_generate_song(args)

    def test_wav_filename_selects_pcm(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song,
                                   {"prompt": "x", "filename": "t.wav"})
        self.assertEqual(gateway.calls[0]["body"]["output_format"],
                         "pcm_44100")

    def test_unsupported_extension_rejected_before_the_call(self):
        gateway = Gateway()
        with mock.patch.object(self.server.urllib.request, "urlopen", gateway):
            with self.assertRaises(ValueError) as ctx:
                self.server.tool_generate_song({"prompt": "x",
                                                "filename": "t.ogg"})
        self.assertIn("ogg", str(ctx.exception))
        self.assertEqual(gateway.calls, [])   # no wasted render

    def test_json_body_on_an_audio_endpoint_is_an_error(self):
        gateway = Gateway(json_body={"detail": "quota exceeded"})
        with mock.patch.object(self.server.urllib.request, "urlopen", gateway):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_generate_song({"prompt": "x"})
        self.assertIn("quota exceeded", str(ctx.exception))

    def test_empty_audio_is_an_error_not_an_empty_file(self):
        gateway = Gateway(audio=b"")
        with mock.patch.object(self.server.urllib.request, "urlopen", gateway):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_generate_song({"prompt": "x"})
        self.assertIn("empty", str(ctx.exception))
        self.assertEqual([f for f in os.listdir(self.tmp)], [])


class PlanTests(ElevenTestCase):
    def test_plan_song_payload_and_summary(self):
        gateway = Gateway(json_body={"composition_plan": PLAN})
        _, out = self.run_tool(self.server.tool_plan_song,
                               {"prompt": "an indie folk song", "seconds": 30},
                               gateway=gateway)
        self.assertTrue(gateway.calls[0]["url"].endswith("/v1/music/plan"))
        self.assertEqual(gateway.calls[0]["body"]["music_length_ms"], 30000)
        self.assertEqual(out["structured"]["sections"], 2)
        self.assertEqual(out["structured"]["total_ms"], 30000)
        self.assertIn("Intro", out["text"])

    def test_plan_song_requires_prompt(self):
        with self.assertRaises(ValueError):
            self.server.tool_plan_song({})

    def test_plan_song_without_sections_is_an_error(self):
        gateway = Gateway(json_body={"nope": True})
        with mock.patch.object(self.server.urllib.request, "urlopen", gateway):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_plan_song({"prompt": "x"})
        self.assertIn("no sections", str(ctx.exception))

    def test_generate_from_plan_payload(self):
        gateway, _ = self.run_tool(self.server.tool_generate_from_plan,
                                   {"composition_plan": PLAN,
                                    "filename": "p.mp3"})
        body = gateway.calls[0]["body"]
        self.assertTrue(gateway.calls[0]["url"].endswith("/v1/music"))
        self.assertEqual(body["composition_plan"], PLAN)
        self.assertNotIn("prompt", body)

    def test_plan_accepted_as_a_json_string(self):
        gateway, _ = self.run_tool(self.server.tool_generate_from_plan,
                                   {"composition_plan": json.dumps(PLAN)})
        self.assertEqual(gateway.calls[0]["body"]["composition_plan"], PLAN)

    def test_malformed_plans_are_rejected_before_the_call(self):
        cases = [
            ("not json at all", "valid JSON"),
            ({}, "sections"),
            ({"sections": []}, "sections"),
            ({"sections": [{"duration_ms": 1000}]}, "3000"),
            ({"sections": [{"duration_ms": 700000}]}, "600000"),
            ({"sections": [{"duration_ms": "soon"}]}, "non-numeric"),
        ]
        for plan, needle in cases:
            gateway = Gateway()
            with mock.patch.object(self.server.urllib.request, "urlopen",
                                   gateway):
                with self.assertRaises(ValueError, msg=str(plan)) as ctx:
                    self.server.tool_generate_from_plan(
                        {"composition_plan": plan})
            self.assertIn(needle, str(ctx.exception))
            self.assertEqual(gateway.calls, [])

    def test_detailed_rejects_prompt_and_plan_together(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_detailed({"prompt": "x",
                                                "composition_plan": PLAN})
        self.assertIn("mutually exclusive", str(ctx.exception))

    def test_detailed_needs_one_of_them(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_detailed({})

    def test_detailed_reads_base64_json(self):
        gateway = Gateway(json_body={
            "audio_base64": base64.b64encode(b"AUDIO").decode(),
            "composition_plan": PLAN})
        _, out = self.run_tool(self.server.tool_generate_detailed,
                               {"prompt": "x"}, gateway=gateway)
        self.assertEqual(out["structured"]["composition_plan"], PLAN)
        with open(out["structured"]["path"], "rb") as f:
            self.assertEqual(f.read(), b"AUDIO")

    def test_detailed_reads_multipart(self):
        boundary = "abc123"
        raw = (b"--abc123\r\nContent-Type: application/json\r\n\r\n"
               + json.dumps({"composition_plan": PLAN}).encode()
               + b"\r\n--abc123\r\nContent-Type: audio/mpeg\r\n\r\nAUDIO\r\n"
               + b"--abc123--")
        gateway = Gateway(audio=raw,
                          content_type="multipart/mixed; boundary=%s" % boundary)
        _, out = self.run_tool(self.server.tool_generate_detailed,
                               {"prompt": "x"}, gateway=gateway)
        self.assertEqual(out["structured"]["composition_plan"], PLAN)
        with open(out["structured"]["path"], "rb") as f:
            self.assertEqual(f.read(), b"AUDIO")

    def test_detailed_without_audio_explains_itself(self):
        gateway = Gateway(json_body={"composition_plan": PLAN})
        with mock.patch.object(self.server.urllib.request, "urlopen", gateway):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_generate_detailed({"prompt": "x"})
        self.assertIn("plan_song", str(ctx.exception))


class SoundTests(ElevenTestCase):
    def test_sound_payload(self):
        gateway, _ = self.run_tool(self.server.tool_generate_sound, {
            "prompt": "a door slamming", "seconds": 3,
            "prompt_influence": 0.8, "loop": True})
        call = gateway.calls[0]
        self.assertTrue(call["url"].endswith("/v1/sound-generation"))
        self.assertEqual(call["body"], {"text": "a door slamming",
                                        "duration_seconds": 3.0,
                                        "prompt_influence": 0.8, "loop": True})

    def test_sound_requires_prompt(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_sound({})

    def test_sound_bounds(self):
        for bad in ({"seconds": 40}, {"prompt_influence": 2}):
            with self.assertRaises(ValueError):
                self.server.tool_generate_sound(dict(bad, prompt="x"))


class ErrorTests(ElevenTestCase):
    def test_missing_key_message(self):
        self.server.API_KEY = ""
        with self.assertRaises(RuntimeError) as ctx:
            self.server.tool_generate_song({"prompt": "x"})
        self.assertIn("elevenlabs_api_key", str(ctx.exception))

    def test_http_401_points_at_the_key(self):
        def broke(req, timeout=None, context=None):
            raise self.server.urllib.error.HTTPError(
                "u", 401, "Unauthorized", {}, io.BytesIO(b"bad key"))
        with mock.patch.object(self.server.urllib.request, "urlopen", broke):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_generate_song({"prompt": "x"})
        self.assertIn("elevenlabs_api_key", str(ctx.exception))

    def test_unreachable_host(self):
        def broke(req, timeout=None, context=None):
            raise self.server.urllib.error.URLError("boom")
        with mock.patch.object(self.server.urllib.request, "urlopen", broke):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_generate_song({"prompt": "x"})
        self.assertIn("Could not reach", str(ctx.exception))

    def test_concurrent_resolves_never_collide(self):
        a = self.server._resolve_output("t.mp3", "hint")
        b = self.server._resolve_output("t.mp3", "hint")
        self.assertNotEqual(a, b)

    def test_list_songs_on_a_fresh_project(self):
        self.assertEqual(
            self.server.tool_list_songs({})["structured"]["songs"], [])


if __name__ == "__main__":
    unittest.main()
