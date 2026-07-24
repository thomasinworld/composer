# Trap / Hip Hop — ACE-Step style pack

## Sound signature

Modern trap: booming 808 bass with pitch glides, rolling triplet hi-hats, a
snappy snare on the half-time backbeat, and a dark two-bar piano or bell loop
on top — menacing, swaggering, trunk-rattling. ACE-Step lands the 808 + hats +
loop trio reliably when all three are named, but left vague it slides toward
boom bap or generic pop-rap, and vocals default to *singing* unless every
verse is tagged `[spoken word]` — rap delivery must be forced, never assumed.

## Parameters

| Setting  | Value |
|----------|-------|
| bpm      | 130–160, sweet spot ~140 — half-time feel, so the snare lands at 70ish |
| Keys     | Minor only: `C# minor`, `F minor`, `G minor`, `A minor` |
| Duration | 15s vibe check → 150–210s final |
| Vocals   | Vocal-first: `male rap vocal, confident flow` in caption, `[spoken word]` verses, ad-libs in `(parentheses)` |

## Caption formula

`trap, <808 descriptor>, <hi-hat descriptor>, <dark loop element>, <vocal descriptor if rapped>, <emotion/scene>, <production>`

Minimal:

```
trap, booming 808 bass, rolling hi-hats, dark piano loop, hard-hitting
```

Rich:

```
trap, booming 808 bass with glide, rolling triplet hi-hats, dark minor-key bell loop, snappy snare, male rap vocal with confident flow, menacing late-night energy, trunk-rattling modern trap production
```

Adventurous:

```
trap, 808s sliding like black ice, hi-hats stuttering into triplet rolls, a detuned music-box loop from a horror film, sparse and cavernous, paranoid 3am parking-garage energy, distorted sub, icy and ruthless
```

## Vocabulary bank

| Dimension | Words that pull toward trap |
|-----------|------------------------------|
| Instruments | booming 808 bass, rolling hi-hats, triplet hi-hat rolls, snappy snare, dark piano loop, detuned bells, eerie synth lead, rimshot clicks, sub-bass, sparse strings |
| Textures | gritty, icy, murky, distorted, boomy, metallic, hollow, saturated, punchy |
| Emotion | menacing, cold, defiant, hungry, paranoid, triumphant, ruthless, swaggering |
| Space/production | trunk-rattling, tight low end, dark and spacious, club-ready, modern trap production, cavernous, clean top end, hard-hitting mix |
| Movement | rolling, gliding, stuttering, bouncing, lurching, snapping, relentless, half-time |

## Lyric blueprint

Hook first — trap leads with the chorus, then loops it hard:

`[Intro]` → `[Chorus]` → `[Verse]` → `[Chorus]` → `[Verse]` → `[Chorus]` → `[Outro]`

Delivery notes: tag every verse `[spoken word]` or the model sings it. Verses
sit at the dense end of the syllable rule — 9–10 per line, kept consistent, so
the flow locks to the hats. The hook goes shorter (6–8 syllables), chant-like,
repeating one phrase. Ad-libs in `(parentheses)` at line ends read as a second
background voice — use them every line or two in verses, sparingly in hooks.
UPPERCASE a punch word where the 808 should hit.

```
[Verse]
[spoken word]
Middle of the night still countin up (still up)
Every door was locked so I built my own (facts)
They was sleepin on me now they WIDE awake (woo)
Took the long way here but I never slowed (never)
Cold world taught me how to keep it froze (icy)
```

## Ready-to-run calls

Vibe check — 15s instrumental draft with `generate_song`:

```json
{
  "prompt": "trap, booming 808 bass with glide, rolling triplet hi-hats, dark minor-key piano loop, menacing, hard-hitting",
  "duration": 15,
  "play": true
}
```

Full track with rapped verses — bpm/key pinned from the draft's metadata:

```json
{
  "prompt": "trap, booming 808 bass with glide, rolling triplet hi-hats, snappy snare, dark bell loop, male rap vocal with confident flow, menacing late-night energy, trunk-rattling modern trap production",
  "lyrics": "[Intro]\n(yeah) (woo)\n\n[Chorus]\nBuilt it up from NOTHING (nothing)\nNow the whole team eatin (eatin)\nBuilt it up from NOTHING (nothing)\nThey can't say we didn't (nah)\n\n[Verse]\n[spoken word]\nMiddle of the night still countin up (still up)\nEvery door was locked so I built my own (facts)\nThey was sleepin on me now they WIDE awake (woo)\nTook the long way here but I never slowed (never)\n\n[Chorus]\nBuilt it up from NOTHING (nothing)\nNow the whole team eatin (eatin)\nBuilt it up from NOTHING (nothing)\nThey can't say we didn't (nah)\n\n[Outro]\n(yeah) built it up (woo)",
  "duration": 165,
  "bpm": 140,
  "key": "C# minor",
  "thinking": true,
  "filename": "from-nothing",
  "title": "From Nothing",
  "play": true
}
```

Auto mode — when the user wants the model to write the bars:

```json
{
  "idea": "a hard menacing trap anthem with booming gliding 808s, rolling triplet hi-hats and a dark bell loop, rapped verses about grinding from nothing with ad-libs",
  "duration": 150,
  "play": true
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Comes out boom bap / lofi hip hop | Put `trap` first; add `modern trap production`, `booming 808s`, `triplet hi-hat rolls`; keep `jazzy`, `vinyl`, `laid-back` out of the caption |
| Verses get sung instead of rapped | Tag every verse `[spoken word]`; add `male rap vocal, confident flow` to the caption; keep verse lines dense and even at 9–10 syllables |
| 808s thin, no glide or knock | Say `booming 808 bass with glide, trunk-rattling sub`; cut any competing bass word (`bassline`, `synth bass`) so the 808 owns the low end |
| Feels frantic double-time, not half-time | Pin `bpm: 140` and add `half-time feel, laid-back bounce`; swap `relentless` for `lurching` or `bouncing` |
