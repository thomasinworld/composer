# Rock / Grunge — ACE-Step style pack

## Sound signature

A wall of fuzzed-out power chords over loose, hard-hit live drums, with a
raspy vocal that mumbles through the verse and tears open in the chorus —
90s alt/garage energy, mixed murky on purpose. The model produces the
distorted-guitar-plus-live-drums core reliably, but left unguided it flattens
the quiet-verse/loud-chorus dynamic into one continuous loud, and it drifts
toward polished modern radio rock — you must demand rawness and the dynamic
contrast explicitly, in both caption and lyric tags.

## Parameters

| Setting | Guidance |
|---------|----------|
| bpm | 100–160 total range; **116–132 sweet spot** (mid-tempo stomp). 100–110 for sludgy brooders, 140–160 for punk-adjacent ragers |
| Keys/mode | E minor, D minor, F# minor, A minor — minor keys only; E minor reads most "drop-tuned" |
| Duration | 15s vibe check → **160–220s finals** (two verse-chorus cycles + solo + last chorus) |
| Vocals | Vocal-led: raspy male lead is the default read; verses low and slurred, choruses belted. Instrumentals work as `garage rock jam, no vocals` |

## Caption formula

`90s grunge, [distorted guitar descriptor], [live drums descriptor], growling bass, [raspy vocal descriptor], [quiet-verse/loud-chorus phrase], [raw production words], [emotion]`

1. **Minimal:** `90s grunge, distorted electric guitars, loose live drums, raspy male vocal, raw`
2. **Rich:** `90s grunge, fuzzed-out power chords, loose cymbal-heavy live drums, growling bass, raspy male vocal, quiet brooding verses exploding into a wall-of-distortion chorus, murky garage recording, restless and disaffected`
3. **Adventurous:** `90s grunge, detuned sludgy guitars swimming in feedback, live drums pounded in a concrete basement, strained raspy vocal cracking at the top of its range, whisper-quiet verses that detonate without warning, tape-saturated and blown-out, like rage rehearsed in a rented storage unit`

## Vocabulary bank

| Dimension | Words |
|-----------|-------|
| Instruments | distorted electric guitar, fuzzed-out power chords, detuned rhythm guitar, growling bass, loose live drums, crashing cymbals, feedback squall, wah lead guitar |
| Textures | fuzzy, sludgy, murky, gritty, blown-out, abrasive, jagged, grimy, thick |
| Emotion | disaffected, seething, restless, brooding, bitter, defiant, cathartic, numb |
| Space/production | garage recording, concrete basement, raw, tape-saturated, roomy drums, cranked amp, live-off-the-floor, unpolished |
| Movement | churning, grinding, lurching, stomping, surging, dropping out, erupting, dragging |

## Lyric blueprint

Two verse-chorus cycles, a solo, then a bridge that strips back down before
the final blowout:

```
[Verse]
[Chorus]
[Verse]
[Chorus]
[Guitar Solo]
[Bridge]
[Chorus]
[Outro]
```

Delivery notes: verses 6–8 syllables, low and slurred — tag them
`[raspy vocal]`, never UPPERCASE. Choruses are 2–4 short repeated phrases in
UPPERCASE with `[powerful belting]`; stretch the hook vowel (`I'm wearing
thiiin`). Tag the bridge `[whispered]` or `[spoken word]` to reset the
dynamic before the last chorus. Lyrics should be blunt and concrete —
resentment, static, broken things — never poetic abstractions.

Example chorus:

```
[Chorus] [powerful belting]
COME UNDONE, I'M COMING UNDONE
(undone)
YOU BUILT THE WALL, I WAS THE ONE
Weeearing thiiin, wearing thin
(wearing thin)
```

## Ready-to-run calls

Vibe check (instrumental, 15s):

```json
{
  "prompt": "90s grunge, fuzzed-out power chords, loose live drums, growling bass, quiet verse exploding into a loud chorus, murky garage recording, no vocals",
  "duration": 15,
  "bpm": 124,
  "play": true
}
```

Full song, params pinned from the draft's metadata:

```json
{
  "prompt": "90s grunge, fuzzed-out power chords, loose cymbal-heavy live drums, growling bass, raspy male vocal, quiet brooding verses exploding into a wall-of-distortion chorus, murky garage recording, seething and disaffected",
  "lyrics": "[Verse] [raspy vocal]\nAnother sun through dirty glass\nI punch the clock, I let it pass\nThe static's all I ever hear\nBeen chewing on the same old year\n\n[Chorus] [powerful belting]\nCOME UNDONE, I'M COMING UNDONE\n(undone)\nYOU BUILT THE WALL, I WAS THE ONE\nWeeearing thiiin, wearing thin\n(wearing thin)\n\n[Verse] [raspy vocal]\nYour promises are wet cement\nI signed my name, the money went\nI keep the pieces in a drawer\nDon't even know what they were for\n\n[Chorus] [powerful belting]\nCOME UNDONE, I'M COMING UNDONE\n(undone)\nYOU BUILT THE WALL, I WAS THE ONE\nWeeearing thiiin, wearing thin\n(wearing thin)\n\n[Guitar Solo]\n\n[Bridge] [whispered]\nQuiet now, quiet now\nThe wire hums, I don't know how\n\n[Chorus] [powerful belting]\nCOME UNDONE, I'M COMING UNDONE\n(undone)\nWeeearing thiiin, wearing thin\n\n[Outro]\n[inst]",
  "bpm": 124,
  "key": "E minor",
  "duration": 200,
  "filename": "coming-undone",
  "title": "Coming Undone",
  "play": true
}
```

Auto mode, when the user wants to be surprised:

```json
{
  "idea": "a seething 90s grunge anthem about quitting a dead-end job, quiet bitter verses that explode into a screamed chorus over fuzzed-out guitars",
  "duration": 190
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Sounds like polished modern radio rock | Anchor the era: `90s grunge` first, then stack `raw`, `murky garage recording`, `tape-saturated`; cut words like `epic`, `anthemic`, `polished` |
| Quiet-loud dynamic flattens into one loud wall | Ask three ways: a caption phrase (`quiet brooding verses exploding into a wall-of-distortion chorus`), `[raspy vocal]` on verses, UPPERCASE + `[powerful belting]` on choruses only |
| Drifts bright / pop-punk bouncy | Pin a minor `key` param (E minor), keep bpm ≤ 132, swap `catchy`/`upbeat` for `sludgy`, `brooding`, `dragging` |
| Vocal comes out clean and pretty | Put `raspy male vocal` in the caption AND `[raspy vocal]` on every verse; add `strained`, `cracking` as vocal texture words |
