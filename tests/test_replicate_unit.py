"""Unit tests for the replicate server: the model registry, output
normalisation, slug validation, and the exact prediction bodies it sends."""
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from helpers import load_server


def _resp(payload):
    resp = io.BytesIO(json.dumps(payload).encode())
    resp.__enter__ = lambda *a: resp
    resp.__exit__ = lambda *a: False
    return resp


def _bytes_resp(raw):
    resp = io.BytesIO(raw)
    resp.__enter__ = lambda *a: resp
    resp.__exit__ = lambda *a: False
    return resp


class Gateway(object):
    """Stands in for urllib.request.urlopen. Serves predictions and files."""

    def __init__(self, output="https://cdn.example.com/out.mp3",
                 status="succeeded", audio=b"ID3fake", poll_statuses=None):
        self.calls = []
        self.output = output
        self.status = status
        self.audio = audio
        self.poll_statuses = list(poll_statuses or [])

    @property
    def posts(self):
        return [c for c in self.calls if c["method"] == "POST"]

    def prediction(self, status=None):
        return {"id": "pred-1", "status": status or self.status,
                "model": "owner/name", "output": self.output}

    def __call__(self, req, timeout=None, context=None):
        url = req.full_url
        self.calls.append({
            "url": url,
            "method": req.get_method(),
            "body": json.loads(req.data.decode()) if req.data else None,
            "headers": {k.lower(): v for k, v in req.headers.items()},
            "timeout": timeout,
        })
        if url.startswith("https://cdn."):
            return _bytes_resp(self.audio)
        if req.get_method() == "GET":
            status = (self.poll_statuses.pop(0) if self.poll_statuses
                      else self.status)
            return _resp(self.prediction(status))
        return _resp(self.prediction("starting" if self.poll_statuses
                                     else self.status))


class ReplicateTestCase(unittest.TestCase):
    def setUp(self):
        self.server = load_server("replicate")
        self.server.API_TOKEN = "test-token"
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = self.tmp
        self.server.WORK_DIR = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_tool(self, fn, args, gateway=None):
        gateway = gateway or Gateway()
        with mock.patch.object(self.server.urllib.request, "urlopen", gateway), \
                mock.patch.object(self.server.time, "sleep", lambda *a: None):
            return gateway, fn(args)


class RegistryTests(ReplicateTestCase):
    def test_every_entry_is_complete(self):
        for name, entry in self.server.MODELS.items():
            self.assertRegex(entry["slug"], r"^[\w.-]+/[\w.-]+$", name)
            self.assertNotIn(":", entry["slug"],
                             "%s pins a version hash, which will rot" % name)
            for key in ("prompt_field", "license", "notes"):
                self.assertTrue(entry.get(key) is not None, "%s.%s" % (name, key))

    def test_list_models_reports_licences(self):
        out = self.server.tool_list_models({})
        registry = out["structured"]["models"]
        self.assertEqual(set(registry), set(self.server.MODELS))
        self.assertIn("CC BY-NC", out["text"])   # the non-commercial warning
        self.assertTrue(registry["musicgen"]["melody_conditioning"])
        self.assertTrue(registry["ace-step"]["takes_lyrics"])
        self.assertFalse(registry["stable-audio"]["takes_lyrics"])

    def test_model_lookup_accepts_name_or_slug(self):
        name, _ = self.server._model_entry("ace-step")
        self.assertEqual(name, "ace-step")
        name, _ = self.server._model_entry("lucataco/ace-step")
        self.assertEqual(name, "ace-step")
        name, _ = self.server._model_entry("ACE-STEP")
        self.assertEqual(name, "ace-step")

    def test_unknown_model_lists_the_options(self):
        with self.assertRaises(ValueError) as ctx:
            self.server._model_entry("bogus")
        self.assertIn("ace-step", str(ctx.exception))
        self.assertIn("run_model", str(ctx.exception))

    def test_slug_validation(self):
        for good in ("owner/name", "own-er/na.me",
                     "owner/name:abc123def456"):
            self.assertEqual(self.server._validate_slug(good), good)
        for bad in ("", "justname", "a/b/c", "owner name", None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.server._validate_slug(bad)


class OutputNormalisationTests(ReplicateTestCase):
    def test_flattens_every_output_shape(self):
        urls = self.server._output_urls
        self.assertEqual(urls({"output": "https://x/a.wav"}),
                         [("output", "https://x/a.wav")])
        self.assertEqual(urls({"output": ["https://x/1.mp3"]}),
                         [("output", "https://x/1.mp3")])
        self.assertEqual(urls({"output": ["https://x/1.mp3", "https://x/2.mp3"]}),
                         [("output_1", "https://x/1.mp3"),
                          ("output_2", "https://x/2.mp3")])
        self.assertEqual(
            sorted(urls({"output": {"vocals": "https://x/v.mp3",
                                    "drums": "https://x/d.mp3"}})),
            [("drums", "https://x/d.mp3"), ("vocals", "https://x/v.mp3")])
        self.assertEqual(urls({"output": None}), [])
        self.assertEqual(urls({}), [])

    def test_non_url_strings_are_ignored(self):
        self.assertEqual(self.server._output_urls({"output": "not a url"}), [])

    def test_extension_comes_from_the_url(self):
        self.assertEqual(self.server._ext_from_url("https://x/a.wav"), ".wav")
        self.assertEqual(self.server._ext_from_url("https://x/a.mp3?sig=1"),
                         ".mp3")
        self.assertEqual(self.server._ext_from_url("https://x/nothing"), ".mp3")


class GenerateTests(ReplicateTestCase):
    def test_prompt_required(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_music({})

    def test_default_model_payload(self):
        gateway, result = self.run_tool(self.server.tool_generate_music, {
            "prompt": "lofi hiphop, dusty drums", "seconds": 30, "seed": 5})
        post = gateway.posts[0]
        self.assertTrue(post["url"].endswith(
            "/v1/models/lucataco/ace-step/predictions"))
        self.assertEqual(post["headers"]["authorization"], "Bearer test-token")
        self.assertEqual(post["body"]["input"], {
            "tags": "lofi hiphop, dusty drums", "duration": 30, "seed": 5})
        self.assertEqual(len(result["structured"]["files"]), 1)

    def test_field_names_are_mapped_per_model(self):
        gateway, _ = self.run_tool(self.server.tool_generate_music, {
            "prompt": "an ambient drone", "model": "stable-audio",
            "seconds": 45})
        self.assertEqual(gateway.posts[0]["body"]["input"],
                         {"prompt": "an ambient drone", "seconds_total": 45})

    def test_musicgen_carries_its_extras(self):
        gateway, _ = self.run_tool(self.server.tool_generate_music, {
            "prompt": "a marimba loop", "model": "musicgen", "seconds": 10})
        self.assertEqual(gateway.posts[0]["body"]["input"], {
            "model_version": "stereo-large", "output_format": "mp3",
            "prompt": "a marimba loop", "duration": 10})

    def test_lyrics_rejected_on_models_without_them(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_music({"prompt": "x", "lyrics": "la la",
                                             "model": "stable-audio"})
        self.assertIn("does not take lyrics", str(ctx.exception))

    def test_lyrics_mapped_where_supported(self):
        gateway, _ = self.run_tool(self.server.tool_generate_music, {
            "prompt": "pop", "lyrics": "[Verse]\nhello", "model": "yue"})
        self.assertEqual(gateway.posts[0]["body"]["input"]["lyrics"],
                         "[Verse]\nhello")

    def test_seconds_ignored_when_the_model_has_no_duration(self):
        gateway, _ = self.run_tool(self.server.tool_generate_music, {
            "prompt": "x", "model": "riffusion", "seconds": 20})
        self.assertNotIn("duration", gateway.posts[0]["body"]["input"])
        self.assertNotIn("seconds", gateway.posts[0]["body"]["input"])

    def test_extra_inputs_pass_through(self):
        gateway, _ = self.run_tool(self.server.tool_generate_music, {
            "prompt": "x", "extra_inputs": {"guidance_scale": 4}})
        self.assertEqual(gateway.posts[0]["body"]["input"]["guidance_scale"], 4)

    def test_wait_false_skips_polling(self):
        gateway, result = self.run_tool(self.server.tool_generate_music, {
            "prompt": "x", "wait": False})
        self.assertEqual(result["structured"]["prediction_id"], "pred-1")
        self.assertEqual(result["structured"]["files"], [])
        self.assertFalse([c for c in gateway.calls if c["method"] == "GET"])
        self.assertNotIn("prefer", gateway.posts[0]["headers"])

    def test_sync_mode_sets_the_prefer_header(self):
        gateway, _ = self.run_tool(self.server.tool_generate_music,
                                   {"prompt": "x"})
        self.assertEqual(gateway.posts[0]["headers"]["prefer"], "wait=60")

    def test_immediate_success_skips_the_poll(self):
        gateway, _ = self.run_tool(self.server.tool_generate_music,
                                   {"prompt": "x"})
        # the only GET should be the file download, not a status poll
        self.assertFalse([c for c in gateway.calls
                          if "/v1/predictions/" in c["url"]],
                         "sync mode already returned succeeded; no poll needed")

    def test_polls_until_terminal(self):
        gateway = Gateway(poll_statuses=["starting", "processing", "succeeded"])
        _, result = self.run_tool(self.server.tool_generate_music,
                                  {"prompt": "x"}, gateway=gateway)
        polls = [c for c in gateway.calls if c["method"] == "GET"
                 and "/v1/predictions/" in c["url"]]
        self.assertEqual(len(polls), 3)
        self.assertEqual(len(result["structured"]["files"]), 1)

    def test_failed_prediction_raises_with_detail(self):
        class Failing(Gateway):
            def __call__(self, req, timeout=None, context=None):
                if req.get_method() == "GET":
                    Gateway.__call__(self, req, timeout, context)
                    return _resp({"id": "pred-1", "status": "failed",
                                  "error": "CUDA out of memory"})
                return Gateway.__call__(self, req, timeout, context)
        gateway = Failing(poll_statuses=["starting"])
        with self.assertRaises(RuntimeError) as ctx:
            self.run_tool(self.server.tool_generate_music, {"prompt": "x"},
                          gateway=gateway)
        self.assertIn("CUDA out of memory", str(ctx.exception))


class StemTests(ReplicateTestCase):
    def make_wav(self, name="song.wav"):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(b"RIFF____WAVEfake")
        return path

    def stem_gateway(self):
        return Gateway(output={"vocals": "https://cdn.example.com/v.wav",
                               "drums": "https://cdn.example.com/d.wav",
                               "bass": "https://cdn.example.com/b.wav",
                               "other": "https://cdn.example.com/o.wav"})

    def test_local_file_is_inlined_as_a_data_uri(self):
        path = self.make_wav()
        gateway, result = self.run_tool(self.server.tool_separate_stems,
                                       {"path": path},
                                       gateway=self.stem_gateway())
        audio = gateway.posts[0]["body"]["input"]["audio"]
        self.assertTrue(audio.startswith("data:"), audio[:40])
        self.assertIn("base64,", audio)
        self.assertEqual(len(result["structured"]["files"]), 4)
        self.assertIn("align=false", result["text"])

    def test_url_is_passed_through(self):
        gateway, _ = self.run_tool(
            self.server.tool_separate_stems,
            {"path": "https://example.com/song.mp3"},
            gateway=self.stem_gateway())
        self.assertEqual(gateway.posts[0]["body"]["input"]["audio"],
                         "https://example.com/song.mp3")

    def test_requested_stems_are_kept_and_others_removed(self):
        path = self.make_wav()
        _, result = self.run_tool(self.server.tool_separate_stems,
                                  {"path": path, "stems": ["vocals", "drums"]},
                                  gateway=self.stem_gateway())
        labels = {f["label"] for f in result["structured"]["files"]}
        self.assertEqual(labels, {"vocals", "drums"})
        left = [f for f in os.listdir(self.tmp) if f.endswith(".wav")]
        # the source plus two kept stems; bass and other were deleted
        self.assertEqual(len(left), 3, left)

    def test_stems_accepts_a_comma_string(self):
        path = self.make_wav()
        _, result = self.run_tool(self.server.tool_separate_stems,
                                  {"path": path, "stems": "vocals"},
                                  gateway=self.stem_gateway())
        self.assertEqual({f["label"] for f in result["structured"]["files"]},
                         {"vocals"})

    def test_unknown_stem_is_rejected(self):
        path = self.make_wav()
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_separate_stems({"path": path,
                                             "stems": ["kazoo"]})
        self.assertIn("kazoo", str(ctx.exception))

    def test_format_validated(self):
        path = self.make_wav()
        with self.assertRaises(ValueError):
            self.server.tool_separate_stems({"path": path, "format": "ogg"})

    def test_missing_file(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_separate_stems({"path": "nope.wav"})
        self.assertIn("No such audio file", str(ctx.exception))

    def test_oversized_file_is_refused_with_advice(self):
        path = os.path.join(self.tmp, "big.wav")
        with open(path, "wb") as f:
            f.write(b"\0" * (25 * 1024 * 1024))
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_separate_stems({"path": path})
        self.assertIn("pass a URL", str(ctx.exception))


class MelodyAndRunTests(ReplicateTestCase):
    def make_wav(self):
        path = os.path.join(self.tmp, "hum.wav")
        with open(path, "wb") as f:
            f.write(b"RIFF____WAVEfake")
        return path

    def test_continue_melody_payload(self):
        gateway, _ = self.run_tool(self.server.tool_continue_melody, {
            "prompt": "full band arrangement", "melody_path": self.make_wav(),
            "seconds": 20})
        inputs = gateway.posts[0]["body"]["input"]
        self.assertTrue(gateway.posts[0]["url"].endswith(
            "/v1/models/meta/musicgen/predictions"))
        self.assertEqual(inputs["prompt"], "full band arrangement")
        self.assertTrue(inputs["input_audio"].startswith("data:"))
        self.assertEqual(inputs["duration"], 20)
        self.assertFalse(inputs["continuation"])

    def test_continue_melody_requires_both_args(self):
        with self.assertRaises(ValueError):
            self.server.tool_continue_melody({"prompt": "x"})
        with self.assertRaises(ValueError):
            self.server.tool_continue_melody({"melody_path": self.make_wav()})

    def test_run_model_passes_inputs_verbatim(self):
        gateway, _ = self.run_tool(self.server.tool_run_model, {
            "model": "owner/thing", "inputs": {"prompt": "x", "steps": 30}})
        self.assertTrue(gateway.posts[0]["url"].endswith(
            "/v1/models/owner/thing/predictions"))
        self.assertEqual(gateway.posts[0]["body"]["input"],
                         {"prompt": "x", "steps": 30})

    def test_run_model_inlines_at_prefixed_paths(self):
        gateway, _ = self.run_tool(self.server.tool_run_model, {
            "model": "owner/thing",
            "inputs": {"audio": "@" + self.make_wav()}})
        self.assertTrue(
            gateway.posts[0]["body"]["input"]["audio"].startswith("data:"))

    def test_run_model_accepts_a_json_string(self):
        gateway, _ = self.run_tool(self.server.tool_run_model, {
            "model": "owner/thing", "inputs": '{"prompt": "x"}'})
        self.assertEqual(gateway.posts[0]["body"]["input"], {"prompt": "x"})

    def test_run_model_validation(self):
        for args in ({"model": "bad slug", "inputs": {"a": 1}},
                     {"model": "owner/thing"},
                     {"model": "owner/thing", "inputs": {}},
                     {"model": "owner/thing", "inputs": "not json"}):
            with self.assertRaises(ValueError, msg=str(args)):
                self.server.tool_run_model(args)

    def test_pinned_version_uses_the_generic_endpoint(self):
        gateway, _ = self.run_tool(self.server.tool_run_model, {
            "model": "owner/thing:abcdef123456", "inputs": {"prompt": "x"}})
        self.assertTrue(gateway.posts[0]["url"].endswith("/v1/predictions"))
        self.assertEqual(gateway.posts[0]["body"]["version"], "abcdef123456")

    def test_get_prediction_single_check(self):
        gateway, result = self.run_tool(self.server.tool_get_prediction,
                                        {"prediction_id": "pred-1"})
        gets = [c for c in gateway.calls if "/v1/predictions/pred-1" in c["url"]]
        self.assertEqual(len(gets), 1)
        self.assertEqual(len(result["structured"]["files"]), 1)

    def test_get_prediction_requires_an_id(self):
        with self.assertRaises(ValueError):
            self.server.tool_get_prediction({})

    def test_get_prediction_download_false(self):
        _, result = self.run_tool(self.server.tool_get_prediction,
                                  {"prediction_id": "pred-1",
                                   "download": False})
        self.assertEqual(result["structured"]["files"], [])


class ErrorTests(ReplicateTestCase):
    def test_missing_token_message(self):
        self.server.API_TOKEN = ""
        with self.assertRaises(RuntimeError) as ctx:
            self.server.tool_generate_music({"prompt": "x"})
        self.assertIn("replicate_api_token", str(ctx.exception))

    def test_http_402_mentions_billing(self):
        def broke(req, timeout=None, context=None):
            raise self.server.urllib.error.HTTPError(
                "u", 402, "Payment Required", {}, io.BytesIO(b""))
        with mock.patch.object(self.server.urllib.request, "urlopen", broke):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_generate_music({"prompt": "x"})
        self.assertIn("billing", str(ctx.exception))

    def test_failed_download_leaves_no_zero_byte_file(self):
        class DeadCDN(Gateway):
            def __call__(inner, req, timeout=None, context=None):
                if req.full_url.startswith("https://cdn."):
                    raise self.server.urllib.error.URLError("dead")
                return Gateway.__call__(inner, req, timeout, context)
        _, result = self.run_tool(self.server.tool_generate_music,
                                  {"prompt": "x", "filename": "t.mp3"},
                                  gateway=DeadCDN())
        self.assertEqual(result["structured"]["files"], [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "t.mp3")))

    def test_list_songs_on_a_fresh_project(self):
        self.assertEqual(
            self.server.tool_list_songs({})["structured"]["songs"], [])


if __name__ == "__main__":
    unittest.main()
