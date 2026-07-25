# House and EDM

## Sound signature

A kick on every beat and everything else negotiating around it. The genre is
built from tension and release: filters open, the beat drops out, the beat
comes back bigger. Sixteen-bar phrases. Vocals are often a chopped fragment
repeated rather than a written verse.

Suno's weakness here is the drop — it tends to arrive without enough build.
Engineer the build explicitly in the style field and the lyrics.

## Style field

Base stack:

```
peak-time tech house, rolling Moog bassline, filtered disco loop,
four-on-the-floor kick, clipped vocal chop, sidechained pad, 126 BPM,
euphoric
```

Variants:

- **Deep house** — `deep house, warm Rhodes chords, soft shuffled hats, sub
  bass, smoky female vocal, 122 BPM, late-night`.
- **Progressive/festival** — `festival progressive house, huge supersaw lead,
  white-noise riser, gated pluck, 128 BPM, triumphant`.
- **Garage/2-step** — `UK garage, shuffled broken beat, pitched vocal chop,
  sub bass, 134 BPM, restless`.
- **Drum and bass** — `liquid drum and bass, rolling break, reese bass, airy
  pad, 174 BPM, driving`.

## Parameters

| Param | Value | Why |
|-------|-------|-----|
| `model` | `V5` | Tightest grid, best low end |
| `style_weight` | 0.8 | Tempo and rhythm tags must be obeyed exactly |
| `weirdness` | 0.3 | Dance music is structural; surprises hurt |
| `negative_tags` | `acoustic guitar, live drums, ballad` | Prevents the mid-track drift to pop |

## Lyric blueprint

Minimal. A hook fragment, repeated, plus structural tags doing the real work.

```
[Intro]

[Build]
Two lines, repeated

[Drop]
[Instrumental]

[Verse]
Four short lines

[Build]

[Drop]

[Breakdown]
[bass only]
Two lines, whispered

[Build]

[Drop]

[Outro]
```

Vocal lines should be four to six syllables — anything longer stops working as
a chop. Repetition is the feature, not laziness.

## Ready-to-run calls

Club instrumental:

```json
{
  "style": "peak-time tech house, rolling Moog bassline, filtered disco loop, four-on-the-floor kick, sidechained pad, 126 BPM, euphoric",
  "title": "Filter Open",
  "instrumental": true,
  "model": "V5",
  "style_weight": 0.8,
  "negative_tags": "acoustic guitar, live drums, ballad",
  "max_takes": 2
}
```

Vocal house with an engineered drop:

```json
{
  "style": "deep house, warm Rhodes chords, soft shuffled hats, rolling sub bass, smoky female vocal, sidechained pad, 122 BPM, late-night",
  "lyrics": "[Intro]\n\n[Build]\nHold it, hold it\nDon't let go yet\n\n[Drop]\n[Instrumental]\n\n[Verse]\nFour in the morning\nNobody's leaving\nSomebody's crying\nSomebody's fine\n\n[Build]\nHold it, hold it\nDon't let go yet\n\n[Drop]\n[Instrumental]\n\n[Breakdown]\n[bass only]\n[whispered]\nDon't let go yet\nDon't let go\n\n[Build]\n\n[Drop]\n\n[Outro]",
  "title": "Don't Let Go Yet",
  "model": "V5",
  "vocal_gender": "f",
  "style_weight": 0.75,
  "weirdness": 0.3
}
```

Festival-scale continuation:

```json
{
  "clip_id": "REPLACE_WITH_CLIP_ID",
  "continue_at": 84,
  "style": "festival progressive house, huge supersaw lead, white-noise riser, gated pluck, wide stereo, 128 BPM, triumphant",
  "title": "Filter Open (Main Stage)",
  "model": "V5",
  "audio_weight": 0.6
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Drop arrives with no build | Add explicit `[Build]` sections and `white-noise riser, filter sweep build` to the style. |
| Kick disappears mid-track | Raise `style_weight` to 0.85 and put `four-on-the-floor kick` in the first three tags. |
| Tempo drifts | Always give a number. `126 BPM` is obeyed; "uptempo" isn't. |
| Vocal sings a whole verse over the drop | Shorten lines to four syllables and mark the drop `[Instrumental]`. |
| Sounds like a pop song with a dance beat | Negative-tag `pop chorus, verse-chorus structure`; cut the lyric to a hook fragment. |
| Track is 90 seconds and over | Dance tracks want length — generate 60-90s and extend twice rather than asking for one long render. |
