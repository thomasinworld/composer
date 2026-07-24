# Hyperpop — ACE-Step style pack

## Sound signature

Maximalist glitch-pop: pitched-up sugary vocals over screaming supersaws,
bitcrushed drums, and sudden whiplash switch-ups — chaotic-cute, glossy and
clipping at the same time. The model nails the supersaw + autotune + glitter
aesthetic when the caption is dense with texture words, but left to itself it
drifts toward generic EDM: you must explicitly ask for the distortion, the
pitch-shifted vocal, and the abrupt structure, or you'll get a polite dance track.

## Parameters

| Setting | Recommendation |
|---------|----------------|
| bpm | 140–170; sweet spot **158–165** (drops often read as halftime ~80) |
| Keys | Bright majors for cute chaos: `A major`, `E major`, `B major`; `F# minor` or `C# minor` for the darker digicore lean |
| Duration | Finals **60–150s** — the style thrives short; over ~180s the chaos flattens into loops. Drafts 15s as usual |
| Vocals | Vocal-forward. Always name the voice in the caption (`pitched-up cute female vocal, heavy autotune`) — without it the model defaults to a plain pop vocal |

## Caption formula

`hyperpop, <pitched-up vocal descriptor>, <lead synth>, <glitch/distortion texture>, <emotion>, <switch-up/movement cue>, <production sheen>`

1. **Minimal:** `hyperpop, pitched-up female vocal, supersaw leads, bubbly and chaotic`
2. **Rich:** `hyperpop, pitched-up cute female vocal with heavy autotune, screaming supersaw stacks, bitcrushed punchy drums, sugary manic energy, sudden switch-ups, glossy digital production`
3. **Adventurous:** `hyperpop, chipmunked vocal chops, detuned supersaw wall, bitcrushed 808s and clipping snares, glitter-coated distortion, sounds like a candy factory exploding inside a computer, jittery stuttering edits, euphoric then abruptly tender`

The adventurous tier leans on the model's metaphor handling — one vivid image
("candy factory exploding inside a computer") does more than three extra
instrument names. Keep `hyperpop` as the first word in all tiers.

## Vocabulary bank

| Dimension | Words |
|-----------|-------|
| Instruments | supersaws, detuned saw stacks, bitcrushed 808s, clipping snares, vocal chops, FM bells, pitch-bent leads, rubbery sub-bass, laser zaps |
| Textures | bitcrushed, glitchy, sugary, plasticky, crunchy, shimmering, distorted, chrome-plated, squeaky |
| Emotion | manic, euphoric, chaotic-cute, giddy, overstimulated, bratty, tender-under-the-noise, lovesick |
| Space/production | glossy, hyper-compressed, in-your-face, clipping, wide stereo smear, phone-speaker lo-fi, ultra-polished yet raw |
| Movement | stuttering, whiplash switch-ups, sudden drops, jittery, sputtering, careening, half-time collapse, sprinting |

## Lyric blueprint

Vocal style. Short-attention-span structure — hit the chorus inside 30
seconds, keep every section brief, and force the switch-ups with dense
structure tags:

```
[Intro]
[Verse]
[Chorus]
[Drop]
[Verse]
[Chorus]
[Breakdown]
[Chorus]
[Outro]
```

Delivery notes: **6–8 syllables per line**, shorter than most genres — punchy
fragments beat full sentences. UPPERCASE the shouted hooks, use
`(parentheses)` for stuttered background yelps, `[falsetto]` on choruses to
push the pitched-up read, `[spoken word]` for deadpan bratty verses. Vowel
extension (`looouder`) sells the autotune warble. Leave the [Drop] and
[Breakdown] tags with no lyric lines under them — the model fills them
instrumentally.

Example chorus:

```
[Chorus] [falsetto]
Sugar crash, static heart (heart, heart)
Pixel tears in bubblegum rain
TURN IT UP TILL THE SPEAKERS SPARK
Love me looouder, break my brain (br-br-brain)
```

## Ready-to-run calls

Vibe check (instrumental, 15s):

```json
{
  "prompt": "hyperpop, screaming supersaw stacks, bitcrushed punchy drums, sugary manic energy, sudden switch-ups, glossy digital production, instrumental, no vocals",
  "duration": 15,
  "bpm": 160
}
```

Full song with lyrics, pinned params:

```json
{
  "prompt": "hyperpop, pitched-up cute female vocal with heavy autotune, detuned supersaw wall, bitcrushed 808s and clipping snares, chaotic-cute euphoria, whiplash switch-ups, glossy hyper-compressed production",
  "lyrics": "[Intro]\n(hey, hey, h-h-hey)\n\n[Verse] [spoken word]\nCandy static on my screen\nYou glitch me out, you know what I mean\n\n[Chorus] [falsetto]\nSugar crash, static heart (heart, heart)\nPixel tears in bubblegum rain\nTURN IT UP TILL THE SPEAKERS SPARK\nLove me looouder, break my brain\n\n[Drop]\n\n[Chorus] [falsetto] [harmonies]\nSugar crash, static heart (heart, heart)\nLove me looouder, break my brain (br-br-brain)\n\n[Outro]\n(hey, hey, h-h-hey)",
  "duration": 95,
  "bpm": 160,
  "key": "A major",
  "title": "Sugar Crash Static",
  "filename": "sugar-crash-static",
  "play": true
}
```

Auto mode:

```json
{
  "idea": "chaotic-cute hyperpop about a crush that feels like a computer virus, pitched-up vocals, supersaws, sudden switch-ups",
  "duration": 90,
  "play": true
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Comes out as generic EDM/festival pop | `hyperpop` must be word one; add at least two glitch words (`bitcrushed`, `stuttering`) and a distortion word (`clipping`) |
| Vocals sound like normal pop, not pitched-up | Stack the descriptor: `pitched-up cute female vocal with heavy autotune` in caption AND `[falsetto]` on the chorus tags |
| Too clean — the chaos got polished away | Swap `glossy digital production` for `clipping, distorted, phone-speaker lo-fi`; drop `polished` entirely |
| One loop for 3 minutes, no switch-ups | Cut duration to 60–120s, densify structure tags ([Drop]/[Breakdown] with empty bodies), add `whiplash switch-ups, sudden drops` to caption |
