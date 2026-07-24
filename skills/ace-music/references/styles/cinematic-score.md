# Cinematic Score — ACE-Step style pack

## Sound signature

Orchestral and hybrid-orchestral cues for trailers and film underscore: string
ostinatos, brass swells, taiko and timpani, plus modern trailer furniture —
braams, sub drops, ticking risers. The model nails the *big* moments (climaxes,
brass walls, percussion hits) but defaults to "loud everywhere" unless the
caption explicitly narrates a dynamic arc; it also drifts toward epic-EDM if
you say generic words like `drums` or `beat` instead of orchestral ones.

## Parameters

| Setting | Value |
|---------|-------|
| bpm | 60–140 by cue type: 60–80 underscore/emotional, 90–110 tension, 120–140 action/trailer. Sweet spot: **72** for underscore, **128** for trailer |
| Keys | Minor keys dominate: `D minor`, `C minor`, `E minor`. `C major` only for wonder/finale cues |
| Duration | 90–180s (a trailer arc needs ≥90s to build; 60s cuts the climax short) |
| Vocals | Instrumental-leaning — voices only as texture (`wordless choir` in the caption), never lyric-driven |

## Caption formula

`<cue-type genre label>, <2–3 named orchestral sections>, <hybrid element if any>, <dynamic arc phrase>, <emotion>, <space/production>`

- Minimal: `cinematic orchestral score, staccato string ostinato, French horn swells, building tension, concert hall reverb`
- Rich: `epic hybrid trailer music, taiko drums, low braams, soaring string ostinato, ticking percussion, quiet piano intro building to a massive brass climax, sub drops, triumphant, wide stereo, huge low end`
- Adventurous: `dark cinematic underscore, bowed metal textures and distant horn calls, like a city holding its breath before a storm, slow dread swelling into one overwhelming brass wall then sudden silence, cavernous scoring-stage reverb`

The arc phrase is the load-bearing part — the model mirrors caption order, so
describe the quiet element first (`quiet piano intro`) and the climax last.

## Vocabulary bank

| Dimension | Words |
|-----------|-------|
| Instruments | staccato strings, string ostinato, French horns, low brass, braams, taiko drums, timpani, solo cello, piano motif, wordless choir |
| Textures | thunderous, soaring, tremolo shimmer, gritty sub-bass, brassy, metallic hits, granular risers, airy harmonics |
| Emotion | triumphant, ominous, heroic, mournful, dread, awe, resolute, bittersweet |
| Space/production | concert hall reverb, cavernous, scoring-stage, wide stereo, huge low end, polished, close-miked intimacy |
| Movement | building, swelling, pulsing ostinato, accelerating, ticking, surging, crashing hits, sudden silence |

## Lyric blueprint

Usually instrumental. For voices, add `wordless female choir` or `epic choir`
to the caption instead of writing lyrics; if you must pass lyrics, use a single
short section of open vowels with structure tags carrying the arc:

```
[Instrumental]

[Build]

[Choir] [harmonies]
Aaaah... aaah... riiise
Aaaah... we riiise

[Drop]

[Outro]
```

## Ready-to-run calls

Vibe check (15s renders roughly one build-and-hit — enough to judge palette):

```json
{
  "prompt": "cinematic orchestral score, staccato string ostinato, French horn swells, building tension, wide stereo",
  "duration": 15
}
```

Full trailer cue, params pinned from a draft you liked:

```json
{
  "prompt": "epic hybrid trailer music, taiko drums, low braams, soaring string ostinato, quiet piano intro, ticking percussion build, massive brass climax with sub drops, triumphant, concert hall reverb, huge low end",
  "duration": 150,
  "bpm": 128,
  "key": "D minor",
  "filename": "trailer-ascent",
  "title": "Ascent",
  "play": true
}
```

Auto mode for an underscore cue (describe the scene, not the music):

```json
{
  "idea": "somber film underscore for a farewell scene at a train station, solo cello over soft strings, swells once then fades",
  "duration": 90
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Loud wall-to-wall, no dynamic arc | Narrate the arc in the caption, quiet part first: `quiet piano intro building to massive climax`; keep `thinking: true` |
| Cheap MIDI-orchestra timbre | Drop the word `epic`, name real sections (`French horns`, `cello ostinato`) and add `scoring-stage recording, polished` |
| Drifts into EDM/rock when percussion is mentioned | Never say `drums` or `beat` alone — say `taiko drums`, `timpani`, `orchestral percussion` |
| Braams/sub drops don't appear | Put `hybrid` in the genre label (`hybrid orchestral trailer`) and name them explicitly (`low braams`, `sub drops`) |
