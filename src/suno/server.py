#!/usr/bin/env python3
"""suno MCP server — song generation via the Suno API.

Part of composer (https://github.com/thomasinworld/composer): MCP servers +
agent skills for AI creative tools.

Suno has no public first-party developer API (as of mid-2026 it is partner-only
and undocumented). This server speaks the de-facto community gateway schema
shared by api.sunoapi.org and api.kie.ai — same paths, same bodies, same
envelope — so pointing `suno_base_url` at either host works unchanged.

A zero-dependency stdio MCP server (Python 3.9+, stdlib only). Speaks
newline-delimited JSON-RPC on stdin/stdout; all logging goes to stderr so the
protocol stream stays clean.

Tools:
  generate_song       — full control: style, lyrics, title, weights, model
  generate_song_auto  — one-line idea; Suno writes style, lyrics, and title
  extend_song         — continue an existing clip past a timestamp
  write_lyrics        — lyrics only, no audio
  get_song_task       — poll / download a task started with wait=false
  check_credits       — remaining credits on the key
  list_songs          — browse generated tracks
  play_song           — play a track through the speakers (afplay, macOS)
  stop_playback       — stop the current playback

Register in a project's .mcp.json:
  {"mcpServers": {"suno": {"command": "python3",
                           "args": ["/path/to/composer/src/suno/server.py"]}}}

Config via environment (or .env in this dir, the repo root, or the cwd):
  suno_api_key     / SUNO_API_KEY     — key from your gateway account
  suno_base_url    / SUNO_BASE_URL    — defaults to https://api.sunoapi.org
                                        (https://api.kie.ai also works)
  suno_model       / SUNO_MODEL       — default model, defaults to V5
  suno_output_dir  / SUNO_OUTPUT_DIR  — where songs land; defaults to <cwd>/output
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
import urllib.parse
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


BASE_URL = _env("suno_base_url", "https://api.sunoapi.org")
API_KEY = _env("suno_api_key")
OUTPUT_DIR = os.path.abspath(_env("suno_output_dir", os.path.join(WORK_DIR, "output")))

# Model versions the gateway accepts, with their per-field character budgets.
# Suno widened the budgets at v4.5; the older pair still caps much lower.
MODEL_LIMITS = {
    "V3_5":     {"lyrics": 3000, "style": 200,  "title": 80},
    "V4":       {"lyrics": 3000, "style": 200,  "title": 80},
    "V4_5":     {"lyrics": 5000, "style": 1000, "title": 100},
    "V4_5PLUS": {"lyrics": 5000, "style": 1000, "title": 100},
    "V5":       {"lyrics": 5000, "style": 1000, "title": 100},
    "V5_5":     {"lyrics": 5000, "style": 1000, "title": 100},
}
DEFAULT_MODEL = "V5"
# In non-custom mode the whole idea has to fit in one short field.
AUTO_PROMPT_LIMIT = 500

SERVER_INFO = {"name": "suno", "version": "1.0.0"}
# Versions this server implements. 2025-03-26 is deliberately absent: that
# revision requires JSON-RPC batch support, which this server does not do.
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-06-18")
SERVER_INSTRUCTIONS = (
    "Generates songs with Suno. Two modes: generate_song (custom — you write "
    "the `style` field, `lyrics` with [Verse]/[Chorus] tags, and `title`) and "
    "generate_song_auto (one line, Suno writes everything). Style is a "
    "comma-separated tag stack — genre, subgenre, instruments, vocal, "
    "production, tempo — not a sentence. Every call returns two takes; pick "
    "one and extend_song it. The suno skill (composer/skills/suno) has the "
    "full prompting guide, model table, and per-style packs."
)

_player = None  # current afplay subprocess, if any
_last_played = None


def log(msg):
    sys.stderr.write("[suno] %s\n" % msg)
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


def _as_number(value, name, lo, hi, cast=float):
    if value is None:
        return None
    try:
        num = cast(float(value))
    except (TypeError, ValueError):
        raise ValueError("%s must be a number between %s and %s" % (name, lo, hi))
    if not lo <= num <= hi:
        raise ValueError("%s must be between %s and %s" % (name, lo, hi))
    return num


def _normalize_model(value):
    """Accept 'v5', '4.5+', 'V4_5PLUS', 'chirp-v5' ... and return the enum."""
    if value is None or str(value).strip() == "":
        return _normalize_model(_env("suno_model", DEFAULT_MODEL))
    raw = str(value).strip().upper()
    raw = re.sub(r"^(SUNO|CHIRP)[-_ ]*", "", raw)
    raw = raw.replace(".", "_").replace("-", "_").replace(" ", "")
    raw = raw.replace("+", "PLUS")
    if not raw.startswith("V"):
        raw = "V" + raw
    if raw in MODEL_LIMITS:
        return raw
    raise ValueError("Unknown model %r — use one of: %s"
                     % (value, ", ".join(sorted(MODEL_LIMITS))))


def _check_len(field, text, model, kind):
    limit = MODEL_LIMITS[model][kind]
    if text and len(text) > limit:
        raise ValueError("%s is %d chars; %s allows %d. Trim it or switch model."
                         % (field, len(text), model, limit))
    return text


def _title_from(style, model, fallback="Untitled"):
    """Suno requires a title in custom mode; derive a decent one if omitted."""
    head = re.split(r"[,\n;]", str(style or ""))[0].strip()
    title = " ".join(w.capitalize() for w in head.split()) or fallback
    return title[:MODEL_LIMITS[model]["title"]]


def _unique_path(path):
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    n = 2
    while os.path.exists("%s_%d%s" % (root, n, ext)):
        n += 1
    return "%s_%d%s" % (root, n, ext)


_path_lock = threading.Lock()

# The gateway hands back mp3 URLs; wav is a separate conversion endpoint.
SUPPORTED_FORMATS = ("mp3",)


def _resolve_output(filename, hint):
    """Turn a user-supplied filename (or None) into an absolute, unique path,
    and reserve it (0-byte placeholder) so concurrent generations can never
    claim the same name.

    Bare names land in OUTPUT_DIR; relative paths resolve from the client
    project's cwd; absolute paths (and ~) are used as-is.
    """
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
    fmt = os.path.splitext(path)[1].lstrip(".").lower()
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError("Unsupported audio format '.%s' — Suno returns mp3; "
                         "use a .mp3 filename" % fmt)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with _path_lock:
        path = _unique_path(path)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    return path


def _check_format(filename):
    """Reject an unusable output extension *before* spending a generation.

    _resolve_output does the same check, but it only runs once the audio is
    already rendered and paid for — far too late to be useful.
    """
    if not filename:
        return
    ext = os.path.splitext(str(filename))[1].lstrip(".").lower()
    if ext and ext not in SUPPORTED_FORMATS:
        raise ValueError("Unsupported audio format '.%s' — Suno returns mp3; "
                         "use a .mp3 filename" % ext)


def _discard_reservation(path):
    """Remove a reserved-but-never-written output file after a failure."""
    try:
        if os.path.exists(path) and os.path.getsize(path) == 0:
            os.remove(path)
    except OSError:
        pass


# ── Suno API ──────────────────────────────────────────────────────────────

# Gateway envelope codes worth translating into something actionable.
CODE_HINTS = {
    401: "the API key was rejected — check suno_api_key",
    403: "the key is not allowed to call this endpoint",
    404: "endpoint not found — check suno_base_url",
    405: "rate limited by the gateway; retry in a moment",
    413: "the request was too large for this model's limits",
    429: "out of credits — top up your gateway account",
    430: "too many calls in flight; retry in a moment",
    455: "the gateway is in maintenance; retry later",
}

# Task states the gateway reports. Anything not listed is treated as pending.
TERMINAL_OK = ("SUCCESS",)
PARTIAL_OK = ("FIRST_SUCCESS",)
TERMINAL_FAIL = ("CREATE_TASK_FAILED", "GENERATE_AUDIO_FAILED",
                 "CALLBACK_EXCEPTION", "SENSITIVE_WORD_ERROR")

_ssl_ctx = ssl.create_default_context()


def _require_key():
    if not API_KEY:
        raise RuntimeError(
            "suno_api_key is not set. Add it to a .env next to the server, in "
            "the composer repo root, or in your project root. Suno has no "
            "public first-party API — get a gateway key at "
            "https://sunoapi.org or https://kie.ai and point suno_base_url at it.")


def _request(method, path, body=None, params=None, timeout=60):
    """Call the Suno gateway and return the unwrapped `data` payload."""
    _require_key()
    url = BASE_URL.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "Authorization": "Bearer %s" % API_KEY,
        "User-Agent": "composer-suno-mcp/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:500]
        except Exception:
            pass
        hint = CODE_HINTS.get(e.code)
        raise RuntimeError("Suno API error HTTP %d%s%s" % (
            e.code, " — %s" % hint if hint else "",
            ": %s" % detail if detail else ""))
    except urllib.error.URLError as e:
        raise RuntimeError("Could not reach %s: %s" % (BASE_URL, e.reason))
    except ValueError:
        raise RuntimeError("Suno returned a non-JSON response from %s" % path)

    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected API response: %s" % str(payload)[:200])
    code = payload.get("code")
    if code not in (200, None):
        hint = CODE_HINTS.get(code)
        raise RuntimeError("Suno API error %s%s%s" % (
            code, " — %s" % hint if hint else "",
            ": %s" % payload.get("msg") if payload.get("msg") else ""))
    return payload.get("data")


def _task_id(data):
    if isinstance(data, dict):
        for key in ("taskId", "task_id", "id"):
            if data.get(key):
                return str(data[key])
    raise RuntimeError("The gateway accepted the request but returned no "
                       "taskId: %s" % str(data)[:200])


def _clips(record):
    """Pull the clip list out of a record-info payload, tolerating shapes."""
    if not isinstance(record, dict):
        return []
    response = record.get("response")
    if isinstance(response, dict):
        for key in ("sunoData", "data", "clips"):
            value = response.get(key)
            if isinstance(value, list):
                return [c for c in value if isinstance(c, dict)]
    if isinstance(response, list):
        return [c for c in response if isinstance(c, dict)]
    return []


def _status(record):
    if isinstance(record, dict):
        return str(record.get("status") or "").upper()
    return ""


def poll_task(task_id, path="/api/v1/generate/record-info", timeout=420,
              interval=6, need_audio=True):
    """Poll a task to completion. Returns (record, timed_out).

    A generation is SUCCESS once both takes are rendered; FIRST_SUCCESS means
    take one is playable already. We keep waiting for the full pair, but if the
    clock runs out with a playable take in hand we hand that back rather than
    throwing away a finished song.
    """
    deadline = time.time() + timeout
    record = None
    while True:
        record = _request("GET", path, params={"taskId": task_id}, timeout=60)
        status = _status(record)
        if status in TERMINAL_OK and (_clips(record) or not need_audio):
            return record, False
        if status in TERMINAL_FAIL:
            message = (record.get("errorMessage") or record.get("msg")
                       or "no detail given")
            if status == "SENSITIVE_WORD_ERROR":
                message += (" (Suno's moderation rejected the lyrics or style "
                            "— rephrase artist names and explicit content)")
            raise RuntimeError("Suno task %s failed (%s): %s"
                               % (task_id, status, message))
        if time.time() >= deadline:
            return record, True
        time.sleep(min(interval, max(1, deadline - time.time())))


def _download(url, path, timeout=300):
    req = urllib.request.Request(url, headers={
        "User-Agent": "composer-suno-mcp/1.0"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx) as resp:
        raw = resp.read()
    if not raw:
        raise RuntimeError("Downloaded an empty file from %s" % url)
    with open(path, "wb") as f:
        f.write(raw)
    return len(raw)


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


# ── shared generation plumbing ────────────────────────────────────────────

def _save_clips(record, filename, hint, artist=None, limit=None):
    """Download every clip in a finished record. Returns a list of dicts."""
    saved = []
    clips = _clips(record)
    if limit:
        clips = clips[:limit]
    for index, clip in enumerate(clips):
        url = clip.get("audioUrl") or clip.get("audio_url") or \
            clip.get("streamAudioUrl") or clip.get("source_audio_url")
        if not url:
            continue
        # Second and later takes reuse the name; _resolve_output numbers them.
        path = _resolve_output(filename, clip.get("title") or hint)
        try:
            size = _download(url, path)
        except Exception as e:
            _discard_reservation(path)
            log("clip %d download failed: %s" % (index + 1, e))
            continue
        _tag_mp3(path, title=clip.get("title") or
                 os.path.splitext(os.path.basename(path))[0],
                 artist=artist, genre=clip.get("tags"))
        saved.append({
            "path": path,
            "bytes": size,
            "clip_id": clip.get("id"),
            "title": clip.get("title"),
            "tags": clip.get("tags"),
            "duration": clip.get("duration"),
            "image_url": clip.get("imageUrl") or clip.get("image_url"),
        })
    return saved


def _generation_result(task_id, record, saved, elapsed, timed_out, play,
                       header="Generated"):
    status = _status(record)
    result = {
        "task_id": task_id,
        "status": status,
        "seconds_elapsed": elapsed,
        "tracks": saved,
    }
    if not saved:
        if status in TERMINAL_OK:
            text = ("Task %s reports %s but no audio could be downloaded. The "
                    "clip URLs may have expired — inspect the task with "
                    "get_song_task." % (task_id, status))
        else:
            text = ("%s task %s is still running (status %s) after %ds. "
                    "Nothing downloaded yet — call get_song_task with this "
                    "task_id to collect it."
                    % (header, task_id, status or "PENDING", elapsed))
        return {"text": text, "structured": result}

    lines = ["%s %d take(s) in %ds (task %s):"
             % (header, len(saved), elapsed, task_id)]
    for track in saved:
        bits = [os.path.basename(track["path"])]
        if track.get("duration"):
            try:
                bits.append("%.0fs" % float(track["duration"]))
            except (TypeError, ValueError):
                pass
        bits.append("%.1f KB" % (track["bytes"] / 1024.0))
        if track.get("clip_id"):
            bits.append("clip_id %s" % track["clip_id"])
        lines.append("  %s  (%s)" % (track["path"], ", ".join(bits[1:])))
        if track.get("tags"):
            lines.append("      tags: %s" % track["tags"])
    if timed_out:
        lines.append("\n(Stopped waiting before the task reported SUCCESS — "
                     "the remaining take may still be rendering. get_song_task "
                     "with task_id %s picks it up.)" % task_id)
    lines.append("\nTo continue one of these, call extend_song with its clip_id.")
    if play:
        try:
            tool_play_song({"path": saved[0]["path"]})
            lines.append("\n▶ Now playing take 1 through the speakers.")
        except Exception as e:
            lines.append("\n(Could not auto-play: %s)" % e)
    return {"text": "\n".join(lines), "structured": result}


def _submit_and_collect(path, body, args, hint, header="Generated"):
    """POST a generation request, optionally wait for it, and save the audio."""
    _check_format(args.get("filename"))
    if args.get("callback_url"):
        body["callBackUrl"] = str(args["callback_url"])
    started = time.time()
    data = _request("POST", path, body=body, timeout=120)
    task_id = _task_id(data)
    log("task %s submitted (%s)" % (task_id, path))

    if not _as_bool(args.get("wait"), True):
        return {
            "text": "Task %s submitted. Not waiting — call get_song_task with "
                    "this task_id in a minute or two to download the takes."
                    % task_id,
            "structured": {"task_id": task_id, "status": "PENDING",
                           "tracks": []},
        }

    timeout = _as_number(args.get("timeout"), "timeout", 30, 1800, cast=int) or 420
    record, timed_out = poll_task(task_id, timeout=timeout)
    saved = _save_clips(record, args.get("filename"), hint,
                        artist=args.get("artist"),
                        limit=_as_number(args.get("max_takes"), "max_takes",
                                         1, 4, cast=int))
    return _generation_result(task_id, record, saved, int(time.time() - started),
                              timed_out, _as_bool(args.get("play")), header)


# ── tool implementations ──────────────────────────────────────────────────

def _apply_shaping(body, args):
    """Negative tags, vocal gender, and the three 0-1 weights.

    Shared by generate_song and extend_song — the gateway accepts the same
    shaping knobs on both, and an extend without them drifts off the source.
    """
    if args.get("negative_tags"):
        body["negativeTags"] = str(args["negative_tags"]).strip()
    gender = (args.get("vocal_gender") or "").strip().lower()
    if gender:
        gender = {"male": "m", "female": "f", "m": "m", "f": "f"}.get(gender)
        if not gender:
            raise ValueError("vocal_gender must be 'm' or 'f'")
        body["vocalGender"] = gender
    for arg_name, api_name in (("style_weight", "styleWeight"),
                               ("weirdness", "weirdnessConstraint"),
                               ("audio_weight", "audioWeight")):
        value = _as_number(args.get(arg_name), arg_name, 0, 1)
        if value is not None:
            body[api_name] = value
    return body


def tool_generate_song(args):
    model = _normalize_model(args.get("model"))
    style = (args.get("style") or "").strip()
    lyrics = (args.get("lyrics") or "").strip()
    title = (args.get("title") or "").strip()

    if not style:
        raise ValueError(
            "generate_song needs a `style` — a comma-separated tag stack like "
            "'dark synthwave, analog arps, breathy female vocal, gated reverb, "
            "110 BPM'. For a one-line idea instead, use generate_song_auto.")

    # No lyrics and no explicit call either way reads as "make me a track".
    explicit_instrumental = args.get("instrumental") is not None
    instrumental = _as_bool(args.get("instrumental"), not lyrics)
    if not instrumental and not lyrics:
        raise ValueError("instrumental is false but no lyrics were given — "
                         "either pass `lyrics` or set instrumental to true.")
    if instrumental and lyrics and explicit_instrumental:
        raise ValueError("instrumental is true but lyrics were given — drop "
                         "the lyrics or set instrumental to false.")

    _check_len("style", style, model, "style")
    if not instrumental:
        _check_len("lyrics", lyrics, model, "lyrics")
    title = title or _title_from(style, model)
    _check_len("title", title, model, "title")

    body = {
        "customMode": True,
        "instrumental": instrumental,
        "model": model,
        "style": style,
        "title": title,
    }
    if not instrumental:
        body["prompt"] = lyrics
    _apply_shaping(body, args)
    return _submit_and_collect("/api/v1/generate", body, args, title)


def tool_generate_song_auto(args):
    idea = (args.get("idea") or "").strip()
    if not idea:
        raise ValueError("Give a one-line idea, e.g. 'a bittersweet indie song "
                         "about leaving your hometown'.")
    if len(idea) > AUTO_PROMPT_LIMIT:
        raise ValueError(
            "idea is %d chars; non-custom mode allows %d. Shorten it, or use "
            "generate_song where the budget is thousands of characters."
            % (len(idea), AUTO_PROMPT_LIMIT))
    body = {
        "customMode": False,
        "instrumental": _as_bool(args.get("instrumental")),
        "model": _normalize_model(args.get("model")),
        "prompt": idea,
    }
    return _submit_and_collect("/api/v1/generate", body, args, idea)


def tool_extend_song(args):
    audio_id = (args.get("clip_id") or "").strip()
    if not audio_id:
        raise ValueError("extend_song needs the `clip_id` of a take from a "
                         "previous generation (generate_song reports them).")
    model = _normalize_model(args.get("model"))
    body = {"audioId": audio_id, "model": model}

    continue_at = _as_number(args.get("continue_at"), "continue_at", 0, 3600)
    style = (args.get("style") or "").strip()
    lyrics = (args.get("lyrics") or "").strip()
    title = (args.get("title") or "").strip()
    # defaultParamFlag true = "I'm supplying fresh direction for the tail";
    # false = "reuse whatever the source clip was generated with".
    override = bool(style or lyrics or title or continue_at is not None)
    body["defaultParamFlag"] = override
    if override:
        if continue_at is None:
            raise ValueError("continue_at (seconds into the source clip) is "
                             "required when you override style/lyrics/title.")
        if not (style and title):
            raise ValueError(
                "A custom extend needs style and title alongside continue_at "
                "— the gateway rejects a partial override. Give all three, or "
                "drop them all to continue the clip with its own settings.")
        body["continueAt"] = continue_at
        if style:
            body["style"] = _check_len("style", style, model, "style")
        if lyrics:
            body["prompt"] = _check_len("lyrics", lyrics, model, "lyrics")
        if title:
            body["title"] = _check_len("title", title, model, "title")
    _apply_shaping(body, args)

    return _submit_and_collect("/api/v1/generate/extend", body, args,
                               title or ("extend_%s" % audio_id),
                               header="Extended into")


def _lyrics_texts(record):
    """Pull lyric variants out of a lyrics record, tolerating shapes."""
    out = []
    response = record.get("response") if isinstance(record, dict) else None
    candidates = []
    if isinstance(response, dict):
        for key in ("data", "lyricsData", "items"):
            if isinstance(response.get(key), list):
                candidates = response[key]
                break
        else:
            candidates = [response]
    elif isinstance(response, list):
        candidates = response
    for item in candidates:
        if not isinstance(item, dict):
            continue
        text = item.get("text") or item.get("lyrics") or item.get("content")
        if text:
            out.append({"title": item.get("title") or "", "text": text,
                        "status": item.get("status")})
    return out


def tool_write_lyrics(args):
    prompt = (args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("Describe the song you want lyrics for, e.g. 'a "
                         "defiant breakup anthem, second person, no cliches'.")
    body = {"prompt": prompt}
    if args.get("callback_url"):
        body["callBackUrl"] = str(args["callback_url"])
    data = _request("POST", "/api/v1/lyrics", body=body, timeout=60)
    task_id = _task_id(data)
    timeout = _as_number(args.get("timeout"), "timeout", 30, 600, cast=int) or 180
    record, timed_out = poll_task(task_id, path="/api/v1/lyrics/record-info",
                                  timeout=timeout, interval=4, need_audio=False)
    variants = _lyrics_texts(record)
    if not variants:
        return {"text": "Lyrics task %s is still running (status %s). Nothing "
                        "returned yet." % (task_id, _status(record) or "PENDING"),
                "structured": {"task_id": task_id, "status": _status(record),
                               "lyrics": []}}
    lines = ["%d lyric variant(s) from task %s:" % (len(variants), task_id)]
    for i, variant in enumerate(variants, 1):
        lines.append("\n── variant %d%s ──\n%s"
                     % (i, ": %s" % variant["title"] if variant["title"] else "",
                        variant["text"]))
    if timed_out:
        lines.append("\n(Stopped waiting early; more variants may follow.)")
    return {"text": "\n".join(lines),
            "structured": {"task_id": task_id, "status": _status(record),
                           "lyrics": variants}}


def tool_get_song_task(args):
    task_id = (args.get("task_id") or "").strip()
    if not task_id:
        raise ValueError("get_song_task needs a task_id.")
    _check_format(args.get("filename"))
    started = time.time()
    wait = _as_number(args.get("wait_seconds"), "wait_seconds", 0, 1800, cast=int)
    if wait:
        record, timed_out = poll_task(task_id, timeout=wait)
    else:
        record = _request("GET", "/api/v1/generate/record-info",
                          params={"taskId": task_id}, timeout=60)
        timed_out = _status(record) not in TERMINAL_OK
    if _as_bool(args.get("download"), True) and \
            _status(record) in TERMINAL_OK + PARTIAL_OK:
        saved = _save_clips(record, args.get("filename"), task_id,
                            artist=args.get("artist"))
    else:
        saved = []
    return _generation_result(task_id, record, saved,
                              int(time.time() - started), timed_out,
                              _as_bool(args.get("play")), header="Collected")


def tool_check_credits(args):
    data = _request("GET", "/api/v1/generate/credit", timeout=30)
    credits = data
    if isinstance(data, dict):
        for key in ("credits", "credit", "balance", "data"):
            if key in data:
                credits = data[key]
                break
    return {"text": "Suno credits remaining: %s" % credits,
            "structured": {"credits": credits}}


def tool_list_songs(args):
    explicit = args.get("directory")
    directory = explicit or OUTPUT_DIR
    if not os.path.isabs(directory):
        directory = os.path.join(WORK_DIR, directory)
    if not os.path.isdir(directory):
        if explicit:
            raise ValueError("Not a directory: %s" % directory)
        # default output dir simply doesn't exist yet — that's just "no songs"
        return {"text": "No songs generated yet (nothing at %s)." % directory,
                "structured": {"directory": directory, "songs": []}}

    entries = []
    for name in os.listdir(directory):
        if name.lower().endswith(AUDIO_EXTS):
            full = os.path.join(directory, name)
            st = os.stat(full)
            if st.st_size == 0:
                continue  # in-flight reservation, not a song yet
            entries.append({
                "path": full,
                "kb": round(st.st_size / 1024.0, 1),
                "modified": time.strftime("%Y-%m-%d %H:%M",
                                          time.localtime(st.st_mtime)),
                "_mtime": st.st_mtime,
            })
    entries.sort(key=lambda e: e.pop("_mtime"), reverse=True)

    if not entries:
        return {"text": "No audio files in %s yet." % directory,
                "structured": {"directory": directory, "songs": []}}
    lines = ["%d track(s) in %s (newest first):" % (len(entries), directory)]
    for e in entries:
        lines.append("  %s  (%.1f KB, %s)" %
                     (os.path.basename(e["path"]), e["kb"], e["modified"]))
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

_MODEL_DESC = ("Suno model version: %s. Defaults to the suno_model env value "
               "or V5. v4.5 and newer take much longer style/lyric fields."
               % ", ".join(sorted(MODEL_LIMITS)))
_WAIT_DESC = ("Block until the takes are rendered and downloaded (default "
              "true). false returns a task_id immediately for get_song_task.")

TOOLS = [
    {
        "name": "generate_song",
        "description": (
            "Generate a song with Suno in custom mode and save the takes as "
            "mp3 files. You control everything: `style` is a comma-separated "
            "tag stack (genre, subgenre, instruments, vocal, production, "
            "tempo — not a sentence), `lyrics` carries [Verse]/[Chorus] "
            "structure tags, `title` names it. Omit lyrics for an "
            "instrumental. Suno returns two takes per call; each reports a "
            "clip_id you can hand to extend_song. Takes roughly 30-120 "
            "seconds."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "style": {
                    "type": "string",
                    "description": "Comma-separated style tags, e.g. 'dark "
                                   "synthwave, analog arps, breathy female "
                                   "vocal, gated reverb drums, 110 BPM, "
                                   "cinematic'. Up to 1000 chars on v4.5+, "
                                   "200 on v3.5/v4."},
                "lyrics": {
                    "type": "string",
                    "description": "Full lyrics with structure tags like "
                                   "[Intro], [Verse], [Chorus], [Bridge], "
                                   "[Outro] and performance tags like "
                                   "[whispered]. Blank lines between "
                                   "sections. Omit for an instrumental."},
                "title": {
                    "type": "string",
                    "description": "Song title (also the ID3 title and the "
                                   "default filename). Derived from the style "
                                   "if omitted."},
                "instrumental": {
                    "type": "boolean",
                    "description": "True for no vocals. Defaults to true when "
                                   "no lyrics are given, false when they are."},
                "model": {"type": "string", "description": _MODEL_DESC},
                "negative_tags": {
                    "type": "string",
                    "description": "Comma-separated things to steer away from, "
                                   "e.g. 'heavy metal, screaming, lo-fi hiss'."},
                "vocal_gender": {
                    "type": "string",
                    "description": "'m' or 'f' to bias the lead vocal. Omit to "
                                   "let Suno choose."},
                "style_weight": {
                    "type": "number",
                    "description": "0-1. How hard to hold the style tags; "
                                   "higher is more literal, lower more "
                                   "musical. Around 0.6-0.75 is a good start."},
                "weirdness": {
                    "type": "number",
                    "description": "0-1 creativity/unpredictability. Low is "
                                   "safe and generic, high risks structural "
                                   "chaos."},
                "audio_weight": {
                    "type": "number",
                    "description": "0-1. How closely a reference/extended "
                                   "clip is followed."},
                "filename": {
                    "type": "string",
                    "description": "Output file name or path (.mp3). Bare "
                                   "names go to the output dir; relative "
                                   "paths resolve from the project root. The "
                                   "second take is numbered automatically."},
                "artist": {
                    "type": "string",
                    "description": "Artist name for the ID3 tag."},
                "max_takes": {
                    "type": "integer",
                    "description": "How many of the returned takes to save "
                                   "(1-4). Default: all of them (usually 2)."},
                "wait": {"type": "boolean", "description": _WAIT_DESC},
                "timeout": {
                    "type": "integer",
                    "description": "Seconds to wait while rendering, 30-1800. "
                                   "Default 420."},
                "callback_url": {
                    "type": "string",
                    "description": "Optional webhook the gateway calls when "
                                   "the task finishes. Rarely needed — this "
                                   "server polls."},
                "play": {
                    "type": "boolean",
                    "description": "Play take 1 through the speakers when "
                                   "done (macOS)."},
            },
            "required": ["style"],
        },
    },
    {
        "name": "generate_song_auto",
        "description": (
            "One-shot: give a single-line idea (500 chars max) and Suno writes "
            "the style, lyrics, and title itself. Best for quick exploration "
            "when the user gives a vibe rather than a spec. Returns two takes "
            "with their clip_ids, same as generate_song."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "idea": {
                    "type": "string",
                    "description": "One-line idea, e.g. 'a bittersweet indie "
                                   "song about leaving your hometown'. Max "
                                   "500 characters."},
                "instrumental": {
                    "type": "boolean",
                    "description": "True for no vocals (default false)."},
                "model": {"type": "string", "description": _MODEL_DESC},
                "filename": {
                    "type": "string",
                    "description": "Output file name or path; derived from the "
                                   "idea if omitted."},
                "artist": {
                    "type": "string",
                    "description": "Artist name for the ID3 tag."},
                "max_takes": {
                    "type": "integer",
                    "description": "How many takes to save (1-4). Default all."},
                "wait": {"type": "boolean", "description": _WAIT_DESC},
                "timeout": {
                    "type": "integer",
                    "description": "Seconds to wait while rendering, 30-1800. "
                                   "Default 420."},
                "callback_url": {
                    "type": "string",
                    "description": "Optional completion webhook."},
                "play": {
                    "type": "boolean",
                    "description": "Play take 1 through the speakers (macOS)."},
            },
            "required": ["idea"],
        },
    },
    {
        "name": "extend_song",
        "description": (
            "Continue an existing take past a timestamp — the way you grow a "
            "60-second sketch into a full arrangement. Pass the `clip_id` "
            "reported by generate_song. Either pass nothing else — the "
            "continuation reuses the source clip's own direction — or pass "
            "`continue_at`, `style`, and `title` together to steer the tail "
            "somewhere new. A partial override is rejected."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "clip_id": {
                    "type": "string",
                    "description": "clip_id of the take to continue, from a "
                                   "previous generate_song / extend_song call."},
                "continue_at": {
                    "type": "number",
                    "description": "Seconds into the source clip to continue "
                                   "from. A custom continuation needs "
                                   "continue_at, style, and title together — "
                                   "pass all three or none."},
                "style": {
                    "type": "string",
                    "description": "New style tags for the continuation. Omit "
                                   "(along with continue_at and title) to "
                                   "reuse the source clip's own direction."},
                "lyrics": {
                    "type": "string",
                    "description": "Lyrics for the continuation, with "
                                   "structure tags. Omit to let Suno carry on."},
                "title": {
                    "type": "string",
                    "description": "Title for the extended version."},
                "model": {"type": "string", "description": _MODEL_DESC},
                "negative_tags": {
                    "type": "string",
                    "description": "Comma-separated things to steer away from."},
                "vocal_gender": {
                    "type": "string",
                    "description": "'m' or 'f' for the continuation's lead "
                                   "vocal. Match the source clip."},
                "style_weight": {
                    "type": "number",
                    "description": "0-1. How hard to hold the style tags."},
                "weirdness": {
                    "type": "number",
                    "description": "0-1 creativity/unpredictability."},
                "audio_weight": {
                    "type": "number",
                    "description": "0-1. How closely the source clip's "
                                   "character is carried into the "
                                   "continuation. High values keep the seam "
                                   "invisible."},
                "filename": {
                    "type": "string",
                    "description": "Output file name or path (.mp3)."},
                "artist": {
                    "type": "string",
                    "description": "Artist name for the ID3 tag."},
                "max_takes": {
                    "type": "integer",
                    "description": "How many takes to save (1-4). Default all."},
                "wait": {"type": "boolean", "description": _WAIT_DESC},
                "timeout": {
                    "type": "integer",
                    "description": "Seconds to wait, 30-1800. Default 420."},
                "callback_url": {
                    "type": "string",
                    "description": "Optional completion webhook."},
                "play": {
                    "type": "boolean",
                    "description": "Play the result when done (macOS)."},
            },
            "required": ["clip_id"],
        },
    },
    {
        "name": "write_lyrics",
        "description": (
            "Generate lyrics only — no audio, no credits spent on rendering. "
            "Useful to draft and edit words before committing them to a "
            "generate_song call. Returns every variant Suno wrote."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "What the lyrics should be about, plus any "
                                   "constraints on voice, tense, or imagery."},
                "timeout": {
                    "type": "integer",
                    "description": "Seconds to wait, 30-600. Default 180."},
                "callback_url": {
                    "type": "string",
                    "description": "Optional completion webhook."},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "get_song_task",
        "description": (
            "Look up a generation task by id — the follow-up for calls made "
            "with wait=false, or ones that timed out mid-render. Downloads "
            "any finished takes by default."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "Task id from a previous generate/extend."},
                "wait_seconds": {
                    "type": "integer",
                    "description": "Keep polling up to this many seconds "
                                   "(0-1800). Omit for a single status check."},
                "download": {
                    "type": "boolean",
                    "description": "Save finished takes to disk (default "
                                   "true)."},
                "filename": {
                    "type": "string",
                    "description": "Output file name or path (.mp3)."},
                "artist": {
                    "type": "string",
                    "description": "Artist name for the ID3 tag."},
                "play": {
                    "type": "boolean",
                    "description": "Play take 1 when done (macOS)."},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "check_credits",
        "description": "Report the credits left on the configured Suno key. "
                       "Cheap; worth checking before a long batch.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "list_songs",
        "description": (
            "List generated audio files (newest first) with sizes and dates. "
            "Defaults to the configured output directory."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "directory": {
                    "type": "string",
                    "description": "Directory to list; relative paths resolve "
                                   "from the project root."},
            },
            "required": [],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "play_song",
        "description": "Play an audio file through the speakers (macOS afplay). "
                       "Non-blocking; use stop_playback to stop.",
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
    "generate_song_auto": tool_generate_song_auto,
    "extend_song": tool_extend_song,
    "write_lyrics": tool_write_lyrics,
    "get_song_task": tool_get_song_task,
    "check_credits": tool_check_credits,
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
        # generations block for minutes — run off-thread so the read loop
        # keeps answering ping and doesn't get declared dead by the client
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
    log("suno MCP server starting (base_url=%s, key=%s, output=%s)" %
        (BASE_URL, "set" if API_KEY else "MISSING", OUTPUT_DIR))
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
