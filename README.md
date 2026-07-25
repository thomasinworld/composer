# composer

[![ci](https://github.com/thomasinworld/composer/actions/workflows/ci.yml/badge.svg)](https://github.com/thomasinworld/composer/actions/workflows/ci.yml)

MCP servers + agent skills for AI creative tools.

Each integration in composer is a pair:

- an **MCP server** (`src/<name>/server.py`) that gives any MCP client —
  Claude Code, Claude Desktop, opencode, etc. — tools to drive a creative
  service, and
- an **agent skill** (`skills/<name>/`) that teaches the agent how to prompt
  that service well: craft guides, style packs, iteration workflows.

The servers are dependency-free Python (3.9+, stdlib only) speaking MCP over
stdio — no `pip install`, no build step. Clone and point your client at them.

## Integrations

| Integration | What it does | Server | Skill |
|-------------|--------------|--------|-------|
| **ace-music** | Full song generation (vocals, lyrics, instrumentals, 10s–10min) via the free hosted [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5) at [acemusic.ai](https://acemusic.ai) | `src/ace_music/server.py` | `skills/ace-music/` |
| **suno** | Suno song generation — custom-mode style tags, structured lyrics, two takes per call, extends, lyrics-only drafts | `src/suno/server.py` | `skills/suno/` |
| **elevenlabs-music** | Eleven Music — prose prompts, editable per-section composition plans, sound effects. Licensed training data, cleared for commercial use | `src/elevenlabs_music/server.py` | `skills/elevenlabs-music/` |
| **replicate** | Open-weight models behind one key (YuE, ACE-Step, MusicGen, Stable Audio, Riffusion, MiniMax) plus **Demucs stem separation** | `src/replicate/server.py` | `skills/replicate/` |
| **mixdesk** | Local analysis and mixing — tempo, key, LUFS, beat-and-key alignment, layering, crossfades, mastering. No API key | `src/mixdesk/server.py` | `skills/mixdesk/` |

Plus **`skills/studio/`** — a skill with no server of its own that
orchestrates the rest: generate parts on different models, then combine them
into one track. Start there for anything multi-model.

More coming — see [ROADMAP.md](ROADMAP.md) for the candidate list. The
structure is built for one-server-plus-one-skill per service.

### Combining models

The reason mixdesk exists: you cannot mix two generated songs by adding their
waveforms — they are at different tempos, in different keys, and their content
collides in the same frequency bands. What works is measure → align → carve
spectral room → sum → normalise → limit, and mixdesk does that chain with real
DSP (multi-band onset flux for tempo, Krumhansl-Kessler chroma correlation for
key, ITU-R BS.1770 for loudness, WSOLA for time-stretch). The derivation is in
[`skills/mixdesk/references/mixing-math.md`](skills/mixdesk/references/mixing-math.md).

For genuine remixing — one song's vocal over another's drums — use
`replicate`'s `separate_stems` first, then mix the stems.

## Quickstart (ace-music)

1. Get a free API key at <https://acemusic.ai/playground/api-key>.
2. Put it in a `.env` — either in this repo (`cp .env.example .env`) or in the
   project you'll generate music from:

   ```env
   ace_api_key=your_key_here
   ```

3. Register the server in your project's `.mcp.json`:

   ```json
   {
     "mcpServers": {
       "ace-music": {
         "command": "python3",
         "args": ["/path/to/composer/src/ace_music/server.py"]
       }
     }
   }
   ```

   Optional env per project: `ace_output_dir` controls where songs land
   (default: `<project>/output/`).

4. Ask your agent for a song: *"make me a dark synthwave track for a night
   drive"*. The `ace-music` skill kicks in, reads the matching style pack,
   and drives `generate_song` through the draft → refine → extend loop.

Working inside this repo directly also works — `.mcp.json` here already
registers the servers, and `.claude/skills` links to `skills/`.

## Quickstart (suno)

Suno has no public first-party developer API — as of mid-2026 it's
partner-only and undocumented. This server speaks the community gateway
schema that [sunoapi.org](https://sunoapi.org) and [kie.ai](https://kie.ai)
both implement, so a key from either works.

1. Get a gateway key and put it in your `.env`:

   ```env
   suno_api_key=your_key_here
   # suno_base_url=https://api.kie.ai   # if you signed up there instead
   ```

2. Register the server:

   ```json
   {
     "mcpServers": {
       "suno": {
         "command": "python3",
         "args": ["/path/to/composer/src/suno/server.py"]
       }
     }
   }
   ```

3. Ask for a song: *"write me a defiant pop anthem about quitting a job I
   hated"*. The `suno` skill reads the matching style pack, writes the style
   tag stack and structure-tagged lyrics, and drives `generate_song`.

Every call returns two takes, each with a `clip_id` — hand the better one to
`extend_song` to grow it past the first minute. Long renders can run with
`wait: false` and be collected later with `get_song_task`.

## Quickstart (the rest)

**elevenlabs-music** — key from your ElevenLabs account settings:

```env
elevenlabs_api_key=your_key_here
```

Prose prompts, not tag stacks. `plan_song` → edit the sections →
`generate_from_plan` is the workflow worth learning; it's how you get an intro
that is actually eight bars.

**replicate** — token from <https://replicate.com/account/api-tokens>:

```env
replicate_api_token=your_token_here
```

`list_models` first: licences differ (MusicGen's weights are CC BY-NC;
ACE-Step and YuE are Apache 2.0). `separate_stems` is the standout — it splits
a finished track into vocals, drums, bass, and other.

**mixdesk** — nothing to configure. Works on WAV out of the box; mp3, flac, and
m4a need `ffmpeg` on PATH. A three-minute mix is tens of seconds of CPU, since
the DSP is pure stdlib Python.

```
analyze_track  → tempo, key, LUFS, true peak, band balance
match_tracks   → can these share a bar? what would it take?
mix_tracks     → align, filter, sum, normalise, limit
```

### Using the skills globally

To make the skills available in every project (not just ones that include
this repo), link them into your user-level skills directory:

```sh
for s in ace-music suno elevenlabs-music replicate mixdesk studio; do
  ln -s /path/to/composer/skills/$s ~/.claude/skills/$s
done
```

## Layout

```
composer/
├── src/                 # MCP servers, one folder per integration
│   ├── ace_music/server.py
│   ├── suno/server.py
│   ├── elevenlabs_music/server.py
│   ├── replicate/server.py
│   └── mixdesk/server.py        # local DSP: analyse, align, mix, master
├── skills/              # agent skills, one folder per integration
│   ├── ace-music/
│   │   ├── SKILL.md     # prompting craft + tool workflow
│   │   └── references/styles/   # per-genre style packs
│   ├── suno/
│   │   ├── SKILL.md
│   │   └── references/  # style field, lyrics/tags, models, style packs
│   ├── elevenlabs-music/SKILL.md
│   ├── replicate/SKILL.md
│   ├── mixdesk/
│   │   ├── SKILL.md
│   │   └── references/mixing-math.md   # why the signal chain is what it is
│   └── studio/SKILL.md  # cross-model pipelines (no server of its own)
├── .claude/skills -> ../skills  # Claude Code skill discovery
├── .mcp.json            # registers the servers for this repo
├── ROADMAP.md           # candidate integrations
└── .env.example
```

## Tests

```sh
python3 -m unittest discover -s tests -v
```

No dependencies, no API key needed. CI runs the suite on macOS + Linux across
Python 3.9/3.13, plus a guard that fails the build if a `.env` file or a
filled-in API key is ever committed. The `*_skills_sync` layers parse every
skill file and style pack and validate example tool calls against each server's
actual tool registry — skills can't drift from the MCP.

mixdesk's tests are empirical rather than mocked: there is no API to fake, so
they synthesise click tracks over triads with known tempo, key, loudness, and
peak, and assert the analysers recover them. That is what makes a claim like
"detects the key" checkable rather than aspirational.

## Adding a new integration

1. `src/<name>/server.py` — stdio MCP server, stdlib only. Copy the JSON-RPC
   scaffolding from `src/ace_music/server.py`; swap the tool registry and API
   calls.
2. `skills/<name>/SKILL.md` — when to trigger, tool reference, prompting
   craft, iteration loop. Put deep material in `references/`.
3. Add the server to `.mcp.json` and a row to the table above.
4. Add `tests/test_<name>_*.py` — unit, protocol, and skills-sync, mirroring
   the existing pairs.

[ROADMAP.md](ROADMAP.md) lists the services and open-weight models queued up
next, with notes on API shape and licensing.

## License

MIT
