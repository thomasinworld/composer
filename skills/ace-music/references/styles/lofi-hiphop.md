# Lofi Hip Hop — ACE-Step style pack

## Sound signature

Dusty boom bap drums slouching under jazzy 7th-chord loops — Rhodes, tack
piano, or muted guitar — buried in vinyl crackle, tape wobble, and
rain-on-the-window ambience. ACE-Step nails the drum swing and dust layer
almost every time; its failure directions are drifting into clean smooth-jazz
noodling, rendering hi-hats too crisp and modern, or sneaking chopped vocal
samples into what should be a pure instrumental.

## Parameters

| Setting | Value |
|---------|-------|
| BPM | 70–90; sweet spot **76–84**. Below 72 turns sluggish, above 88 loses the slouch |
| Keys/mode | Minor, or major voiced with 7ths/9ths: `D minor`, `A minor`, `F major`, `Bb major` |
| Duration | 15s vibe check → 90–180s final; a loop rarely earns more than ~3 minutes |
| Vocals | Instrumental-leaning — omit `lyrics` AND end the caption with `instrumental` |

## Caption formula

`lofi hip hop, <drum descriptor> boom bap drums, <keys instrument> playing jazzy 7th chords, <dust texture>, <scene/weather vibe>[, <production word>], instrumental`

Minimal:

```
lofi hip hop, dusty boom bap drums, jazzy Rhodes 7th chords, vinyl crackle, instrumental
```

Rich:

```
lofi hip hop, laid-back boom bap drums with soft swung hats, warm jazzy 7th chords on Rhodes, muted upright bass, vinyl crackle and tape wobble, rainy cafe at dusk, intimate lo-fi mix, instrumental
```

Adventurous:

```
lofi hip hop, shuffling dusty boom bap, detuned tack piano drifting through wistful 7ths, reversed guitar wisps, rain against the window, a distant train horn, tape-saturated and wobbling, like a half-remembered Sunday afternoon, instrumental
```

## Vocabulary bank

| Row | Words |
|-----|-------|
| Instruments | Rhodes, tack piano, muted trumpet, upright bass, nylon guitar, mellow sax, kalimba, brushed snare, swung hi-hats |
| Textures | dusty, warm, vinyl crackle, tape hiss, tape wobble, muffled, hazy, saturated, detuned |
| Emotion | nostalgic, cozy, wistful, sleepy, bittersweet, contented, daydreaming, homesick |
| Space/production | lo-fi, intimate, small room, cafe ambience, rain outside, low-passed, narrow stereo, softly compressed |
| Movement | laid-back, shuffling, swaying, head-nodding, unhurried, looping, drifting, lazy swing |

## Lyric blueprint

Usually instrumental — omit `lyrics` entirely. If the user insists on a
voice, keep it to one sparse `[spoken word]` or `[whispered]` verse (6–8
syllables per line) sandwiched between `[inst]` passages, and add `soft
distant vocal` to the caption so the voice sits behind the beat, not on top.

## Ready-to-run calls

15-second vibe check (`generate_song`):

```json
{
  "prompt": "lofi hip hop, dusty boom bap drums, jazzy Rhodes 7th chords, vinyl crackle, rainy cafe vibe, instrumental",
  "duration": 15,
  "play": true
}
```

Full render with params pinned from the draft (`generate_song`):

```json
{
  "prompt": "lofi hip hop, laid-back boom bap drums with soft swung hats, warm jazzy 7th chords on Rhodes, muted upright bass, vinyl crackle and tape wobble, rainy cafe at dusk, intimate lo-fi mix, instrumental",
  "bpm": 78,
  "key": "D minor",
  "duration": 150,
  "filename": "rainy-cafe-loop",
  "title": "Rainy Cafe Loop",
  "play": true
}
```

Surprise-me (`generate_song_auto`):

```json
{
  "idea": "cozy instrumental lofi study beat for a rainy Sunday morning, jazzy keys over dusty drums, vinyl warmth",
  "duration": 120,
  "play": true
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Hi-hats come out crisp and modern-trap | Say `boom bap` explicitly, add `dusty`; never write `crisp` in a lofi caption — that word pulls toward trap |
| Drifts into busy smooth-jazz solos | Keep `lofi hip hop` as the very first words; add `simple looping chords, no solos`; cut the instrument list to keys + bass |
| Mix too clean and polished | Stack two dust words (`vinyl crackle` plus `tape hiss` or `tape wobble`) and add `lo-fi, muffled` |
| Chopped vocal samples sneak in | End the caption with `instrumental, no vocals` — omitting `lyrics` alone doesn't always suppress them |
