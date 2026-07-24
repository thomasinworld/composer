# R&B — ACE-Step style pack

## Sound signature

Modern R&B slow jam: a silky lead vocal floating in falsetto over lush Rhodes
or electric-piano chords, warm sub-bass, and sparse trap-tinged drums —
snaps, soft 808s, hats that roll then vanish. ACE-Step renders the keys/bass
bed and the smooth lead convincingly; its failure directions are letting the
drums harden into a busy trap banger, flattening the vocal into generic pop
belting, and skipping ad-libs/background vocals unless you write them in.

## Parameters

| Setting | Value |
|---------|-------|
| BPM | 60–100; sweet spot **68–80** for slow jams, 85–95 for a mid-tempo bounce. Pin it — unpinned drafts creep faster |
| Keys/mode | Flat keys voiced with 7ths/9ths: `Eb major`, `Ab major`, `F minor`, `C# minor`, `F# minor` |
| Duration | 15s vibe check → 150–240s final; verse/chorus/bridge structure earns full length |
| Vocals | Vocal-first style — silky falsetto lead, `[harmonies]` stacks, `(parentheses)` ad-libs are the genre's signature |

## Caption formula

`smooth R&B slow jam, <vocal descriptor> male/female vocal with <harmony/ad-lib descriptor>, <keys instrument> chords, sparse trap-tinged drums, <bass descriptor>, <scene vibe>[, <production word>]`

Minimal:

```
smooth R&B slow jam, silky falsetto male vocal, lush Rhodes chords, sparse trap-tinged drums
```

Rich:

```
smooth R&B slow jam, silky falsetto male vocal with stacked harmonies and soft ad-libs, lush Rhodes chords, warm sub-bass, sparse trap-tinged drums with finger snaps, late night bedroom vibe, polished intimate mix
```

Adventurous:

```
smooth R&B slow jam, breathy falsetto gliding over velvet stacked harmonies, glassy electric piano and reversed vocal wisps, simmering sub-bass, hats that flicker and disappear, like city lights through a rain-streaked windshield at 2am, glossy but intimate
```

## Vocabulary bank

| Row | Words |
|-----|-------|
| Instruments | Rhodes, electric piano, lush synth pads, warm sub-bass, soft 808s, snap snare, sparse trap hi-hats, muted electric guitar licks, finger snaps |
| Textures | silky, velvety, breathy, airy, glassy, plush, smooth, honeyed, warm |
| Emotion | sensual, tender, yearning, intimate, sultry, wistful, devoted, moody |
| Space/production | polished, intimate, close-mic vocal, wide stereo, soft reverb, glossy, bedroom studio, clean low end |
| Movement | gliding, swaying, half-time, laid-back, pocketed, simmering, unhurried, rolling |

## Lyric blueprint

Skeleton: `[Intro]` (hummed or ad-lib) → `[Verse]` → `[Pre-Chorus]` →
`[Chorus]` → `[Verse]` → `[Chorus]` → `[Bridge]` → `[Outro]` (ad-libs over
the chorus chords).

Delivery notes: 6–8 syllables per line, conversational and second-person
("you/we"), intimate not anthemic. Put `[falsetto]` on the chorus and
`[harmonies]` on the bridge; write `(parentheses)` echo lines after lead
lines — that is how ad-libs and background vocals actually render. Stretch
vowels for melisma on line ends: `staaay`, `looow`. UPPERCASE only for one
peak line in the bridge, if at all.

Example chorus:

```
[Chorus] [falsetto]
Stay a little longer (a little longer)
Phone face-down, lights low (lights looow)
We don't need no music (no, no)
Your heartbeat keeps the tempo (yeah, yeah)
```

## Ready-to-run calls

15-second vibe check (`generate_song`):

```json
{
  "prompt": "smooth R&B slow jam, lush Rhodes chords, warm sub-bass, sparse trap-tinged drums with finger snaps, late night vibe, instrumental",
  "duration": 15,
  "play": true
}
```

Full render with lyrics, params pinned from the draft (`generate_song`):

```json
{
  "prompt": "smooth R&B slow jam, silky falsetto male vocal with stacked harmonies and soft ad-libs, lush Rhodes chords, warm sub-bass, sparse trap-tinged drums with finger snaps, late night bedroom vibe, polished intimate mix",
  "lyrics": "[Intro] [ad-lib]\nMmm, yeah (yeah)\n\n[Verse]\nCandle burning slow tonight\nYour name in the smoke and light\nEvery word you don't say\nPulls me closer anyway\n\n[Chorus] [falsetto]\nStay a little longer (a little longer)\nPhone face-down, lights low (lights looow)\nWe don't need no music (no, no)\nYour heartbeat keeps the tempo (yeah, yeah)\n\n[Bridge] [harmonies]\nIf the morning never comes (never comes)\nI'd be fine right where we are\n\n[Outro] [ad-lib]\nStaaay, oh (stay with me, yeah)",
  "bpm": 72,
  "key": "Eb major",
  "duration": 200,
  "filename": "stay-a-little-longer",
  "title": "Stay a Little Longer",
  "play": true
}
```

Surprise-me (`generate_song_auto`):

```json
{
  "idea": "a silky modern R&B slow jam about staying in on a rainy night, falsetto hooks with stacked harmonies and ad-libs over lush keys and sparse trap drums",
  "duration": 180,
  "play": true
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Drums harden into a busy trap banger | Keep `slow jam` and `sparse` in the caption, soften `trap` to `trap-tinged`, and pin `bpm` at or below 80 |
| Lead vocal turns into generic pop belting | Say `silky falsetto` in the caption AND tag `[falsetto]` on the chorus; never write `powerful` in an R&B caption |
| No ad-libs or background vocals render | Write them literally as `(parentheses)` lines after lead lines — caption words like "ad-libs" alone rarely produce them |
| Low end muddy under lush keys + sub | Add `clean low end, spacious mix`; cut the pad layers to one keys instrument plus sub-bass |
