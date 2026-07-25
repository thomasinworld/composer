#!/usr/bin/env python3
"""replicate MCP server — open-weight music models, and stem separation.

Part of composer (https://github.com/thomasinworld/composer): MCP servers +
agent skills for AI creative tools.

The other integrations each wrap one service. This one is a *router*: Replicate
hosts dozens of open-weight audio models behind one API and one key, so a
single server covers YuE, ACE-Step, MusicGen, Stable Audio, Riffusion, MiniMax,
and Demucs — and new models arrive as a registry entry rather than a new
integration.

Two things this unlocks that nothing else in composer can do:

  - **melody conditioning** (MusicGen) — hum or upload a line and get an
    arrangement built on it
  - **stem separation** (Demucs) — split a finished track into vocals, drums,
    bass, and other, which is what makes real remixing possible. Feed the stems
    to mixdesk with align=false and recombine them.

Predictions are submitted, then polled to completion. `Prefer: wait` gets the
short ones back in the same request; anything longer falls through to polling.
Calls go to /v1/models/{owner}/{name}/predictions, which always runs a model's
*latest* version — so no pinned version hashes to rot in this file.

A zero-dependency stdio MCP server (Python 3.9+, stdlib only). Speaks
newline-delimited JSON-RPC on stdin/stdout; all logging goes to stderr so the
protocol stream stays clean.

Tools:
  generate_music     — text to music on a curated open-weight model
  continue_melody    — melody-conditioned generation (MusicGen)
  separate_stems     — split a track into stems (Demucs)
  run_model          — any Replicate model by slug, for anything not curated
  get_prediction     — poll / download a prediction started with wait=false
  list_models        — the curated registry, with notes on each
  list_songs         — browse downloaded audio
  play_song          — play a track through the speakers (afplay, macOS)
  stop_playback      — stop the current playback

Register in a project's .mcp.json:
  {"mcpServers": {"replicate": {"command": "python3",
     "args": ["/path/to/composer/src/replicate/server.py"]}}}

Config via environment (or .env in this dir, the repo root, or the cwd):
  replicate_api_token / REPLICATE_API_TOKEN — from replicate.com/account
  replicate_base_url  / REPLICATE_BASE_URL  — defaults to https://api.replicate.com
  replicate_output_dir / REPLICATE_OUTPUT_DIR — defaults to <cwd>/output
"""

import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(BASE_DIR))
WORK_DIR = os.getcwd()  # the client project that launched us
AUDIO_EXTS = (".mp3", ".wav", ".flac", ".ogg", ".m4a")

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


BASE_URL = _env("replicate_base_url", "https://api.replicate.com")
API_TOKEN = _env("replicate_api_token")
OUTPUT_DIR = os.path.abspath(_env("replicate_output_dir",
                                  os.path.join(WORK_DIR, "output")))

# Curated registry. `slug` is owner/name — no version hash, so the latest
# version always runs and this table cannot go stale. `prompt_field` and
# `duration_field` map composer's vocabulary onto each model's own input names,
# which is the whole reason a router is possible.
MODELS = {
    "musicgen": {
        "slug": "meta/musicgen",
        "prompt_field": "prompt",
        "duration_field": "duration",
        "extra": {"model_version": "stereo-large", "output_format": "mp3"},
        "melody_field": "input_audio",
        "license": "weights CC BY-NC — non-commercial",
        "notes": "Melody conditioning is the standout feature: pass a "
                 "reference and it arranges around that line. Up to ~30s.",
    },
    "ace-step": {
        "slug": "lucataco/ace-step",
        "prompt_field": "tags",
        "duration_field": "duration",
        "extra": {},
        "lyrics_field": "lyrics",
        "license": "Apache 2.0 — commercial use fine",
        "notes": "Comma-separated tags plus optional lyrics. Fast, and the "
                 "same model composer's ace-music server reaches hosted.",
    },
    "riffusion": {
        "slug": "riffusion/riffusion",
        "prompt_field": "prompt_a",
        "duration_field": None,
        "extra": {},
        "license": "MIT",
        "notes": "Short loops via spectrogram diffusion. Cheap and quick; "
                 "distinctive lo-fi character.",
    },
    "stable-audio": {
        "slug": "stackadoc/stable-audio-open-1.0",
        "prompt_field": "prompt",
        "duration_field": "seconds_total",
        "extra": {},
        "license": "Stability Community License",
        "notes": "Sound design, textures, and loops rather than songs. Best "
                 "in composer for atmospheres and one-shots.",
    },
    "yue": {
        "slug": "zsxkib/yue",
        "prompt_field": "genre_description",
        "duration_field": None,
        "extra": {},
        "lyrics_field": "lyrics",
        "license": "Apache 2.0 — commercial use fine",
        "notes": "Full songs with real vocals from lyrics — the closest "
                 "open-weight thing to Suno. Slow: several minutes per run.",
    },
    "minimax-music": {
        "slug": "minimax/music-1.5",
        "prompt_field": "prompt",
        "duration_field": None,
        "extra": {},
        "lyrics_field": "lyrics",
        "license": "commercial API model",
        "notes": "Strong vocals for the price. Not open weights, but hosted "
                 "on the same API so it costs nothing extra to support.",
    },
}

STEM_MODEL = {
    "slug": "ryan5453/demucs",
    "audio_field": "audio",
    "notes": "Hybrid Transformer Demucs. Splits into vocals, drums, bass, "
             "other.",
}

STEM_NAMES = ("vocals", "drums", "bass", "other", "guitar", "piano")

# Terminal prediction states, per the Replicate API.
DONE = ("succeeded",)
FAILED = ("failed", "canceled")

SERVER_INFO = {"name": "replicate", "version": "1.0.0"}
# Versions this server implements. 2025-03-26 is deliberately absent: that
# revision requires JSON-RPC batch support, which this server does not do.
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-06-18")
SERVER_INSTRUCTIONS = (
    "Runs open-weight audio models on Replicate through one key. "
    "list_models shows the curated set with licences — check that before "
    "generating anything commercial, since MusicGen's weights are "
    "non-commercial while ACE-Step and YuE are Apache 2.0. separate_stems is "
    "the important one: it splits a finished track into vocals/drums/bass/"
    "other, which is what makes real remixing possible — feed the stems to "
    "mixdesk with align=false. run_model reaches anything else on Replicate. "
    "Runs take 30s to several minutes; use wait=false plus get_prediction for "
    "the slow ones."
)

_player = None  # current afplay subprocess, if any
_last_played = None


def log(msg):
    sys.stderr.write("[replicate] %s\n" % msg)
    sys.stderr.flush()


# ── small helpers ─────────────────────────────────────────────────────────

def _slugify(text, fallback="track"):
    slug = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return (slug[:48].rstrip("_")) or fallback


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


def _unique_path(path):
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    n = 2
    while os.path.exists("%s_%d%s" % (root, n, ext)):
        n += 1
    return "%s_%d%s" % (root, n, ext)


_path_lock = threading.Lock()


def _resolve_output(filename, hint, ext=".mp3"):
    filename = str(filename) if filename is not None else ""
    if not filename:
        filename = _slugify(hint) + ext
    filename = os.path.expanduser(filename)
    if not os.path.splitext(filename)[1]:
        filename += ext
    base = os.path.basename(filename)
    if base.startswith(".") or not os.path.splitext(base)[0]:
        filename = os.path.join(os.path.dirname(filename), _slugify(hint) + ext)
    if os.path.isabs(filename):
        path = filename
    elif os.sep in filename:
        path = os.path.join(WORK_DIR, filename)
    else:
        path = os.path.join(OUTPUT_DIR, filename)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with _path_lock:
        path = _unique_path(path)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    return path


def _discard_reservation(path):
    try:
        if os.path.exists(path) and os.path.getsize(path) == 0:
            os.remove(path)
    except OSError:
        pass


def _resolve_input(path, label="path"):
    """Local file, or a URL passed straight through to the model."""
    text = str(path or "").strip()
    if not text:
        raise ValueError("%s is required — a local audio file or a public URL"
                         % label)
    if text.startswith("http://") or text.startswith("https://"):
        return text, True
    expanded = os.path.expanduser(text)
    for candidate in ([expanded] if os.path.isabs(expanded)
                      else [os.path.join(WORK_DIR, expanded),
                            os.path.join(OUTPUT_DIR, expanded)]):
        if os.path.isfile(candidate):
            return candidate, False
    raise ValueError("No such audio file: %s (or pass a public URL)" % text)


def _as_data_uri(path):
    """Replicate accepts data: URIs for file inputs, which avoids needing a
    separate upload step or a publicly reachable URL."""
    import base64
    import mimetypes
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as f:
        raw = f.read()
    if len(raw) > 24 * 1024 * 1024:
        raise ValueError(
            "%s is %.1f MB — too large to inline. Host it and pass a URL "
            "instead." % (os.path.basename(path), len(raw) / 1048576.0))
    return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode())


# ── Replicate API ─────────────────────────────────────────────────────────

CODE_HINTS = {
    401: "the API token was rejected — check replicate_api_token",
    402: "billing required — add a payment method on replicate.com",
    404: "model not found — check the slug with list_models",
    422: "the input fields were rejected; this model may name them differently",
    429: "rate limited — retry shortly",
}

_ssl_ctx = ssl.create_default_context()


def _require_token():
    if not API_TOKEN:
        raise RuntimeError(
            "replicate_api_token is not set. Add it to a .env next to the "
            "server, in the composer repo root, or in your project root — get "
            "one at https://replicate.com/account/api-tokens")


def _request(method, path, body=None, timeout=120, wait_seconds=None):
    _require_token()
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "Authorization": "Bearer %s" % API_TOKEN,
        "User-Agent": "composer-replicate-mcp/1.0",
    }
    if wait_seconds:
        # sync mode: hold the request open and maybe skip polling entirely
        headers["Prefer"] = "wait=%d" % int(wait_seconds)
    req = urllib.request.Request(
        BASE_URL.rstrip("/") + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:500]
        except Exception:
            pass
        hint = CODE_HINTS.get(e.code)
        raise RuntimeError("Replicate API error HTTP %d%s%s" % (
            e.code, " — %s" % hint if hint else "",
            ": %s" % detail if detail else ""))
    except urllib.error.URLError as e:
        raise RuntimeError("Could not reach %s: %s" % (BASE_URL, e.reason))
    except ValueError:
        raise RuntimeError("Replicate returned a non-JSON response from %s"
                           % path)


def _validate_slug(slug):
    """owner/name, or owner/name:version — anything else is a typo."""
    text = str(slug or "").strip()
    if not re.match(r"^[\w.-]+/[\w.-]+(:[0-9a-f]{6,})?$", text):
        raise ValueError("model must look like 'owner/name' or "
                         "'owner/name:version', got %r" % slug)
    return text


def submit(slug, inputs, wait_seconds=60):
    """Create a prediction. Returns the prediction object."""
    slug = _validate_slug(slug)
    if ":" in slug:
        # a pinned version goes to the generic endpoint
        _, version = slug.split(":", 1)
        return _request("POST", "/v1/predictions",
                        {"version": version, "input": inputs},
                        timeout=max(120, wait_seconds + 30),
                        wait_seconds=wait_seconds)
    return _request("POST", "/v1/models/%s/predictions" % slug,
                    {"input": inputs}, timeout=max(120, wait_seconds + 30),
                    wait_seconds=wait_seconds)


def poll(prediction_id, timeout=600, interval=5):
    """Poll a prediction to a terminal state. Returns (prediction, timed_out)."""
    deadline = time.time() + timeout
    prediction = None
    while True:
        prediction = _request("GET", "/v1/predictions/%s" % prediction_id,
                              timeout=60)
        status = (prediction.get("status") or "").lower()
        if status in DONE:
            return prediction, False
        if status in FAILED:
            raise RuntimeError("Replicate prediction %s %s: %s" % (
                prediction_id, status,
                prediction.get("error") or "no detail given"))
        if time.time() >= deadline:
            return prediction, True
        time.sleep(min(interval, max(1, deadline - time.time())))


def _output_urls(prediction):
    """Flatten a prediction's output into a list of (label, url).

    Model outputs are wildly inconsistent — a bare URL string, a list of URLs,
    or a dict of named stems. Normalising here is what lets one server front
    six models.
    """
    output = prediction.get("output")
    urls = []

    def walk(value, label):
        if isinstance(value, str):
            if value.startswith("http"):
                urls.append((label, value))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, "%s_%d" % (label, i + 1) if len(value) > 1 else label)
        elif isinstance(value, dict):
            for key, item in value.items():
                walk(item, str(key))

    walk(output, "output")
    return urls


def _download(url, path, timeout=300):
    req = urllib.request.Request(url, headers={
        "User-Agent": "composer-replicate-mcp/1.0"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx) as resp:
        raw = resp.read()
    if not raw:
        raise RuntimeError("Downloaded an empty file from %s" % url)
    with open(path, "wb") as f:
        f.write(raw)
    return len(raw)


def _ext_from_url(url, default=".mp3"):
    tail = url.split("?")[0].rsplit("/", 1)[-1]
    ext = os.path.splitext(tail)[1].lower()
    return ext if ext in AUDIO_EXTS else default


def _collect(prediction, filename, hint, only_audio=True):
    """Download every output of a finished prediction."""
    saved = []
    for label, url in _output_urls(prediction):
        ext = _ext_from_url(url)
        if only_audio and ext not in AUDIO_EXTS:
            continue
        name = filename
        if not name:
            base = _slugify(hint)
            name = ("%s_%s%s" % (base, _slugify(label, "out"), ext)
                    if label not in ("output",) else base + ext)
        elif label not in ("output",):
            root, given_ext = os.path.splitext(str(name))
            name = "%s_%s%s" % (root, _slugify(label, "out"),
                                given_ext or ext)
        path = _resolve_output(name, hint, ext)
        try:
            size = _download(url, path)
        except Exception as e:
            _discard_reservation(path)
            log("download of %s failed: %s" % (label, e))
            continue
        saved.append({"path": path, "bytes": size, "label": label, "url": url})
    return saved


def _report(prediction, saved, elapsed, timed_out, play, header="Generated"):
    result = {
        "prediction_id": prediction.get("id"),
        "status": prediction.get("status"),
        "model": prediction.get("model") or prediction.get("version"),
        "seconds_elapsed": elapsed,
        "files": saved,
    }
    if not saved:
        text = ("Prediction %s is %s after %ds and nothing was downloaded. "
                "Call get_prediction with this id to collect it."
                % (prediction.get("id"), prediction.get("status") or "pending",
                   elapsed))
        return {"text": text, "structured": result}
    lines = ["%s %d file(s) in %ds (prediction %s):"
             % (header, len(saved), elapsed, prediction.get("id"))]
    for item in saved:
        lines.append("  %s  (%.1f KB%s)"
                     % (item["path"], item["bytes"] / 1024.0,
                        ", %s" % item["label"]
                        if item["label"] != "output" else ""))
    if timed_out:
        lines.append("\n(Stopped waiting before the prediction finished; more "
                     "output may follow.)")
    if play:
        try:
            tool_play_song({"path": saved[0]["path"]})
            lines.append("\n▶ Now playing through the speakers.")
        except Exception as e:
            lines.append("\n(Could not auto-play: %s)" % e)
    return {"text": "\n".join(lines), "structured": result}


def _run(slug, inputs, args, hint, header="Generated", only_audio=True,
         default_timeout=600):
    started = time.time()
    prediction = submit(slug, inputs,
                        wait_seconds=0 if not _as_bool(args.get("wait"), True)
                        else 60)
    if not _as_bool(args.get("wait"), True):
        return {"text": "Prediction %s submitted on %s. Not waiting — call "
                        "get_prediction with this id."
                        % (prediction.get("id"), slug),
                "structured": {"prediction_id": prediction.get("id"),
                               "status": prediction.get("status"),
                               "files": []}}
    timeout = _as_number(args.get("timeout"), "timeout", 30, 3600, cast=int,
                         default=default_timeout)
    timed_out = False
    if (prediction.get("status") or "").lower() not in DONE:
        prediction, timed_out = poll(prediction["id"], timeout=timeout)
    saved = _collect(prediction, args.get("filename"), hint, only_audio)
    return _report(prediction, saved, int(time.time() - started), timed_out,
                   _as_bool(args.get("play")), header)


# ── tool implementations ──────────────────────────────────────────────────

def _model_entry(name):
    key = str(name or "").strip().lower()
    if not key:
        raise ValueError("model is required — see list_models")
    if key in MODELS:
        return key, MODELS[key]
    # tolerate someone passing the full slug of a curated model
    for candidate, entry in MODELS.items():
        if entry["slug"].lower() == key:
            return candidate, entry
    raise ValueError("Unknown model %r. Curated models: %s. For anything else "
                     "use run_model with the owner/name slug."
                     % (name, ", ".join(sorted(MODELS))))


def tool_generate_music(args):
    prompt = (args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("generate_music needs a `prompt`.")
    name, entry = _model_entry(args.get("model") or "ace-step")
    inputs = dict(entry.get("extra") or {})
    inputs[entry["prompt_field"]] = prompt
    lyrics = (args.get("lyrics") or "").strip()
    if lyrics:
        field = entry.get("lyrics_field")
        if not field:
            raise ValueError("%s does not take lyrics — use ace-step, yue, or "
                             "minimax-music for vocals." % name)
        inputs[field] = lyrics
    seconds = _as_number(args.get("seconds"), "seconds", 1, 600)
    if seconds is not None:
        field = entry.get("duration_field")
        if field:
            inputs[field] = int(seconds)
        else:
            log("%s has no duration input; ignoring seconds" % name)
    seed = _as_number(args.get("seed"), "seed", 0, 2 ** 31 - 1, cast=int)
    if seed is not None:
        inputs["seed"] = seed
    for key, value in (args.get("extra_inputs") or {}).items():
        inputs[key] = value
    return _run(entry["slug"], inputs, args, args.get("title") or prompt)


def tool_continue_melody(args):
    prompt = (args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("continue_melody needs a `prompt` describing the "
                         "arrangement to build around the melody.")
    entry = MODELS["musicgen"]
    source, is_url = _resolve_input(args.get("melody_path"),
                                   "melody_path")
    inputs = dict(entry["extra"])
    inputs[entry["prompt_field"]] = prompt
    inputs[entry["melody_field"]] = source if is_url else _as_data_uri(source)
    inputs["continuation"] = _as_bool(args.get("continuation"))
    seconds = _as_number(args.get("seconds"), "seconds", 1, 300)
    if seconds is not None:
        inputs[entry["duration_field"]] = int(seconds)
    return _run(entry["slug"], inputs, args, args.get("title") or prompt)


def tool_separate_stems(args):
    source, is_url = _resolve_input(args.get("path"), "path")
    inputs = {STEM_MODEL["audio_field"]:
              source if is_url else _as_data_uri(source)}
    stems = args.get("stems")
    if isinstance(stems, str):
        stems = [s.strip() for s in stems.split(",") if s.strip()]
    if stems:
        unknown = [s for s in stems if s not in STEM_NAMES]
        if unknown:
            raise ValueError("Unknown stem(s) %s — choose from: %s"
                             % (", ".join(unknown), ", ".join(STEM_NAMES)))
    fmt = (args.get("format") or "mp3").strip().lower()
    if fmt not in ("mp3", "wav", "flac"):
        raise ValueError("format must be mp3, wav, or flac")
    inputs["output_format"] = fmt
    for key, value in (args.get("extra_inputs") or {}).items():
        inputs[key] = value
    hint = _slugify(os.path.splitext(os.path.basename(
        source if not is_url else source.split("/")[-1]))[0], "stems")
    out = _run(STEM_MODEL["slug"], inputs, args, hint, header="Separated",
               default_timeout=900)
    files = out["structured"].get("files") or []
    if stems and files:
        # the model returns every stem; keep only the ones asked for
        keep, drop = [], []
        for item in files:
            (keep if any(s in item["label"].lower() for s in stems)
             else drop).append(item)
        if keep:
            for item in drop:
                try:
                    os.remove(item["path"])
                except OSError:
                    pass
            out["structured"]["files"] = keep
            out["text"] += ("\n(Kept %s; discarded the other stems.)"
                            % ", ".join(sorted(s for s in stems)))
    out["text"] += ("\n\nTo recombine, pass these to mixdesk's mix_tracks with "
                    "align=false — they already share a grid.")
    return out


def tool_run_model(args):
    slug = _validate_slug(args.get("model"))
    inputs = args.get("inputs")
    if isinstance(inputs, str):
        try:
            inputs = json.loads(inputs)
        except ValueError:
            raise ValueError("inputs is not valid JSON")
    if not isinstance(inputs, dict) or not inputs:
        raise ValueError("run_model needs an `inputs` object matching that "
                         "model's own schema, e.g. {\"prompt\": \"...\"}")
    for key, value in list(inputs.items()):
        # let callers name a local file and have it inlined automatically
        if isinstance(value, str) and value.startswith("@"):
            path, is_url = _resolve_input(value[1:])
            inputs[key] = path if is_url else _as_data_uri(path)
    return _run(slug, inputs, args, args.get("title") or slug.replace("/", "_"),
                only_audio=not _as_bool(args.get("all_outputs")))


def tool_get_prediction(args):
    prediction_id = str(args.get("prediction_id") or "").strip()
    if not prediction_id:
        raise ValueError("get_prediction needs a prediction_id.")
    started = time.time()
    wait = _as_number(args.get("wait_seconds"), "wait_seconds", 0, 3600,
                      cast=int)
    if wait:
        prediction, timed_out = poll(prediction_id, timeout=wait)
    else:
        prediction = _request("GET", "/v1/predictions/%s" % prediction_id,
                              timeout=60)
        timed_out = (prediction.get("status") or "").lower() not in DONE
    saved = []
    if _as_bool(args.get("download"), True) and \
            (prediction.get("status") or "").lower() in DONE:
        saved = _collect(prediction, args.get("filename"), prediction_id,
                         not _as_bool(args.get("all_outputs")))
    return _report(prediction, saved, int(time.time() - started), timed_out,
                   _as_bool(args.get("play")), header="Collected")


def tool_list_models(args):
    lines = ["Curated music models (pass the left-hand name as `model`):"]
    registry = {}
    for name in sorted(MODELS):
        entry = MODELS[name]
        registry[name] = {"slug": entry["slug"], "license": entry["license"],
                          "notes": entry["notes"],
                          "takes_lyrics": bool(entry.get("lyrics_field")),
                          "takes_duration": bool(entry.get("duration_field")),
                          "melody_conditioning": bool(entry.get("melody_field"))}
        lines.append("\n  %s  (%s)" % (name, entry["slug"]))
        lines.append("     licence: %s" % entry["license"])
        lines.append("     %s" % entry["notes"])
        flags = []
        if entry.get("lyrics_field"):
            flags.append("lyrics")
        if entry.get("duration_field"):
            flags.append("duration")
        if entry.get("melody_field"):
            flags.append("melody conditioning")
        if flags:
            lines.append("     supports: %s" % ", ".join(flags))
    lines.append("\n  stem separation: %s — %s"
                 % (STEM_MODEL["slug"], STEM_MODEL["notes"]))
    lines.append("\nAnything else on Replicate: run_model with an owner/name "
                 "slug and that model's own inputs.")
    return {"text": "\n".join(lines),
            "structured": {"models": registry,
                           "stem_model": STEM_MODEL["slug"],
                           "stem_names": list(STEM_NAMES)}}


def tool_list_songs(args):
    explicit = args.get("directory")
    directory = explicit or OUTPUT_DIR
    if not os.path.isabs(directory):
        directory = os.path.join(WORK_DIR, directory)
    if not os.path.isdir(directory):
        if explicit:
            raise ValueError("Not a directory: %s" % directory)
        return {"text": "Nothing at %s yet." % directory,
                "structured": {"directory": directory, "songs": []}}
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
        return {"text": "No audio files in %s yet." % directory,
                "structured": {"directory": directory, "songs": []}}
    lines = ["%d file(s) in %s (newest first):" % (len(entries), directory)]
    for e in entries:
        lines.append("  %s  (%.1f KB, %s)"
                     % (os.path.basename(e["path"]), e["kb"], e["modified"]))
    return {"text": "\n".join(lines),
            "structured": {"directory": directory, "songs": entries}}


_player_lock = threading.Lock()


def _terminate_player():
    """Stop the current afplay; call with _player_lock held."""
    global _player
    stopped = False
    if _player and _player.poll() is None:
        _player.terminate()
        try:
            _player.wait(timeout=5)
        except Exception:
            pass
        stopped = True
    _player = None
    return stopped


def tool_play_song(args):
    global _player, _last_played
    if not shutil.which("afplay"):
        raise RuntimeError("afplay not found — playback is only supported on macOS")
    path = os.path.expanduser(str(args.get("path") or ""))
    if not os.path.isabs(path):
        path = os.path.join(WORK_DIR, path)
    if not os.path.isfile(path):
        raise ValueError("No such file: %s" % path)
    with _player_lock:
        _terminate_player()
        _player = subprocess.Popen(["afplay", path])
        _last_played = path
    return {"text": "▶ Playing %s (call stop_playback to stop)." % path,
            "structured": {"playing": path}}


def tool_stop_playback(args):
    with _player_lock:
        if _terminate_player():
            return {"text": "⏹ Stopped playback of %s." % (_last_played or "track"),
                    "structured": {"stopped": True}}
    return {"text": "Nothing is playing.", "structured": {"stopped": False}}


# ── tool registry ─────────────────────────────────────────────────────────

_WAIT_DESC = ("Block until the run finishes and the files are downloaded "
              "(default true). false returns a prediction_id for "
              "get_prediction.")
_TIMEOUT_DESC = "Seconds to wait, 30-3600. Default 600 (900 for stems)."
_FILE_DESC = ("Output file name or path. Bare names go to the output dir. "
              "Multiple outputs get the stem or index appended.")
_EXTRA_DESC = ("Any additional model-specific inputs, passed through "
               "untouched. Use this before reaching for run_model.")

TOOLS = [
    {
        "name": "generate_music",
        "description": (
            "Generate music on a curated open-weight model. Call list_models "
            "first if you don't know which to use — they differ in licence "
            "(MusicGen's weights are non-commercial; ACE-Step and YuE are "
            "Apache 2.0), in whether they accept lyrics, and in speed. "
            "Prompting differs too: ace-step wants comma-separated tags, the "
            "rest want prose."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Style description. Comma-separated tags "
                                   "for ace-step, prose for the others."},
                "model": {
                    "type": "string",
                    "description": "One of the curated names from "
                                   "list_models: ace-step, musicgen, yue, "
                                   "stable-audio, riffusion, minimax-music. "
                                   "Default ace-step."},
                "lyrics": {
                    "type": "string",
                    "description": "Lyrics, for the models that accept them "
                                   "(ace-step, yue, minimax-music)."},
                "seconds": {
                    "type": "number",
                    "description": "Target length, 1-600, for models with a "
                                   "duration input. Ignored (with a log line) "
                                   "on models without one."},
                "seed": {"type": "integer", "description": "Random seed."},
                "extra_inputs": {"type": "object", "description": _EXTRA_DESC},
                "filename": {"type": "string", "description": _FILE_DESC},
                "title": {"type": "string",
                          "description": "Used for the auto filename."},
                "wait": {"type": "boolean", "description": _WAIT_DESC},
                "timeout": {"type": "integer", "description": _TIMEOUT_DESC},
                "play": {"type": "boolean",
                         "description": "Play when done (macOS)."},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "separate_stems",
        "description": (
            "Split a finished track into stems — vocals, drums, bass, other — "
            "with Demucs. This is the tool that makes real remixing possible: "
            "take the vocal off one generated song and the drums off another, "
            "then recombine them with mixdesk's mix_tracks using align=false "
            "(stems of one track already share a grid). Local files are "
            "inlined automatically; public URLs also work. Takes a few "
            "minutes."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string",
                         "description": "Audio file to split, or a public "
                                        "URL. Local files up to 24 MB are "
                                        "inlined as a data URI."},
                "stems": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Which stems to keep: vocals, drums, bass, "
                                   "other, guitar, piano. Omit to keep all."},
                "format": {"type": "string",
                           "description": "mp3, wav, or flac. Default mp3; "
                                          "prefer wav when the stems are "
                                          "going straight back into a mix."},
                "extra_inputs": {"type": "object", "description": _EXTRA_DESC},
                "filename": {"type": "string", "description": _FILE_DESC},
                "wait": {"type": "boolean", "description": _WAIT_DESC},
                "timeout": {"type": "integer", "description": _TIMEOUT_DESC},
                "play": {"type": "boolean",
                         "description": "Play the first stem when done "
                                        "(macOS)."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "continue_melody",
        "description": (
            "Melody-conditioned generation with MusicGen: give it a reference "
            "recording and a prose prompt, and it arranges around that melody "
            "rather than inventing one. Nothing else in composer can do this. "
            "Note MusicGen's weights are CC BY-NC — non-commercial only."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string",
                           "description": "Prose description of the "
                                          "arrangement to build around the "
                                          "melody."},
                "melody_path": {"type": "string",
                                "description": "Reference audio: a local file "
                                               "or a public URL. A hummed "
                                               "line works."},
                "continuation": {
                    "type": "boolean",
                    "description": "True continues *from* the reference "
                                   "instead of re-arranging it."},
                "seconds": {"type": "number",
                            "description": "Target length, 1-300. MusicGen is "
                                           "strongest under about 30."},
                "filename": {"type": "string", "description": _FILE_DESC},
                "title": {"type": "string",
                          "description": "Used for the auto filename."},
                "wait": {"type": "boolean", "description": _WAIT_DESC},
                "timeout": {"type": "integer", "description": _TIMEOUT_DESC},
                "play": {"type": "boolean",
                         "description": "Play when done (macOS)."},
            },
            "required": ["prompt", "melody_path"],
        },
    },
    {
        "name": "run_model",
        "description": (
            "Run any Replicate model by slug with its own input schema — the "
            "escape hatch for anything not curated. Prefix a string input "
            "with @ to have a local file inlined, e.g. "
            "{\"audio\": \"@take.wav\"}."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {"type": "string",
                          "description": "owner/name, or owner/name:version "
                                         "to pin. Without a version the "
                                         "latest runs."},
                "inputs": {"type": "object",
                           "description": "That model's own inputs. Values "
                                          "starting with @ are treated as "
                                          "local file paths and inlined."},
                "all_outputs": {"type": "boolean",
                                "description": "Download non-audio outputs "
                                               "too (images, JSON, text)."},
                "filename": {"type": "string", "description": _FILE_DESC},
                "title": {"type": "string",
                          "description": "Used for the auto filename."},
                "wait": {"type": "boolean", "description": _WAIT_DESC},
                "timeout": {"type": "integer", "description": _TIMEOUT_DESC},
                "play": {"type": "boolean",
                         "description": "Play when done (macOS)."},
            },
            "required": ["model", "inputs"],
        },
    },
    {
        "name": "get_prediction",
        "description": ("Look up a prediction by id — the follow-up for calls "
                        "made with wait=false or ones that timed out. "
                        "Downloads finished output by default."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prediction_id": {"type": "string",
                                  "description": "Id from a previous call."},
                "wait_seconds": {"type": "integer",
                                 "description": "Keep polling up to this many "
                                                "seconds (0-3600). Omit for a "
                                                "single status check."},
                "download": {"type": "boolean",
                             "description": "Save finished output (default "
                                            "true)."},
                "all_outputs": {"type": "boolean",
                                "description": "Include non-audio outputs."},
                "filename": {"type": "string", "description": _FILE_DESC},
                "play": {"type": "boolean",
                         "description": "Play when done (macOS)."},
            },
            "required": ["prediction_id"],
        },
    },
    {
        "name": "list_models",
        "description": ("The curated model registry with licences, notes, and "
                        "which inputs each one accepts. Read this before "
                        "generating anything that will be used commercially — "
                        "the licences genuinely differ."),
        "inputSchema": {"type": "object", "properties": {}, "required": []},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "list_songs",
        "description": ("List downloaded audio files (newest first). Defaults "
                        "to the configured output directory."),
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
    {
        "name": "play_song",
        "description": ("Play an audio file through the speakers (macOS "
                        "afplay). Non-blocking; use stop_playback to stop."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string",
                         "description": "Audio file to play; relative paths "
                                        "resolve from the project root."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "stop_playback",
        "description": "Stop the currently playing track, if any.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
]

TOOL_HANDLERS = {
    "generate_music": tool_generate_music,
    "separate_stems": tool_separate_stems,
    "continue_melody": tool_continue_melody,
    "run_model": tool_run_model,
    "get_prediction": tool_get_prediction,
    "list_models": tool_list_models,
    "list_songs": tool_list_songs,
    "play_song": tool_play_song,
    "stop_playback": tool_stop_playback,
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
        # runs block for minutes — off-thread so the read loop answers ping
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
    log("replicate MCP server starting (base_url=%s, token=%s, output=%s)"
        % (BASE_URL, "set" if API_TOKEN else "MISSING", OUTPUT_DIR))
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
