# Synthwave

## Sound signature

Analog polysynths, a bassline that never stops moving, and drums that sound
like they were recorded in 1984 in a room made of chrome. The genre lives on
repetition — a four-bar arpeggio that runs the whole track and a chorus that
opens the filter rather than adding instruments. Vocals, when present, sit
back in the mix behind reverb.

Reference points to describe, never to name: neon night driving, VHS credits,
outrun, the last twenty minutes of an 80s thriller.

## Style field

Base stack:

```
synthwave, 1984, Juno-106 pad, analog arpeggiator, gated reverb snare,
punchy Moog bassline, 110 BPM, neon and nocturnal
```

Variants:

- **Darksynth** — swap in `distorted bass`, `minor key`, `menacing`, drop the
  pad, push to 128 BPM.
- **Dreamwave** — `lush chorus pad`, `breathy female vocal`, `shimmer reverb`,
  95 BPM.
- **Outrun** — `driving 16th-note bass`, `gated toms`, `soaring lead synth`,
  132 BPM.

## Parameters

| Param | Value | Why |
|-------|-------|-----|
| `model` | `V5` | Handles the repetition without getting bored |
| `style_weight` | 0.75 | The genre is a checklist; hold it |
| `weirdness` | 0.35 | Synthwave rewards convention |
| `vocal_gender` | `f` | The breathy female topline is the genre default |
| `negative_tags` | `acoustic drums, brass, orchestral` | Kills the drift to generic 80s pop |

## Lyric blueprint

Second person, night, motion, a city. Short lines — the vocal is a texture
here, not a story.

```
[Intro]

[Verse 1]
Four lines, six syllables each, one concrete image per line

[Chorus]
Title line
Title line
Two lines that answer it

[Verse 2]

[Chorus]

[Instrumental]

[Chorus]

[Outro]
```

Avoid: literal 80s references ("cassette", "arcade") — they read as pastiche.
The synths already say 1984.

## Ready-to-run calls

Vibe check, instrumental, one take:

```json
{
  "style": "synthwave, 1984, Juno-106 pad, analog arpeggiator, gated reverb snare, punchy Moog bassline, 110 BPM, neon and nocturnal",
  "title": "Coast Road",
  "instrumental": true,
  "model": "V5",
  "style_weight": 0.75,
  "max_takes": 1
}
```

Full vocal track:

```json
{
  "style": "dreamwave, lush chorus pad, analog arpeggiator, gated reverb drums, breathy female alto, shimmer reverb, 98 BPM, wistful",
  "lyrics": "[Intro]\n\n[Verse 1]\nHeadlights on the overpass\nYour hand against the glass\nNothing here but motion\nAnd the radio\n\n[Chorus]\nDrive until it's morning\nDrive until it's morning\nThe city keeps its distance\nAnd we keep the road\n\n[Verse 2]\nExit signs we didn't take\nEvery mile a small mistake\nNothing here but motion\nAnd the radio\n\n[Chorus]\n\n[Instrumental]\n\n[Chorus]\n\n[Outro]\nAnd the radio",
  "title": "Drive Until It's Morning",
  "model": "V5",
  "vocal_gender": "f",
  "negative_tags": "acoustic drums, brass, orchestral",
  "style_weight": 0.7,
  "weirdness": 0.35
}
```

Darker continuation of a take you liked:

```json
{
  "clip_id": "REPLACE_WITH_CLIP_ID",
  "continue_at": 58,
  "style": "darksynth, distorted bass, minor key arpeggiator, gated toms, no vocals, 128 BPM, menacing",
  "title": "Coast Road (Descent)",
  "model": "V5"
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Sounds like generic 80s pop-rock | Add `negative_tags: acoustic drums, brass`. Real drums are the tell. |
| Arpeggio disappears after the intro | Put `analog arpeggiator` earlier in the stack and raise `style_weight` to 0.8. |
| Vocal too forward and modern | Add `reverb-drenched vocal, sits back in the mix`; drop `vocal_gender` if the delivery is too clean. |
| Track goes nowhere for 90s | That's the genre working. If the user wants change, ask for `filter sweep build` and a `[Drop]` section. |
| Too fast to feel nocturnal | Anything above 120 BPM reads as outrun, not night drive. Set the number explicitly. |
