"""Unit tests for the mixdesk server.

Unlike the API integrations, there is nothing to mock here — mixdesk is pure
local DSP, so these tests synthesise audio with *known* tempo, key, loudness,
and peak, and check the analysers recover them. A click track at 120 BPM over
an A-minor triad has ground truth by construction.
"""
import math
import os
import shutil
import tempfile
import unittest
from array import array

from helpers import load_server

RATE = 22050


def triad_click(server, bpm=120.0, seconds=8.0, root_midi=57, minor=True,
                offset=0.0, amp=0.12, rate=RATE):
    """Impulses on the beat over a sustained triad: tempo and key both known.

    root_midi 57 is A3, so the default is A minor at 120 BPM.
    """
    n = int(seconds * rate)
    chan = array("f", [0.0]) * n
    third = 3 if minor else 4
    for semi in (0, third, 7):
        freq = 440.0 * 2 ** ((root_midi + semi - 69) / 12.0)
        step = 2 * math.pi * freq / rate
        for i in range(n):
            chan[i] += amp * math.sin(step * i)
    beat = offset
    while beat < seconds:
        start = int(beat * rate)
        for i in range(min(1200, n - start)):
            chan[start + i] += 0.55 * math.exp(-i / 260.0) * math.sin(
                2 * math.pi * 62.0 * i / rate)
        beat += 60.0 / bpm
    return server.Audio(rate, [chan, array("f", chan)])


def sine(server, freq=1000.0, seconds=3.0, amp=0.1, rate=48000):
    n = int(seconds * rate)
    chan = array("f", [0.0]) * n
    step = 2 * math.pi * freq / rate
    for i in range(n):
        chan[i] = amp * math.sin(step * i)
    return server.Audio(rate, [chan, array("f", chan)])


class MixdeskTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = load_server("mixdesk")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.server.OUTPUT_DIR = self.tmp
        self.server.WORK_DIR = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, audio):
        path = os.path.join(self.tmp, name)
        self.server._write_wav(path, audio)
        return path


class WavIOTests(MixdeskTestCase):
    def test_round_trip_preserves_samples(self):
        audio = triad_click(self.server, seconds=1.0)
        path = self.write("rt.wav", audio)
        back = self.server._read_wav(path)
        self.assertEqual(back.rate, audio.rate)
        self.assertEqual(len(back.channels), 2)
        self.assertEqual(back.frames, audio.frames)
        # 16-bit quantisation is the only difference allowed
        for i in range(0, audio.frames, 997):
            self.assertAlmostEqual(back.channels[0][i], audio.channels[0][i],
                                   delta=1.0 / 32000)

    def test_max_seconds_truncates_the_read(self):
        path = self.write("long.wav", triad_click(self.server, seconds=4.0))
        short = self.server._read_wav(path, max_seconds=1.0)
        self.assertAlmostEqual(short.seconds, 1.0, delta=0.01)

    def test_mono_downmix_averages(self):
        left = array("f", [1.0, 1.0])
        right = array("f", [-1.0, 0.0])
        audio = self.server.Audio(RATE, [left, right])
        self.assertEqual(list(audio.mono()), [0.0, 0.5])

    def test_non_wav_without_ffmpeg_is_a_clear_error(self):
        fake = os.path.join(self.tmp, "not_really.mp3")
        with open(fake, "wb") as f:
            f.write(b"\x00" * 128)
        if self.server.FFMPEG:
            self.skipTest("ffmpeg present; the no-ffmpeg path is unreachable")
        with self.assertRaises(RuntimeError) as ctx:
            self.server.load_audio(fake)
        self.assertIn("ffmpeg", str(ctx.exception))


class TempoTests(MixdeskTestCase):
    def detect(self, **kwargs):
        audio = triad_click(self.server, **kwargs)
        env, env_rate = self.server.onset_envelope(audio.mono(), audio.rate)
        return self.server.estimate_tempo(env, env_rate)

    def test_recovers_known_tempos(self):
        for bpm in (90.0, 120.0, 140.0):
            got, confidence = self.detect(bpm=bpm, seconds=8.0)
            self.assertAlmostEqual(got, bpm, delta=2.5,
                                   msg="detected %.2f for %g BPM" % (got, bpm))
            self.assertGreater(confidence, 0.5)

    def test_onset_envelope_is_sparse(self):
        """A dense envelope means the flux is tracking waveform ripple rather
        than onsets, which used to make every track detect as the same tempo."""
        audio = triad_click(self.server, bpm=120.0, seconds=8.0)
        env, env_rate = self.server.onset_envelope(audio.mono(), audio.rate)
        spikes = sum(1 for v in env if v > 0)
        beats = 8.0 * 120.0 / 60.0
        self.assertLess(spikes, beats * 4,
                        "%d spikes for ~%d beats — envelope is noise" %
                        (spikes, beats))
        self.assertGreater(spikes, beats * 0.5)

    def test_beat_offset_finds_the_phase(self):
        audio = triad_click(self.server, bpm=120.0, seconds=8.0, offset=0.25)
        env, env_rate = self.server.onset_envelope(audio.mono(), audio.rate)
        bpm, _ = self.server.estimate_tempo(env, env_rate)
        offset = self.server.beat_offset(env, env_rate, bpm)
        # the phase is only defined modulo one beat (0.5s at 120 BPM)
        self.assertAlmostEqual(offset % 0.5, 0.25, delta=0.07)

    def test_silence_does_not_crash(self):
        quiet = self.server.Audio(RATE, [array("f", [0.0]) * RATE])
        env, env_rate = self.server.onset_envelope(quiet.mono(), RATE)
        bpm, confidence = self.server.estimate_tempo(env, env_rate)
        self.assertIsInstance(bpm, float)


class KeyTests(MixdeskTestCase):
    def detect(self, root_midi, minor):
        audio = triad_click(self.server, seconds=6.0, root_midi=root_midi,
                            minor=minor)
        chroma = self.server.chroma_vector(audio.mono(), audio.rate)
        tonic, mode, _ = self.server.estimate_key(chroma)
        return self.server.key_name(tonic, mode)

    def test_recovers_known_keys(self):
        # a rotation bug here is silent and poisons every transposition, so
        # check tonics that would collide under an off-by-N mapping
        for root, minor, want in ((57, True, "A minor"), (60, False, "C major"),
                                  (54, True, "F# minor"), (67, False, "G major")):
            self.assertEqual(self.detect(root, minor), want)

    def test_chroma_concentrates_on_the_triad(self):
        # The loudest pitch class is often the fifth, not the tonic — which is
        # exactly why key-finding correlates against a profile instead of
        # taking an argmax. What must hold is that the triad dominates.
        audio = triad_click(self.server, seconds=6.0, root_midi=57, minor=True)
        chroma = self.server.chroma_vector(audio.mono(), audio.rate)
        triad = {9, 0, 4}   # A, C, E
        top3 = {i for i, _ in sorted(enumerate(chroma), key=lambda p: -p[1])[:3]}
        self.assertTrue(triad & top3, "triad absent from the top of %s" % chroma)
        self.assertGreater(sum(chroma[i] for i in triad), 0.5)

    def test_parse_key_accepts_the_usual_spellings(self):
        cases = {"A minor": (9, "minor"), "Am": (9, "minor"),
                 "a min": (9, "minor"), "C": (0, "major"),
                 "C major": (0, "major"), "F# minor": (6, "minor"),
                 "Bb major": (10, "major"), "Eb": (3, "major")}
        for text, want in cases.items():
            self.assertEqual(self.server.parse_key(text), want, text)

    def test_parse_key_rejects_nonsense(self):
        with self.assertRaises(ValueError):
            self.server.parse_key("banana")

    def test_key_round_trips_through_naming(self):
        for tonic in range(12):
            for mode in ("major", "minor"):
                name = self.server.key_name(tonic, mode)
                self.assertEqual(self.server.parse_key(name), (tonic, mode))


class HarmonicMathTests(MixdeskTestCase):
    def test_circle_of_fifths_distance(self):
        pitch = self.server.PITCHES.index
        cases = [
            (("A", "minor"), ("C", "major"), 0),   # relative major/minor
            (("C", "major"), ("G", "major"), 1),   # a fifth apart
            (("C", "major"), ("F", "major"), 1),   # a fourth apart
            (("C", "major"), ("F#", "major"), 6),  # tritone: as far as it goes
            (("E", "minor"), ("G", "major"), 0),
        ]
        for (ka, ma), (kb, mb), want in cases:
            self.assertEqual(
                self.server.circle_distance(pitch(ka), ma, pitch(kb), mb),
                want, "%s %s -> %s %s" % (ka, ma, kb, mb))

    def test_distance_is_symmetric_and_bounded(self):
        for a in range(12):
            for b in range(12):
                d = self.server.circle_distance(a, "major", b, "major")
                self.assertEqual(d, self.server.circle_distance(b, "major",
                                                                a, "major"))
                self.assertTrue(0 <= d <= 6)

    def test_semitone_delta_takes_the_short_way(self):
        self.assertEqual(self.server.semitone_delta(9, 0), 3)    # A -> C up
        self.assertEqual(self.server.semitone_delta(0, 9), -3)   # C -> A down
        self.assertEqual(self.server.semitone_delta(0, 6), 6)
        self.assertEqual(self.server.semitone_delta(0, 0), 0)
        for a in range(12):
            for b in range(12):
                self.assertTrue(-6 <= self.server.semitone_delta(a, b) <= 6)


class LoudnessTests(MixdeskTestCase):
    def test_lufs_of_a_known_sine(self):
        # -20 dBFS 997 Hz on both channels: mean square 0.005 per channel,
        # summed 0.01, plus the -0.691 offset and ~0 dB of K-weighting at 1 kHz
        measured = self.server.loudness_lufs(sine(self.server, amp=0.1))
        self.assertAlmostEqual(measured, -20.7, delta=1.5)

    def test_lufs_scales_with_amplitude(self):
        quiet = self.server.loudness_lufs(sine(self.server, amp=0.1))
        loud = self.server.loudness_lufs(sine(self.server, amp=0.2))
        self.assertAlmostEqual(loud - quiet, 6.02, delta=0.3)

    def test_true_peak_of_a_known_amplitude(self):
        self.assertAlmostEqual(
            self.server.true_peak_db(sine(self.server, amp=0.5, seconds=0.5)),
            -6.02, delta=0.3)

    def test_normalize_hits_the_target(self):
        audio = triad_click(self.server, seconds=6.0)
        info = self.server.normalize_loudness(audio, -14.0, -1.0)
        self.assertIsNotNone(info["measured_lufs"])
        self.assertAlmostEqual(self.server.loudness_lufs(audio), -14.0,
                               delta=1.0)

    def test_limiter_never_exceeds_the_ceiling(self):
        """A smoothed envelope without look-ahead overshoots on transients —
        this is the regression guard for that."""
        audio = triad_click(self.server, seconds=6.0, amp=0.2)
        self.server.gain_audio(audio, 18.0)   # drive it well over full scale
        self.server.normalize_loudness(audio, -6.0, -1.0)
        self.assertLessEqual(self.server.true_peak_db(audio), -1.0 + 0.01)

    def test_too_short_for_a_block_returns_none(self):
        tiny = self.server.Audio(48000, [array("f", [0.1]) * 100])
        self.assertIsNone(self.server.loudness_lufs(tiny))

    def test_sliding_min(self):
        got = list(self.server._sliding_min(array("f", [5, 1, 4, 3, 2, 9]), 2))
        self.assertEqual(got, [1.0, 1.0, 2.0, 2.0, 2.0, 9.0])

    def test_sliding_min_window_larger_than_input(self):
        got = list(self.server._sliding_min(array("f", [3, 1, 2]), 10))
        self.assertEqual(got, [1.0, 1.0, 2.0])


class StretchTests(MixdeskTestCase):
    def test_length_follows_alpha(self):
        src = triad_click(self.server, seconds=6.0).channels[0]
        for alpha in (0.8, 1.25):
            out = self.server.wsola(src, alpha, RATE)
            self.assertAlmostEqual(len(out) / float(len(src)), alpha,
                                   delta=0.06)

    def test_energy_survives_the_overlap_add(self):
        """A broken overlap-add cancels to near-silence instead of erroring."""
        src = triad_click(self.server, seconds=6.0).channels[0]
        rms_in = math.sqrt(sum(v * v for v in src) / len(src))
        for alpha in (0.8, 1.25):
            out = self.server.wsola(src, alpha, RATE)
            rms_out = math.sqrt(sum(v * v for v in out) / len(out))
            self.assertAlmostEqual(20 * math.log10(rms_out / rms_in), 0.0,
                                   delta=2.0)

    def test_tiny_ratios_are_passed_through_untouched(self):
        src = triad_click(self.server, seconds=1.0).channels[0]
        out = self.server.wsola(src, 1.001, RATE)
        self.assertEqual(len(out), len(src))

    def test_stretching_changes_the_detected_tempo(self):
        audio = triad_click(self.server, bpm=120.0, seconds=8.0)
        stretched = self.server.stretch_audio(audio, 120.0 / 100.0)
        env, env_rate = self.server.onset_envelope(stretched.mono(),
                                                   stretched.rate)
        bpm, _ = self.server.estimate_tempo(env, env_rate)
        self.assertAlmostEqual(bpm, 100.0, delta=3.0)

    def test_transposition_moves_the_key_and_keeps_the_length(self):
        audio = triad_click(self.server, seconds=6.0, root_midi=57, minor=True)
        up = self.server.transpose_audio(audio.copy(), 3)   # A minor -> C minor
        tonic, mode, _ = self.server.estimate_key(
            self.server.chroma_vector(up.mono(), up.rate))
        self.assertEqual(self.server.key_name(tonic, mode), "C minor")
        self.assertAlmostEqual(up.seconds, audio.seconds, delta=0.25)

    def test_empty_input_is_handled(self):
        self.assertEqual(len(self.server.wsola(array("f"), 1.5, RATE)), 0)


class MixToolTests(MixdeskTestCase):
    def two_tracks(self):
        a = self.write("a.wav", triad_click(self.server, bpm=120.0, seconds=6.0,
                                            root_midi=57, minor=True))
        b = self.write("b.wav", triad_click(self.server, bpm=128.0, seconds=6.0,
                                            root_midi=60, minor=False))
        return a, b

    def test_analyze_track_reports_everything(self):
        path = self.write("solo.wav", triad_click(self.server, bpm=120.0,
                                                  seconds=8.0))
        out = self.server.tool_analyze_track({"path": path})
        report = out["structured"]
        self.assertAlmostEqual(report["bpm"], 120.0, delta=2.5)
        self.assertEqual(report["key"], "A minor")
        self.assertIsNotNone(report["lufs"])
        self.assertIn("low", report["band_balance_db"])
        self.assertIn("tempo", out["text"])

    def test_analyze_missing_file(self):
        with self.assertRaises(ValueError):
            self.server.tool_analyze_track({"path": "nope.wav"})

    def test_match_tracks_plans_a_common_grid(self):
        a, b = self.two_tracks()
        plan = self.server.tool_match_tracks({"paths": [a, b]})["structured"]
        self.assertAlmostEqual(plan["target_bpm"], 120.0, delta=2.5)
        self.assertEqual(plan["target_key"], "A minor")
        second = plan["tracks"][1]
        # 128 -> 120 is about -6%, and C major -> A minor is -3 semitones
        self.assertAlmostEqual(second["stretch_percent"], -6.3, delta=3.0)
        self.assertEqual(second["transpose_semitones"], -3)
        self.assertEqual(plan["tracks"][0]["transpose_semitones"], 0)
        self.assertTrue(plan["notes"])

    def test_match_requires_two_paths(self):
        a, _ = self.two_tracks()
        with self.assertRaises(ValueError):
            self.server.tool_match_tracks({"paths": [a]})

    def test_match_honours_explicit_targets(self):
        a, b = self.two_tracks()
        plan = self.server.tool_match_tracks(
            {"paths": [a, b], "target_bpm": 100, "target_key": "E minor"}
        )["structured"]
        self.assertEqual(plan["target_bpm"], 100.0)
        self.assertEqual(plan["target_key"], "E minor")

    def test_match_warns_about_extreme_stretches(self):
        a = self.write("slow.wav", triad_click(self.server, bpm=70.0,
                                               seconds=8.0))
        b = self.write("fast.wav", triad_click(self.server, bpm=175.0,
                                               seconds=8.0))
        plan = self.server.tool_match_tracks({"paths": [a, b]})["structured"]
        # 175 -> 70 is impossible directly; halving gives 87.5, still a long way
        self.assertTrue(any("stretch" in n for n in plan["notes"]),
                        plan["notes"])

    def test_mix_tracks_writes_a_normalised_file(self):
        a, b = self.two_tracks()
        out = self.server.tool_mix_tracks({
            "layers": [{"path": a},
                       {"path": b, "gain_db": -4, "highpass_hz": 200,
                        "pan": 0.3}],
            "out": "mix.wav", "target_lufs": -14})
        result = out["structured"]
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertEqual(len(result["layers"]), 2)
        mixed = self.server.load_audio(result["path"])
        self.assertEqual(len(mixed.channels), 2)
        self.assertAlmostEqual(self.server.loudness_lufs(mixed), -14.0,
                               delta=1.2)
        self.assertLessEqual(self.server.true_peak_db(mixed), -1.0 + 0.01)

    def test_mix_accepts_bare_strings_as_layers(self):
        a, b = self.two_tracks()
        out = self.server.tool_mix_tracks({"layers": [a, b], "out": "m2.wav"})
        self.assertEqual(len(out["structured"]["layers"]), 2)

    def test_mix_respects_mute_and_start_offset(self):
        a, b = self.two_tracks()
        out = self.server.tool_mix_tracks({
            "layers": [{"path": a}, {"path": b, "mute": True}],
            "out": "m3.wav"})
        self.assertEqual(len(out["structured"]["layers"]), 1)
        delayed = self.server.tool_mix_tracks({
            "layers": [{"path": a}, {"path": b, "start_seconds": 2.0}],
            "align": False, "out": "m4.wav"})
        self.assertGreater(delayed["structured"]["seconds"], 7.5)

    def test_mix_all_muted_is_an_error(self):
        a, _ = self.two_tracks()
        with self.assertRaises(ValueError):
            self.server.tool_mix_tracks({"layers": [{"path": a, "mute": True}]})

    def test_mix_requires_layers(self):
        with self.assertRaises(ValueError):
            self.server.tool_mix_tracks({})
        with self.assertRaises(ValueError):
            self.server.tool_mix_tracks({"layers": [{"gain_db": 3}]})

    def test_mix_duration_trims(self):
        a, b = self.two_tracks()
        out = self.server.tool_mix_tracks({
            "layers": [{"path": a}, {"path": b}], "duration_seconds": 3.0,
            "out": "m5.wav"})
        self.assertAlmostEqual(out["structured"]["seconds"], 3.0, delta=0.05)

    def test_align_false_skips_stretching(self):
        a, b = self.two_tracks()
        out = self.server.tool_mix_tracks({
            "layers": [{"path": a}, {"path": b}], "align": False,
            "out": "m6.wav"})
        for layer in out["structured"]["layers"]:
            self.assertEqual(layer["stretch"], 1.0)
            self.assertEqual(layer["transpose_semitones"], 0)

    def test_crossfade_writes_a_longer_file(self):
        a, b = self.two_tracks()
        out = self.server.tool_crossfade_tracks({
            "from_path": a, "to_path": b, "beats": 8, "at_seconds": 3.0,
            "out": "xf.wav"})
        result = out["structured"]
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertGreater(result["seconds"], 6.0)
        self.assertEqual(result["beats"], 8)

    def test_crossfade_rejects_a_bad_curve(self):
        a, b = self.two_tracks()
        with self.assertRaises(ValueError):
            self.server.tool_crossfade_tracks({"from_path": a, "to_path": b,
                                               "curve": "sideways"})

    def test_loop_section_length_is_bar_accurate(self):
        a, _ = self.two_tracks()
        out = self.server.tool_loop_section({
            "path": a, "beats": 4, "repeats": 3, "bpm": 120,
            "start_seconds": 0.0, "out": "loop.wav"})
        # 4 beats at 120 BPM = 2s, three times = 6s (minus the splices)
        self.assertAlmostEqual(out["structured"]["seconds"], 6.0, delta=0.1)

    def test_loop_past_the_end_is_an_error(self):
        a, _ = self.two_tracks()
        with self.assertRaises(ValueError):
            self.server.tool_loop_section({"path": a, "beats": 64,
                                           "repeats": 2, "bpm": 120})

    def test_master_track_hits_target_and_ceiling(self):
        a, _ = self.two_tracks()
        out = self.server.tool_master_track({
            "path": a, "target_lufs": -9, "highpass_hz": 30,
            "out": "master.wav"})
        result = out["structured"]
        self.assertAlmostEqual(result["final_lufs"], -9.0, delta=1.0)
        self.assertLessEqual(result["final_true_peak_dbtp"], -1.0 + 0.01)

    def test_convert_wav_to_wav_is_a_copy(self):
        a, _ = self.two_tracks()
        out = self.server.tool_convert_audio({"path": a, "out": "copy.wav"})
        self.assertEqual(os.path.getsize(out["structured"]["path"]),
                         os.path.getsize(a))

    def test_convert_refuses_to_overwrite_itself(self):
        a, _ = self.two_tracks()
        with self.assertRaises(ValueError):
            self.server.tool_convert_audio({"path": a, "out": a})

    def test_list_audio(self):
        self.assertEqual(self.server.tool_list_audio({})["structured"]["files"],
                         [])
        self.two_tracks()
        listed = self.server.tool_list_audio({})["structured"]["files"]
        self.assertEqual({os.path.basename(f["path"]) for f in listed},
                         {"a.wav", "b.wav"})

    def test_list_audio_bad_directory(self):
        with self.assertRaises(ValueError):
            self.server.tool_list_audio({"directory": "/nope/nope"})


class ValidationTests(MixdeskTestCase):
    def test_out_of_range_numbers_are_rejected(self):
        a = self.write("v.wav", triad_click(self.server, seconds=2.0))
        cases = [
            (self.server.tool_mix_tracks,
             {"layers": [{"path": a, "pan": 4}]}),
            (self.server.tool_mix_tracks,
             {"layers": [{"path": a}], "target_lufs": 5}),
            (self.server.tool_master_track, {"path": a, "ceiling_dbtp": 3}),
            (self.server.tool_loop_section, {"path": a, "repeats": 999}),
            (self.server.tool_crossfade_tracks,
             {"from_path": a, "to_path": a, "beats": 999}),
        ]
        for fn, args in cases:
            with self.assertRaises(ValueError, msg=str(args)):
                fn(args)

    def test_non_numeric_is_a_friendly_error(self):
        with self.assertRaises(ValueError) as ctx:
            self.server._as_number("soon", "target_lufs", -40, 0)
        self.assertIn("target_lufs", str(ctx.exception))

    def test_as_bool_handles_stringified_false(self):
        self.assertFalse(self.server._as_bool("false"))
        self.assertTrue(self.server._as_bool("true"))
        self.assertTrue(self.server._as_bool(None, default=True))

    def test_non_wav_output_without_ffmpeg_is_rejected_early(self):
        if self.server.FFMPEG:
            self.skipTest("ffmpeg present; mp3 output is allowed")
        with self.assertRaises(ValueError) as ctx:
            self.server._resolve_output("out.mp3", "hint")
        self.assertIn("ffmpeg", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
