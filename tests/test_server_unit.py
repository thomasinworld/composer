"""Unit tests for the ace-music server: helpers, validation, and the exact
API payload it sends (guarded against drift from the known-working format)."""
import base64
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from helpers import load_server


def fake_response(audio_bytes=b"ID3fakemp3data", content="**BPM**: 92\n**Key**: C major"):
    payload = {
        "choices": [{
            "message": {
                "content": content,
                "audio": [{"audio_url": {
                    "url": "data:audio/mp3;base64," +
                           base64.b64encode(audio_bytes).decode()}}],
            }
        }]
    }
    resp = io.BytesIO(json.dumps(payload).encode())
    resp.__enter__ = lambda *a: resp
    resp.__exit__ = lambda *a: False
    return resp


class HelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server()

    def test_parse_meta_extracts_pairs(self):
        meta = self.server._parse_meta("**BPM**: 92\n**Key**: C major\nnoise")
        self.assertEqual(meta, {"bpm": "92", "key": "C major"})

    def test_parse_meta_empty_content(self):
        self.assertEqual(self.server._parse_meta("Music generated successfully."), {})

    def test_slugify_basic(self):
        self.assertEqual(self.server._slugify("Dark Synthwave, 80s!"),
                         "dark_synthwave_80s")

    def test_slugify_unicode_and_empty(self):
        self.assertEqual(self.server._slugify("日本語だけ"), "song")
        self.assertEqual(self.server._slugify(""), "song")
        self.assertEqual(self.server._slugify("", fallback="x"), "x")

    def test_slugify_caps_length(self):
        self.assertLessEqual(len(self.server._slugify("a b " * 40)), 48)

    def test_unique_path_numbers_collisions(self):
        d = tempfile.mkdtemp()
        try:
            first = os.path.join(d, "song.mp3")
            self.assertEqual(self.server._unique_path(first), first)
            open(first, "w").close()
            second = self.server._unique_path(first)
            self.assertEqual(second, os.path.join(d, "song_2.mp3"))
            open(second, "w").close()
            self.assertEqual(self.server._unique_path(first),
                             os.path.join(d, "song_3.mp3"))
        finally:
            shutil.rmtree(d)


class ResolveOutputTests(unittest.TestCase):
    def setUp(self):
        self.server = load_server()
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = os.path.join(self.tmp, "out")
        self.server.WORK_DIR = os.path.join(self.tmp, "work")
        os.makedirs(self.server.WORK_DIR)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_bare_name_goes_to_output_dir(self):
        path = self.server._resolve_output("track.mp3", "hint")
        self.assertEqual(path, os.path.join(self.server.OUTPUT_DIR, "track.mp3"))

    def test_none_derives_from_hint_with_mp3(self):
        path = self.server._resolve_output(None, "Dreamy Synthwave!")
        self.assertEqual(os.path.basename(path), "dreamy_synthwave.mp3")

    def test_missing_extension_defaults_mp3(self):
        path = self.server._resolve_output("mysong", "hint")
        self.assertTrue(path.endswith("mysong.mp3"))

    def test_relative_path_resolves_from_work_dir(self):
        path = self.server._resolve_output(os.path.join("sub", "t.wav"), "hint")
        self.assertEqual(path, os.path.join(self.server.WORK_DIR, "sub", "t.wav"))
        self.assertTrue(os.path.isdir(os.path.dirname(path)))

    def test_absolute_path_kept(self):
        target = os.path.join(self.tmp, "abs", "t.mp3")
        self.assertEqual(self.server._resolve_output(target, "hint"), target)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.server = load_server()
        self.server.API_KEY = "test-key"

    def test_empty_generate_song_rejected(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_song({})

    def test_duration_out_of_range(self):
        for bad in (5, 601, 0, -3):
            with self.assertRaises(ValueError):
                self.server.tool_generate_song({"prompt": "x", "duration": bad})

    def test_bpm_out_of_range(self):
        for bad in (10, 500):
            with self.assertRaises(ValueError):
                self.server.tool_generate_song({"prompt": "x", "bpm": bad})

    def test_auto_requires_idea(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_song_auto({})

    def test_missing_key_message_is_helpful(self):
        self.server.API_KEY = ""
        with self.assertRaises(RuntimeError) as ctx:
            self.server.ace_generate("hello")
        self.assertIn("ace_api_key", str(ctx.exception))


class PayloadFidelityTests(unittest.TestCase):
    """The request body must match the known-working soundcraft format exactly."""

    def setUp(self):
        self.server = load_server()
        self.server.API_KEY = "test-key"
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = self.tmp
        self.server.WORK_DIR = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def capture(self, fn, args):
        captured = {}

        def fake_urlopen(req, timeout=None, context=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode())
            captured["headers"] = {k.lower(): v for k, v in req.headers.items()}
            captured["timeout"] = timeout
            return fake_response()

        with mock.patch.object(self.server.urllib.request, "urlopen", fake_urlopen):
            result = fn(args)
        return captured, result

    def test_generate_song_payload(self):
        captured, result = self.capture(self.server.tool_generate_song, {
            "prompt": "dark synthwave, driving arps",
            "lyrics": "[Verse]\nNeon streets below",
            "duration": 60, "bpm": 100, "key": "F# minor",
            "vocal_language": "en", "filename": "t.mp3",
        })
        body = captured["body"]
        self.assertTrue(captured["url"].endswith("/v1/chat/completions"))
        self.assertEqual(body["model"], "acemusic/acestep-v1.5-turbo")
        self.assertFalse(body["stream"])
        self.assertEqual(
            body["messages"],
            [{"role": "user",
              "content": "<prompt>dark synthwave, driving arps</prompt>\n"
                         "<lyrics>[Verse]\nNeon streets below</lyrics>"}])
        self.assertTrue(body["thinking"])
        self.assertEqual(body["vocal_language"], "en")
        self.assertEqual(body["audio_config"],
                         {"format": "mp3", "vocal_language": "en"})
        self.assertEqual(body["audio_duration"], 60)
        self.assertEqual(body["bpm"], 100)
        self.assertEqual(body["key_scale"], "F# minor")
        self.assertNotIn("sample_mode", body)
        self.assertEqual(captured["headers"]["authorization"], "Bearer test-key")
        self.assertEqual(captured["headers"]["user-agent"], "curl/8.7.1")
        # response side
        self.assertEqual(result["structured"]["meta"],
                         {"bpm": "92", "key": "C major"})
        with open(result["structured"]["path"], "rb") as f:
            self.assertEqual(f.read(), b"ID3fakemp3data")

    def test_auto_payload_uses_sample_mode_plain_content(self):
        captured, _ = self.capture(self.server.tool_generate_song_auto, {
            "idea": "a bittersweet song about leaving home",
        })
        body = captured["body"]
        self.assertTrue(body["sample_mode"])
        self.assertEqual(body["messages"][0]["content"],
                         "a bittersweet song about leaving home")
        self.assertNotIn("<prompt>", body["messages"][0]["content"])
        self.assertNotIn("audio_duration", body)

    def test_prompt_only_has_no_lyrics_tag(self):
        captured, _ = self.capture(self.server.tool_generate_song,
                                   {"prompt": "ambient piano"})
        content = captured["body"]["messages"][0]["content"]
        self.assertEqual(content, "<prompt>ambient piano</prompt>")

    def test_timeout_scales_with_duration(self):
        captured, _ = self.capture(self.server.tool_generate_song,
                                   {"prompt": "x", "duration": 300})
        self.assertEqual(captured["timeout"], 600)
        captured, _ = self.capture(self.server.tool_generate_song,
                                   {"prompt": "x", "duration": 15})
        self.assertEqual(captured["timeout"], 300)

    def test_wav_extension_sets_format(self):
        captured, _ = self.capture(self.server.tool_generate_song,
                                   {"prompt": "x", "filename": "t.wav"})
        self.assertEqual(captured["body"]["audio_config"]["format"], "wav")


class HardeningTests(unittest.TestCase):
    """Regressions for the adversarial-review findings."""

    def setUp(self):
        self.server = load_server()
        self.server.API_KEY = "test-key"
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = self.tmp
        self.server.WORK_DIR = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def capture(self, fn, args):
        captured = {}

        def fake_urlopen(req, timeout=None, context=None):
            if isinstance(req, str):  # follow-up fetch of a hosted audio URL
                captured["fetched_url"] = req
                resp = io.BytesIO(b"hostedaudio")
                resp.__enter__ = lambda *a: resp
                resp.__exit__ = lambda *a: False
                return resp
            captured["body"] = json.loads(req.data.decode())
            return fake_response()

        with mock.patch.object(self.server.urllib.request, "urlopen", fake_urlopen):
            return captured, fn(args)

    def test_stringified_numbers_are_coerced(self):
        captured, _ = self.capture(self.server.tool_generate_song, {
            "prompt": "x", "duration": "15.5", "bpm": "120"})
        self.assertEqual(captured["body"]["audio_duration"], 15.5)
        self.assertEqual(captured["body"]["bpm"], 120)

    def test_non_numeric_duration_is_friendly_error(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({"prompt": "x", "duration": "soon"})
        self.assertIn("duration", str(ctx.exception))

    def test_as_bool_handles_stringified_false(self):
        self.assertFalse(self.server._as_bool("false"))
        self.assertFalse(self.server._as_bool("False"))
        self.assertTrue(self.server._as_bool("true"))
        self.assertTrue(self.server._as_bool(True))
        self.assertTrue(self.server._as_bool(None, default=True))
        self.assertFalse(self.server._as_bool(None))

    def test_uppercase_extension_normalized(self):
        captured, _ = self.capture(self.server.tool_generate_song,
                                   {"prompt": "x", "filename": "T.MP3"})
        self.assertEqual(captured["body"]["audio_config"]["format"], "mp3")

    def test_unsupported_extension_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({"prompt": "x",
                                            "filename": "notes.txt"})
        self.assertIn("txt", str(ctx.exception))

    def test_empty_choices_is_friendly_error(self):
        def fake_urlopen(req, timeout=None, context=None):
            resp = io.BytesIO(json.dumps({"choices": []}).encode())
            resp.__enter__ = lambda *a: resp
            resp.__exit__ = lambda *a: False
            return resp
        with mock.patch.object(self.server.urllib.request, "urlopen", fake_urlopen):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.ace_generate("x")
        self.assertIn("No audio", str(ctx.exception))

    def test_empty_audio_payload_is_error_not_zero_byte_file(self):
        def fake_urlopen(req, timeout=None, context=None):
            resp = fake_response(audio_bytes=b"")
            return resp
        with mock.patch.object(self.server.urllib.request, "urlopen", fake_urlopen):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.ace_generate("x")
        self.assertIn("empty audio", str(ctx.exception))

    def test_hosted_https_audio_url_is_fetched(self):
        def fake_urlopen(req, timeout=None, context=None):
            if isinstance(req, str):
                resp = io.BytesIO(b"hostedaudio")
            else:
                payload = {"choices": [{"message": {
                    "content": "", "audio": [{"audio_url": {
                        "url": "https://cdn.example.com/x.mp3"}}]}}]}
                resp = io.BytesIO(json.dumps(payload).encode())
            resp.__enter__ = lambda *a: resp
            resp.__exit__ = lambda *a: False
            return resp
        with mock.patch.object(self.server.urllib.request, "urlopen", fake_urlopen):
            raw, _, _ = self.server.ace_generate("x")
        self.assertEqual(raw, b"hostedaudio")

    def test_concurrent_resolves_never_collide(self):
        a = self.server._resolve_output("track.mp3", "hint")
        b = self.server._resolve_output("track.mp3", "hint")
        self.assertNotEqual(a, b)  # reservation makes the second one track_2

    def test_failed_generation_cleans_up_reservation(self):
        def fake_urlopen(req, timeout=None, context=None):
            raise self.server.urllib.error.URLError("boom")
        with mock.patch.object(self.server.urllib.request, "urlopen", fake_urlopen):
            with self.assertRaises(RuntimeError):
                self.server.tool_generate_song({"prompt": "x",
                                                "filename": "doomed.mp3"})
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "doomed.mp3")))

    def test_tilde_expansion(self):
        fake_home = os.path.join(self.tmp, "home")
        os.makedirs(fake_home)
        with mock.patch.object(self.server.os.path, "expanduser",
                               lambda p: p.replace("~", fake_home, 1)):
            path = self.server._resolve_output("~/song.mp3", "hint")
        self.assertEqual(path, os.path.join(fake_home, "song.mp3"))

    def test_slugify_non_string(self):
        self.assertEqual(self.server._slugify(123), "123")
        self.assertEqual(self.server._slugify(None), "song")

    def test_dotfile_filename_reslugged(self):
        path = self.server._resolve_output(".mp3", "nice hint")
        self.assertEqual(os.path.basename(path), "nice_hint.mp3")


class ListSongsTests(unittest.TestCase):
    def setUp(self):
        self.server = load_server()
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = self.tmp
        self.server.WORK_DIR = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_empty_dir(self):
        out = self.server.tool_list_songs({})
        self.assertEqual(out["structured"]["songs"], [])

    def test_lists_audio_newest_first_ignores_others(self):
        for name in ("a.mp3", "b.wav", "notes.txt"):
            with open(os.path.join(self.tmp, name), "w") as f:
                f.write("data")
        open(os.path.join(self.tmp, "reserved.mp3"), "w").close()  # 0-byte
        os.utime(os.path.join(self.tmp, "a.mp3"), (1000, 1000))
        out = self.server.tool_list_songs({})
        names = [os.path.basename(s["path"]) for s in out["structured"]["songs"]]
        self.assertEqual(names, ["b.wav", "a.mp3"])  # no .txt, no reservation

    def test_missing_dir_raises(self):
        with self.assertRaises(ValueError):
            self.server.tool_list_songs({"directory": "/nope/nope"})


if __name__ == "__main__":
    unittest.main()
