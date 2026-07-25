---
name: mixdesk
description: >-
  Analyse and mix audio locally with the `mixdesk` MCP server — tempo, key, and
  LUFS measurement, beat-and-key alignment, layering, beat-matched crossfades,
  looping, and mastering. Use this skill whenever the user wants to combine,
  blend, mash up, layer, or mix two or more tracks (especially generated ones
  from different models), or asks what tempo/key/loudness something is, or
  wants a track normalised, mastered, made louder, looped, or transitioned into
  another. Also use it when a mix sounds muddy, phasey, quiet, or out of time
  and they want to know why. No API key and no network — it runs on the
  machine.
---

# mixdesk

Every other composer integration *makes* audio. mixdesk is what you do
afterwards. It measures, aligns, and combines — locally, with no key.

The one thing to understand before using it: **you cannot mix two songs by
adding their waveforms.** Two generated tracks are at different tempos, in
different keys, with different loudness and phase-unrelated content. Summing
them gives you drifting time, clashing harmony, and cancellation. What works is
a specific sequence, and it's what `mix_tracks` does by default:

```
measure → pick a common grid → trim to beat one → time-stretch → transpose
        → filter for spectral room → gain-stage → sum → normalise → limit
```

`references/mixing-math.md` derives each step and says what breaks if you skip
it. Read it before doing anything unusual.

## Tools

| Tool | Use it for |
|------|-----------|
| `analyze_track` | Tempo, beat-one offset, key, LUFS, true peak, band balance. Always start here. |
| `match_tracks` | "Can these two live in the same bar?" Returns the target grid, per-track stretch/transpose, and warnings. |
| `mix_tracks` | The main event. Layer N tracks with alignment, filters, pan, gain, loudness target. |
| `crossfade_tracks` | Beat-matched transition from one track into another. |
| `loop_section` | Pull N bars out and repeat them into a bed. |
| `master_track` | Loudness-normalise and true-peak limit. The last step. |
| `convert_audio` | Format conversion (needs ffmpeg). |
| `list_audio` | What's on disk. |

### Dependencies, honestly

- **WAV works with nothing installed.** All DSP is pure stdlib Python.
- **mp3/flac/m4a need ffmpeg on PATH.** Without it those files error with a
  clear message. Generated tracks usually arrive as mp3, so tell the user to
  install ffmpeg, or generate WAV where the model supports it.
- **It is not fast.** A three-minute mix is tens of seconds of CPU. That's
  expected — say so rather than assuming a hang.

## Workflow: songs from different models into one track

This is the main reason mixdesk exists.

1. **Generate deliberately, not randomly.** The single biggest factor in
   whether two takes will combine is whether you *asked* for a common tempo
   and key. Put the same `BPM` and key in every prompt: Suno's `style` field
   takes `128 BPM` and `F# minor` directly, ACE-Step has explicit `bpm` and
   `key` parameters. Two tracks generated at the same tempo need no stretching,
   and no stretching means no smearing.
2. **Give each model a different job.** Layering two full arrangements almost
   never works — both have drums, bass, and a vocal, and they fight for the
   same spectrum. Ask for complementary parts instead:
   - Suno for the vocal-led take (it has the best vocals)
   - ACE-Step for a long instrumental bed
   - a third model for texture, pads, or percussion only
   Prompts like `drums and bass only, no vocals, no melody` and
   `pad and texture only, no drums` are what make the sum work.
3. **Measure before mixing.** `analyze_track` each file, then `match_tracks`.
   If it warns about a >25% stretch or a >3-semitone transposition, regenerate
   rather than force it — the maths is telling you the truth.
4. **Carve room in the spectrum.** Two layers in the same band is the number
   one cause of mud. Give the low end to exactly one layer:
   `{"path": "pad.wav", "highpass_hz": 300}` keeps the pad out of the bass's
   way. `lowpass_hz` pushes a layer behind another.
5. **Gain-stage before you normalise.** Summing N similar-loudness layers adds
   roughly `10·log10(N)` dB, so start supporting layers 4–8 dB down. Then let
   `target_lufs` handle the final level.
6. **Master last, once.** `mix_tracks` already normalises. Only run
   `master_track` on top if you're changing the target or the ceiling.

## Recipes

**Blend two takes of the same song** (same prompt, two generations):

```json
{
  "layers": [{"path": "take_a.wav"},
             {"path": "take_b.wav", "gain_db": -6, "highpass_hz": 400}],
  "target_lufs": -14,
  "out": "blend.wav"
}
```
Take B high-passed and 6 dB down reads as thickening rather than doubling.
Use `crossfade_tracks` with `curve: "linear"` instead if the two are nearly
identical — equal-power would sum them hot in the middle.

**Vocal from one model over a bed from another:**

```json
{
  "layers": [{"path": "ace_instrumental.wav"},
             {"path": "suno_vocal_take.wav", "gain_db": -2, "highpass_hz": 120}],
  "target_key": "F# minor",
  "target_bpm": 128,
  "out": "hybrid.wav"
}
```

**Loop four good bars and layer something over the top:**

```json
{"path": "sketch.wav", "beats": 16, "repeats": 8, "out": "bed.wav"}
```
then `mix_tracks` the bed with a new layer.

**DJ-style transition between two songs:**

```json
{"from_path": "song_one.wav", "to_path": "song_two.wav", "beats": 32,
 "curve": "equal_power", "out": "set.wav"}
```

## Reading the numbers

| Reading | What it means |
|---------|---------------|
| `bpm_confidence` < 0.4 | The tempo is a guess. Rubato, ambient, or no percussion. Pass `target_bpm` yourself or mix with `align: false`. |
| `key_confidence` < 0.3 | Modal, atonal, or drum-only material. Don't let it transpose — pass `target_key` explicitly. |
| `circle_of_fifths_distance` 0–1 | Harmonically compatible. Layer freely. |
| `circle_of_fifths_distance` ≥ 3 | Distant. Transpose, or accept dissonance as a choice. |
| `stretch_percent` beyond ±25 | WSOLA will smear. Regenerate at the right tempo instead. |
| `transpose_semitones` beyond ±3 | Vocals get formant-shifted and start sounding synthetic. |
| `lufs` around -14 | Streaming-normalised. -9 is club-loud, -23 is broadcast. |
| `limiter_reduction_db` > 3 | The mix is fighting the ceiling. Turn layers down instead of leaning on the limiter. |
| `band_balance_db` low > mid | Bass-heavy. Probably two layers sharing the low end — high-pass one. |

## Failure modes

| Symptom | Cause | Fix |
|---------|-------|-----|
| Mix sounds muddy | Two layers in the same band | `highpass_hz` on the less important one |
| Mix sounds thin or hollow | Phase cancellation between correlated layers | Offset one by `start_seconds`, or high-pass one |
| Layers drift out of time | Wrong tempo detected on one file | Pass `target_bpm`; check `bpm_confidence` |
| Everything is out of tune | Low `key_confidence` caused a bad transposition | Pass `target_key`, or accept `transpose_semitones: 0` by matching keys at generation |
| Vocals sound robotic | Transposed too far | Regenerate in the target key instead |
| Transients smeared | Stretch too large | Half or double the source tempo, or regenerate |
| Mix is quiet | Nothing — `target_lufs` handles it | Set `target_lufs: -9` if they want it loud |
| Click at a loop seam | Splice too short | Raise `crossfade_ms` to 25–50 |
| mp3 input errors | No ffmpeg | Install ffmpeg, or work in WAV |
| Feels like a hang | Pure-Python DSP on a long file | Expected; tens of seconds for three minutes |

## What mixdesk does not do

Be straight with the user about these:

- **No stem separation.** It cannot pull the vocal out of a finished mix. That
  needs a Demucs-class model — use the `replicate` server's stem tool, or a
  hosted service. Filters are a crude substitute: `lowpass_hz: 200` gets you
  something bass-ish, not a bass stem.
- **No pitch correction, no quantising individual notes.** It moves whole
  tracks, not events inside them.
- **No spectral repair or de-essing.** Only the filters and the limiter.
- **The transposition resampler is linear-interpolated**, not a sinc
  resampler. Fine for a few semitones; not mastering-grade at extremes.
- **Analysis defaults to the first 180 seconds** (`mix_max_seconds`), which is
  the right call for tempo and key but means a track that changes tempo
  halfway won't be characterised properly.
