# House / EDM — ACE-Step style pack

## Sound signature

Four-on-the-floor dance music: a kick on every beat, offbeat hats, sidechained
pads that "pump" against the kick, and a build → drop arc. The model nails the
groove when you literally write `four-on-the-floor kick`, but drifts into
generic EDM-pop unless you name a precise subgenre (deep house, tech house,
big room); drops only land when structure words appear in BOTH the caption and
the lyric tags.

## Parameters

| Setting | Recommendation |
|---------|---------------|
| bpm | 118–150 total range; **124–126** sweet spot for deep/tech house, 128 for classic house, 140–150 for big room/festival |
| Keys | Minor almost always: `A minor`, `F minor`, `F# minor`, `G minor`. Major only for tropical/sunrise flavors |
| Duration | 15s vibe check → **150–210s** finals (needs room for build → drop → breakdown → second drop) |
| Vocals | Optional. Short repeated hooks and chants, not verse-heavy songs; `airy female house vocal` and `vocal chops` both work well in the caption |

## Caption formula

`<subgenre>, four-on-the-floor kick, <bass type>, <lead or pad>, <texture word>, <structure phrase with build/drop/breakdown>, <space/production>`

Minimal:

```
deep house, four-on-the-floor kick, warm sub-bass, sidechained pads, late-night groove
```

Rich:

```
tech house, four-on-the-floor kick, rolling bassline, plucked synth lead, crisp shakers and claps, filtered build into a punchy drop, dark club atmosphere, tight polished mix
```

Adventurous:

```
big room festival EDM, pounding four-on-the-floor kick, massive supersaw lead, white-noise risers, snare-roll build, euphoric hands-in-the-air drop, breakdown with airy vocal chops, stadium reverb, wide stereo
```

## Vocabulary bank

| Dimension | Words |
|-----------|-------|
| Instruments | four-on-the-floor kick, sidechained pads, plucked synth lead, supersaw stack, rolling sub-bass, offbeat bass stabs, house piano chords, vocal chops, claps and shakers, white-noise riser |
| Textures | pumping, punchy, rubbery, filtered, glossy, deep, crisp, saturated, gritty |
| Emotion | euphoric, hypnotic, anthemic, uplifting, sultry, moody, driving, hedonistic |
| Space/production | dark club, warehouse, festival main stage, wide stereo, tight low end, polished, compressed, sidechain pumping |
| Movement | pumping, rolling, looping, rising, filtering upward, dropping, snare-roll acceleration, relentless pulse |

## Lyric blueprint

House vocals are hooks, not stories — one or two lines repeated beats a full
verse every time. Skeleton (tags the model knows):

```
[Intro]
[Verse]
[Build]
[Drop]
[Breakdown]
[Build]
[Drop]
[Outro]
```

Delivery notes: 4–7 syllables per line (shorter than the usual 6–10 — chants,
not sentences); repeat the hook verbatim in both `[Drop]` sections; use
`(parentheses)` for echo answers and UPPERCASE for the final pre-drop line;
mark instrumental drops with `[inst]` under the `[Drop]` tag.

Example section:

```
[Build]
Hands up to the ceiling
(hands up)
Chasing down that feeling
(feeling)
DON'T STOP THE MUSIC NOW
```

## Ready-to-run calls

Vibe check (15s, instrumental):

```json
{"prompt": "tech house, four-on-the-floor kick, rolling bassline, plucked synth lead, dark club atmosphere", "duration": 15, "play": true}
```

Full track, params pinned from the draft's metadata:

```json
{
  "prompt": "big room festival EDM, pounding four-on-the-floor kick, massive supersaw lead, white-noise risers, snare-roll build into a euphoric drop, breakdown with airy pads, wide stereo, polished",
  "lyrics": "[Intro]\n[inst]\n\n[Verse]\nCity lights are calling\nMidnight in our veins\n\n[Build]\nHands up to the ceiling\n(hands up)\nWE'RE NEVER COMING DOWN\n\n[Drop]\nNever coming down\n(down, down)\n\n[Breakdown]\n[whispered]\nMidnight in our veins\n\n[Build]\nWE'RE NEVER COMING DOWN\n\n[Drop]\nNever coming down\n(down, down)\n\n[Outro]\n[inst]",
  "bpm": 128,
  "key": "F minor",
  "duration": 180,
  "filename": "never-coming-down",
  "title": "Never Coming Down",
  "play": true
}
```

Auto mode:

```json
{"idea": "sunrise deep house set closer, warm and hopeful, one soft repeated vocal hook", "duration": 150}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Track stays flat — the drop never arrives | Put a structure phrase in the caption (`snare-roll build into a euphoric drop`) AND `[Build]`/`[Drop]` tags in the lyrics; keep `thinking: true` |
| Groove shuffles into breakbeat or trap | Write `four-on-the-floor kick` verbatim as the first instrument; pin `bpm` to 124–128 |
| Sounds like generic radio EDM-pop | Name the subgenre precisely (`deep house`, `tech house`, `big room`) and cut pop words like `catchy` from the caption |
| Drop is a wall of noise | List fewer layers; add `tight low end` and `clean mix`; save `massive`/`stadium` words for big room only |
