---
name: elevenlabs-music
description: >-
  Generate music and sound effects with Eleven Music through the
  `elevenlabs-music` MCP server — prose prompts, editable composition plans
  with per-section control, and licensed audio cleared for commercial use. Use
  this skill when the user mentions ElevenLabs or Eleven Music, when a track
  needs to be commercially safe (client work, ads, YouTube, a game, anything
  monetised), when they want structural control over sections rather than one
  prompt for a whole song, or when they need sound effects, foley, risers, or
  one-shots. Prefer Suno for vocal-forward radio pop, ACE-Step for free
  open-weight generation, and this for anything going in front of an audience.
---

# Eleven Music

Two things make this different from every other generator in composer.

**1. It's cleared for commercial use.** Eleven Music is trained on licensed
material and generated tracks are usable commercially on paid plans (film, TV,
and large studio games need Enterprise). If the user is making something that
will be monetised, this is the safe choice — say so.

**2. It takes prose, not tags.** This is the exact opposite of Suno. Write
sentences describing the arrangement and how it develops:

```
A melancholy indie folk song at a slow walking pace. Fingerpicked acoustic
guitar and upright bass carry the verses under a close-miked male voice with
audible breath. A brushed snare enters at the second verse, and the last
chorus opens out into a full band with a string swell.
```

Comma-separated tag stacks work badly here. Describe, don't list.

## Tools

| Tool | Use it for |
|------|-----------|
| `generate_song` | Prose prompt in, audio out. The default path. |
| `plan_song` | Draft a composition plan — no render spent. Returns editable sections. |
| `generate_from_plan` | Render a plan, yours or an edited draft. Real structural control. |
| `generate_detailed` | Generate *and* return the plan the model used, to learn from. |
| `generate_sound` | Sound effects, foley, risers, one-shots. |
| `list_songs` / `play_song` / `stop_playback` | Housekeeping and playback (macOS). |

Length is `seconds` (3–600) or `length_ms` (3000–600000). Omit it and the model
picks from the prompt. `instrumental: true` guarantees no vocals; `seed` makes
runs more repeatable.

## The composition plan workflow

This is the reason to reach for Eleven Music over a prompt-only model. Instead
of hoping a prompt produces an 8-bar intro, you specify it.

1. `plan_song` with the brief. Costs no render. Returns sections, each with its
   own `duration_ms`, local styles, and lyrics.
2. Read the plan back to the user and edit it — lengthen the intro, change the
   bridge's styles, rewrite a section's lyrics, delete a section.
3. `generate_from_plan` with the whole edited object.

Section durations must total 3000–600000 ms; the server checks this before
spending a call, so a plan that doesn't add up comes back as an error rather
than a wasted render.

If you want to learn how the model reads a prompt, `generate_detailed` returns
the plan it chose alongside the audio. Iterate on that plan rather than
rewording the prompt — it's a much shorter feedback loop.

## Prompting

Cover these, in prose, in roughly this order:

- **What kind of song and how fast.** "A slow, spacious neo-soul ballad."
- **Instrumentation, specifically.** "Rhodes electric piano, upright bass,
  brushed drums" beats "soulful instruments" every time.
- **The vocal**, if any. Register, texture, delivery: "a smoky female alto,
  close and conversational."
- **How it develops.** This is what prose buys you that tags can't: "sparse for
  the first thirty seconds, full arrangement from the halfway point, drops back
  to just piano and voice for the last eight bars."
- **Production character.** "Warm, analogue, lightly saturated, wide stereo."

Don't name artists — it's both a legal problem and a quality one. Describe the
sound instead.

## Sound effects

`generate_sound` is a different model path: short, non-musical, and much
cheaper. `prompt_influence` near 1 follows your description literally, near 0
takes liberties. `loop: true` makes seamless ambiences.

Pair it with mixdesk: generate a riser or an impact, then layer it under a
track at a section boundary with `mix_tracks` and a `start_seconds` offset.

## Working with the rest of composer

- **Match tempo and key at generation time** if the output is going into a
  mixdesk mix. Put them in the prose: "at 128 BPM in F# minor". Two tracks
  generated at the same tempo need no stretching, and no stretching means no
  smearing.
- **Ask for complementary parts, not two full songs.** "Drums and bass only,
  no vocals or melody" from one model and a vocal take from another layer far
  better than two complete arrangements.
- **Master last.** mixdesk's `master_track` at -14 LUFS for streaming.

## Ready-to-run calls

Quick commercial-safe bed:

```json
{
  "prompt": "A warm, unobtrusive corporate-optimistic bed at 110 BPM in C major. Felt piano and soft synth pad, light shaker, no drums until the halfway point, then a gentle kick and clap. Nothing attention-grabbing — it sits under a voiceover.",
  "seconds": 60,
  "instrumental": true,
  "filename": "vo_bed.mp3"
}
```

Draft a plan first:

```json
{
  "prompt": "A three-minute indie folk song about leaving a house you grew up in. Fingerpicked acoustic guitar, upright bass, brushed snare from the second verse, string swell in the last chorus. Close-miked male tenor with audible breath. 76 BPM, A minor.",
  "seconds": 180
}
```

Sound effect to layer under a drop:

```json
{
  "prompt": "A long white-noise riser building to a hard impact, cinematic, with a low sub drop on the hit",
  "seconds": 4,
  "prompt_influence": 0.8,
  "filename": "riser.mp3"
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Render ignores the style | You wrote tags. Rewrite as prose sentences. |
| Structure is wrong | Stop prompting; use `plan_song` and set the section durations. |
| Vocals when you wanted none | `instrumental: true` — the prompt alone is not reliable. |
| Plan rejected before rendering | Section durations don't total 3000–600000 ms. |
| `prompt and composition_plan are mutually exclusive` | A plan already carries per-section styles; send one or the other. |
| HTTP 403 | The key exists but the plan doesn't include Music. |
| HTTP 422 | Usually the length is out of range, or a plan section is malformed. |
| Track too quiet next to others | Normal — run mixdesk's `master_track`. |
