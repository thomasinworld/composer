#!/usr/bin/env python3
"""mixdesk MCP server — analyse, align, and mix generated audio.

Part of composer (https://github.com/thomasinworld/composer): MCP servers +
agent skills for AI creative tools.

Every other integration in composer *makes* audio. This one is what you use
afterwards: measure what you got, work out whether two tracks can live in the
same bar, bend them onto a common grid, and sum them into something new.

No API key, no network, no pip. All DSP is pure Python on the stdlib `wave`
module. ffmpeg is used only to decode/encode formats `wave` can't (mp3, m4a,
flac) and is optional — everything works on WAV without it.

The maths, in the order the tools apply it:

  1. tempo      multi-band energy flux through a biquad filterbank, then
                autocorrelation of the onset envelope with a log-normal prior
                around 120 BPM, plus an octave-error check
  2. beat grid  cross-correlation of the onset envelope against a pulse train
                at the detected period, to find the phase of beat one
  3. key        magnitude spectra on sampled frames folded into a 12-bin
                chroma vector, correlated against the Krumhansl-Kessler major
                and minor profiles at all 12 rotations
  4. loudness   ITU-R BS.1770 K-weighting (two biquads, bilinear-transformed
                for the file's own sample rate) with 400 ms gated blocks
  5. alignment  WSOLA time-stretch (transient-preserving, coarse-to-fine
                correlation search) and resample-plus-restretch transposition
  6. summing    constant-power panning, per-layer biquad filters, then a sum
                normalised to a target LUFS and true-peak limited

Tools:
  analyze_track     — tempo, key, loudness, peak, band balance
  match_tracks      — can these play together? target tempo/key + per-track ops
  align_track       — stretch and transpose one track onto a target grid
  mix_tracks        — layer several tracks into one mix
  crossfade_tracks  — beat-matched transition between two tracks
  loop_section      — pull N bars out and repeat them
  master_track      — loudness-normalise and true-peak limit
  convert_audio     — format conversion (needs ffmpeg)
  list_audio        — browse audio files

Register in a project's .mcp.json:
  {"mcpServers": {"mixdesk": {"command": "python3",
                              "args": ["/path/to/composer/src/mixdesk/server.py"]}}}

Config via environment (or .env in this dir, the repo root, or the cwd):
  mix_output_dir  / MIX_OUTPUT_DIR  — where renders land; defaults to <cwd>/output
  mix_ffmpeg      / MIX_FFMPEG      — ffmpeg binary; defaults to whatever is on PATH
  mix_max_seconds / MIX_MAX_SECONDS — analysis cap in seconds (default 180)
"""

import cmath
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from array import array

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(BASE_DIR))
WORK_DIR = os.getcwd()  # the client project that launched us
AUDIO_EXTS = (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff", ".aif")

# ── load .env (server dir, then composer repo root, then client cwd) ──────
for _dotenv in (os.path.join(BASE_DIR, ".env"),
                os.path.join(REPO_ROOT, ".env"),
                os.path.join(WORK_DIR, ".env")):
    if os.path.exists(_dotenv):
        with open(_dotenv) as _f:
            for _line in _f:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _v = _line.split("=", 1)
                    os.environ.setdefault(_k.strip(), _v.strip())


def _env(name, default=""):
    return os.environ.get(name) or os.environ.get(name.upper()) or default


OUTPUT_DIR = os.path.abspath(_env("mix_output_dir", os.path.join(WORK_DIR, "output")))
FFMPEG = _env("mix_ffmpeg") or shutil.which("ffmpeg") or ""
MAX_SECONDS = float(_env("mix_max_seconds", "180") or 180)

SERVER_INFO = {"name": "mixdesk", "version": "1.0.0"}
# Versions this server implements. 2025-03-26 is deliberately absent: that
# revision requires JSON-RPC batch support, which this server does not do.
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-06-18")
SERVER_INSTRUCTIONS = (
    "Analyses and mixes audio files locally — no API key, no network. Use "
    "analyze_track to get tempo, key, and loudness; match_tracks to check "
    "whether two generated songs can share a grid and what it would take; "
    "mix_tracks to layer them (it time-stretches and transposes onto a common "
    "tempo and key, then sums to a target LUFS). Works on WAV with no "
    "dependencies; mp3 needs ffmpeg on PATH. A three-minute mix takes tens of "
    "seconds of CPU — that is expected, not a hang. The mixdesk skill "
    "(composer/skills/mixdesk) explains the signal chain and the failure modes."
)

PITCHES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

# Krumhansl-Kessler tonal hierarchy profiles — the standard reference vectors
# for key-finding by correlation.
KK_MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
KK_MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


def log(msg):
    sys.stderr.write("[mixdesk] %s\n" % msg)
    sys.stderr.flush()


# ── generic helpers ───────────────────────────────────────────────────────

def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _as_number(value, name, lo, hi, cast=float, default=None):
    if value is None or value == "":
        return default
    try:
        num = cast(float(value))
    except (TypeError, ValueError):
        raise ValueError("%s must be a number between %s and %s" % (name, lo, hi))
    if not lo <= num <= hi:
        raise ValueError("%s must be between %s and %s" % (name, lo, hi))
    return num


def _slugify(text, fallback="mix"):
    import re
    slug = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return (slug[:48].rstrip("_")) or fallback


def _resolve_input(path, label="path"):
    if not path:
        raise ValueError("%s is required" % label)
    path = os.path.expanduser(str(path))
    if not os.path.isabs(path):
        candidates = [os.path.join(WORK_DIR, path), os.path.join(OUTPUT_DIR, path)]
    else:
        candidates = [path]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    raise ValueError("No such audio file: %s" % path)


def _resolve_output(filename, hint, default_ext=".wav"):
    filename = str(filename) if filename else ""
    if not filename:
        filename = _slugify(hint) + default_ext
    filename = os.path.expanduser(filename)
    if not os.path.splitext(filename)[1]:
        filename += default_ext
    if os.path.isabs(filename):
        path = filename
    elif os.sep in filename:
        path = os.path.join(WORK_DIR, filename)
    else:
        path = os.path.join(OUTPUT_DIR, filename)
    ext = os.path.splitext(path)[1].lower()
    if ext != ".wav" and not FFMPEG:
        raise ValueError(
            "Writing %s needs ffmpeg on PATH (or mix_ffmpeg set). Use a .wav "
            "filename to stay dependency-free." % ext)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    return path


# ── audio container and I/O ───────────────────────────────────────────────

class Audio(object):
    """Deinterleaved float samples: one array('f') per channel, -1.0..1.0."""

    __slots__ = ("rate", "channels")

    def __init__(self, rate, channels):
        self.rate = int(rate)
        self.channels = channels  # list of array('f')

    @property
    def frames(self):
        return len(self.channels[0]) if self.channels else 0

    @property
    def seconds(self):
        return self.frames / float(self.rate) if self.rate else 0.0

    def mono(self):
        if len(self.channels) == 1:
            return self.channels[0]
        n = self.frames
        out = array("f", [0.0]) * n
        scale = 1.0 / len(self.channels)
        for chan in self.channels:
            for i in range(n):
                out[i] += chan[i] * scale
        return out

    def copy(self):
        return Audio(self.rate, [array("f", c) for c in self.channels])


def _read_wav(path, max_seconds=None):
    with wave.open(path, "rb") as w:
        channels, width, rate, total = (w.getnchannels(), w.getsampwidth(),
                                        w.getframerate(), w.getnframes())
        if channels < 1:
            raise ValueError("%s has no audio channels" % path)
        want = total
        if max_seconds:
            want = min(total, int(max_seconds * rate))
        raw = w.readframes(want)
    n = len(raw) // (width * channels) if width and channels else 0
    out = [array("f", [0.0]) * n for _ in range(channels)]

    if width == 2:
        flat = array("h")
        flat.frombytes(raw[:n * channels * 2])
        if sys.byteorder == "big":
            flat.byteswap()
        inv = 1.0 / 32768.0
        for c in range(channels):
            chan = out[c]
            for i in range(n):
                chan[i] = flat[i * channels + c] * inv
    elif width == 1:
        # 8-bit WAV is unsigned, centred on 128
        for c in range(channels):
            chan = out[c]
            for i in range(n):
                chan[i] = (raw[i * channels + c] - 128) / 128.0
    elif width == 3:
        inv = 1.0 / 8388608.0
        for c in range(channels):
            chan = out[c]
            for i in range(n):
                off = (i * channels + c) * 3
                b0, b1, b2 = raw[off], raw[off + 1], raw[off + 2]
                value = b0 | (b1 << 8) | (b2 << 16)
                if value & 0x800000:
                    value -= 0x1000000
                chan[i] = value * inv
    elif width == 4:
        flat = array("i")
        flat.frombytes(raw[:n * channels * 4])
        if sys.byteorder == "big":
            flat.byteswap()
        inv = 1.0 / 2147483648.0
        for c in range(channels):
            chan = out[c]
            for i in range(n):
                chan[i] = flat[i * channels + c] * inv
    else:
        raise ValueError("Unsupported WAV sample width: %d bytes" % width)
    return Audio(rate, out)


def _write_wav(path, audio, width=2):
    n, channels = audio.frames, len(audio.channels)
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(audio.rate)
        flat = array("h", [0]) * (n * channels)
        for c in range(channels):
            chan = audio.channels[c]
            for i in range(n):
                # round, don't truncate: truncation doubles the quantisation
                # error and biases every sample toward zero
                s = chan[i] * 32767.0
                v = int(s + 0.5) if s >= 0 else int(s - 0.5)
                if v > 32767:
                    v = 32767
                elif v < -32768:
                    v = -32768
                flat[i * channels + c] = v
        if sys.byteorder == "big":
            flat.byteswap()
        w.writeframes(flat.tobytes())
    return path


def _ffmpeg(args, what="convert audio"):
    if not FFMPEG:
        raise RuntimeError(
            "ffmpeg is needed to %s but was not found. Install it (brew "
            "install ffmpeg / apt install ffmpeg) or set mix_ffmpeg, or work "
            "in WAV which needs nothing." % what)
    proc = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
                          + list(args), capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed: %s"
                           % (proc.stderr or "").strip()[:400])


def load_audio(path, max_seconds=None):
    """Decode any supported file to an Audio. WAV needs nothing; the rest
    goes through ffmpeg into a temporary WAV."""
    path = _resolve_input(path)
    if os.path.splitext(path)[1].lower() == ".wav":
        try:
            return _read_wav(path, max_seconds)
        except wave.Error:
            pass  # a .wav ffmpeg can read but the stdlib can't (e.g. float32)
    tmp_dir = tempfile.mkdtemp(prefix="mixdesk-")
    tmp = os.path.join(tmp_dir, "decoded.wav")
    try:
        args = ["-i", path]
        if max_seconds:
            args += ["-t", "%.3f" % max_seconds]
        _ffmpeg(args + ["-c:a", "pcm_s16le", tmp], "read %s"
                % os.path.splitext(path)[1])
        return _read_wav(tmp)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def save_audio(path, audio):
    """Write an Audio out, going through ffmpeg for non-WAV targets."""
    if os.path.splitext(path)[1].lower() == ".wav":
        return _write_wav(path, audio)
    tmp_dir = tempfile.mkdtemp(prefix="mixdesk-")
    tmp = os.path.join(tmp_dir, "render.wav")
    try:
        _write_wav(tmp, audio)
        _ffmpeg(["-i", tmp, path], "write %s" % os.path.splitext(path)[1])
        return path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── DSP primitives ────────────────────────────────────────────────────────

def biquad(samples, coeffs):
    """Direct-form-1 biquad. coeffs = (b0, b1, b2, a1, a2), a0 normalised."""
    b0, b1, b2, a1, a2 = coeffs
    x1 = x2 = y1 = y2 = 0.0
    out = array("f", [0.0]) * len(samples)
    for i, x0 in enumerate(samples):
        y0 = b0 * x0 + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        out[i] = y0
        x2, x1 = x1, x0
        y2, y1 = y1, y0
    return out


def _rbj(kind, rate, freq, q=0.7071067811865476, gain_db=0.0):
    """RBJ audio-EQ-cookbook coefficients, normalised by a0."""
    # clamp relative to the rate, so callers can pass a normalised rate/freq
    # pair (as decimate does) instead of real hertz
    freq = max(rate * 1e-5, min(float(freq), rate * 0.49))
    w0 = 2.0 * math.pi * freq / rate
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2.0 * q)
    if kind == "lowpass":
        b0, b1, b2 = (1 - cw) / 2, 1 - cw, (1 - cw) / 2
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == "highpass":
        b0, b1, b2 = (1 + cw) / 2, -(1 + cw), (1 + cw) / 2
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == "bandpass":
        b0, b1, b2 = alpha, 0.0, -alpha
        a0, a1, a2 = 1 + alpha, -2 * cw, 1 - alpha
    elif kind == "highshelf":
        A = 10.0 ** (gain_db / 40.0)
        beta = math.sqrt(A) / q
        b0 = A * ((A + 1) + (A - 1) * cw + beta * sw)
        b1 = -2 * A * ((A - 1) + (A + 1) * cw)
        b2 = A * ((A + 1) + (A - 1) * cw - beta * sw)
        a0 = (A + 1) - (A - 1) * cw + beta * sw
        a1 = 2 * ((A - 1) - (A + 1) * cw)
        a2 = (A + 1) - (A - 1) * cw - beta * sw
    else:
        raise ValueError("unknown filter kind %r" % kind)
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def resample_linear(samples, rate_in, rate_out):
    """Linearly interpolated resampler. Good enough for the small ratios
    transposition needs; not a mastering-grade sinc resampler."""
    if rate_in == rate_out:
        return array("f", samples)
    n = len(samples)
    if n == 0:
        return array("f")
    ratio = float(rate_in) / float(rate_out)
    out_n = max(1, int(n / ratio))
    out = array("f", [0.0]) * out_n
    for i in range(out_n):
        pos = i * ratio
        j = int(pos)
        if j >= n - 1:
            out[i] = samples[n - 1]
        else:
            frac = pos - j
            out[i] = samples[j] * (1.0 - frac) + samples[j + 1] * frac
    return out


def decimate(samples, factor):
    """Anti-aliased decimation: lowpass, then subsample.

    The (rate, freq) pair is normalised — 2*factor and 0.8 puts the cutoff at
    0.4 of the *new* Nyquist regardless of the real sample rate, which is all
    a biquad needs.
    """
    if factor <= 1:
        return array("f", samples)
    filtered = biquad(samples, _rbj("lowpass", 2.0 * factor, 0.8))
    return array("f", filtered[::factor])


def _fft(x):
    """In-place iterative radix-2 FFT over a list of complex; len == 2**k."""
    n = len(x)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            x[i], x[j] = x[j], x[i]
    size = 2
    while size <= n:
        step = cmath.exp(-2j * math.pi / size)
        half = size >> 1
        for start in range(0, n, size):
            w = 1 + 0j
            for k in range(start, start + half):
                u, v = x[k], x[k + half] * w
                x[k] = u + v
                x[k + half] = u - v
                w *= step
        size <<= 1
    return x


def _hann(n):
    return [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)) for i in range(n)]


def spectrum(samples, start, size, window):
    """Magnitude spectrum of one frame; returns size//2 bins."""
    frame = [complex(samples[start + i] * window[i], 0.0) for i in range(size)]
    _fft(frame)
    return [abs(frame[k]) for k in range(size // 2)]


# ── analysis: onsets, tempo, beat grid ────────────────────────────────────

# Six octave-ish bands. Percussive onsets are broadband, so summing rectified
# energy differences across bands finds them without an FFT per frame.
FLUX_BANDS = (80.0, 200.0, 500.0, 1200.0, 3000.0, 7000.0)
FLUX_RATE = 5512   # analysis rate for the onset envelope
FLUX_HOP = 64      # -> ~86 Hz envelope, fine enough for 200 BPM


def onset_envelope(mono, rate):
    """Multi-band rectified energy flux. Returns (envelope, envelope_rate)."""
    factor = max(1, int(round(rate / float(FLUX_RATE))))
    low = decimate(mono, factor)
    low_rate = rate / float(factor)
    if len(low) < FLUX_HOP * 4:
        return [], 1.0

    # The measurement window has to span several cycles of the lowest band, or
    # per-frame RMS oscillates at the waveform's own rate and every second
    # frame reads as an onset. Four hops (~46 ms) covers a 60 Hz kick.
    win = FLUX_HOP * 4
    n_frames = max(0, (len(low) - win) // FLUX_HOP)
    if n_frames < 8:
        return [], 1.0
    env = [0.0] * n_frames
    for edge in FLUX_BANDS:
        if edge >= low_rate * 0.45:
            continue
        band = biquad(low, _rbj("bandpass", low_rate, edge, q=0.8))
        energies = [0.0] * n_frames
        for f in range(n_frames):
            base = f * FLUX_HOP
            acc = 0.0
            for i in range(base, base + win):
                acc += band[i] * band[i]
            energies[f] = math.sqrt(acc / win)
        # one-pole smoothing kills what ripple survives the longer window
        smoothed = energies[0]
        for f in range(n_frames):
            smoothed += 0.5 * (energies[f] - smoothed)
            energies[f] = smoothed
        # seed from the first frame, not from zero: a file that starts abruptly
        # would otherwise register a log-flux spike of ~9 at frame 0, which is
        # an order of magnitude larger than any real onset and swamps the
        # autocorrelation that tempo estimation runs on
        prev = energies[0]
        for f in range(n_frames):
            energy = energies[f]
            # log-domain difference, half-wave rectified: onsets only
            diff = math.log10(energy + 1e-9) - math.log10(prev + 1e-9)
            if diff > 0:
                env[f] += diff
            prev = energy
    env_rate = low_rate / FLUX_HOP
    # the biquads ring for a few frames from their zero initial state
    for f in range(min(4, len(env))):
        env[f] = 0.0

    # Peak-pick: keep local maxima above mean + 0.6 sigma and zero the rest.
    # A sparse spike train autocorrelates to an unambiguous beat period; a
    # dense noisy envelope produces a dozen near-equal candidates instead.
    n = len(env)
    mean = sum(env) / n
    var = sum((v - mean) ** 2 for v in env) / n
    threshold = mean + 0.6 * math.sqrt(var)
    peaks = [0.0] * n
    for f in range(1, n - 1):
        v = env[f]
        if v > threshold and v >= env[f - 1] and v >= env[f + 1]:
            peaks[f] = v - threshold
    return peaks, env_rate


TEMPO_MIN, TEMPO_MAX = 60.0, 200.0


def estimate_tempo(env, env_rate):
    """Autocorrelate the onset envelope and pick the best beat period.

    A log-normal prior centred on 120 BPM breaks ties the way listeners do,
    and an explicit half/double check catches the classic octave error.
    """
    if not env or env_rate <= 0:
        return 0.0, 0.0
    lag_min = max(1, int(env_rate * 60.0 / TEMPO_MAX))
    lag_max = min(len(env) - 1, int(env_rate * 60.0 / TEMPO_MIN))
    if lag_max <= lag_min:
        return 0.0, 0.0

    n = len(env)
    power = (sum(v * v for v in env) / n) or 1e-9
    scores = {}
    for lag in range(lag_min, lag_max + 1):
        acc = 0.0
        for i in range(n - lag):
            acc += env[i] * env[i + lag]
        # divide by the number of overlapping terms, not the total: the biased
        # estimator falls off with lag and would tilt every result fast
        acc /= (n - lag) * power
        bpm = 60.0 * env_rate / lag
        # prior: sigma of 0.9 octaves around 120 BPM, gentle enough that a
        # genuine 75 or 160 BPM track still wins on evidence
        prior = math.exp(-0.5 * (math.log(bpm / 120.0) / 0.9) ** 2)
        scores[lag] = acc * prior

    best_lag = max(scores, key=lambda k: scores[k])
    best = scores[best_lag]
    # octave check: prefer the half/double that actually correlates better
    for alt in (best_lag * 2, best_lag // 2):
        if lag_min <= alt <= lag_max and scores.get(alt, 0.0) > best * 1.15:
            best_lag, best = alt, scores[alt]
    bpm = 60.0 * env_rate / best_lag
    peak = max(scores.values()) or 1e-9
    mean = sum(scores.values()) / len(scores)
    confidence = max(0.0, min(1.0, (peak - mean) / peak))
    return bpm, confidence


def beat_offset(env, env_rate, bpm):
    """Phase of beat one: the pulse-train alignment with the most onset energy."""
    if not env or bpm <= 0:
        return 0.0
    period = env_rate * 60.0 / bpm
    best_phase, best_score = 0.0, -1.0
    steps = max(8, int(period))
    for step in range(steps):
        phase = step * period / steps
        score, pos = 0.0, phase
        while pos < len(env) - 1:
            i = int(pos)
            frac = pos - i
            score += env[i] * (1 - frac) + env[i + 1] * frac
            pos += period
        if score > best_score:
            best_phase, best_score = phase, score
    return best_phase / env_rate


# ── analysis: key ─────────────────────────────────────────────────────────

CHROMA_RATE = 11025
CHROMA_SIZE = 2048
CHROMA_FRAMES = 200   # sampled across the file, not every frame


def chroma_vector(mono, rate):
    """Fold sampled magnitude spectra into 12 pitch classes."""
    factor = max(1, int(round(rate / float(CHROMA_RATE))))
    low = decimate(mono, factor)
    low_rate = rate / float(factor)
    if len(low) < CHROMA_SIZE * 2:
        return [0.0] * 12

    window = _hann(CHROMA_SIZE)
    usable = len(low) - CHROMA_SIZE - 1
    hop = max(CHROMA_SIZE // 2, usable // CHROMA_FRAMES)
    # bin -> pitch class, precomputed once
    mapping = []
    for k in range(1, CHROMA_SIZE // 2):
        freq = k * low_rate / CHROMA_SIZE
        if 65.0 <= freq <= 2100.0:
            # semitones from A440, then +9 because A is index 9 of PITCHES,
            # which starts at C
            pc = (int(round(12.0 * math.log(freq / 440.0, 2))) + 9) % 12
            mapping.append((k, pc))

    chroma = [0.0] * 12
    start = 0
    while start < usable:
        mags = spectrum(low, start, CHROMA_SIZE, window)
        for k, pc in mapping:
            chroma[pc] += mags[k] * mags[k]
        start += hop
    total = sum(chroma) or 1e-9
    return [v / total for v in chroma]


def _correlate(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    da = math.sqrt(sum((v - ma) ** 2 for v in a))
    db = math.sqrt(sum((v - mb) ** 2 for v in b))
    return num / (da * db) if da and db else 0.0


def estimate_key(chroma):
    """Best (tonic, mode) by correlation against the KK profiles."""
    if not any(chroma):
        return None, None, 0.0
    best = (None, None, -2.0)
    ranked = []
    for tonic in range(12):
        rotated = chroma[tonic:] + chroma[:tonic]
        for mode, profile in (("major", KK_MAJOR), ("minor", KK_MINOR)):
            score = _correlate(rotated, list(profile))
            ranked.append(score)
            if score > best[2]:
                best = (tonic, mode, score)
    ranked.sort(reverse=True)
    # confidence as the margin between the winner and the runner-up
    margin = (ranked[0] - ranked[1]) if len(ranked) > 1 else 0.0
    return best[0], best[1], max(0.0, min(1.0, margin * 4.0))


def key_name(tonic, mode):
    if tonic is None:
        return "unknown"
    return "%s %s" % (PITCHES[tonic], mode)


def parse_key(text):
    """'F# minor', 'Am', 'c major' -> (tonic index, mode)."""
    if not text:
        return None, None
    raw = str(text).strip()
    if not raw:
        return None, None
    body = raw.replace("♯", "#").replace("♭", "b")
    letter = body[0].upper()
    rest = body[1:]
    if rest[:1] == "#":
        letter, rest = letter + "#", rest[1:]
    elif rest[:1] == "b" and (len(rest) == 1 or not rest[1].isalpha()
                              or rest[1:].strip().lower() in ("", "minor",
                                                              "major")):
        flats = {"Cb": "B", "Db": "C#", "Eb": "D#", "Fb": "E", "Gb": "F#",
                 "Ab": "G#", "Bb": "A#"}
        letter, rest = flats.get(letter + "b", letter), rest[1:]
    if letter not in PITCHES:
        raise ValueError("Could not read a key from %r — try 'F# minor'" % text)
    # The tail has to be a mode word. Without this check 'banana' parses as
    # B major, and a typo silently transposes someone's mix.
    tail = rest.strip().lower().lstrip("-_ ")
    if tail in ("", "maj", "major", "M"):
        mode = "major"
    elif tail in ("m", "min", "minor"):
        mode = "minor"
    else:
        raise ValueError("Could not read a key from %r — expected something "
                         "like 'C', 'A minor', 'F# min', or 'Bb major'" % text)
    return PITCHES.index(letter), mode


def circle_distance(tonic_a, mode_a, tonic_b, mode_b):
    """Steps apart on the circle of fifths, treating relative major/minor as
    the same position — which is exactly what harmonic mixing rules encode."""
    def position(tonic, mode):
        # a minor key sits at the same circle position as its relative major
        return ((tonic + 3) % 12 * 7) % 12 if mode == "minor" else (tonic * 7) % 12
    if tonic_a is None or tonic_b is None:
        return None
    diff = abs(position(tonic_a, mode_a) - position(tonic_b, mode_b)) % 12
    return min(diff, 12 - diff)


def semitone_delta(from_tonic, to_tonic):
    """Shortest signed transposition, wrapped into -6..+6 semitones."""
    if from_tonic is None or to_tonic is None:
        return 0
    diff = (to_tonic - from_tonic) % 12
    return diff - 12 if diff > 6 else diff


# ── analysis: loudness (ITU-R BS.1770) ────────────────────────────────────

# The standard publishes 48 kHz coefficients; these are the analog prototypes
# they come from, bilinear-transformed here for whatever rate the file uses.
K_SHELF_FREQ, K_SHELF_Q, K_SHELF_GAIN = 1681.974450955533, 0.7071752369554196, 3.999843853973347
K_HPF_FREQ, K_HPF_Q = 38.13547087602444, 0.5003270373238773

# BS.1770 channel weights for the layouts we can see from a WAV header.
CHANNEL_WEIGHTS = {1: (1.0,), 2: (1.0, 1.0),
                   3: (1.0, 1.0, 1.0), 4: (1.0, 1.0, 1.41, 1.41),
                   5: (1.0, 1.0, 1.0, 1.41, 1.41),
                   6: (1.0, 1.0, 1.0, 0.0, 1.41, 1.41)}


def k_weight(samples, rate):
    shelf = _rbj("highshelf", rate, K_SHELF_FREQ, K_SHELF_Q, K_SHELF_GAIN)
    hpf = _rbj("highpass", rate, K_HPF_FREQ, K_HPF_Q)
    return biquad(biquad(samples, shelf), hpf)


def loudness_lufs(audio):
    """Gated integrated loudness, BS.1770-style.

    400 ms blocks at 75% overlap, an absolute gate at -70 LUFS, then a
    relative gate 10 LU below the ungated mean — as specified.
    """
    rate = audio.rate
    block = int(0.4 * rate)
    step = max(1, block // 4)
    if audio.frames < block:
        return None
    weights = CHANNEL_WEIGHTS.get(len(audio.channels),
                                  tuple([1.0] * len(audio.channels)))
    weighted = [k_weight(c, rate) for c in audio.channels]

    # per-block mean square, summed across weighted channels
    blocks = []
    start = 0
    while start + block <= audio.frames:
        total = 0.0
        for ci, chan in enumerate(weighted):
            if weights[ci] == 0.0:
                continue
            acc = 0.0
            for i in range(start, start + block):
                acc += chan[i] * chan[i]
            total += weights[ci] * (acc / block)
        blocks.append(total)
        start += step
    if not blocks:
        return None

    def to_lufs(power):
        return -0.691 + 10.0 * math.log10(power) if power > 0 else float("-inf")

    absolute = [p for p in blocks if to_lufs(p) > -70.0]
    if not absolute:
        return None
    relative_gate = to_lufs(sum(absolute) / len(absolute)) - 10.0
    kept = [p for p in absolute if to_lufs(p) > relative_gate]
    if not kept:
        kept = absolute
    return to_lufs(sum(kept) / len(kept))


def true_peak_db(audio, oversample=4):
    """Inter-sample peak estimate: linear interpolation at 4x, which catches
    the peaks that a plain sample-peak reading misses."""
    peak = 0.0
    for chan in audio.channels:
        n = len(chan)
        for i in range(n - 1):
            a, b = chan[i], chan[i + 1]
            peak = max(peak, abs(a))
            for s in range(1, oversample):
                frac = s / float(oversample)
                peak = max(peak, abs(a + (b - a) * frac))
        if n:
            peak = max(peak, abs(chan[n - 1]))
    return 20.0 * math.log10(peak) if peak > 0 else float("-inf")


BALANCE_BANDS = (("low", 20.0, 200.0), ("mid", 200.0, 2000.0),
                 ("high", 2000.0, 16000.0))


def band_balance(mono, rate):
    """Rough energy split across low/mid/high, in dB relative to total."""
    total = sum(v * v for v in mono) or 1e-9
    out = {}
    for name, lo, hi in BALANCE_BANDS:
        signal = mono
        if lo > 25.0:
            signal = biquad(signal, _rbj("highpass", rate, lo))
        if hi < rate * 0.45:
            signal = biquad(signal, _rbj("lowpass", rate, hi))
        energy = sum(v * v for v in signal)
        out[name] = round(10.0 * math.log10((energy / total) + 1e-12), 1)
    return out


# ── transforms: stretch, transpose, gain, pan, fades ──────────────────────

def wsola(samples, alpha, rate):
    """Waveform-similarity overlap-add time stretch.

    alpha > 1 makes it longer. Frames are placed on a fixed synthesis grid and
    read from a *searched* analysis position, so periodic waveforms line up
    instead of cancelling. The search runs on a 4x-decimated copy and is then
    refined at full rate — a full-rate search would be ~30x slower for no
    audible gain.
    """
    n = len(samples)
    if n == 0:
        return array("f")
    if abs(alpha - 1.0) < 0.003:   # under ~0.3% is inaudible; don't touch it
        return array("f", samples)

    frame = max(256, int(0.050 * rate))          # 50 ms
    frame -= frame % 2
    hop_out = frame // 2
    hop_in = max(1, int(round(hop_out / alpha)))
    search = max(8, int(0.010 * rate))           # +/-10 ms
    window = _hann(frame)

    out_len = max(frame, int(n * alpha) + frame + 1)
    out = array("f", [0.0]) * out_len
    norm = array("f", [0.0]) * out_len

    coarse = 4
    small = array("f", samples[::coarse])
    frame_s = frame // coarse

    # Both grids are fixed: analysis at k*hop_in, synthesis at k*hop_out. The
    # search only nudges *which* frame is read, never where the next one is
    # expected — letting `read` accumulate from the search result instead lets
    # the drift compound until the winner is always the previous frame plus
    # hop_out, i.e. no stretch at all.
    step = 0
    prev = None   # input index of the frame we placed last
    while True:
        read, write = step * hop_in, step * hop_out
        if read + frame > n or write + frame > out_len:
            break
        if prev is None:
            best = read
        else:
            # The waveform that would seamlessly continue the previous frame is
            # the previous frame advanced by the *synthesis* hop. Find the
            # analysis frame near `read` that looks most like it.
            ref0 = prev + hop_out
            if ref0 + frame > n:
                break
            lo, hi = max(0, read - search), min(n - frame, read + search)
            if hi < lo:
                break
            ref_s = ref0 // coarse
            best, best_score = lo, -1e30
            if ref_s + frame_s <= len(small):
                for cand_s in range(lo // coarse, hi // coarse + 1):
                    if cand_s + frame_s > len(small):
                        break
                    acc = 0.0
                    for i in range(0, frame_s, 2):
                        acc += small[cand_s + i] * small[ref_s + i]
                    if acc > best_score:
                        best_score, best = acc, cand_s * coarse
            # refine at full rate around the coarse winner
            fine_lo, fine_hi = max(lo, best - coarse), min(hi, best + coarse)
            best_score = -1e30
            for cand in range(fine_lo, fine_hi + 1):
                acc = 0.0
                for i in range(0, frame, 8):
                    acc += samples[cand + i] * samples[ref0 + i]
                if acc > best_score:
                    best_score, best = acc, cand
        for i in range(frame):
            w = window[i]
            out[write + i] += samples[best + i] * w
            norm[write + i] += w
        prev = best
        step += 1

    end = min(out_len, step * hop_out + frame)
    for i in range(end):
        if norm[i] > 1e-6:
            out[i] /= norm[i]
    del out[end:]
    return out


def stretch_audio(audio, alpha):
    if abs(alpha - 1.0) < 0.003:
        return audio
    return Audio(audio.rate, [wsola(c, alpha, audio.rate) for c in audio.channels])


def transpose_audio(audio, semitones):
    """Pitch shift by resampling, then stretching back to the original length."""
    if not semitones:
        return audio
    ratio = 2.0 ** (semitones / 12.0)
    channels = []
    for chan in audio.channels:
        # play faster/slower (pitch and duration both move), then fix duration
        shifted = resample_linear(chan, int(audio.rate * ratio), audio.rate)
        channels.append(wsola(shifted, ratio, audio.rate))
    return Audio(audio.rate, channels)


def resample_audio(audio, rate_out):
    if audio.rate == rate_out:
        return audio
    return Audio(rate_out, [resample_linear(c, audio.rate, rate_out)
                            for c in audio.channels])


def gain_audio(audio, db):
    if abs(db) < 1e-9:
        return audio
    g = 10.0 ** (db / 20.0)
    for chan in audio.channels:
        for i in range(len(chan)):
            chan[i] *= g
    return audio


def to_stereo(audio, pan=0.0):
    """Constant-power pan into two channels. pan -1 = hard left, +1 = right."""
    mono = audio.mono() if len(audio.channels) != 2 or pan else None
    if len(audio.channels) == 2 and not pan:
        return audio
    theta = (float(pan) + 1.0) * math.pi / 4.0
    gl, gr = math.cos(theta), math.sin(theta)
    if len(audio.channels) == 2:
        # keep the existing image, just weight the sides
        left, right = audio.channels
        gl *= math.sqrt(2.0)
        gr *= math.sqrt(2.0)
        for i in range(len(left)):
            left[i] *= gl
            right[i] *= gr
        return audio
    gl *= math.sqrt(2.0)
    gr *= math.sqrt(2.0)
    left = array("f", [v * gl for v in mono])
    right = array("f", [v * gr for v in mono])
    return Audio(audio.rate, [left, right])


def filter_audio(audio, highpass=None, lowpass=None):
    for i, chan in enumerate(audio.channels):
        if highpass:
            chan = biquad(chan, _rbj("highpass", audio.rate, highpass))
        if lowpass:
            chan = biquad(chan, _rbj("lowpass", audio.rate, lowpass))
        audio.channels[i] = chan
    return audio


def fade(audio, fade_in_s=0.0, fade_out_s=0.0):
    n = audio.frames
    fi = min(n, int(fade_in_s * audio.rate))
    fo = min(n, int(fade_out_s * audio.rate))
    for chan in audio.channels:
        for i in range(fi):
            chan[i] *= i / float(fi)
        for i in range(fo):
            chan[n - 1 - i] *= i / float(fo)
    return audio


def normalize_loudness(audio, target_lufs, ceiling_dbtp=-1.0):
    """Gain to a target LUFS, then hold the true peak under the ceiling.

    Over-ceiling material gets a smoothed gain-reduction envelope rather than
    a hard clip, so the limiter costs transparency instead of harmonics.
    """
    measured = loudness_lufs(audio)
    applied = 0.0
    if measured is not None and measured > float("-inf"):
        applied = target_lufs - measured
        gain_audio(audio, applied)
    peak_db = true_peak_db(audio)
    reduced = 0.0
    if peak_db > ceiling_dbtp:
        reduced = peak_db - ceiling_dbtp
        _limit(audio, 10.0 ** (ceiling_dbtp / 20.0))
        # the limiter works on sample peaks; inter-sample peaks can still poke
        # through, so trim whatever is left statically and honour the contract
        after = true_peak_db(audio)
        if after > ceiling_dbtp:
            gain_audio(audio, ceiling_dbtp - after)
    return {"measured_lufs": measured, "gain_db": round(applied, 2),
            "peak_before_dbtp": round(peak_db, 2),
            "limiter_reduction_db": round(reduced, 2)}


def _sliding_min(values, window):
    """out[i] = min(values[i .. i+window]), in O(n) via a monotonic deque."""
    from collections import deque
    n = len(values)
    out = array("f", [0.0]) * n
    dq = deque()
    for i in range(n):
        while dq and values[dq[-1]] >= values[i]:
            dq.pop()
        dq.append(i)
        j = i - window
        if j >= 0:
            while dq[0] < j:
                dq.popleft()
            out[j] = values[dq[0]]
    for j in range(max(0, n - window), n):
        while dq and dq[0] < j:
            dq.popleft()
        out[j] = values[dq[0]] if dq else values[j]
    return out


def _limit(audio, ceiling, lookahead_ms=2.0, release_ms=60.0):
    """Look-ahead peak limiter.

    The required gain per sample is min(1, ceiling/peak); taking a sliding
    minimum over the look-ahead window means the gain is already down *before*
    a transient arrives. A one-pole recovery then lets it back up slowly, and
    because we clamp to the windowed minimum at every sample the output can
    never exceed the ceiling — which a plain smoothed envelope does, since it
    always lags the peak it is reacting to.
    """
    rate = audio.rate
    n = audio.frames
    if n == 0:
        return audio
    required = array("f", [1.0]) * n
    for i in range(n):
        peak = 0.0
        for chan in audio.channels:
            v = abs(chan[i])
            if v > peak:
                peak = v
        if peak > ceiling:
            required[i] = ceiling / peak
    look = max(1, int(lookahead_ms * 0.001 * rate))
    gains = _sliding_min(required, look)
    rel = math.exp(-1.0 / max(1.0, release_ms * 0.001 * rate))
    env = gains[0]
    for i in range(n):
        env = min(gains[i], env + (1.0 - rel) * (1.0 - env))
        gains[i] = env
    for chan in audio.channels:
        for i in range(n):
            chan[i] *= gains[i]
    return audio


def sum_audio(layers, rate, channels=2):
    """Sum aligned layers. Each layer is (Audio, offset_frames)."""
    length = 0
    for audio, offset in layers:
        length = max(length, offset + audio.frames)
    buses = [array("f", [0.0]) * length for _ in range(channels)]
    for audio, offset in layers:
        src = audio.channels
        for c in range(channels):
            chan = src[c % len(src)]
            bus = buses[c]
            for i in range(len(chan)):
                bus[offset + i] += chan[i]
    return Audio(rate, buses)


# ── analysis entry point ──────────────────────────────────────────────────

def analyze(path, max_seconds=None):
    """Full analysis of one file. The expensive part of every other tool."""
    limit = max_seconds if max_seconds is not None else MAX_SECONDS
    audio = load_audio(path, limit)
    if audio.frames == 0:
        raise ValueError("%s decoded to zero samples" % path)
    mono = audio.mono()
    env, env_rate = onset_envelope(mono, audio.rate)
    bpm, tempo_conf = estimate_tempo(env, env_rate)
    offset = beat_offset(env, env_rate, bpm) if bpm else 0.0
    chroma = chroma_vector(mono, audio.rate)
    tonic, mode, key_conf = estimate_key(chroma)
    lufs = loudness_lufs(audio)
    return {
        "path": path,
        "seconds": round(audio.seconds, 2),
        "sample_rate": audio.rate,
        "channels": len(audio.channels),
        "analyzed_seconds": round(audio.seconds, 2),
        "bpm": round(bpm, 2) if bpm else None,
        "bpm_confidence": round(tempo_conf, 2),
        "beat_offset_seconds": round(offset, 3),
        "beats_per_bar": 4,
        "key": key_name(tonic, mode),
        "key_tonic": tonic,
        "key_mode": mode,
        "key_confidence": round(key_conf, 2),
        "lufs": round(lufs, 2) if lufs is not None else None,
        "true_peak_dbtp": round(true_peak_db(audio), 2),
        "band_balance_db": band_balance(mono, audio.rate),
    }


def _plan(reports, target_bpm=None, target_key=None, anchor=0):
    """Work out a common grid and what each track needs to reach it."""
    bpms = [r["bpm"] for r in reports if r.get("bpm")]
    if target_bpm is None:
        target_bpm = reports[anchor].get("bpm") or (
            sum(bpms) / len(bpms) if bpms else 120.0)
    if target_key is None:
        tonic = reports[anchor].get("key_tonic")
        mode = reports[anchor].get("key_mode")
    else:
        tonic, mode = parse_key(target_key)

    ops = []
    for r in reports:
        bpm = r.get("bpm") or target_bpm
        # a stretch beyond +/-25% is where WSOLA starts to smear; halving or
        # doubling the source tempo usually gets back inside that window
        ratio = target_bpm / bpm if bpm else 1.0
        for candidate in (ratio, ratio * 2.0, ratio / 2.0):
            if 0.75 <= candidate <= 1.34:
                ratio = candidate
                break
        semitones = semitone_delta(r.get("key_tonic"), tonic)
        distance = circle_distance(r.get("key_tonic"), r.get("key_mode"),
                                   tonic, mode)
        ops.append({
            "path": r["path"],
            "detected_bpm": r.get("bpm"),
            "detected_key": r.get("key"),
            "stretch": round(ratio, 5),
            "stretch_percent": round((ratio - 1.0) * 100.0, 2),
            "transpose_semitones": semitones,
            "circle_of_fifths_distance": distance,
            "trim_seconds": r.get("beat_offset_seconds", 0.0),
            "lufs": r.get("lufs"),
        })
    return {"target_bpm": round(target_bpm, 2),
            "target_key": key_name(tonic, mode),
            "tracks": ops}


def _verdict(ops):
    """Plain-language read on whether this is going to work."""
    notes = []
    for op in ops:
        name = os.path.basename(op["path"])
        stretch = abs(op["stretch_percent"])
        if stretch > 25:
            notes.append("%s needs a %.0f%% stretch — expect smearing; "
                         "consider a different pairing or a half/double tempo"
                         % (name, stretch))
        elif stretch > 12:
            notes.append("%s needs a %.0f%% stretch — audible but usually fine"
                         % (name, stretch))
        if abs(op["transpose_semitones"]) > 3:
            notes.append("%s needs %+d semitones — vocals will sound formant-"
                         "shifted at that distance"
                         % (name, op["transpose_semitones"]))
        distance = op["circle_of_fifths_distance"]
        if distance is not None and distance > 2:
            notes.append("%s is %d steps around the circle of fifths from the "
                         "target key — harmonically distant, transpose or "
                         "reharmonise" % (name, distance))
    if not notes:
        notes.append("Tempos and keys are close enough to layer directly.")
    return notes


# ── tool implementations ──────────────────────────────────────────────────

def tool_analyze_track(args):
    seconds = _as_number(args.get("seconds"), "seconds", 5, 900)
    report = analyze(_resolve_input(args.get("path")), seconds)
    lines = ["%s — %.1fs, %d Hz, %d ch"
             % (os.path.basename(report["path"]), report["seconds"],
                report["sample_rate"], report["channels"])]
    lines.append("  tempo    %s BPM (confidence %.2f), beat one at %.3fs"
                 % (report["bpm"], report["bpm_confidence"],
                    report["beat_offset_seconds"]))
    lines.append("  key      %s (confidence %.2f)"
                 % (report["key"], report["key_confidence"]))
    lines.append("  loudness %s LUFS, true peak %s dBTP"
                 % (report["lufs"], report["true_peak_dbtp"]))
    balance = report["band_balance_db"]
    lines.append("  balance  low %+.1f dB / mid %+.1f dB / high %+.1f dB"
                 % (balance["low"], balance["mid"], balance["high"]))
    return {"text": "\n".join(lines), "structured": report}


def tool_match_tracks(args):
    paths = args.get("paths") or []
    if isinstance(paths, str):
        paths = [paths]
    if len(paths) < 2:
        raise ValueError("match_tracks needs at least two paths.")
    seconds = _as_number(args.get("seconds"), "seconds", 5, 900)
    reports = [analyze(_resolve_input(p), seconds) for p in paths]
    plan = _plan(reports, _as_number(args.get("target_bpm"), "target_bpm",
                                     40, 300),
                 args.get("target_key"))
    plan["notes"] = _verdict(plan["tracks"])

    lines = ["Common grid: %s BPM, %s" % (plan["target_bpm"], plan["target_key"])]
    for op in plan["tracks"]:
        lines.append("  %s" % os.path.basename(op["path"]))
        lines.append("     detected %s BPM, %s"
                     % (op["detected_bpm"], op["detected_key"]))
        lines.append("     stretch %+.2f%%, transpose %+d semitones, trim %.3fs"
                     % (op["stretch_percent"], op["transpose_semitones"],
                        op["trim_seconds"]))
    lines.append("")
    lines.extend("  - %s" % n for n in plan["notes"])
    return {"text": "\n".join(lines), "structured": plan}


def _prepare_layer(path, target_bpm, target_tonic, target_mode, rate,
                   report=None, align=True, trim=True):
    """Load one layer and put it on the target grid."""
    audio = load_audio(path)
    audio = resample_audio(audio, rate)
    info = {"path": path, "stretch": 1.0, "transpose_semitones": 0,
            "trimmed_seconds": 0.0}
    if not align:
        return audio, info
    report = report or analyze(path)
    bpm = report.get("bpm")
    if trim and report.get("beat_offset_seconds"):
        cut = int(report["beat_offset_seconds"] * rate)
        if 0 < cut < audio.frames:
            for i, chan in enumerate(audio.channels):
                audio.channels[i] = array("f", chan[cut:])
            info["trimmed_seconds"] = round(report["beat_offset_seconds"], 3)
    if bpm and target_bpm:
        ratio = target_bpm / bpm
        for candidate in (ratio, ratio * 2.0, ratio / 2.0):
            if 0.75 <= candidate <= 1.34:
                ratio = candidate
                break
        if abs(ratio - 1.0) >= 0.003:
            audio = stretch_audio(audio, ratio)
            info["stretch"] = round(ratio, 5)
    semitones = semitone_delta(report.get("key_tonic"), target_tonic)
    if semitones:
        audio = transpose_audio(audio, semitones)
        info["transpose_semitones"] = semitones
    return audio, info


def tool_mix_tracks(args):
    layers_in = args.get("layers") or []
    if isinstance(layers_in, dict):
        layers_in = [layers_in]
    if len(layers_in) < 1:
        raise ValueError(
            "mix_tracks needs a `layers` array, e.g. "
            '[{"path": "suno_take.wav"}, {"path": "ace_take.wav", '
            '"gain_db": -4, "highpass_hz": 200}]')
    normalized = []
    for layer in layers_in:
        if isinstance(layer, str):
            layer = {"path": layer}
        if not isinstance(layer, dict) or not layer.get("path"):
            raise ValueError("Every layer needs a `path`.")
        normalized.append(layer)

    align = _as_bool(args.get("align"), True)
    target_lufs = _as_number(args.get("target_lufs"), "target_lufs",
                             -40, 0, default=-14.0)
    ceiling = _as_number(args.get("ceiling_dbtp"), "ceiling_dbtp",
                         -12, 0, default=-1.0)

    paths = [_resolve_input(l["path"]) for l in normalized]
    reports = [analyze(p) for p in paths] if align else [None] * len(paths)
    rate = 44100
    if align:
        rate = max(r["sample_rate"] for r in reports)
        plan = _plan(reports, _as_number(args.get("target_bpm"), "target_bpm",
                                         40, 300),
                     args.get("target_key"))
        target_bpm = plan["target_bpm"]
        target_tonic, target_mode = parse_key(plan["target_key"])
    else:
        plan = None
        target_bpm = target_tonic = target_mode = None

    prepared, details = [], []
    for i, layer in enumerate(normalized):
        audio, info = _prepare_layer(paths[i], target_bpm, target_tonic,
                                     target_mode, rate, reports[i], align,
                                     _as_bool(layer.get("trim"), True))
        if _as_bool(layer.get("mute")):
            continue
        filter_audio(audio,
                     _as_number(layer.get("highpass_hz"), "highpass_hz",
                                10, 20000),
                     _as_number(layer.get("lowpass_hz"), "lowpass_hz",
                                20, 22000))
        gain_audio(audio, _as_number(layer.get("gain_db"), "gain_db",
                                     -60, 24, default=0.0))
        audio = to_stereo(audio, _as_number(layer.get("pan"), "pan", -1, 1,
                                            default=0.0) or 0.0)
        fade_in = _as_number(layer.get("fade_in_seconds"), "fade_in_seconds",
                             0, 60, default=0.0)
        fade_out = _as_number(layer.get("fade_out_seconds"), "fade_out_seconds",
                              0, 60, default=0.0)
        if fade_in or fade_out:
            fade(audio, fade_in, fade_out)
        start = _as_number(layer.get("start_seconds"), "start_seconds",
                           0, 3600, default=0.0)
        info["gain_db"] = _as_number(layer.get("gain_db"), "gain_db", -60, 24,
                                     default=0.0)
        info["start_seconds"] = start
        details.append(info)
        prepared.append((audio, int(start * rate)))

    if not prepared:
        raise ValueError("Every layer was muted — nothing to mix.")

    mixed = sum_audio(prepared, rate)
    duration = _as_number(args.get("duration_seconds"), "duration_seconds",
                          1, 1800)
    if duration:
        want = int(duration * rate)
        for i, chan in enumerate(mixed.channels):
            if len(chan) > want:
                mixed.channels[i] = array("f", chan[:want])
            elif len(chan) < want:
                chan.extend(array("f", [0.0]) * (want - len(chan)))
    if _as_number(args.get("fade_out_seconds"), "fade_out_seconds", 0, 60,
                  default=0.0):
        fade(mixed, 0.0, args["fade_out_seconds"])

    gains = normalize_loudness(mixed, target_lufs, ceiling)
    out = _resolve_output(args.get("out"), "mix")
    save_audio(out, mixed)

    result = {"path": out, "seconds": round(mixed.seconds, 2),
              "sample_rate": rate, "target_lufs": target_lufs,
              "loudness": gains, "layers": details, "plan": plan}
    lines = ["Mixed %d layer(s) into %s (%.1fs)"
             % (len(details), out, mixed.seconds)]
    if plan:
        lines.append("  grid: %s BPM, %s" % (plan["target_bpm"],
                                             plan["target_key"]))
    for info in details:
        lines.append("  %s: stretch %+.2f%%, %+d semitones, gain %+.1f dB, "
                     "in at %.2fs"
                     % (os.path.basename(info["path"]),
                        (info["stretch"] - 1.0) * 100.0,
                        info["transpose_semitones"], info.get("gain_db", 0.0),
                        info.get("start_seconds", 0.0)))
    lines.append("  loudness: %s LUFS in, %+.2f dB applied, limiter took "
                 "%.2f dB, target %s LUFS"
                 % (gains["measured_lufs"], gains["gain_db"],
                    gains["limiter_reduction_db"], target_lufs))
    return {"text": "\n".join(lines), "structured": result}


def tool_crossfade_tracks(args):
    a_path = _resolve_input(args.get("from_path"), "from_path")
    b_path = _resolve_input(args.get("to_path"), "to_path")
    beats = _as_number(args.get("beats"), "beats", 1, 128, cast=int,
                       default=16)
    curve = (args.get("curve") or "equal_power").strip().lower()
    if curve not in ("equal_power", "linear"):
        raise ValueError("curve must be 'equal_power' or 'linear'")

    report_a, report_b = analyze(a_path), analyze(b_path)
    rate = max(report_a["sample_rate"], report_b["sample_rate"])
    target_bpm = report_a["bpm"] or report_b["bpm"] or 120.0
    tonic, mode = report_a["key_tonic"], report_a["key_mode"]

    audio_a = resample_audio(load_audio(a_path), rate)
    audio_b, info_b = _prepare_layer(b_path, target_bpm, tonic, mode, rate,
                                     report_b, True, True)

    at = _as_number(args.get("at_seconds"), "at_seconds", 0, 3600)
    if at is None:
        at = max(0.0, audio_a.seconds - (beats * 60.0 / target_bpm))
    # snap to the nearest beat of A so the transition lands musically
    period = 60.0 / target_bpm
    grid = report_a["beat_offset_seconds"]
    at = grid + round((at - grid) / period) * period
    at = max(0.0, min(at, audio_a.seconds))

    fade_frames = max(1, int(beats * period * rate))
    start = int(at * rate)
    audio_a = to_stereo(audio_a)
    audio_b = to_stereo(audio_b)
    total = start + max(fade_frames, audio_b.frames)
    buses = [array("f", [0.0]) * total for _ in range(2)]

    for c in range(2):
        bus = buses[c]
        src_a = audio_a.channels[c]
        for i in range(min(start, len(src_a))):
            bus[i] = src_a[i]
        for i in range(fade_frames):
            t = i / float(fade_frames)
            if curve == "equal_power":
                # sin/cos keeps summed *power* constant, which is right for
                # two uncorrelated sources; linear keeps amplitude constant
                ga, gb = math.cos(t * math.pi / 2), math.sin(t * math.pi / 2)
            else:
                ga, gb = 1.0 - t, t
            va = src_a[start + i] if start + i < len(src_a) else 0.0
            vb = audio_b.channels[c][i] if i < audio_b.frames else 0.0
            bus[start + i] = va * ga + vb * gb
        for i in range(fade_frames, audio_b.frames):
            if start + i < total:
                bus[start + i] = audio_b.channels[c][i]

    mixed = Audio(rate, buses)
    gains = normalize_loudness(
        mixed, _as_number(args.get("target_lufs"), "target_lufs", -40, 0,
                          default=-14.0),
        _as_number(args.get("ceiling_dbtp"), "ceiling_dbtp", -12, 0,
                   default=-1.0))
    out = _resolve_output(args.get("out"), "crossfade")
    save_audio(out, mixed)
    result = {"path": out, "seconds": round(mixed.seconds, 2),
              "at_seconds": round(at, 3), "beats": beats, "curve": curve,
              "target_bpm": round(target_bpm, 2),
              "to_track": info_b, "loudness": gains}
    return {"text": "Crossfaded %s into %s over %d beats (%.2fs) at %.2fs, "
                    "%s curve.\nWrote %s (%.1fs)."
                    % (os.path.basename(a_path), os.path.basename(b_path),
                       beats, fade_frames / float(rate), at, curve, out,
                       mixed.seconds),
            "structured": result}


def tool_loop_section(args):
    path = _resolve_input(args.get("path"))
    repeats = _as_number(args.get("repeats"), "repeats", 1, 64, cast=int,
                         default=4)
    beats = _as_number(args.get("beats"), "beats", 1, 256, cast=int, default=8)
    report = analyze(path)
    bpm = _as_number(args.get("bpm"), "bpm", 40, 300) or report["bpm"] or 120.0
    period = 60.0 / bpm
    start = _as_number(args.get("start_seconds"), "start_seconds", 0, 3600)
    if start is None:
        start = report["beat_offset_seconds"]
    audio = load_audio(path)
    rate = audio.rate
    length = int(beats * period * rate)
    begin = int(start * rate)
    if begin + length > audio.frames:
        raise ValueError("The requested %d beats from %.2fs run past the end "
                         "of the file (%.2fs long)."
                         % (beats, start, audio.seconds))

    crossfade = int(_as_number(args.get("crossfade_ms"), "crossfade_ms",
                               0, 500, default=10.0) * rate / 1000.0)
    channels = []
    for chan in audio.channels:
        piece = array("f", chan[begin:begin + length])
        out = array("f")
        for r in range(repeats):
            if r and crossfade:
                # butt-join with a short equal-power splice to kill the click
                tail = len(out)
                for i in range(crossfade):
                    t = i / float(crossfade)
                    ga = math.cos(t * math.pi / 2)
                    gb = math.sin(t * math.pi / 2)
                    out[tail - crossfade + i] = (
                        out[tail - crossfade + i] * ga + piece[i] * gb)
                out.extend(piece[crossfade:])
            else:
                out.extend(piece)
        channels.append(out)
    looped = Audio(rate, channels)
    out_path = _resolve_output(args.get("out"), "loop")
    save_audio(out_path, looped)
    return {"text": "Looped %d beats from %.2fs, %d times -> %s (%.1fs at "
                    "%.1f BPM)." % (beats, start, repeats, out_path,
                                    looped.seconds, bpm),
            "structured": {"path": out_path, "seconds": round(looped.seconds, 2),
                           "beats": beats, "repeats": repeats,
                           "bpm": round(bpm, 2),
                           "start_seconds": round(start, 3)}}


def tool_master_track(args):
    path = _resolve_input(args.get("path"))
    target = _as_number(args.get("target_lufs"), "target_lufs", -40, 0,
                        default=-14.0)
    ceiling = _as_number(args.get("ceiling_dbtp"), "ceiling_dbtp", -12, 0,
                         default=-1.0)
    audio = load_audio(path)
    highpass = _as_number(args.get("highpass_hz"), "highpass_hz", 10, 200)
    if highpass:
        filter_audio(audio, highpass, None)
    gains = normalize_loudness(audio, target, ceiling)
    out = _resolve_output(args.get("out"), "master_" + _slugify(
        os.path.splitext(os.path.basename(path))[0]))
    save_audio(out, audio)
    after = loudness_lufs(audio)
    result = {"path": out, "target_lufs": target, "ceiling_dbtp": ceiling,
              "loudness": gains, "final_lufs": round(after, 2)
              if after is not None else None,
              "final_true_peak_dbtp": round(true_peak_db(audio), 2)}
    return {"text": "Mastered %s -> %s\n  %s LUFS in, %+.2f dB applied, "
                    "limiter took %.2f dB\n  out: %s LUFS, %s dBTP"
                    % (os.path.basename(path), out, gains["measured_lufs"],
                       gains["gain_db"], gains["limiter_reduction_db"],
                       result["final_lufs"], result["final_true_peak_dbtp"]),
            "structured": result}


def tool_convert_audio(args):
    path = _resolve_input(args.get("path"))
    out = _resolve_output(args.get("out"), os.path.splitext(
        os.path.basename(path))[0], default_ext=".wav")
    if os.path.abspath(out) == os.path.abspath(path):
        raise ValueError("Input and output are the same file.")
    if os.path.splitext(path)[1].lower() == ".wav" and \
            os.path.splitext(out)[1].lower() == ".wav":
        shutil.copyfile(path, out)
    else:
        _ffmpeg(["-i", path, out], "convert %s to %s"
                % (os.path.splitext(path)[1], os.path.splitext(out)[1]))
    return {"text": "Wrote %s (%.1f KB)." % (out, os.path.getsize(out) / 1024.0),
            "structured": {"path": out, "bytes": os.path.getsize(out)}}


def tool_list_audio(args):
    explicit = args.get("directory")
    directory = explicit or OUTPUT_DIR
    if not os.path.isabs(directory):
        directory = os.path.join(WORK_DIR, directory)
    if not os.path.isdir(directory):
        if explicit:
            raise ValueError("Not a directory: %s" % directory)
        return {"text": "Nothing at %s yet." % directory,
                "structured": {"directory": directory, "files": []}}
    entries = []
    for name in os.listdir(directory):
        if name.lower().endswith(AUDIO_EXTS):
            full = os.path.join(directory, name)
            st = os.stat(full)
            if st.st_size == 0:
                continue
            entries.append({"path": full, "kb": round(st.st_size / 1024.0, 1),
                            "modified": time.strftime(
                                "%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                            "_mtime": st.st_mtime})
    entries.sort(key=lambda e: e.pop("_mtime"), reverse=True)
    if not entries:
        return {"text": "No audio files in %s." % directory,
                "structured": {"directory": directory, "files": []}}
    lines = ["%d file(s) in %s (newest first):" % (len(entries), directory)]
    for e in entries:
        lines.append("  %s  (%.1f KB, %s)"
                     % (os.path.basename(e["path"]), e["kb"], e["modified"]))
    return {"text": "\n".join(lines),
            "structured": {"directory": directory, "files": entries}}


# ── tool registry ─────────────────────────────────────────────────────────

_LUFS_DESC = ("Target integrated loudness in LUFS. -14 is the streaming "
              "standard, -9 is club-loud, -23 is broadcast. Default -14.")
_CEILING_DESC = ("True-peak ceiling in dBTP. Default -1.0, which leaves room "
                 "for lossy encoders.")

TOOLS = [
    {
        "name": "analyze_track",
        "description": (
            "Measure one audio file: tempo (BPM) with a beat-one offset, "
            "musical key, integrated LUFS loudness, true peak, and low/mid/"
            "high energy balance. Run this before mixing anything — every "
            "other decision depends on these numbers. Pure local DSP, no "
            "network."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string",
                         "description": "Audio file to analyse. WAV needs no "
                                        "dependencies; mp3/flac/m4a need "
                                        "ffmpeg on PATH."},
                "seconds": {"type": "number",
                            "description": "Analyse only the first N seconds "
                                           "(5-900). Defaults to 180 — enough "
                                           "for a stable tempo and key, and "
                                           "much faster than a whole track."},
            },
            "required": ["path"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "match_tracks",
        "description": (
            "Compare two or more tracks and report whether they can share a "
            "bar. Returns a common target tempo and key, then per track: the "
            "time-stretch ratio, the transposition in semitones, the trim to "
            "beat one, and the distance around the circle of fifths — plus "
            "plain-language warnings when a stretch or transposition is far "
            "enough to audibly damage the material. Run this before "
            "mix_tracks when combining songs from different models."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"},
                          "description": "Two or more audio files to compare."},
                "target_bpm": {"type": "number",
                               "description": "Force a target tempo (40-300). "
                                              "Defaults to the first track's."},
                "target_key": {"type": "string",
                               "description": "Force a target key, e.g. "
                                              "'F# minor'. Defaults to the "
                                              "first track's."},
                "seconds": {"type": "number",
                            "description": "Analysis window per track (5-900)."},
            },
            "required": ["paths"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "mix_tracks",
        "description": (
            "Layer several tracks into one mix. By default each layer is put "
            "on a common grid first — trimmed to its own beat one, "
            "time-stretched to the target tempo (WSOLA, so transients "
            "survive), and transposed to the target key — then panned, "
            "filtered, gain-staged, summed, loudness-normalised, and "
            "true-peak limited. This is how you turn takes from Suno, "
            "ACE-Step, and anything else into a single new track. A "
            "three-minute mix takes tens of seconds of CPU."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "layers": {
                    "type": "array",
                    "description": "One object per layer. Only `path` is "
                                   "required.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string",
                                     "description": "Audio file for this layer."},
                            "gain_db": {"type": "number",
                                        "description": "Level trim, -60 to "
                                                       "+24 dB."},
                            "pan": {"type": "number",
                                    "description": "-1 hard left to +1 hard "
                                                   "right, constant power."},
                            "highpass_hz": {"type": "number",
                                            "description": "Roll off below "
                                                           "this. The main "
                                                           "tool for stopping "
                                                           "two layers "
                                                           "fighting in the "
                                                           "low end."},
                            "lowpass_hz": {"type": "number",
                                           "description": "Roll off above "
                                                          "this — use it to "
                                                          "push a layer "
                                                          "behind another."},
                            "start_seconds": {"type": "number",
                                              "description": "Delay this "
                                                             "layer's entry."},
                            "fade_in_seconds": {"type": "number",
                                                "description": "Fade in "
                                                               "length."},
                            "fade_out_seconds": {"type": "number",
                                                 "description": "Fade out "
                                                                "length."},
                            "trim": {"type": "boolean",
                                     "description": "Trim to the detected "
                                                    "beat one (default true)."},
                            "mute": {"type": "boolean",
                                     "description": "Skip this layer."},
                        },
                        "required": ["path"],
                    }},
                "align": {"type": "boolean",
                          "description": "Put every layer on a common tempo "
                                         "and key first (default true). Set "
                                         "false to sum as-is, which is right "
                                         "when the layers are already stems "
                                         "of one track."},
                "target_bpm": {"type": "number",
                               "description": "Target tempo (40-300). "
                                              "Defaults to the first layer's."},
                "target_key": {"type": "string",
                               "description": "Target key, e.g. 'A minor'. "
                                              "Defaults to the first layer's."},
                "target_lufs": {"type": "number", "description": _LUFS_DESC},
                "ceiling_dbtp": {"type": "number", "description": _CEILING_DESC},
                "duration_seconds": {"type": "number",
                                     "description": "Trim or pad the mix to "
                                                    "this length."},
                "fade_out_seconds": {"type": "number",
                                     "description": "Fade the finished mix "
                                                    "out over N seconds."},
                "out": {"type": "string",
                        "description": "Output file (.wav, or any ffmpeg "
                                       "format when ffmpeg is available)."},
            },
            "required": ["layers"],
        },
    },
    {
        "name": "crossfade_tracks",
        "description": (
            "Beat-matched transition from one track into another. The second "
            "track is stretched and transposed onto the first one's grid, the "
            "fade point is snapped to a beat, and the crossfade uses an "
            "equal-power (sin/cos) curve so the level doesn't dip in the "
            "middle the way a linear fade does."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "from_path": {"type": "string",
                              "description": "Track that plays first."},
                "to_path": {"type": "string",
                            "description": "Track that comes in."},
                "at_seconds": {"type": "number",
                               "description": "Where the fade starts. Snapped "
                                              "to the nearest beat. Defaults "
                                              "to one fade-length before the "
                                              "end of the first track."},
                "beats": {"type": "integer",
                          "description": "Fade length in beats (1-128). "
                                         "Default 16 — four bars."},
                "curve": {"type": "string",
                          "description": "'equal_power' (default, for "
                                         "different material) or 'linear' "
                                         "(for two versions of the same "
                                         "thing, which would otherwise sum "
                                         "hot in the middle)."},
                "target_lufs": {"type": "number", "description": _LUFS_DESC},
                "ceiling_dbtp": {"type": "number", "description": _CEILING_DESC},
                "out": {"type": "string", "description": "Output file."},
            },
            "required": ["from_path", "to_path"],
        },
    },
    {
        "name": "loop_section",
        "description": (
            "Pull a bar-accurate section out of a track and repeat it. Uses "
            "the detected tempo to convert beats to samples, and splices each "
            "repeat with a short equal-power crossfade so the seam doesn't "
            "click. Good for turning four good bars into a bed you can layer "
            "something else over."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Source audio."},
                "start_seconds": {"type": "number",
                                  "description": "Where the section starts. "
                                                 "Defaults to the detected "
                                                 "beat one."},
                "beats": {"type": "integer",
                          "description": "Section length in beats (1-256). "
                                         "Default 8 — two bars."},
                "repeats": {"type": "integer",
                            "description": "How many times to play it (1-64). "
                                           "Default 4."},
                "bpm": {"type": "number",
                        "description": "Override the detected tempo (40-300)."},
                "crossfade_ms": {"type": "number",
                                 "description": "Splice length between "
                                                "repeats, 0-500 ms. Default 10."},
                "out": {"type": "string", "description": "Output file."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "master_track",
        "description": (
            "Loudness-normalise a file to a target LUFS and hold its true "
            "peak under a ceiling with a smoothed limiter rather than "
            "clipping. Generated tracks usually land quiet and inconsistent; "
            "this is the last step before anyone hears them."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Audio to master."},
                "target_lufs": {"type": "number", "description": _LUFS_DESC},
                "ceiling_dbtp": {"type": "number", "description": _CEILING_DESC},
                "highpass_hz": {"type": "number",
                                "description": "Optional rumble filter, "
                                               "10-200 Hz. 30 is a safe "
                                               "default for generated audio."},
                "out": {"type": "string", "description": "Output file."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "convert_audio",
        "description": ("Convert between audio formats. WAV-to-WAV is a copy "
                        "and needs nothing; anything else needs ffmpeg on "
                        "PATH."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Input file."},
                "out": {"type": "string",
                        "description": "Output file; the extension picks the "
                                       "format."},
            },
            "required": ["path", "out"],
        },
    },
    {
        "name": "list_audio",
        "description": ("List audio files (newest first) with sizes and "
                        "dates. Defaults to the configured output directory."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "directory": {"type": "string",
                              "description": "Directory to list; relative "
                                             "paths resolve from the project "
                                             "root."},
            },
            "required": [],
        },
        "annotations": {"readOnlyHint": True},
    },
]

TOOL_HANDLERS = {
    "analyze_track": tool_analyze_track,
    "match_tracks": tool_match_tracks,
    "mix_tracks": tool_mix_tracks,
    "crossfade_tracks": tool_crossfade_tracks,
    "loop_section": tool_loop_section,
    "master_track": tool_master_track,
    "convert_audio": tool_convert_audio,
    "list_audio": tool_list_audio,
}


# ── JSON-RPC over stdio ───────────────────────────────────────────────────

_send_lock = threading.Lock()
_inflight = []  # running tool-call threads, drained before exit


def _send(obj):
    with _send_lock:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def _reply(msg_id, result):
    _send({"jsonrpc": "2.0", "id": msg_id, "result": result})


def _reply_error(msg_id, code, message):
    _send({"jsonrpc": "2.0", "id": msg_id,
           "error": {"code": code, "message": message}})


def _run_tool(msg_id, name, arguments):
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        _reply_error(msg_id, -32602, "Unknown tool: %s" % name)
        return
    try:
        out = handler(arguments)
        _reply(msg_id, {
            "content": [{"type": "text", "text": out["text"]}],
            "structuredContent": out["structured"],
            "isError": False,
        })
    except Exception as e:
        log("tool %s failed: %s" % (name, e))
        _reply(msg_id, {
            "content": [{"type": "text", "text": "Error: %s" % e}],
            "isError": True,
        })


def handle(msg):
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method is None:
        # a response object from the client — nothing for us to answer
        return
    if msg_id is None:
        # notification: never reply, and never execute side effects
        if not method.startswith("notifications/"):
            log("dropped id-less request %r" % method)
        return

    if method == "initialize":
        requested = params.get("protocolVersion")
        version = (requested if requested in SUPPORTED_PROTOCOL_VERSIONS
                   else SUPPORTED_PROTOCOL_VERSIONS[-1])
        _reply(msg_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": SERVER_INSTRUCTIONS,
        })
    elif method == "ping":
        _reply(msg_id, {})
    elif method == "tools/list":
        _reply(msg_id, {"tools": TOOLS})
    elif method == "tools/call":
        # DSP on a long file blocks for tens of seconds — run it off-thread so
        # the read loop keeps answering ping
        t = threading.Thread(
            target=_run_tool,
            args=(msg_id, params.get("name"), params.get("arguments") or {}),
        )
        t.start()
        _inflight.append(t)
        _inflight[:] = [x for x in _inflight if x.is_alive()]
    else:
        _reply_error(msg_id, -32601, "Method not found: %s" % method)


def main():
    # stdio MCP messages are UTF-8 regardless of the platform's default
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    log("mixdesk MCP server starting (output=%s, ffmpeg=%s)"
        % (OUTPUT_DIR, FFMPEG or "MISSING (WAV only)"))
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            _send({"jsonrpc": "2.0", "id": None,
                   "error": {"code": -32700, "message": "Parse error"}})
            continue
        if not isinstance(msg, dict):
            _send({"jsonrpc": "2.0", "id": None,
                   "error": {"code": -32600,
                             "message": "Invalid Request: expected an object"}})
            continue
        try:
            handle(msg)
        except Exception as e:
            log("internal error: %s" % e)
            if msg.get("id") is not None:
                _reply_error(msg.get("id"), -32603, "Internal error: %s" % e)
    for t in _inflight:
        t.join()
    log("stdin closed, exiting")


if __name__ == "__main__":
    main()
