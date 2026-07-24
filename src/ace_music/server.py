#!/usr/bin/env python3
"""ace-music MCP server — song generation via ACE Music (hosted ACE-Step 1.5).

Part of composer (https://github.com/thomasinworld/composer): MCP servers +
agent skills for AI creative tools.

A zero-dependency stdio MCP server (Python 3.9+, stdlib only). Speaks
newline-delimited JSON-RPC on stdin/stdout; all logging goes to stderr so the
protocol stream stays clean.

Tools:
  generate_song       — full-control generation (prompt, lyrics, bpm, key, ...)
  generate_song_auto  — one-line idea; the LM writes caption + lyrics itself
  list_songs          — browse generated tracks
  play_song           — play a track through the speakers (afplay, macOS)
  stop_playback       — stop the current playback

Register in a project's .mcp.json:
  {"mcpServers": {"ace-music": {"command": "python3",
                                "args": ["/path/to/composer/src/ace_music/server.py"]}}}

Config via environment (or .env in this dir, the repo root, or the cwd):
  ace_api_key     / ACE_API_KEY     — free key: https://acemusic.ai/playground/api-key
  ace_base_url    / ACE_BASE_URL    — defaults to https://api.acemusic.ai
  ace_output_dir  / ACE_OUTPUT_DIR  — where songs land; defaults to <cwd>/output
"""

import base64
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


BASE_URL = _env("ace_base_url", "https://api.acemusic.ai")
API_KEY = _env("ace_api_key")
OUTPUT_DIR = os.path.abspath(_env("ace_output_dir", os.path.join(WORK_DIR, "output")))
MODEL = "acemusic/acestep-v1.5-turbo"

SERVER_INFO = {"name": "ace-music", "version": "1.0.0"}
# Versions this server implements. 2025-03-26 is deliberately absent: that
# revision requires JSON-RPC batch support, which this server does not do.
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-06-18")
SERVER_INSTRUCTIONS = (
    "Generates full songs (vocals or instrumental) via the hosted ACE-Step 1.5 "
    "model. Captions work best when they layer 3-5 dimensions: genre, "
    "instruments, emotion, texture, era/vibe. Lyrics use [Verse]/[Chorus] "
    "structure tags. Start with short durations (~15s) to find the vibe, then "
    "extend. The ace-music skill (composer/skills/ace-music) has the full "
    "prompting guide and per-style packs."
)

_player = None  # current afplay subprocess, if any
_last_played = None


def log(msg):
    sys.stderr.write("[ace-music] %s\n" % msg)
    sys.stderr.flush()


# ── ACE Music API ─────────────────────────────────────────────────────────

def _parse_meta(content):
    """Pull **Key**: value pairs out of the model's markdown reply."""
    meta = {}
    for k, v in re.findall(r"\*\*(\w[\w ]+?)\*\*:\s*(.+)", content):
        meta[k.strip().lower().replace(" ", "_")] = v.strip()
    return meta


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


def _unique_path(path):
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    n = 2
    while os.path.exists("%s_%d%s" % (root, n, ext)):
        n += 1
    return "%s_%d%s" % (root, n, ext)


_path_lock = threading.Lock()

SUPPORTED_FORMATS = ("mp3", "wav", "flac", "ogg", "m4a")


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
        raise ValueError("Unsupported audio format '.%s' — use one of: %s"
                         % (fmt, ", ".join(SUPPORTED_FORMATS)))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with _path_lock:
        path = _unique_path(path)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    return path


def _discard_reservation(path):
    """Remove a reserved-but-never-written output file after a failure."""
    try:
        if os.path.exists(path) and os.path.getsize(path) == 0:
            os.remove(path)
    except OSError:
        pass


def ace_generate(content, thinking=True, vocal_language="en", fmt="mp3",
                 duration=None, bpm=None, key=None, sample_mode=False):
    """Call ACE Music and return (raw_audio_bytes, meta_dict, reply_text)."""
    if not API_KEY:
        raise RuntimeError(
            "ace_api_key is not set. Add it to a .env next to the server, in "
            "the composer repo root, or in your project root (get a free key "
            "at https://acemusic.ai/playground/api-key)")

    body = {
        "model": MODEL,
        "stream": False,
        "messages": [{"role": "user", "content": content}],
        "thinking": thinking,
        "vocal_language": vocal_language,
        "audio_config": {"format": fmt, "vocal_language": vocal_language},
    }
    if sample_mode:
        body["sample_mode"] = True
    if duration:
        body["audio_duration"] = duration
    if bpm:
        body["bpm"] = bpm
    if key:
        body["key_scale"] = key

    req = urllib.request.Request(
        BASE_URL.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": "Bearer %s" % API_KEY,
            "User-Agent": "curl/8.7.1",
        },
    )
    timeout = max(300, int(float(duration or 0)) * 2)
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:500]
        except Exception:
            pass
        if e.code == 401:
            raise RuntimeError(
                "ACE Music rejected the API key (HTTP 401). Check ace_api_key "
                "— get a fresh one at https://acemusic.ai/playground/api-key")
        raise RuntimeError("ACE Music API error HTTP %d: %s" % (e.code, detail))
    except urllib.error.URLError as e:
        raise RuntimeError("Could not reach %s: %s" % (BASE_URL, e.reason))

    if not isinstance(data, dict):
        raise RuntimeError("Unexpected API response: %s" % str(data)[:200])
    choices = data.get("choices") or [{}]
    choice = (choices[0] or {}).get("message") or {}
    reply_text = choice.get("content", "") or ""
    audio_list = choice.get("audio") or []
    if not audio_list:
        raise RuntimeError(
            "No audio in the response. The model said: %s" %
            (reply_text[:400] or "(nothing)"))

    try:
        audio_url = audio_list[0]["audio_url"]["url"]
    except (KeyError, TypeError, IndexError):
        raise RuntimeError("Unexpected audio payload shape in the API response")
    if audio_url.startswith("data:") and "," in audio_url:
        raw = base64.b64decode(audio_url.split(",", 1)[1])
    elif audio_url.startswith("http"):
        with urllib.request.urlopen(audio_url, timeout=120, context=ctx) as r:
            raw = r.read()
    else:
        raise RuntimeError("Unrecognized audio URL format from the API")
    if not raw:
        raise RuntimeError("The API returned empty audio — try again")
    return raw, _parse_meta(reply_text), reply_text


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


# ── tool implementations ──────────────────────────────────────────────────

def _generation_result(path, raw, meta, reply_text, elapsed, play):
    result = {
        "path": path,
        "bytes": len(raw),
        "seconds_to_generate": elapsed,
        "meta": meta,
    }
    lines = [
        "Saved %s (%.1f KB, generated in %ds)." % (path, len(raw) / 1024.0, elapsed),
    ]
    if meta:
        lines.append("Metadata: " + ", ".join(
            "%s=%s" % (k, v) for k, v in sorted(meta.items())))
    if reply_text.strip():
        lines.append("\nModel notes:\n" + reply_text.strip())
    if play:
        try:
            tool_play_song({"path": path})
            lines.append("\n▶ Now playing through the speakers.")
        except Exception as e:
            lines.append("\n(Could not auto-play: %s)" % e)
    return {"text": "\n".join(lines), "structured": result}


def tool_generate_song(args):
    prompt = (args.get("prompt") or "").strip()
    lyrics = (args.get("lyrics") or "").strip()
    if not prompt and not lyrics:
        raise ValueError("Give at least a prompt (style caption) or lyrics.")

    duration = _as_number(args.get("duration"), "duration", 10, 600)
    bpm = _as_number(args.get("bpm"), "bpm", 30, 300, cast=int)

    parts = []
    if prompt:
        parts.append("<prompt>%s</prompt>" % prompt)
    if lyrics:
        parts.append("<lyrics>%s</lyrics>" % lyrics)

    path = _resolve_output(args.get("filename"), args.get("title") or prompt)
    fmt = os.path.splitext(path)[1].lstrip(".").lower()

    started = time.time()
    try:
        raw, meta, reply = ace_generate(
            "\n".join(parts),
            thinking=_as_bool(args.get("thinking"), True),
            vocal_language=args.get("vocal_language", "en"),
            fmt=fmt,
            duration=duration,
            bpm=bpm,
            key=args.get("key"),
        )
        with open(path, "wb") as f:
            f.write(raw)
    except Exception:
        _discard_reservation(path)
        raise
    if fmt == "mp3":
        _tag_mp3(path,
                 title=args.get("title") or
                 os.path.splitext(os.path.basename(path))[0],
                 artist=args.get("artist"))
    return _generation_result(path, raw, meta, reply,
                              int(time.time() - started),
                              _as_bool(args.get("play")))


def tool_generate_song_auto(args):
    idea = (args.get("idea") or "").strip()
    if not idea:
        raise ValueError("Give a one-line idea, e.g. 'a bittersweet song about "
                         "leaving your hometown'.")
    duration = _as_number(args.get("duration"), "duration", 10, 600)

    path = _resolve_output(args.get("filename"), idea)
    fmt = os.path.splitext(path)[1].lstrip(".").lower()

    started = time.time()
    try:
        raw, meta, reply = ace_generate(
            idea,
            sample_mode=True,
            thinking=_as_bool(args.get("thinking"), True),
            vocal_language=args.get("vocal_language", "en"),
            fmt=fmt,
            duration=duration,
        )
        with open(path, "wb") as f:
            f.write(raw)
    except Exception:
        _discard_reservation(path)
        raise
    if fmt == "mp3":
        _tag_mp3(path, title=os.path.splitext(os.path.basename(path))[0],
                 artist=args.get("artist"))
    return _generation_result(path, raw, meta, reply,
                              int(time.time() - started),
                              _as_bool(args.get("play")))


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

TOOLS = [
    {
        "name": "generate_song",
        "description": (
            "Generate a song with the ACE-Step 1.5 model and save it as an "
            "audio file. Provide a style caption (`prompt`) layering 3-5 "
            "dimensions — genre, instruments, emotion, texture, vibe — and "
            "optionally full `lyrics` with [Verse]/[Chorus] structure tags. "
            "Leave lyrics empty for an instrumental. Generation takes roughly "
            "30-120 seconds. Returns the saved path plus the bpm/key/duration "
            "metadata the model chose."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Style caption, e.g. 'dark synthwave, pulsating "
                                   "bass, driving arpeggios, retro 80s, cinematic'. "
                                   "~2000 chars max is the sweet spot."},
                "lyrics": {
                    "type": "string",
                    "description": "Full lyrics with structure tags like [Intro], "
                                   "[Verse], [Chorus], [Bridge], [Outro] and vocal "
                                   "tags like [whispered] or [powerful belting]. "
                                   "Blank lines between sections. Omit for "
                                   "instrumental."},
                "duration": {
                    "type": "number",
                    "description": "Target length in seconds, 10-600. Treated as a "
                                   "guide. Omit to let the model decide. Use ~15 "
                                   "for quick vibe checks."},
                "bpm": {
                    "type": "integer",
                    "description": "Tempo, 30-300. 60-80 slow, 90-120 mid, "
                                   "130-180 fast."},
                "key": {
                    "type": "string",
                    "description": "Musical key, e.g. 'C major', 'F# minor', 'Am'."},
                "vocal_language": {
                    "type": "string",
                    "description": "Two-letter vocal language code (en, zh, ja, es, "
                                   "fr, ...). Default en."},
                "thinking": {
                    "type": "boolean",
                    "description": "Use the 5Hz LM planner for better structure "
                                   "(default true). false = faster, less coherent."},
                "filename": {
                    "type": "string",
                    "description": "Output file name or path (.mp3/.wav/.flac). "
                                   "Bare names go to the output dir; relative "
                                   "paths resolve from the project root. "
                                   "Auto-derived from the prompt if omitted."},
                "title": {
                    "type": "string",
                    "description": "Song title for the ID3 tag and auto filename."},
                "artist": {
                    "type": "string",
                    "description": "Artist name for the ID3 tag."},
                "play": {
                    "type": "boolean",
                    "description": "Play through the speakers when done (macOS)."},
            },
            "required": [],
        },
    },
    {
        "name": "generate_song_auto",
        "description": (
            "Suno-style one-shot: give a single-line song idea and the ACE-Step "
            "LM invents the caption, lyrics, and arrangement itself "
            "(sample_mode). Best for quick exploration when the user gives a "
            "vibe rather than a spec. Returns the saved path plus metadata, "
            "including the lyrics the model wrote."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "idea": {
                    "type": "string",
                    "description": "One-line idea, e.g. 'a bittersweet indie song "
                                   "about leaving your hometown'."},
                "duration": {
                    "type": "number",
                    "description": "Target length in seconds, 10-600. Omit to let "
                                   "the model decide."},
                "vocal_language": {
                    "type": "string",
                    "description": "Two-letter vocal language code. Default en."},
                "thinking": {
                    "type": "boolean",
                    "description": "Use the LM planner (default true)."},
                "filename": {
                    "type": "string",
                    "description": "Output file name or path; auto-derived from "
                                   "the idea if omitted."},
                "artist": {
                    "type": "string",
                    "description": "Artist name for the ID3 tag."},
                "play": {
                    "type": "boolean",
                    "description": "Play through the speakers when done (macOS)."},
            },
            "required": ["idea"],
        },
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
    log("ace-music MCP server starting (base_url=%s, key=%s, output=%s)" %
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
