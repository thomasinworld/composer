---
name: ace-music
description: Generate real, playable songs (vocals or instrumental) with the ACE-Step 1.5 model via the ace-music MCP server. Use this skill whenever the user wants music made — "make me a song/track/beat/jingle", "background music for X", "a soundtrack", "something chill/epic/sad", lyrics turned into a song, or any mention of ACE Music, acemusic.ai, ACE-Step, or soundcraft — even if they don't say "generate" explicitly. Also use it when refining or iterating on an already-generated track.
---

# ace-music — songcraft with ACE-Step 1.5

This skill drives the **ace-music MCP server** (composer repo,
`src/ace_music/server.py`), which talks to the free hosted ACE-Step 1.5 model
at acemusic.ai. It generates complete songs — structure, instruments, vocals,
lyrics in 50+ languages — from 10 seconds up to 10 minutes.

If the `ace-music` MCP tools are not available in the session, use the
project-local config for the user's client.

For Codex, add `.codex/config.toml`:

```toml
[mcp_servers.ace-music]
command = "python3"
args = ["/path/to/composer/src/ace_music/server.py"]
startup_timeout_sec = 10
tool_timeout_sec = 180
```

For clients that support the shared MCP project format, add `.mcp.json`:

```json
{"mcpServers": {"ace-music": {"command": "python3",
  "args": ["/path/to/composer/src/ace_music/server.py"]}}}
```

Start a new task after changing MCP configuration so the client loads the
server and exposes its tools.

## The tools

| Tool | Use it for |
|------|-----------|
| `generate_song` | Full control: style caption + optional lyrics, bpm, key, duration |
| `generate_song_auto` | One-line idea; the model writes caption + lyrics itself |
| `list_songs` | Browse what's been generated |
| `play_song` / `stop_playback` | Playback through the speakers (macOS) |

Generation takes 30–120 seconds per track — tell the user it's rendering.
Every generation returns the bpm/key/duration the model chose; quote these
back so the user can pin them (`bpm`, `key` params) on the next iteration.

**Choosing between the two generators:** if the user gives a vibe
("something dreamy for late-night coding"), craft a caption yourself with
`generate_song` — you'll get far better control than `generate_song_auto`.
Reserve `generate_song_auto` for when the user explicitly wants the model to
surprise them, or wants lyrics invented wholesale.

## The iteration loop (default workflow)

1. **Draft short.** First call: `duration: 15`, no committed lyrics. This is a
   vibe check, not the song. (The hosted API treats `duration` as a loose
   suggestion — drafts often come back 1–2 minutes anyway. Judge the first
   20 seconds and move on.)
2. **Play it.** Pass `play: true` (or call `play_song`) so the user hears it
   immediately.
3. **Refine the caption**, not just the params: add/swap texture words, emotion
   words, instruments. One change per iteration teaches you what each word does.
4. **Extend** to full duration once the vibe lands. Pin bpm/key from the
   draft's metadata so the long render stays in the same world.
5. **Save keepers** with a real `filename`/`title` — everything else can stay
   auto-named.

## Caption recipe

A great caption layers **3–5 dimensions** in one comma-separated line
(~2000 chars max, but 1–2 lines is the sweet spot):

| Dimension | Examples |
|-----------|----------|
| Genre | `lofi hip hop`, `dark synthwave`, `ambient piano`, `soulful R&B` |
| Instruments | `warm pads`, `fingerpicked guitar`, `808s`, `crisp hi-hats` |
| Emotion | `melancholic`, `euphoric`, `dreamy`, `tense`, `triumphant` |
| Texture/timbre | `warm`, `gritty`, `glassy`, `airy`, `punchy`, `lush` |
| Era / vibe | `retro 80s`, `90s grunge`, `rainy night`, `sunset drive` |
| Space | `cathedral reverb`, `tiny room`, `wide stereo`, `intimate` |
| Production | `lo-fi`, `polished`, `raw`, `tape-saturated` |

Good: `dark synthwave, pulsating bass, driving arpeggios, retro 80s feel, cinematic`
Bad: `a sad song` (one dimension) · `classical strings + hardcore metal`
(conflict) · `like Radiohead - Creep` (model doesn't know specific songs).

The model also understands **metaphor**: "sounds like a painting of broken
glass" shapes timbre and texture. For abstract/experimental pieces, skip genre
labels and lean on texture + space + movement words entirely.

Keep musical metadata **in params, not prose**: use `bpm`/`key`/`duration`
arguments instead of writing "120bpm in C major" into the caption.

## Lyric craft

Structure tags (in square brackets, blank line between sections):

```
[Intro] [Verse] [Pre-Chorus] [Chorus] [Bridge] [Outro]
[Instrumental] [Build] [Drop] [Breakdown] [Guitar Solo]
```

Vocal direction tags: `[whispered]`, `[raspy vocal]`, `[falsetto]`,
`[powerful belting]`, `[spoken word]`, `[harmonies]`, `[call and response]`.

Rules that matter:
- **6–10 syllables per line**, consistent within a section
- UPPERCASE = stronger delivery; `(parentheses)` = background vocals
- Vowel extension works: `Feeeling so aliiive`
- Keep lyrics under ~2000 chars; don't stack many tags on one section
- Caption and lyrics must agree — no "gentle lullaby" caption with
  `[powerful belting]` lyrics

Instrumental = simply omit `lyrics` (optionally add "instrumental, no vocals"
to the caption).

## Parameters cheatsheet

| Param | Range | Notes |
|-------|-------|-------|
| `duration` | 10–600s | A guide, not exact. 15s drafts → 120–240s finals |
| `bpm` | 30–300 | 60–80 slow · 90–120 mid · 130–180 fast |
| `key` | e.g. `C major`, `F# minor` | Minor = darker, major = brighter |
| `vocal_language` | `en`, `zh`, `ja`, `es`, ... | 50+ languages |
| `thinking` | default `true` | Keep on; `false` only for throwaway drafts |

Same prompt re-run = new seed = a different take. Generating 2–3 takes and
picking the best is a legitimate move for finals.

## Style packs

Before writing a caption for a recognizable genre, read the matching pack in
`references/styles/` — each has a tuned caption formula, vocabulary bank,
bpm/key ranges, lyric blueprint, and ready-to-use tool calls:

| Pack | Read when the request sounds like |
|------|-----------------------------------|
| `synthwave.md` | retro 80s, outrun, neon, night drive |
| `lofi-hiphop.md` | study beats, chill, vinyl, cozy |
| `indie-folk.md` | acoustic, singer-songwriter, heartfelt |
| `cinematic-score.md` | epic, trailer, orchestral, film/game music |
| `ambient-drone.md` | atmospheric, meditation, sleep, texture |
| `house-edm.md` | dance, club, festival, four-on-the-floor |
| `rock-grunge.md` | guitars, 90s, garage, anthemic |
| `jazz-soul.md` | smoky bar, swing, horns, late night |
| `hyperpop.md` | glitchy, maximalist, PC Music, chaotic pop |
| `rnb.md` | smooth, slow jam, modern R&B |
| `trap-hiphop.md` | 808s, hard beat, rap, drill |
| `chiptune-electropunk.md` | Crystal Castles vibes, 8-bit, glitchy, arcade, electro-punk |
| `abstract-experimental.md` | sound art, gallery pieces, "make it weird" |

For hybrid requests ("lofi but cinematic"), read both packs and merge
vocabularies — anchor on ONE genre label and borrow textures from the other.

## Failure modes

| Symptom | Fix |
|---------|-----|
| Track ignores the genre | Put the genre label first in the caption |
| Muddy / cluttered mix | Fewer instruments listed; add `clean mix`, `spacious` |
| Vocals feel wrong | Add a vocal descriptor to the caption (`female breathy vocal`) and vocal tags in lyrics |
| Structure meanders | Keep `thinking: true`; add structure words (`building intro`, `dramatic drop`) |
| Nothing like the vision | Re-run for a new seed before rewriting everything |
