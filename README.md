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

More coming — see [ROADMAP.md](ROADMAP.md) for the candidate list. The
structure is built for one-server-plus-one-skill per service.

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

### Using the skills globally

To make the skills available in every project (not just ones that include
this repo), link them into your user-level skills directory:

```sh
ln -s /path/to/composer/skills/ace-music ~/.claude/skills/ace-music
ln -s /path/to/composer/skills/suno ~/.claude/skills/suno
```

## Layout

```
composer/
├── src/                 # MCP servers, one folder per integration
│   ├── ace_music/server.py
│   └── suno/server.py
├── skills/              # agent skills, one folder per integration
│   ├── ace-music/
│   │   ├── SKILL.md     # prompting craft + tool workflow
│   │   └── references/styles/   # per-genre style packs
│   └── suno/
│       ├── SKILL.md
│       └── references/  # style field, lyrics/tags, models, style packs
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
filled-in API key is ever committed. The `test_skills_sync` layer parses every
style pack and validates its example tool calls against the server's actual
tool registry — skills can't drift from the MCP.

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
