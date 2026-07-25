---
name: studio
description: >-
  End-to-end pipelines across composer's servers — generate on several models,
  then combine the results into one new track. Use this skill when the user
  wants to use more than one music model together, mash up or blend generated
  songs, build a track from parts made by different models, run an A/B
  comparison across models, or asks "which model should I use". It routes to the
  per-service skills (suno, ace-music, elevenlabs-music, replicate) and to
  mixdesk for the combining, and it carries the recipes that make a multi-model
  result actually sound like one song rather than two playing at once.
---

# Studio

composer has five servers. This skill is about using them *together*.

| Server | What it's for | Key needed |
|--------|---------------|------------|
| `suno` | Vocal-forward, radio-shaped songs. Best vocals. | gateway key |
| `elevenlabs-music` | Commercially cleared audio; per-section composition plans; SFX. | ElevenLabs key |
| `ace-music` | Free hosted ACE-Step. Long instrumentals, explicit bpm/key. | free key |
| `replicate` | Open-weight models + **stem separation**. | Replicate token |
| `mixdesk` | Measure, align, mix, master. | none — local |

## The one rule that decides whether a multi-model track works

**Generate at a shared tempo and key, and give each model a different job.**

Everything else in this skill is damage control for skipping that step. Two
takes generated at 128 BPM in F# minor need no stretching and no transposition,
so they sum cleanly. Two takes at 119 and 134 BPM in unrelated keys need a 12%
stretch and a 5-semitone shift, and both of those audibly degrade the audio.

And two *full arrangements* never layer well — both have drums, bass, and a
vocal competing for the same spectrum. Ask each model for a part:

| Model | Ask it for |
|-------|-----------|
| Suno | the vocal-led take |
| ace-music | a long instrumental bed (`bpm` and `key` are explicit parameters) |
| elevenlabs-music | a commercially safe bed, or the section-accurate arrangement |
| replicate / stable-audio | texture, pads, atmosphere only |
| elevenlabs-music `generate_sound` | risers, impacts, foley to mark transitions |

Prompt fragments that do the work: `drums and bass only, no vocals, no melody`
— `pad and texture only, no drums` — `acapella, vocal only`.

## Pipeline A — parts from different models into one track

The main event. Nothing gets mixed until it's been measured.

1. **Fix the grid.** Pick a tempo and key up front, e.g. 128 BPM, F# minor.
2. **Generate each part**, putting the grid in every prompt:
   - `suno` `generate_song` with `style: "... 128 BPM ..."` and lyrics
   - `ace-music` `generate_song` with `bpm: 128, key: "F# minor"`, no lyrics
   - optionally `replicate` `generate_music` on `stable-audio` for texture
3. **Measure.** `mixdesk` `analyze_track` on each, then `match_tracks` on all
   of them. Read the warnings out loud — if it says a >25% stretch or >3
   semitones, regenerate rather than force it.
4. **Mix**, giving each layer its own band:

```json
{
  "layers": [
    {"path": "ace_bed.wav"},
    {"path": "suno_vocal.wav", "gain_db": -2, "highpass_hz": 120},
    {"path": "texture.wav", "gain_db": -8, "highpass_hz": 400}
  ],
  "target_bpm": 128,
  "target_key": "F# minor",
  "target_lufs": -14,
  "out": "hybrid.wav"
}
```

5. **Master** only if you're changing the target: `master_track`.

## Pipeline B — real remixing, via stems

Use this when the source is a *finished* track and you want its parts.

1. `replicate` `separate_stems` on each source, `format: "wav"`.
2. Pick across sources: vocal from A, drums and bass from B.
3. `mixdesk` `mix_tracks`:
   - **stems from the same source track → `align: false`** (they already share
     a grid; aligning would pull them apart)
   - **stems from different tracks → `align: true`** (they genuinely need it)

```json
{
  "layers": [
    {"path": "songA_vocals.wav"},
    {"path": "songB_drums.wav"},
    {"path": "songB_bass.wav", "lowpass_hz": 300}
  ],
  "align": true,
  "target_lufs": -14,
  "out": "mashup.wav"
}
```

This is the only path to a genuine acapella-over-a-different-beat result.
mixdesk's filters cannot do it — a low-pass gives you something bass-*ish*,
not a bass stem.

## Pipeline C — same brief, several models, pick a winner

For "which model is best for this?"

1. Write one brief, translate it per model — **the prompt style differs and
   this is where people go wrong**:
   - `suno`: comma-separated tag stack (`dark synthwave, analog arps, 110 BPM`)
   - `elevenlabs-music`: prose sentences
   - `ace-music`: caption layering 3–5 dimensions, plus explicit `bpm`/`key`
   - `replicate` `ace-step`: tags; every other Replicate model: prose
2. Generate with the same tempo, key, and length everywhere.
3. `mixdesk` `analyze_track` on all of them — it will show real differences in
   loudness and band balance, not just vibe.
4. Play them (`play_song`, macOS) and let the user choose.
5. `master_track` the winner to -14 LUFS.

Don't compare a Suno take at -8 LUFS against an ACE-Step take at -18 LUFS by
ear — the loud one always wins. Normalise first or the test is meaningless.

## Pipeline D — build a long track from a short good idea

Generated tracks are often strongest in their first 30 seconds.

1. Generate short (15–30s) and iterate cheaply until one is genuinely good.
2. Either `suno` `extend_song` from its `clip_id`, or
   `mixdesk` `loop_section` for a bar-accurate bed:
   `{"path": "sketch.wav", "beats": 16, "repeats": 8, "out": "bed.wav"}`
3. Layer new parts over the bed with `mix_tracks`.
4. `crossfade_tracks` to move between sections, `beats: 16` or `32` on a
   downbeat.

## Choosing a model

| The user wants | Use |
|----------------|-----|
| A song with a real chorus and a convincing vocal | `suno` |
| Something monetised — ad, client work, game, YouTube | `elevenlabs-music` |
| An exact structure (8-bar intro, key change at the bridge) | `elevenlabs-music` plan_song → generate_from_plan |
| A long instrumental bed at an exact bpm and key | `ace-music` |
| Free / open weights / self-hostable | `replicate` (ace-step, yue — both Apache 2.0) |
| An arrangement around a melody they hummed | `replicate` continue_melody (non-commercial weights) |
| Sound design, atmospheres, one-shots | `replicate` stable-audio, or `elevenlabs-music` generate_sound |
| The vocal or drums *out of* an existing track | `replicate` separate_stems |
| Anything measured, aligned, mixed, or mastered | `mixdesk` |

Licensing is not a detail: MusicGen's weights are **CC BY-NC**, so say so if
the work is commercial. ACE-Step and YuE are Apache 2.0. Eleven Music is
licensed and cleared. Suno's terms depend on the user's plan.

## Practicalities to state up front

- **mixdesk needs WAV or ffmpeg.** Generators mostly emit mp3. If ffmpeg isn't
  installed, either install it or ask models for WAV where they support it.
- **mixdesk is CPU-bound pure Python.** Tens of seconds for a three-minute mix.
  Not a hang.
- **Long runs**: `wait: false` plus `get_song_task` (suno) or `get_prediction`
  (replicate) instead of blocking.
- **Keys are separate per service.** A missing key produces a clear error
  naming the env var; don't retry, just tell the user which one is missing.

## Failure modes across the pipeline

| Symptom | Where it went wrong |
|---------|---------------------|
| Mix sounds like two songs at once | Two full arrangements. Regenerate with complementary briefs. |
| Muddy low end | Two layers below 300 Hz. `highpass_hz` on one. |
| Drifts out of time | Tempo mismatch, or low `bpm_confidence` on an ambient track. Pass `target_bpm`. |
| Out of tune | Bad key detection. Pass `target_key`, or match keys at generation. |
| Vocals sound synthetic | Transposed too far. Regenerate in the target key. |
| Stems out of sync | `align: true` on stems of one track. Use `align: false`. |
| The A/B test feels rigged | Loudness wasn't normalised before comparing. |
| Everything is quiet | Expected. `master_track` at the end. |
