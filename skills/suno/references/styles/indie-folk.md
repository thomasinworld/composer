# Indie folk

## Sound signature

Close-miked acoustic guitar with audible finger noise, a voice near enough
that you hear the breath, and arrangements that add one instrument per section
rather than starting full. Space is the point. A folk render that arrives with
drums in bar one has already failed.

Lyrics carry more weight here than in any other genre in this library —
specific nouns, small scenes, no abstractions.

## Style field

Base stack:

```
indie folk, close-mic acoustic guitar, fingerpicked, upright bass, brushed
snare entering late, warm male tenor with breath, room tone, 76 BPM,
intimate and wistful
```

Variants:

- **Chamber folk** — add `string quartet`, `felt piano`, `swelling cello`,
  keep 70 BPM.
- **Alt-country** — `pedal steel`, `slide guitar`, `gravel-throated baritone`,
  `1998`, 84 BPM.
- **Bedroom folk** — `lo-fi`, `tape hiss`, `single take`, `whispered vocal`,
  `no drums`, 68 BPM.

## Parameters

| Param | Value | Why |
|-------|-------|-----|
| `model` | `V5_5` | Breath and vocal texture are the product |
| `style_weight` | 0.6 | Too high and the performance goes stiff |
| `weirdness` | 0.35 | Small amount keeps the phrasing human |
| `negative_tags` | `drum kit, electric guitar, synth, heavy compression` | Folk drifts to indie-rock without this |

## Lyric blueprint

Verse-heavy. The chorus can be a refrain of two lines — folk doesn't need a
pop chorus.

```
[Intro]

[Verse 1]
Six lines, 8-12 syllables, one room and one object

[Refrain]
Two lines, the title in one of them

[Verse 2]
Six lines, same room, time has passed

[Refrain]

[Bridge]
Four lines, the perspective widens

[Refrain]

[Outro]
One line, or [Instrumental]
```

Write the nouns first. "Your coat still on the second hook" carries the whole
song; "the memory of you lingers" carries nothing.

## Ready-to-run calls

Sparse instrumental bed:

```json
{
  "style": "indie folk instrumental, close-mic fingerpicked acoustic guitar, upright bass, room tone, no drums, 74 BPM, intimate",
  "title": "Second Hook",
  "instrumental": true,
  "model": "V5_5",
  "style_weight": 0.6,
  "max_takes": 1
}
```

Full song:

```json
{
  "style": "indie folk, close-mic acoustic guitar, fingerpicked, upright bass, brushed snare entering late, warm male tenor with breath, room tone, 76 BPM, intimate and wistful",
  "lyrics": "[Intro]\n\n[Verse 1]\nYour coat is still on the second hook\nI moved it once and then I moved it back\nThe kettle does the thing it always did\nAnd I still make enough for two\nThe radio is talking to the kitchen\nAnd the kitchen doesn't answer anymore\n\n[Refrain]\nI'm not keeping it for you\nI'm just not ready for the empty hook\n\n[Verse 2]\nThe neighbour asked me how I've been\nI told her fine, which isn't quite a lie\nI learned the way the floorboards sound at four\nWhen nobody is coming down the stairs\nI put your books in order by the spine\nAnd left the one you didn't finish out\n\n[Refrain]\n\n[Bridge]\nThey say a house forgets\nBut it hasn't yet\nIt holds you in the corners\nWhere I don't look\n\n[Refrain]\n\n[Outro]\nI'm just not ready",
  "title": "Second Hook",
  "model": "V5_5",
  "vocal_gender": "m",
  "negative_tags": "drum kit, electric guitar, synth, heavy compression",
  "style_weight": 0.6,
  "weirdness": 0.35
}
```

Chamber-folk swell for the back half:

```json
{
  "clip_id": "REPLACE_WITH_CLIP_ID",
  "continue_at": 96,
  "style": "chamber folk, string quartet swell, felt piano, fingerpicked acoustic, warm male tenor, 76 BPM, aching",
  "title": "Second Hook (Strings)",
  "model": "V5_5",
  "audio_weight": 0.75
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Full band from bar one | `no drums` plus `brushed snare entering late`; add `drum kit` to negative tags. |
| Vocal sounds processed | `dry close-mic vocal, audible breath, single take`; drop `heavy compression`. |
| Turns into indie rock at the chorus | Negative-tag `electric guitar, distortion`. Shorten the chorus to a two-line refrain. |
| Guitar sounds fake | `fingerpicked, audible fret noise, room tone` — texture tags fix this better than "acoustic". |
| Too tidy, no humanity | Lower `style_weight` to 0.5, raise `weirdness` to 0.45. |
| Lyrics feel generic | Not a parameter problem. Rewrite with concrete nouns and re-run. |
