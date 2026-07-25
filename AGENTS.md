# composer — agent guide

composer is a collection of **MCP servers + agent skills for AI creative
tools**. Every integration is a pair: a server that exposes a creative
service's API as MCP tools, and a skill that teaches an agent how to prompt
that service well.

This file is the canonical agent instructions. `CLAUDE.md` symlinks here;
`.claude/skills` symlinks to `skills/`; `opencode.json` points at the same
places. Keep it that way — one source of truth, every agent runtime reads it.

## Layout

```
src/<integration>/server.py   — stdio MCP server (Python 3.9+, stdlib ONLY)
skills/<integration>/SKILL.md — the prompting skill for that service
skills/<integration>/references/  — deep material (style packs, guides)
.mcp.json                     — registers every server for this repo
```

Current integrations:

- **ace-music** — song generation via the hosted ACE-Step 1.5 at acemusic.ai.
- **suno** — Suno song generation. Suno has no public first-party API, so the
  server targets the community gateway schema shared by api.sunoapi.org and
  api.kie.ai; `suno_base_url` swaps between them.
- **elevenlabs-music** — Eleven Music. First-party API, licensed training data,
  and composition plans: per-section duration, styles, and lyrics. Prose
  prompts, not tag stacks.
- **replicate** — a *router*, not a single service. One key fronts YuE,
  ACE-Step, MusicGen, Stable Audio, Riffusion, MiniMax, and Demucs. Slugs are
  stored without version hashes so `/v1/models/{owner}/{name}/predictions`
  always runs the latest and the registry cannot rot.
- **mixdesk** — local analysis and mixing. No key, no network. Pure-stdlib DSP;
  ffmpeg is optional and only decodes what the `wave` module cannot.

`skills/studio/` is a skill with no server: it orchestrates the others for
multi-model work. Its sync test loads *every* server and fails if the skill
names a tool none of them provide.

`ROADMAP.md` lists candidate integrations, with API shape and licensing notes.

## Hard rules

- **Servers stay dependency-free.** Python 3.9+ stdlib only — users clone and
  run, no pip, no build. Optional deps (like mutagen for ID3 tags) must be
  guarded with try/except ImportError.
- **stdout is sacred.** MCP servers speak newline-delimited JSON-RPC on
  stdout. Never print there — log to stderr.
- **Never commit secrets.** API keys live in `.env` (gitignored);
  `.env.example` documents the names. Servers read `.env` from the server
  dir, the repo root, and the client project's cwd, and accept both
  lowercase and UPPERCASE env names.
- **Skills and servers must agree.** Tool names, parameter names, and ranges
  in `skills/<x>/` must exactly match the server's tool registry. If you
  change one, change the other in the same commit.
- **Validate before spending a call.** Anything that costs money or time —
  a generation, a render — must reject bad arguments *before* the request goes
  out. Both suno and elevenlabs-music shipped bugs where an unusable output
  filename was only caught after the audio was already paid for; the tests now
  assert no HTTP call happens on a validation failure.
- **mixdesk claims must be measurable.** It asserts things about audio, so its
  tests synthesise signals with known tempo, key, loudness, and peak and check
  the analysers recover them. Don't add an analyser without a ground-truth
  test — every DSP bug found so far was silent and plausible-looking.

## Adding an integration

1. Copy the JSON-RPC scaffolding from `src/ace_music/server.py` (everything
   below the "JSON-RPC over stdio" divider is reusable as-is). Swap the tool
   registry, handlers, and API client.
2. Write `skills/<name>/SKILL.md`: frontmatter `name` + a trigger-rich
   `description`, then tool reference, prompting craft, iteration workflow.
   Deep material goes in `references/` and gets pointed to from SKILL.md.
3. Register the server in `.mcp.json` and add a row to README's table.
4. Add the three test layers as `tests/test_<name>_unit.py`,
   `tests/test_<name>_protocol.py`, `tests/test_<name>_skills_sync.py`.
   `helpers.load_server("<dir>")` imports a server module by its `src/` folder
   name.

## Testing

Run the whole suite (stdlib unittest, no deps, no API key needed):

```sh
python3 -m unittest discover -s tests -v
```

Three layers per integration, all enforced by CI
(`.github/workflows/ci.yml`, macOS+Linux, Python 3.9 and 3.13):

- `*_unit.py` — helpers, validation, and **payload fidelity**: the exact
  request body sent to the API, mocked at the urllib layer. mixdesk's is
  different by necessity — it has no API, so it synthesises audio with known
  properties and checks the analysers against ground truth.
- `*_protocol.py` — spawns the real server over stdio and checks MCP framing,
  handshake, error contracts, and stdout purity. Every case must fail before
  any network I/O; the protocol tests assert the error text does *not* mention
  the API key, which is how they prove validation ran first.
- `*_skills_sync.py` — parses every skill file and style pack and validates
  tool names, params, ranges, model values, licences, and ready-to-run JSON
  against the server's tool registry. **If you touch a tool schema or a skill,
  this is what keeps them honest.** `test_studio_skills_sync.py` goes further
  and checks a skill against *every* server at once. CI also fails if a `.env`
  is ever tracked.

The elevenlabs and replicate protocol suites are generated from one template
(they differ only in tool set, key env name, and validation cases) — if you
edit one, keep the other in step.

Manual handshake without an API key (should print two JSON lines and exit
clean):

```sh
printf '%s\n%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"test","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | python3 src/ace_music/server.py    # or any other src/*/server.py
```

mixdesk needs no key at all, so it can be driven end to end from the shell —
the protocol tests do exactly that against a synthesised WAV.

Real generation calls hit the live API and take 30–120s — fine to run one
short (~15s duration) test when verifying changes, but don't burn quota in
loops.
