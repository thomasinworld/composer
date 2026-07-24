# Jazz & Soul — ACE-Step style pack

## Sound signature

Smoky-bar small-combo music: swung ride cymbal, walking upright bass, warm
Rhodes or piano voicing extended chords, horn stabs answering a raspy,
run-heavy soul vocal. The model nails the laid-back swing feel and Rhodes/bass
warmth when you name them explicitly, but left to defaults it drifts toward
straight-eighth pop drums, plain triads, and a smooth-jazz sax wash — so the
caption has to spell out swing, brushes, and *which* horn you want.

## Parameters

| Setting | Recommendation |
|---------|----------------|
| BPM | 60–120 total range; **66–76** for brushed ballads, **88–100** sweet spot for mid-tempo soul swing |
| Keys | Flat minors for torch songs (`F minor`, `Bb minor`, `D minor`); `Eb major` / `Ab major` for warm horn-friendly soul |
| Duration | 15s vibe-check drafts; 150–210s finals (leave room for a `[Piano Interlude]`) |
| Vocals | Vocal-leaning: raspy or velvet lead with expressive runs; piano-trio instrumental also lands well |

## Caption formula

`<jazz/soul genre label>, <vocal descriptor or lead instrument>, <2–3 rhythm-section instruments with feel words>, <emotion>, <smoky scene/space>, <era or production>`

1. Minimal — `soul jazz, swung ride cymbal, walking upright bass, warm Rhodes, late-night bar`
2. Rich — `soulful jazz ballad, female raspy vocal with expressive runs, brushed drums, walking upright bass, warm Rhodes chords, muted trumpet answering each phrase, smoky basement bar, intimate, tape-saturated`
3. Adventurous — `spiritual soul jazz, modal Rhodes swirling, loose swung drums behind the beat, upright bass drone, horn section rising like smoke, ecstatic and mournful at once, live room bleed, sounds like a séance in a supper club`

## Vocabulary bank

| Dimension | Words that pull toward this style |
|-----------|-----------------------------------|
| Instruments | upright bass, Rhodes, brushed drums, swung ride cymbal, muted trumpet, tenor sax, horn stabs, Hammond organ, hollow-body guitar |
| Textures | warm, smoky, woody, buttery, dusty, husky, velvet, mellow |
| Emotion | yearning, bittersweet, sultry, wistful, tender, aching, defiant, slow-burning |
| Space/production | smoky basement bar, dim stage, live room bleed, close-mic'd vocal, tape-saturated, vintage, intimate, small combo |
| Movement | swung, walking, laid-back, behind the beat, simmering, swaying, loping, call-and-response |

## Lyric blueprint

Skeleton: `[Intro]` → `[Verse]` → `[Chorus]` → `[Verse]` → `[Chorus]` →
`[Piano Interlude]` → `[Bridge]` → `[Chorus]` → `[Outro]`.

Delivery notes: 6–9 syllables per line and leave air after phrases — the
horns answer in the gaps. Vowel extension is your melisma control
(`aloooone` triggers a run). `(parentheses)` = backing harmonies echoing the
hook; `[ad-lib]` on the `[Outro]` for scatted fills; save UPPERCASE +
`[powerful belting]` for the final chorus only, and pair `[raspy vocal]` or
`[harmonies]` earlier.

Example chorus:

```
[Chorus] [harmonies]
Pour me somethin' slow tonight (slow tonight)
Let the trumpet talk for me
Ooooh, I'm puttin' out this fire (out this fire)
One ember at a tiiime
```

## Ready-to-run calls

15-second instrumental vibe check:

```json
{
  "prompt": "smoky soul jazz, swung ride cymbal, walking upright bass, warm Rhodes chords, muted trumpet, dim bar after midnight, instrumental, no vocals",
  "duration": 15,
  "play": true
}
```

Full ballad with lyrics, params pinned from the draft's metadata:

```json
{
  "prompt": "soulful jazz ballad, female raspy vocal with expressive runs, brushed drums, walking upright bass, warm Rhodes, muted trumpet answering each phrase, smoky basement bar, intimate, tape-saturated",
  "lyrics": "[Verse]\nLast call bleeds through the velvet dark\nOne more glass, one more slow song\nThe bassline walks me to your ghost\nMmm, I have stayed too long\n\n[Chorus] [harmonies]\nPour me somethin' slow tonight (slow tonight)\nLet the trumpet talk for me\nOoooh, I'm puttin' out this fire (out this fire)\nOne ember at a tiiime\n\n[Piano Interlude]\n\n[Chorus] [powerful belting]\nPour me somethin' SLOW tonight (slow tonight)\nLet the trumpet talk for me\nOoooh, I'm puttin' out this fire (out this fire)\nOne ember at a tiiime\n\n[Outro] [ad-lib]\nSlow tonight... mmm... slow tonight",
  "bpm": 70,
  "key": "F minor",
  "duration": 180,
  "vocal_language": "en",
  "filename": "smoke-and-honey",
  "title": "Smoke and Honey"
}
```

Auto mode, when the user wants the model to write the song:

```json
{
  "idea": "a late-night soul-jazz torch song about closing time at a basement bar, husky vocal with long runs, horns answering every line",
  "duration": 150
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Drums go straight/pop instead of swinging | Put `swung ride cymbal` or `brushed drums` in the first few caption slots and pin `bpm` below 100 — swing collapses at pop tempos |
| Chords sound like plain pop triads | Name the harmony carriers: `warm Rhodes chords`, `extended jazz harmony`, `Hammond organ`; drop any bright-synth words |
| Horns smear into a smooth-jazz wash | Ask for a specific horn with a role — `muted trumpet answering each phrase`, `horn stabs` — instead of `saxophone` alone |
| Vocal too clean and modern | Add `raspy vocal with expressive runs` to the caption, `[raspy vocal]`/`[ad-lib]` tags in lyrics, and stretch vowels (`tiiime`) to force runs |
