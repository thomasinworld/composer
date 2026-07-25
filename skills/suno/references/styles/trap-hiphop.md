# Trap and hip-hop

## Sound signature

An 808 that slides, hi-hats subdivided into triplets, and a lot of empty
space. The beat is mostly silence with punctuation. Vocals carry the track
through cadence rather than melody — where the syllables land against the grid
matters more than the notes.

Suno handles trap production well and rap flow inconsistently. Write short,
percussive lines and it holds; write dense multisyllabic bars and it slurs.

## Style field

Base stack:

```
trap, sliding 808 sub bass, triplet hi-hat rolls, sparse dark piano loop,
male baritone rap, ad-libs in the gaps, 140 BPM, menacing
```

Variants:

- **Boom bap** — `boom bap, mid-90s, dusty vinyl-sampled loop, swung MPC drums,
  upright bass, conversational flow, 92 BPM`.
- **Melodic trap** — `melodic trap, auto-tuned sung hook, bell lead, reverbed
  808, 150 BPM, wistful`.
- **Drill** — `UK drill, sliding bass, skippy hi-hats, dark string stab, 142
  BPM, cold`.

## Parameters

| Param | Value | Why |
|-------|-------|-----|
| `model` | `V5` | Best pocket and 808 weight |
| `style_weight` | 0.8 | Trap is defined by production specifics; hold them |
| `weirdness` | 0.4 | A little keeps the beat from being stock |
| `vocal_gender` | `m` | Default; set `f` explicitly when the brief calls for it |
| `negative_tags` | `singing, pop chorus, acoustic guitar` | Stops the drift to pop-rap |

## Lyric blueprint

Sixteen-bar verses are too long for Suno — it loses the thread. Use eight-bar
verses and a four-line hook.

```
[Intro]
Two ad-lib lines

[Hook]
Four short lines, the title in the first and last

[Verse 1]
Eight lines, 4-7 syllables each, end-rhyme every two

[Hook]

[Verse 2]
Eight lines, same cadence

[Hook]

[Outro]
```

Cadence rules:

- Keep syllables per line low and even. Suno's flow follows syllable count more
  than stress.
- Put the rhyme at the line end, every second line. Internal rhyme gets lost.
- Ad-libs go on their own short lines — they render as ad-libs rather than
  being sung into the bar.

## Ready-to-run calls

Beat only, for a writer to rap over:

```json
{
  "style": "trap instrumental, sliding 808 sub bass, triplet hi-hat rolls, sparse dark piano loop, wide reverb, 140 BPM, menacing",
  "title": "Cold Open",
  "instrumental": true,
  "model": "V5",
  "style_weight": 0.8,
  "max_takes": 2
}
```

Full track with hook and verses:

```json
{
  "style": "trap, sliding 808 sub bass, triplet hi-hat rolls, sparse dark piano loop, male baritone rap, ad-libs in the gaps, 140 BPM, menacing",
  "lyrics": "[Intro]\nYeah\nCold open\n\n[Hook]\nCold open, no light\nCame up on a school night\nCold open, no light\nAnd I ain't going back twice\n\n[Verse 1]\nEight on the clock\nNobody talking\nTwo on the block\nBoth of them watching\nCame with a plan\nLeft with a habit\nAsked for a hand\nLearned how to grab it\n\n[Hook]\n\n[Verse 2]\nMoney don't sleep\nNeither do I\nCounting it deep\nWatching the sky\nBrother said wait\nBrother was right\nBrother was late\nI was on time\n\n[Hook]\n\n[Outro]\nCold open",
  "title": "Cold Open",
  "model": "V5",
  "vocal_gender": "m",
  "negative_tags": "singing, pop chorus, acoustic guitar",
  "style_weight": 0.8,
  "weirdness": 0.4
}
```

Melodic flip of a take:

```json
{
  "clip_id": "REPLACE_WITH_CLIP_ID",
  "continue_at": 45,
  "style": "melodic trap, auto-tuned sung hook, bell lead, reverbed 808, 150 BPM, wistful",
  "lyrics": "[Hook]\nStayed up counting on a feeling\nCame down looking at the ceiling\nStayed up counting on a feeling\nAnd it left",
  "title": "Cold Open (Melodic)",
  "model": "V5"
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Rap turns into singing | `negative_tags: singing, melodic vocal`; add `spoken cadence, rapped` to the style. |
| Flow slurs and rushes | Lines are too long. Cut to 5-6 syllables and even them out. |
| 808 is thin | `sliding 808 sub bass, heavy low end` early in the stack; avoid `lo-fi`. |
| Beat too busy | Add `sparse mix, lots of space`; remove instrument tags rather than adding more. |
| Hi-hats sound like a drum machine demo | `triplet hi-hat rolls, swung hats` and drop `programmed` from the stack. |
| Verses lose the thread after 8 bars | They will. Keep verses at eight lines and extend instead. |
