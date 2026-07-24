# Indie Folk — ACE-Step style pack

## Sound signature

Fingerpicked acoustic guitar under a hushed, close-mic vocal, with harmonies
that feel like a second person in the room — warm, woody, and recorded like a
living room, not a studio. The model nails the warm-guitar-plus-intimate-voice
core easily, but left unguided it drifts toward glossy pop-folk: full drum
kits appear, fingerpicking becomes strumming, and harmonies vanish unless you
ask for them in both caption and lyric tags.

## Parameters

| Setting | Guidance |
|---------|----------|
| bpm | 90–130 total range; **100–112 sweet spot** (lilting fingerpick). 90–96 for ballads, 118–130 for a foot-stomp closer |
| Keys/mode | G major, C major, D major (open-string warmth); E minor or A minor for the sadder cuts |
| Duration | 15s vibe check → **150–210s finals** — verse-heavy structures need room for three verses |
| Vocals | Vocal-led: hushed close-mic lead + `(parentheses)` harmonies. Solo-guitar instrumentals also land well |

## Caption formula

`indie folk, fingerpicked [guitar type], [hushed/breathy] [male/female] close-mic vocal, [harmony or second instrument], [texture + production], [emotion/scene]`

1. **Minimal:** `indie folk, fingerpicked acoustic guitar, soft male close-mic vocal, warm and intimate`
2. **Rich:** `indie folk, fingerpicked acoustic guitar, breathy female close-mic vocal, layered harmonies, brushed drums, upright bass, warm tape saturation, small wooden room, wistful autumn evening`
3. **Adventurous:** `indie folk, fingerpicked nylon guitar over a droning banjo, hushed male vocal doubled in fragile harmony, creaking-floorboard rawness, one-take living-room recording, like a letter read aloud in an empty farmhouse`

## Vocabulary bank

| Dimension | Words |
|-----------|-------|
| Instruments | fingerpicked acoustic guitar, nylon-string guitar, banjo, mandolin, upright bass, brushed drums, harmonica, cello, pump organ, glockenspiel |
| Textures | warm, woody, breathy, papery, dusty, fragile, honeyed, tape-saturated, creaking |
| Emotion | wistful, tender, bittersweet, homesick, aching, nostalgic, quietly hopeful, weathered |
| Space/production | close-mic, small wooden room, living-room recording, one-take, raw, natural room reverb, front-porch, unpolished |
| Movement | lilting, swaying, gently rolling, loping, unhurried, breathing, drifting, cantering |

## Lyric blueprint

Verse-heavy storytelling — verses carry the plot, the chorus is a short
refrain that recurs like a memory:

```
[Verse]
[Verse]
[Chorus]
[Verse]
[Chorus]
[Outro]
```

Delivery notes: 7–9 syllables per line, conversational phrasing — concrete
household images (coffee, coats, porch lights), never abstractions. Put
`[harmonies]` on every chorus and echo line-ends in `(parentheses)`; save
`[whispered]` for the outro. No UPPERCASE — this style never belts.

Example chorus:

```
[Chorus] [harmonies]
The river knows the way back home
(way back home)
It carried every stone we've thrown
Come morning we won't walk alone
(walk alone)
```

## Ready-to-run calls

Vibe check (instrumental, 15s):

```json
{
  "prompt": "indie folk, fingerpicked acoustic guitar, warm woody tone, small wooden room, wistful, no vocals",
  "duration": 15,
  "bpm": 106,
  "play": true
}
```

Full song, params pinned from the draft's metadata:

```json
{
  "prompt": "indie folk, fingerpicked acoustic guitar, hushed male close-mic vocal, layered harmonies on the chorus, brushed drums, upright bass, warm tape saturation, living-room recording, bittersweet and quietly hopeful",
  "lyrics": "[Verse]\nCoffee going cold on the sill\nYour coat still hangs where it always will\nDust on the letters you never sent\nI read them slow, I know what they meant\n\n[Verse]\nThe maple out front is turning red\nI rake the yard like you always said\nSome things keep growing when you're gone\nThe garden, the silence, this song\n\n[Chorus] [harmonies]\nThe river knows the way back home\n(way back home)\nIt carried every stone we've thrown\nCome morning we won't walk alone\n(walk alone)\n\n[Chorus] [harmonies]\nThe river knows the way back home\n(way back home)\nIt carried every stone we've thrown\nCome morning we won't walk alone\n\n[Outro] [whispered]\nPorch light on, porch light on\n(porch light on)",
  "bpm": 104,
  "key": "G major",
  "duration": 180,
  "filename": "porch-light",
  "title": "Porch Light",
  "play": true
}
```

Auto mode, when the user wants to be surprised:

```json
{
  "idea": "a homesick indie folk song about driving back to your hometown in October, fingerpicked guitar and quiet harmonies",
  "duration": 180
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Guitar strums instead of fingerpicks | Put `fingerpicked acoustic guitar` immediately after the genre label; add a movement word like `gently rolling` |
| Full pop drum kit stomps in | Swap to `brushed drums` or cut drums from the caption entirely (`just guitar, voice, and upright bass`); avoid energy words like `driving` |
| Vocal sounds big and studio-polished | Stack `hushed`, `close-mic`, `one-take`, `living-room recording` in the caption; keep lyrics free of UPPERCASE |
| Harmonies never show up | Ask three times: `layered harmonies` in the caption, `[harmonies]` on the chorus tag, `(parentheses)` echo lines |
