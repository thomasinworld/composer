# Integration roadmap

Candidate integrations for composer — one MCP server plus one skill each,
same shape as the ones already shipped.

## Shipped

- **ace-music** — hosted ACE-Step 1.5.
- **suno** — via the sunoapi.org / kie.ai gateway schema.
- **elevenlabs-music** — first-party API, composition plans, sound effects.
- **replicate** — router over YuE, ACE-Step, MusicGen, Stable Audio,
  Riffusion, MiniMax, and Demucs stem separation.
- **mixdesk** — local analysis, alignment, mixing, mastering. No key.
- **studio** — cross-model pipeline skill (no server).

Everything below is still open.

Ordered by what would earn its slot fastest. Effort assumes the JSON-RPC
scaffolding is copied from an existing server, so it's really "how much API
surface and skill material does this need".

Endpoints below are what the vendors documented as of mid-2026 — **verify the
current request shape when you implement**, don't trust this file as a spec.

## Tier 1 — hosted song generation, official APIs

These are first-party APIs with real docs and clear licensing. Highest
value-per-hour, and they slot straight into the existing pattern.

| Service | Access | API shape | Why |
|---------|--------|-----------|-----|
| **Stability — Stable Audio 2.5** | Official REST API, paid; open weights also exist | `POST /v2beta/audio/stable-audio-2/text-to-audio` plus audio-to-audio and inpainting variants. | Best-in-class for sound design, stems, and loops rather than songs. Complements Suno instead of duplicating it. Audio-to-audio makes it the natural "transform this take" tool. |
| **Google Lyria** | Gemini API / Vertex AI | Text-to-music, 48 kHz stereo; a realtime streaming variant exists for interactive generation. | Highest raw fidelity, and the realtime variant is a genuinely different interaction model — an MCP tool that streams a jam session has no equivalent in the repo. |
| **MiniMax Music** | Official API, also on fal/Replicate | Prompt + lyrics, cheap per track. | Already reachable via the `replicate` router. A first-party server would mainly buy better error reporting and streaming. |
| **Mureka** | Official API | Song generation with lyrics, reference-audio conditioning. | Fast-moving, feature-rich, and independent of the Suno gateway ecosystem. |
| **Riffusion / Flow Music** | Official API | Text-to-music, fast. | Reachable today through the `replicate` router; a first-party server would add its own controls. |
| **Beatoven / Mubert / Loudly / Soundraw** | Official APIs | Mood/genre/duration → royalty-free bed. | One server could cover the whole "background music for a video" category. Lower ceiling, but dead simple and the licensing story is clean. |

**Not viable right now:** Udio has no open developer API, and its post-settlement
licensing makes a community gateway a bad thing to build on.

## Tier 2 — open-weight models

Open weights mean you choose the host: Replicate and fal.ai for zero-setup,
Hugging Face for cheap, or local GPU for free-and-private. Two possible
shapes:

- **One server per model** — cleanest skills, most files.
- **One router server per host** (`replicate`, `fal`) exposing many models
  through a shared tool with a `model` parameter. Fewer servers, one auth
  story, and new models land as a skill update rather than a new integration.

The router turned out to be the right call, and it shipped: `src/replicate/`
covers most of the table below through one key. Adding a model is a registry
entry plus a row in the skill's table — the sync test enforces the pair.

A second router for **fal.ai** would be the same shape and worth having: it is
materially faster on several of these models and prices some of them lower.

| Model | License | Notes |
|-------|---------|-------|
| **YuE** | Apache 2.0 | Full-song lyrics-to-vocals, the closest open thing to Suno. Heavy — best via a host. |
| **DiffRhythm / DiffRhythm 2** | Open | Full-length songs in seconds via diffusion. The speed is the feature; good for wide exploration. |
| **ACE-Step 3.5B** | Apache 2.0 | Reachable three ways now: hosted (`ace-music`), and via `replicate`. A *local* path would remove the key dependency entirely and add per-step control neither hosted route exposes. |
| **Stable Audio Open 1.5** | Stability Community License | Sound design and texture, ~47s. Commercial use under a revenue threshold. Runs on modest hardware. |
| **MusicGen / MAGNeT (Meta)** | Weights CC BY-NC | Melody conditioning is the standout feature — hum a line, get an arrangement. Non-commercial weights, so flag that in the skill. |
| **Tencent SongGeneration (LeVo)** | Open | Full songs with vocals; strong on Mandarin as well as English. |
| **InspireMusic (Alibaba)** | Open | Long-form instrumental with high-fidelity output. |
| **AudioLDM 2 / Tango 2 / MusicLDM** | Open, research-grade | Text-to-audio more than text-to-song. Worth one shared "research models" slot at most. |

## Tier 3 — the rest of the studio

composer is "MCP servers + skills for AI creative tools", not just generation.
These make it possible to take a generated track somewhere, and each is a much
smaller build than a song model.

| Category | Candidates | Why it matters |
|----------|-----------|----------------|
| **Stem separation** | ~~Demucs~~ — **shipped** via `replicate` `separate_stems`. Still open: Moises, LALAL.ai, AudioShake for quality comparison, or local Demucs to avoid the API round trip. | Split a generated track into vocals/drums/bass/other. Turns a finished mp3 back into something editable. |
| **Mastering** | LANDR, Masterchannel | Generated tracks are quiet and unbalanced. One tool call to a finished master closes the loop. |
| **Sound effects** | ElevenLabs SFX | Foley and one-shots. Trivial to add alongside an ElevenLabs Music server. |
| **Voice** | ElevenLabs TTS/voice design, Kits.ai voice conversion | Swap the vocal on a generated song, or narrate over a bed. |
| **Analysis** | ~~tempo/key/loudness~~ — **shipped** in `mixdesk`. Still open: structure segmentation (verse/chorus boundaries via a self-similarity matrix), which would make `loop_section` and `crossfade_tracks` land on section edges rather than bar counts. | Key, BPM, and loudness are done. Structure is the remaining gap. |
| **Sample libraries** | Freesound (CC-licensed, free API) | Search and pull real recordings to layer under generated material. |

## Suggested build order from here

1. **Stability Stable Audio (first-party)** — `replicate` reaches Stable Audio
   Open, but the 2.5 API adds audio-to-audio and inpainting, which are
   transform operations nothing in composer has.
2. **A mastering server** (LANDR or Masterchannel) — mixdesk normalises and
   limits, but it does not do multiband dynamics or stereo widening.
3. **Structure segmentation in mixdesk** — self-similarity matrix over chroma
   and MFCC, so mixes can align on section boundaries instead of bar counts.
4. **A `fal` router** — same shape as `replicate`, faster on several models.
5. **Lyria** — when the realtime streaming path is worth the protocol work.
6. **Time-frequency masking in mixdesk** — the Wiener-style mask described in
   `skills/mixdesk/references/mixing-math.md`, which would resolve spectral
   conflicts automatically instead of relying on manual filters.

## House rules for any of these

Same constraints as everything else in the repo:

- Python 3.9+, stdlib only. Optional deps guarded with try/except.
- stdout is JSON-RPC only; logging goes to stderr.
- Keys via `.env`, documented in `.env.example`, never committed.
- Every tool name, parameter, and range in the skill must match the server's
  registry — and a `tests/test_<name>_skills_sync.py` to enforce it.
- Long generations run off the read loop so pings keep getting answered.
