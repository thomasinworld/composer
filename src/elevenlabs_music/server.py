#!/usr/bin/env python3
"""elevenlabs-music MCP server — song generation via the Eleven Music API.

Part of composer (https://github.com/thomasinworld/composer): MCP servers +
agent skills for AI creative tools.

Eleven Music is the one model in composer with a first-party public API and
music trained on licensed material, cleared for broad commercial use on paid
plans. Its distinguishing feature is the **composition plan**: instead of one
prompt for a whole song, you describe each section — its length, its style, its
lyrics — and the model renders that structure. Studio-grade control that a
single prompt string cannot express.

A zero-dependency stdio MCP server (Python 3.9+, stdlib only). Speaks
newline-delimited JSON-RPC on stdin/stdout; all logging goes to stderr so the
protocol stream stays clean.

Tools:
  generate_song      — prompt-based generation
  generate_detailed  — generate and also return the plan the model used
  plan_song          — draft a composition plan without spending a render
  generate_from_plan — render a composition plan (yours, or an edited draft)
  generate_sound     — sound effects and one-shots
  list_songs         — browse generated tracks
  play_song          — play a track through the speakers (afplay, macOS)
  stop_playback      — stop the current playback

Register in a project's .mcp.json:
  {"mcpServers": {"elevenlabs-music": {"command": "python3",
     "args": ["/path/to/composer/src/elevenlabs_music/server.py"]}}}

Config via environment (or .env in this dir, the repo root, or the cwd):
  elevenlabs_api_key    / ELEVENLABS_API_KEY    — from elevenlabs.io settings
  elevenlabs_base_url   / ELEVENLABS_BASE_URL   — defaults to https://api.elevenlabs.io
  elevenlabs_model      / ELEVENLABS_MODEL      — defaults to music_v2
  elevenlabs_output_dir / ELEVENLABS_OUTPUT_DIR — defaults to <cwd>/output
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


BASE_URL = _env("elevenlabs_base_url", "https://api.elevenlabs.io")
API_KEY = _env("elevenlabs_api_key")
DEFAULT_MODEL = _env("elevenlabs_model", "music_v2")
OUTPUT_DIR = os.path.abspath(_env("elevenlabs_output_dir",
                                  os.path.join(WORK_DIR, "output")))

# The API takes song length in milliseconds, bounded at both ends.
MIN_MS, MAX_MS = 3000, 600000
# Output formats the API exposes, keyed by the file extension we write.
OUTPUT_FORMATS = {"mp3": "mp3_44100_128", "wav": "pcm_44100"}

SERVER_INFO = {"name": "elevenlabs-music", "version": "1.0.0"}
# Versions this server implements. 2025-03-26 is deliberately absent: that
# revision requires JSON-RPC batch support, which this server does not do.
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-06-18")
SERVER_INSTRUCTIONS = (
    "Generates music via Eleven Music — the one model here with licensed "
    "training data and broad commercial clearance. For a quick track use "
    "generate_song with a prose prompt (it takes prose, not comma-separated "
    "tags — that is the opposite of Suno). For real structural control use "
    "plan_song to draft a composition plan, edit the sections, then "
    "generate_from_plan. generate_sound covers effects and one-shots. The "
    "elevenlabs-music skill (composer/skills/elevenlabs-music) has the "
    "prompting guide and plan schema."
)

_player = None  # current afplay subprocess, if any
_last_played = None


def log(msg):
    sys.stderr.write("[elevenlabs-music] %s\n" % msg)
    sys.stderr.flush()


# ── small helpers ─────────────────────────────────────────────────────────

def _slugify(text, fallback="song"):
    slug = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return (slug[:48].rstrip("_")) or fallback


def _as_bool(value, default=False):
    """Tolerate stringified booleans — LLM clients send 'false' more often
    than you'd hope, and a truthy 'false' would blast audio at the user."""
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


def _length_ms(args):
    """Accept seconds (friendlier) or raw milliseconds (what the API takes)."""
    seconds = _as_number(args.get("seconds"), "seconds",
                         MIN_MS / 1000.0, MAX_MS / 1000.0)
    if seconds is not None:
        return int(seconds * 1000)
    return _as_number(args.get("length_ms"), "length_ms", MIN_MS, MAX_MS,
                      cast=int)


def _unique_path(path):
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    n = 2
    while os.path.exists("%s_%d%s" % (root, n, ext)):
        n += 1
    return "%s_%d%s" % (root, n, ext)


_path_lock = threading.Lock()
SUPPORTED_FORMATS = tuple(OUTPUT_FORMATS)


def _check_format(filename):
    """Reject an unusable extension before spending a generation."""
    if not filename:
        return
    ext = os.path.splitext(str(filename))[1].lstrip(".").lower()
    if ext and ext not in SUPPORTED_FORMATS:
        raise ValueError("Unsupported audio format '.%s' — use one of: %s"
                         % (ext, ", ".join(sorted(SUPPORTED_FORMATS))))


def _resolve_output(filename, hint):
    """Turn a user-supplied filename (or None) into an absolute, unique path,
    and reserve it (0-byte placeholder) so concurrent generations can never
    claim the same name."""
    filename = str(filename) if filename is not None else ""
    if not filename:
        filename = _slugify(hint) + ".mp3"
    filename = os.path.expanduser(filename)
    if not os.path.splitext(filename)[1]:
        filename += ".mp3"
    base = os.path.basename(filename)
    if base.startswith(".") or not os.path.splitext(base)[0]:
        ext = os.path.splitext(base)[1] or ".mp3"
        filename = os.path.join(os.path.dirname(filename), _slugify(hint) + ext)
    if os.path.isabs(filename):
        path = filename
    elif os.sep in filename:
        path = os.path.join(WORK_DIR, filename)
    else:
        path = os.path.join(OUTPUT_DIR, filename)
    _check_format(path)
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


# ── Eleven Music API ──────────────────────────────────────────────────────

CODE_HINTS = {
    401: "the API key was rejected — check elevenlabs_api_key",
    403: "this key is not allowed to call Eleven Music (plan or scope)",
    404: "endpoint not found — check elevenlabs_base_url",
    422: "the request body was rejected — check the prompt and length",
    429: "rate limited or out of credits",
}

_ssl_ctx = ssl.create_default_context()


def _require_key():
    if not API_KEY:
        raise RuntimeError(
            "elevenlabs_api_key is not set. Add it to a .env next to the "
            "server, in the composer repo root, or in your project root — get "
            "one from your ElevenLabs account settings.")


def _request(path, body, expect="json", timeout=300):
    """POST to the API. Returns parsed JSON, or raw bytes for audio replies."""
    _require_key()
    req = urllib.request.Request(
        BASE_URL.rstrip("/") + path,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "*/*" if expect == "bytes" else "application/json",
            "xi-api-key": API_KEY,
            "User-Agent": "composer-elevenlabs-mcp/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx) as resp:
            raw = resp.read()
            content_type = (resp.headers.get("Content-Type") or "").lower()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:500]
        except Exception:
            pass
        hint = CODE_HINTS.get(e.code)
        raise RuntimeError("Eleven Music API error HTTP %d%s%s" % (
            e.code, " — %s" % hint if hint else "",
            ": %s" % detail if detail else ""))
    except urllib.error.URLError as e:
        raise RuntimeError("Could not reach %s: %s" % (BASE_URL, e.reason))

    if expect == "detailed":
        # This endpoint returns audio *and* the plan the model used. Some
        # deployments send multipart, others JSON with base64 audio — support
        # both rather than betting on one.
        if "multipart" in content_type:
            boundary = ""
            for part in content_type.split(";"):
                if "boundary=" in part:
                    boundary = part.split("boundary=", 1)[1].strip().strip('"')
            if boundary:
                return _multipart_split(raw, boundary)
        if content_type.startswith("application/json"):
            try:
                payload = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                payload = {}
            return _base64_audio(payload), (payload if isinstance(payload, dict)
                                            else {})
        return (raw or None), {}
    if expect == "bytes":
        # a JSON body on an audio endpoint means the API is reporting an error
        if content_type.startswith("application/json"):
            try:
                payload = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                payload = {}
            raise RuntimeError("Eleven Music returned no audio: %s"
                               % (json.dumps(payload)[:400] or "(empty)"))
        if not raw:
            raise RuntimeError("Eleven Music returned an empty audio body")
        return raw
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise RuntimeError("Eleven Music returned a non-JSON response from %s"
                           % path)


def _base64_audio(payload):
    """Find and decode a base64 audio field in a JSON reply."""
    if not isinstance(payload, dict):
        return None
    import base64
    for key in ("audio_base64", "audio_base_64", "audio"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            try:
                return base64.b64decode(value)
            except Exception:
                continue
    return None


def _multipart_split(raw, boundary):
    """Pull the JSON metadata and the audio part out of a multipart reply.

    compose/detailed returns both the audio and the plan the model used; the
    parts are split on the boundary and told apart by their content type.
    """
    marker = b"--" + boundary.encode()
    audio, meta = None, None
    for part in raw.split(marker):
        if not part.strip() or part.strip() == b"--":
            continue
        head, _, payload = part.partition(b"\r\n\r\n")
        if not payload:
            continue
        payload = payload.rstrip(b"\r\n")
        headers = head.decode("utf-8", "replace").lower()
        if "application/json" in headers:
            try:
                meta = json.loads(payload.decode("utf-8", "replace"))
            except ValueError:
                pass
        elif "audio" in headers or "octet-stream" in headers:
            audio = payload
    return audio, meta


def _tag_mp3(path, title=None, artist=None, genre=None):
    """Best-effort ID3 tagging; silently skipped if mutagen is unavailable."""
    try:
        from mutagen.mp3 import MP3
        from mutagen.id3 import ID3, TIT2, TPE1, TCON
    except ImportError:
        return
    try:
        audio = MP3(path, ID3=ID3)
        if audio.tags is None:
            audio.tags = ID3()
        if title:
            audio.tags["TIT2"] = TIT2(encoding=3, text=title)
        if artist:
            audio.tags["TPE1"] = TPE1(encoding=3, text=artist)
        if genre:
            audio.tags["TCON"] = TCON(encoding=3, text=genre)
        audio.save()
    except Exception:
        pass


# ── composition plans ─────────────────────────────────────────────────────

def _normalize_plan(plan):
    """Accept a plan as a dict or a JSON string, and sanity-check its shape.

    A malformed plan comes back from the API as an opaque 422, so it is worth
    catching the obvious mistakes here where the message can be useful.
    """
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except ValueError:
            raise ValueError("composition_plan is not valid JSON. Pass the "
                             "object from plan_song, or a JSON string of it.")
    if not isinstance(plan, dict):
        raise ValueError("composition_plan must be an object")
    sections = plan.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ValueError("composition_plan needs a non-empty `sections` list. "
                         "Use plan_song to draft one.")
    total = 0
    for i, section in enumerate(sections):
        if not isinstance(section, dict):
            raise ValueError("section %d is not an object" % i)
        duration = section.get("duration_ms") or section.get("durationMs")
        if duration:
            try:
                total += int(duration)
            except (TypeError, ValueError):
                raise ValueError("section %d has a non-numeric duration_ms" % i)
    if total and not MIN_MS <= total <= MAX_MS:
        raise ValueError("the plan's sections total %d ms; Eleven Music allows "
                         "%d-%d ms. Adjust the section durations."
                         % (total, MIN_MS, MAX_MS))
    return plan, total


def _plan_summary(plan):
    lines = []
    for i, section in enumerate(plan.get("sections") or [], 1):
        name = section.get("section_name") or section.get("name") or "section %d" % i
        duration = section.get("duration_ms") or section.get("durationMs") or 0
        bits = ["%s (%.1fs)" % (name, int(duration) / 1000.0)]
        styles = section.get("positive_local_styles") or section.get("styles")
        if styles:
            bits.append("styles: %s" % ", ".join(
                styles if isinstance(styles, list) else [str(styles)]))
        lines.append("  %d. %s" % (i, " — ".join(bits)))
    return "\n".join(lines)


# ── tool implementations ──────────────────────────────────────────────────

def _compose_body(args, model=None):
    body = {"model_id": model or args.get("model") or DEFAULT_MODEL}
    if _as_bool(args.get("instrumental")):
        body["force_instrumental"] = True
    seed = _as_number(args.get("seed"), "seed", 0, 2 ** 31 - 1, cast=int)
    if seed is not None:
        body["seed"] = seed
    return body


def _save_and_report(raw, args, hint, extra=None, header="Generated"):
    path = _resolve_output(args.get("filename"), hint)
    try:
        with open(path, "wb") as f:
            f.write(raw)
    except Exception:
        _discard_reservation(path)
        raise
    if os.path.splitext(path)[1].lower() == ".mp3":
        _tag_mp3(path, title=args.get("title") or
                 os.path.splitext(os.path.basename(path))[0],
                 artist=args.get("artist"))
    result = {"path": path, "bytes": len(raw)}
    if extra:
        result.update(extra)
    lines = ["%s %s (%.1f KB)." % (header, path, len(raw) / 1024.0)]
    if extra and extra.get("composition_plan"):
        lines.append("Plan the model used:")
        lines.append(_plan_summary(extra["composition_plan"]))
    if _as_bool(args.get("play")):
        try:
            tool_play_song({"path": path})
            lines.append("\n▶ Now playing through the speakers.")
        except Exception as e:
            lines.append("\n(Could not auto-play: %s)" % e)
    return {"text": "\n".join(lines), "structured": result}


def tool_generate_song(args):
    prompt = (args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError(
            "generate_song needs a `prompt` — prose, not tags. e.g. 'A "
            "melancholy indie folk song, fingerpicked acoustic guitar and a "
            "close-miked male voice, building to a full band in the last "
            "chorus.'")
    _check_format(args.get("filename"))
    body = _compose_body(args)
    body["prompt"] = prompt
    length = _length_ms(args)
    if length:
        body["music_length_ms"] = length
    fmt = os.path.splitext(str(args.get("filename") or "x.mp3"))[1].lstrip(
        ".").lower()
    body["output_format"] = OUTPUT_FORMATS.get(fmt, OUTPUT_FORMATS["mp3"])
    started = time.time()
    raw = _request("/v1/music", body, expect="bytes")
    return _save_and_report(raw, args, args.get("title") or prompt,
                            {"seconds_to_generate": int(time.time() - started),
                             "prompt": prompt, "model": body["model_id"]})


def tool_generate_detailed(args):
    prompt = (args.get("prompt") or "").strip()
    plan = args.get("composition_plan")
    if not prompt and not plan:
        raise ValueError("Give a `prompt` or a `composition_plan`.")
    if prompt and plan:
        raise ValueError("prompt and composition_plan are mutually exclusive — "
                         "a plan already carries its own per-section styles.")
    _check_format(args.get("filename"))
    body = _compose_body(args)
    if plan:
        body["composition_plan"], _ = _normalize_plan(plan)
    else:
        body["prompt"] = prompt
        length = _length_ms(args)
        if length:
            body["music_length_ms"] = length
    started = time.time()
    audio, meta = _request("/v1/music/detailed", body, expect="detailed",
                           timeout=300)
    meta = meta or {}
    if not audio:
        raise RuntimeError(
            "The detailed endpoint returned no decodable audio. Use "
            "generate_song for the audio and plan_song for the plan; "
            "metadata received: %s" % json.dumps(meta)[:300])
    extra = {"seconds_to_generate": int(time.time() - started),
             "model": body["model_id"]}
    for key in ("composition_plan", "compositionPlan"):
        if isinstance(meta.get(key), dict):
            extra["composition_plan"] = meta[key]
            break
    if meta.get("song_metadata"):
        extra["song_metadata"] = meta["song_metadata"]
    return _save_and_report(audio, args, args.get("title") or prompt or "plan",
                            extra)


def tool_plan_song(args):
    prompt = (args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("plan_song needs a `prompt` describing the song.")
    body = {"prompt": prompt, "model_id": args.get("model") or DEFAULT_MODEL}
    length = _length_ms(args)
    if length:
        body["music_length_ms"] = length
    payload = _request("/v1/music/plan", body, expect="json", timeout=180)
    plan = payload if isinstance(payload, dict) else {}
    for key in ("composition_plan", "compositionPlan"):
        if isinstance(plan.get(key), dict):
            plan = plan[key]
            break
    if not plan.get("sections"):
        raise RuntimeError("The API returned no sections: %s"
                           % json.dumps(payload)[:300])
    total = sum(int(s.get("duration_ms") or 0)
                for s in plan["sections"] if isinstance(s, dict))
    lines = ["Composition plan (%d sections, %.1fs total):"
             % (len(plan["sections"]), total / 1000.0),
             _plan_summary(plan),
             "\nEdit any section, then pass the whole object to "
             "generate_from_plan."]
    return {"text": "\n".join(lines),
            "structured": {"composition_plan": plan,
                           "total_ms": total,
                           "sections": len(plan["sections"])}}


def tool_generate_from_plan(args):
    plan, total = _normalize_plan(args.get("composition_plan"))
    _check_format(args.get("filename"))
    body = _compose_body(args)
    body["composition_plan"] = plan
    fmt = os.path.splitext(str(args.get("filename") or "x.mp3"))[1].lstrip(
        ".").lower()
    body["output_format"] = OUTPUT_FORMATS.get(fmt, OUTPUT_FORMATS["mp3"])
    started = time.time()
    raw = _request("/v1/music", body, expect="bytes")
    return _save_and_report(
        raw, args, args.get("title") or "planned_song",
        {"seconds_to_generate": int(time.time() - started),
         "composition_plan": plan, "planned_ms": total,
         "model": body["model_id"]})


def tool_generate_sound(args):
    prompt = (args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("generate_sound needs a `prompt`, e.g. 'a heavy wooden "
                         "door slamming in a stone corridor'.")
    _check_format(args.get("filename"))
    body = {"text": prompt}
    seconds = _as_number(args.get("seconds"), "seconds", 0.5, 30)
    if seconds:
        body["duration_seconds"] = seconds
    influence = _as_number(args.get("prompt_influence"), "prompt_influence",
                           0, 1)
    if influence is not None:
        body["prompt_influence"] = influence
    if _as_bool(args.get("loop")):
        body["loop"] = True
    started = time.time()
    raw = _request("/v1/sound-generation", body, expect="bytes", timeout=180)
    return _save_and_report(raw, args, prompt,
                            {"seconds_to_generate": int(time.time() - started),
                             "prompt": prompt},
                            header="Generated sound")


def tool_list_songs(args):
    explicit = args.get("directory")
    directory = explicit or OUTPUT_DIR
    if not os.path.isabs(directory):
        directory = os.path.join(WORK_DIR, directory)
    if not os.path.isdir(directory):
        if explicit:
            raise ValueError("Not a directory: %s" % directory)
        return {"text": "No songs generated yet (nothing at %s)." % directory,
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
    lines = ["%d track(s) in %s (newest first):" % (len(entries), directory)]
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

_LENGTH_DESC = ("Song length in seconds, 3-600. Omit to let the model choose "
                "from the prompt.")
_MODEL_DESC = ("Model id; defaults to the elevenlabs_model env value or "
               "music_v2.")
_FILE_DESC = ("Output file name or path (.mp3 or .wav). Bare names go to the "
              "output dir; relative paths resolve from the project root.")

TOOLS = [
    {
        "name": "generate_song",
        "description": (
            "Generate a song from a prose prompt and save it. Eleven Music "
            "wants **prose, not comma-separated tags** — describe the "
            "arrangement, the instruments, the vocal, and how the song should "
            "develop, in sentences. Music is trained on licensed material and "
            "cleared for broad commercial use on paid plans, which is the "
            "reason to reach for this over Suno when the track is going in "
            "front of an audience."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Prose description of the whole song: "
                                   "genre, instrumentation, vocal, mood, and "
                                   "how it should develop over its length."},
                "seconds": {"type": "number", "description": _LENGTH_DESC},
                "length_ms": {
                    "type": "integer",
                    "description": "Length in milliseconds (3000-600000). "
                                   "Alternative to `seconds`."},
                "instrumental": {
                    "type": "boolean",
                    "description": "Force an instrumental with no vocals."},
                "seed": {
                    "type": "integer",
                    "description": "Random seed. The same seed with the same "
                                   "parameters gives more consistent results, "
                                   "though not guaranteed reproducibility."},
                "model": {"type": "string", "description": _MODEL_DESC},
                "filename": {"type": "string", "description": _FILE_DESC},
                "title": {"type": "string",
                          "description": "Title for the ID3 tag and the "
                                         "auto-derived filename."},
                "artist": {"type": "string",
                           "description": "Artist name for the ID3 tag."},
                "play": {"type": "boolean",
                         "description": "Play through the speakers when done "
                                        "(macOS)."},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "plan_song",
        "description": (
            "Draft a composition plan without rendering audio — no render "
            "spent. Returns the sections the model would use, each with its "
            "own duration, styles, and lyrics. Edit the returned object and "
            "pass it to generate_from_plan. This is the workflow that makes "
            "Eleven Music different from prompt-only models: you get to see "
            "and change the structure before committing to it."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string",
                           "description": "Prose description of the song to "
                                          "plan."},
                "seconds": {"type": "number", "description": _LENGTH_DESC},
                "length_ms": {"type": "integer",
                              "description": "Length in milliseconds "
                                             "(3000-600000)."},
                "model": {"type": "string", "description": _MODEL_DESC},
            },
            "required": ["prompt"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "generate_from_plan",
        "description": (
            "Render a composition plan — the one from plan_song, edited, or "
            "one you wrote. Each section carries its own duration_ms, local "
            "styles, and lyrics, so this is how you get an intro that is "
            "actually 8 bars and a bridge that actually changes key."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "composition_plan": {
                    "type": "object",
                    "description": "The plan object, with a `sections` list. "
                                   "Section durations must total 3000-600000 "
                                   "ms. A JSON string is also accepted."},
                "instrumental": {"type": "boolean",
                                 "description": "Force an instrumental."},
                "seed": {"type": "integer", "description": "Random seed."},
                "model": {"type": "string", "description": _MODEL_DESC},
                "filename": {"type": "string", "description": _FILE_DESC},
                "title": {"type": "string", "description": "ID3 title."},
                "artist": {"type": "string", "description": "ID3 artist."},
                "play": {"type": "boolean",
                         "description": "Play when done (macOS)."},
            },
            "required": ["composition_plan"],
        },
    },
    {
        "name": "generate_detailed",
        "description": (
            "Generate audio and return the composition plan the model actually "
            "used alongside it. Useful for learning what a prompt turns into — "
            "render once, read the plan, then iterate on the plan instead of "
            "the prompt."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string",
                           "description": "Prose description. Mutually "
                                          "exclusive with composition_plan."},
                "composition_plan": {
                    "type": "object",
                    "description": "A plan to render instead of a prompt."},
                "seconds": {"type": "number", "description": _LENGTH_DESC},
                "length_ms": {"type": "integer",
                              "description": "Length in milliseconds."},
                "instrumental": {"type": "boolean",
                                 "description": "Force an instrumental."},
                "seed": {"type": "integer", "description": "Random seed."},
                "model": {"type": "string", "description": _MODEL_DESC},
                "filename": {"type": "string", "description": _FILE_DESC},
                "title": {"type": "string", "description": "ID3 title."},
                "artist": {"type": "string", "description": "ID3 artist."},
                "play": {"type": "boolean",
                         "description": "Play when done (macOS)."},
            },
            "required": [],
        },
    },
    {
        "name": "generate_sound",
        "description": (
            "Generate a sound effect or one-shot rather than a song — foley, "
            "impacts, risers, ambiences, drum hits. Short by design; pair it "
            "with mixdesk to layer results under music."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string",
                           "description": "What the sound is, e.g. 'a heavy "
                                          "wooden door slamming in a stone "
                                          "corridor'."},
                "seconds": {"type": "number",
                            "description": "Duration, 0.5-30. Omit to let the "
                                           "model choose."},
                "prompt_influence": {
                    "type": "number",
                    "description": "0-1. Higher follows the prompt more "
                                   "literally, lower is more creative."},
                "loop": {"type": "boolean",
                         "description": "Make the result loop seamlessly."},
                "filename": {"type": "string", "description": _FILE_DESC},
                "title": {"type": "string", "description": "ID3 title."},
                "artist": {"type": "string", "description": "ID3 artist."},
                "play": {"type": "boolean",
                         "description": "Play when done (macOS)."},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "list_songs",
        "description": ("List generated audio files (newest first) with sizes "
                        "and dates. Defaults to the configured output "
                        "directory."),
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
    "generate_song": tool_generate_song,
    "plan_song": tool_plan_song,
    "generate_from_plan": tool_generate_from_plan,
    "generate_detailed": tool_generate_detailed,
    "generate_sound": tool_generate_sound,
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
        # generations block for a minute or more — run off-thread so the read
        # loop keeps answering ping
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
    log("elevenlabs-music MCP server starting (base_url=%s, key=%s, output=%s)"
        % (BASE_URL, "set" if API_KEY else "MISSING", OUTPUT_DIR))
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
