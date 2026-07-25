"""Unit tests for the suno server: helpers, validation, and the exact request
bodies it sends to the gateway (guarded against drift from the documented
sunoapi.org / kie.ai schema)."""
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from helpers import load_server


def _resp(data):
    resp = io.BytesIO(data)
    resp.__enter__ = lambda *a: resp
    resp.__exit__ = lambda *a: False
    return resp


def record(status="SUCCESS", clips=2, task_id="task-123"):
    suno_data = [{
        "id": "clip-%d" % (i + 1),
        "audioUrl": "https://cdn.example.com/clip%d.mp3" % (i + 1),
        "streamAudioUrl": "https://cdn.example.com/stream%d" % (i + 1),
        "imageUrl": "https://cdn.example.com/cover%d.jpeg" % (i + 1),
        "title": "Take",
        "tags": "synthwave, neon",
        "duration": 121.5,
    } for i in range(clips)]
    return {"code": 200, "msg": "success", "data": {
        "taskId": task_id,
        "status": status,
        "response": {"taskId": task_id, "sunoData": suno_data},
        "errorCode": None,
        "errorMessage": None,
    }}


class FakeGateway(object):
    """Stands in for urllib.request.urlopen and records every call."""

    def __init__(self, records=None, audio=b"ID3fakemp3", task_id="task-123"):
        self.calls = []
        self.records = list(records) if records else [record()]
        self.audio = audio
        self.task_id = task_id

    @property
    def posts(self):
        return [c for c in self.calls if c["method"] == "POST"]

    def __call__(self, req, timeout=None, context=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        body = json.loads(req.data.decode()) if getattr(req, "data", None) else None
        self.calls.append({
            "url": url,
            "method": req.get_method() if hasattr(req, "get_method") else "GET",
            "body": body,
            "headers": {k.lower(): v for k, v in
                        getattr(req, "headers", {}).items()},
            "timeout": timeout,
        })
        if url.startswith("https://cdn."):
            return _resp(self.audio)
        if "record-info" in url:
            payload = (self.records.pop(0) if len(self.records) > 1
                       else self.records[0])
            return _resp(json.dumps(payload).encode())
        if "/generate/credit" in url:
            return _resp(json.dumps({"code": 200, "data": 42}).encode())
        return _resp(json.dumps({"code": 200, "msg": "success",
                                 "data": {"taskId": self.task_id}}).encode())


class SunoTestCase(unittest.TestCase):
    def setUp(self):
        self.server = load_server("suno")
        self.server.API_KEY = "test-key"
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = self.tmp
        self.server.WORK_DIR = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_tool(self, fn, args, gateway=None):
        """Run a tool against a fake gateway on a fake clock.

        Polling loops sleep between attempts; the fake clock makes sleeps
        advance time instantly so a timeout test costs no wall-clock seconds.
        """
        gateway = gateway or FakeGateway()
        clock = {"now": 1000.0}

        def sleep(seconds):
            clock["now"] += max(float(seconds or 0), 1.0)

        with mock.patch.object(self.server.urllib.request, "urlopen", gateway), \
                mock.patch.object(self.server.time, "time",
                                  lambda: clock["now"]), \
                mock.patch.object(self.server.time, "sleep", sleep):
            result = fn(args)
        return gateway, result


class ModelTests(SunoTestCase):
    def test_canonical_values_pass_through(self):
        for name in ("V3_5", "V4", "V4_5", "V4_5PLUS", "V5", "V5_5"):
            self.assertEqual(self.server._normalize_model(name), name)

    def test_loose_spellings_normalize(self):
        cases = {"v5": "V5", "4.5+": "V4_5PLUS", "v4.5": "V4_5",
                 "chirp-v3.5": "V3_5", " V5_5 ": "V5_5", "suno v4": "V4",
                 "V4_5plus": "V4_5PLUS"}
        for raw, want in cases.items():
            self.assertEqual(self.server._normalize_model(raw), want, raw)

    def test_unknown_model_is_friendly_error(self):
        with self.assertRaises(ValueError) as ctx:
            self.server._normalize_model("V9")
        self.assertIn("V5", str(ctx.exception))  # lists the valid values

    def test_empty_falls_back_to_default(self):
        self.assertEqual(self.server._normalize_model(None),
                         self.server.DEFAULT_MODEL)
        self.assertEqual(self.server._normalize_model(""),
                         self.server.DEFAULT_MODEL)

    def test_limits_are_enforced_per_model(self):
        long_style = "x" * 500
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({"style": long_style, "model": "V4"})
        self.assertIn("V4", str(ctx.exception))
        # the same style is fine on a wide-budget model
        gateway, _ = self.run_tool(self.server.tool_generate_song,
                                   {"style": long_style, "model": "V5"})
        self.assertEqual(gateway.posts[0]["body"]["style"], long_style)

    def test_lyrics_limit_enforced(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({"style": "pop", "model": "V4",
                                            "lyrics": "la " * 2000})
        self.assertIn("lyrics", str(ctx.exception))


class GenerateSongTests(SunoTestCase):
    def test_style_is_required(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({})
        self.assertIn("style", str(ctx.exception))

    def test_custom_mode_payload(self):
        gateway, result = self.run_tool(self.server.tool_generate_song, {
            "style": "dark synthwave, 110 BPM",
            "lyrics": "[Verse]\nNeon streets",
            "title": "Coast Road",
            "model": "v5",
            "negative_tags": "heavy metal",
            "vocal_gender": "female",
            "style_weight": 0.7,
            "weirdness": 0.35,
            "audio_weight": 0.5,
            "filename": "t.mp3",
        })
        post = gateway.posts[0]
        self.assertTrue(post["url"].endswith("/api/v1/generate"))
        self.assertEqual(post["headers"]["authorization"], "Bearer test-key")
        self.assertEqual(post["body"], {
            "customMode": True,
            "instrumental": False,
            "model": "V5",
            "style": "dark synthwave, 110 BPM",
            "title": "Coast Road",
            "prompt": "[Verse]\nNeon streets",
            "negativeTags": "heavy metal",
            "vocalGender": "f",
            "styleWeight": 0.7,
            "weirdnessConstraint": 0.35,
            "audioWeight": 0.5,
        })
        self.assertEqual(result["structured"]["status"], "SUCCESS")

    def test_no_lyrics_means_instrumental(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song,
                                   {"style": "ambient drone"})
        body = gateway.posts[0]["body"]
        self.assertTrue(body["instrumental"])
        self.assertNotIn("prompt", body)

    def test_explicit_instrumental_false_without_lyrics_is_error(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({"style": "pop",
                                            "instrumental": False})
        self.assertIn("lyrics", str(ctx.exception))

    def test_instrumental_true_with_lyrics_is_error(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_song({"style": "pop", "lyrics": "[Verse]\nx",
                                            "instrumental": True})

    def test_title_derived_from_style(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song,
                                   {"style": "dark synthwave, 110 BPM"})
        self.assertEqual(gateway.posts[0]["body"]["title"], "Dark Synthwave")

    def test_vocal_gender_validated(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_song({"style": "pop", "vocal_gender": "x"})

    def test_weights_range_checked(self):
        for bad in (1.5, -0.1):
            with self.assertRaises(ValueError):
                self.server.tool_generate_song({"style": "pop",
                                                "style_weight": bad})

    def test_stringified_booleans_and_numbers(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song, {
            "style": "pop", "instrumental": "true", "style_weight": "0.8"})
        body = gateway.posts[0]["body"]
        self.assertTrue(body["instrumental"])
        self.assertEqual(body["styleWeight"], 0.8)

    def test_both_takes_are_saved_and_numbered(self):
        gateway, result = self.run_tool(self.server.tool_generate_song,
                                        {"style": "pop", "filename": "t.mp3"})
        tracks = result["structured"]["tracks"]
        self.assertEqual([os.path.basename(t["path"]) for t in tracks],
                         ["t.mp3", "t_2.mp3"])
        self.assertEqual([t["clip_id"] for t in tracks], ["clip-1", "clip-2"])
        for track in tracks:
            with open(track["path"], "rb") as f:
                self.assertEqual(f.read(), b"ID3fakemp3")
        self.assertIn("clip_id", result["text"])

    def test_max_takes_limits_downloads(self):
        _, result = self.run_tool(self.server.tool_generate_song,
                                  {"style": "pop", "max_takes": 1})
        self.assertEqual(len(result["structured"]["tracks"]), 1)

    def test_wait_false_returns_task_id_without_polling(self):
        gateway, result = self.run_tool(self.server.tool_generate_song,
                                        {"style": "pop", "wait": False})
        self.assertEqual(result["structured"]["task_id"], "task-123")
        self.assertEqual(result["structured"]["tracks"], [])
        self.assertFalse([c for c in gateway.calls if "record-info" in c["url"]])

    def test_callback_url_passed_through_when_given(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song,
                                   {"style": "pop", "wait": False,
                                    "callback_url": "https://x.test/hook"})
        self.assertEqual(gateway.posts[0]["body"]["callBackUrl"],
                         "https://x.test/hook")

    def test_no_callback_url_by_default(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song,
                                   {"style": "pop", "wait": False})
        self.assertNotIn("callBackUrl", gateway.posts[0]["body"])

    def test_wav_filename_rejected_with_mp3_hint(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song({"style": "pop", "filename": "t.wav"})
        self.assertIn("mp3", str(ctx.exception))


class AutoModeTests(SunoTestCase):
    def test_non_custom_payload(self):
        gateway, _ = self.run_tool(self.server.tool_generate_song_auto,
                                   {"idea": "a song about leaving home"})
        self.assertEqual(gateway.posts[0]["body"], {
            "customMode": False,
            "instrumental": False,
            "model": "V5",
            "prompt": "a song about leaving home",
        })

    def test_idea_required(self):
        with self.assertRaises(ValueError):
            self.server.tool_generate_song_auto({})

    def test_idea_length_capped(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_generate_song_auto({"idea": "x" * 501})
        self.assertIn("500", str(ctx.exception))


class ExtendTests(SunoTestCase):
    def test_clip_id_required(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_extend_song({})
        self.assertIn("clip_id", str(ctx.exception))

    def test_reuses_source_params_by_default(self):
        gateway, _ = self.run_tool(self.server.tool_extend_song,
                                   {"clip_id": "clip-1"})
        post = gateway.posts[0]
        self.assertTrue(post["url"].endswith("/api/v1/generate/extend"))
        self.assertEqual(post["body"], {"audioId": "clip-1", "model": "V5",
                                        "defaultParamFlag": False})

    def test_override_requires_continue_at(self):
        with self.assertRaises(ValueError) as ctx:
            self.server.tool_extend_song({"clip_id": "clip-1",
                                          "style": "darksynth"})
        self.assertIn("continue_at", str(ctx.exception))

    def test_partial_override_is_rejected_before_the_gateway_sees_it(self):
        # the gateway needs style + title alongside a custom continue point
        for partial in ({"continue_at": 30},
                        {"continue_at": 30, "style": "darksynth"},
                        {"continue_at": 30, "title": "Descent"}):
            args = dict(partial, clip_id="clip-1")
            with self.assertRaises(ValueError) as ctx:
                self.server.tool_extend_song(args)
            self.assertIn("style and title", str(ctx.exception))

    def test_shaping_knobs_apply_to_extends_too(self):
        gateway, _ = self.run_tool(self.server.tool_extend_song, {
            "clip_id": "clip-1", "audio_weight": 0.8, "style_weight": 0.6,
            "weirdness": 0.2, "vocal_gender": "m",
            "negative_tags": "screaming"})
        self.assertEqual(gateway.posts[0]["body"], {
            "audioId": "clip-1", "model": "V5", "defaultParamFlag": False,
            "negativeTags": "screaming", "vocalGender": "m",
            "styleWeight": 0.6, "weirdnessConstraint": 0.2, "audioWeight": 0.8})

    def test_override_payload(self):
        gateway, _ = self.run_tool(self.server.tool_extend_song, {
            "clip_id": "clip-1", "continue_at": 58, "style": "darksynth",
            "title": "Descent", "model": "V4_5"})
        self.assertEqual(gateway.posts[0]["body"], {
            "audioId": "clip-1", "model": "V4_5", "defaultParamFlag": True,
            "continueAt": 58.0, "style": "darksynth", "title": "Descent"})


class PollingTests(SunoTestCase):
    def test_waits_through_pending_states(self):
        gateway = FakeGateway(records=[
            record(status="PENDING", clips=0),
            record(status="TEXT_SUCCESS", clips=0),
            record(status="SUCCESS"),
        ])
        _, result = self.run_tool(self.server.tool_generate_song,
                                  {"style": "pop"}, gateway=gateway)
        polls = [c for c in gateway.calls if "record-info" in c["url"]]
        self.assertEqual(len(polls), 3)
        self.assertEqual(len(result["structured"]["tracks"]), 2)

    def test_success_without_clips_keeps_polling(self):
        gateway = FakeGateway(records=[record(status="SUCCESS", clips=0),
                                       record(status="SUCCESS")])
        _, result = self.run_tool(self.server.tool_generate_song,
                                  {"style": "pop"}, gateway=gateway)
        self.assertEqual(len(result["structured"]["tracks"]), 2)

    def test_failed_status_raises_with_detail(self):
        bad = record(status="GENERATE_AUDIO_FAILED", clips=0)
        bad["data"]["errorMessage"] = "render died"
        gateway = FakeGateway(records=[bad])
        with self.assertRaises(RuntimeError) as ctx:
            self.run_tool(self.server.tool_generate_song, {"style": "pop"},
                          gateway=gateway)
        self.assertIn("render died", str(ctx.exception))

    def test_moderation_error_explains_itself(self):
        gateway = FakeGateway(records=[record(status="SENSITIVE_WORD_ERROR",
                                              clips=0)])
        with self.assertRaises(RuntimeError) as ctx:
            self.run_tool(self.server.tool_generate_song, {"style": "pop"},
                          gateway=gateway)
        self.assertIn("moderation", str(ctx.exception))

    def test_timeout_returns_partial_take(self):
        gateway = FakeGateway(records=[record(status="FIRST_SUCCESS", clips=1)])
        _, result = self.run_tool(self.server.tool_generate_song,
                                  {"style": "pop", "timeout": 30}, gateway=gateway)
        self.assertEqual(len(result["structured"]["tracks"]), 1)
        self.assertIn("may still be rendering", result["text"])

    def test_clip_shapes_are_tolerated(self):
        self.assertEqual(self.server._clips({}), [])
        self.assertEqual(self.server._clips({"response": None}), [])
        self.assertEqual(
            self.server._clips({"response": {"data": [{"id": "a"}]}}),
            [{"id": "a"}])
        self.assertEqual(self.server._clips({"response": [{"id": "b"}]}),
                         [{"id": "b"}])


class ErrorHandlingTests(SunoTestCase):
    def test_missing_key_message_is_helpful(self):
        self.server.API_KEY = ""
        with self.assertRaises(RuntimeError) as ctx:
            self.server.tool_check_credits({})
        self.assertIn("suno_api_key", str(ctx.exception))

    def test_envelope_error_code_is_translated(self):
        def broke(req, timeout=None, context=None):
            return _resp(json.dumps({"code": 429, "msg": "no credit"}).encode())
        with mock.patch.object(self.server.urllib.request, "urlopen", broke):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_check_credits({})
        self.assertIn("credits", str(ctx.exception))

    def test_http_401_points_at_the_key(self):
        def broke(req, timeout=None, context=None):
            raise self.server.urllib.error.HTTPError(
                "u", 401, "Unauthorized", {}, io.BytesIO(b"nope"))
        with mock.patch.object(self.server.urllib.request, "urlopen", broke):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_check_credits({})
        self.assertIn("suno_api_key", str(ctx.exception))

    def test_unreachable_host_is_friendly(self):
        def broke(req, timeout=None, context=None):
            raise self.server.urllib.error.URLError("boom")
        with mock.patch.object(self.server.urllib.request, "urlopen", broke):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_check_credits({})
        self.assertIn("Could not reach", str(ctx.exception))

    def test_failed_download_leaves_no_zero_byte_file(self):
        class DeadCDN(FakeGateway):
            def __call__(self, req, timeout=None, context=None):
                url = req.full_url if hasattr(req, "full_url") else str(req)
                if url.startswith("https://cdn."):
                    raise self.server_error
                return FakeGateway.__call__(self, req, timeout, context)
        gateway = DeadCDN()
        gateway.server_error = self.server.urllib.error.URLError("dead")
        _, result = self.run_tool(self.server.tool_generate_song,
                                  {"style": "pop", "filename": "t.mp3"},
                                  gateway=gateway)
        self.assertEqual(result["structured"]["tracks"], [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "t.mp3")))

    def test_missing_task_id_in_response_is_explained(self):
        def no_task(req, timeout=None, context=None):
            return _resp(json.dumps({"code": 200, "data": {}}).encode())
        with mock.patch.object(self.server.urllib.request, "urlopen", no_task):
            with self.assertRaises(RuntimeError) as ctx:
                self.server.tool_generate_song({"style": "pop"})
        self.assertIn("taskId", str(ctx.exception))


class TaskAndCreditTests(SunoTestCase):
    def test_get_song_task_single_check_downloads(self):
        gateway, result = self.run_tool(self.server.tool_get_song_task,
                                        {"task_id": "task-123"})
        polls = [c for c in gateway.calls if "record-info" in c["url"]]
        self.assertEqual(len(polls), 1)
        self.assertIn("taskId=task-123", polls[0]["url"])
        self.assertEqual(len(result["structured"]["tracks"]), 2)

    def test_get_song_task_requires_id(self):
        with self.assertRaises(ValueError):
            self.server.tool_get_song_task({})

    def test_download_false_skips_files(self):
        _, result = self.run_tool(self.server.tool_get_song_task,
                                  {"task_id": "task-123", "download": False})
        self.assertEqual(result["structured"]["tracks"], [])

    def test_check_credits(self):
        gateway, result = self.run_tool(self.server.tool_check_credits, {})
        self.assertTrue(gateway.calls[0]["url"].endswith("/api/v1/generate/credit"))
        self.assertEqual(result["structured"]["credits"], 42)


class LyricsTests(SunoTestCase):
    def lyrics_gateway(self, payload):
        class G(FakeGateway):
            def __call__(inner, req, timeout=None, context=None):
                url = req.full_url if hasattr(req, "full_url") else str(req)
                inner.calls.append({"url": url, "method": req.get_method(),
                                    "body": json.loads(req.data.decode())
                                    if getattr(req, "data", None) else None,
                                    "headers": {}, "timeout": timeout})
                if "record-info" in url:
                    return _resp(json.dumps(payload).encode())
                return _resp(json.dumps(
                    {"code": 200, "data": {"taskId": "lyr-1"}}).encode())
        return G()

    def test_lyrics_flow(self):
        payload = {"code": 200, "data": {
            "taskId": "lyr-1", "status": "SUCCESS",
            "response": {"data": [
                {"title": "Second Hook", "text": "[Verse]\nYour coat",
                 "status": "complete"}]}}}
        gateway, result = self.run_tool(self.server.tool_write_lyrics,
                                        {"prompt": "a quiet breakup song"},
                                        gateway=self.lyrics_gateway(payload))
        self.assertTrue(gateway.calls[0]["url"].endswith("/api/v1/lyrics"))
        self.assertEqual(gateway.calls[0]["body"]["prompt"],
                         "a quiet breakup song")
        self.assertIn("/api/v1/lyrics/record-info", gateway.calls[1]["url"])
        self.assertEqual(len(result["structured"]["lyrics"]), 1)
        self.assertIn("Your coat", result["text"])

    def test_lyrics_prompt_required(self):
        with self.assertRaises(ValueError):
            self.server.tool_write_lyrics({})

    def test_lyrics_shapes_are_tolerated(self):
        self.assertEqual(
            self.server._lyrics_texts({"response": {"text": "hi"}}),
            [{"title": "", "text": "hi", "status": None}])
        self.assertEqual(
            self.server._lyrics_texts({"response": [{"lyrics": "yo"}]}),
            [{"title": "", "text": "yo", "status": None}])
        self.assertEqual(self.server._lyrics_texts({}), [])


class OutputPathTests(SunoTestCase):
    def test_bare_name_goes_to_output_dir(self):
        self.server.OUTPUT_DIR = os.path.join(self.tmp, "out")
        path = self.server._resolve_output("track.mp3", "hint")
        self.assertEqual(path, os.path.join(self.server.OUTPUT_DIR, "track.mp3"))

    def test_none_derives_from_hint(self):
        path = self.server._resolve_output(None, "Dreamy Synthwave!")
        self.assertEqual(os.path.basename(path), "dreamy_synthwave.mp3")

    def test_missing_extension_defaults_mp3(self):
        self.assertTrue(self.server._resolve_output("mysong", "h").endswith(
            "mysong.mp3"))

    def test_relative_path_resolves_from_work_dir(self):
        path = self.server._resolve_output(os.path.join("sub", "t.mp3"), "h")
        self.assertEqual(path, os.path.join(self.tmp, "sub", "t.mp3"))

    def test_concurrent_resolves_never_collide(self):
        a = self.server._resolve_output("track.mp3", "hint")
        b = self.server._resolve_output("track.mp3", "hint")
        self.assertNotEqual(a, b)

    def test_dotfile_filename_reslugged(self):
        path = self.server._resolve_output(".mp3", "nice hint")
        self.assertEqual(os.path.basename(path), "nice_hint.mp3")


class ListSongsTests(SunoTestCase):
    def test_empty_dir(self):
        self.assertEqual(self.server.tool_list_songs({})["structured"]["songs"],
                         [])

    def test_lists_audio_newest_first_ignores_others(self):
        for name in ("a.mp3", "b.wav", "notes.txt"):
            with open(os.path.join(self.tmp, name), "w") as f:
                f.write("data")
        open(os.path.join(self.tmp, "reserved.mp3"), "w").close()
        os.utime(os.path.join(self.tmp, "a.mp3"), (1000, 1000))
        out = self.server.tool_list_songs({})
        names = [os.path.basename(s["path"]) for s in out["structured"]["songs"]]
        self.assertEqual(names, ["b.wav", "a.mp3"])

    def test_missing_dir_raises(self):
        with self.assertRaises(ValueError):
            self.server.tool_list_songs({"directory": "/nope/nope"})


if __name__ == "__main__":
    unittest.main()
