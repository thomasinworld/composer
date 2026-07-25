# Pop anthem

## Sound signature

Everything serves the chorus. Verses are sparse — often just a beat and a
keyboard — so the chorus can arrive as a wall. Vocals are close, dry, and
loud. The hook is short enough to remember after one listen and repeated
enough that you can't avoid it.

This is the genre where lyric craft matters most, because there's nowhere for
a bad line to hide.

## Style field

Base stack:

```
modern pop anthem, sparse verse production, stacked harmony chorus,
punchy programmed drums, bright piano, clear female vocal, 120 BPM,
euphoric and defiant
```

Variants:

- **Stadium** — `wide stereo guitars`, `gang vocal chorus`, `four-on-the-floor
  kick`, 128 BPM.
- **Dark pop** — `minor key`, `distorted 808`, `whispered verse vocal`,
  `sparse mix`, 100 BPM.
- **Y2K revival** — `2001`, `glossy synth stabs`, `talkbox ad-libs`,
  `programmed LinnDrum`, 105 BPM.

## Parameters

| Param | Value | Why |
|-------|-------|-----|
| `model` | `V5_5` | Vocal realism is the whole product here |
| `style_weight` | 0.65 | Leave room for musicality; a rigid pop render sounds robotic |
| `weirdness` | 0.3 | Anthems are conventional by design |
| `negative_tags` | `lo-fi, muddy mix, spoken word` | Pop must sound expensive |

## Lyric blueprint

Verse–prechorus–chorus, and the prechorus is non-negotiable — it's the ramp.

```
[Verse 1]
Four lines, 8-10 syllables, one specific scene

[Pre-Chorus]
Two lines, shorter, rising

[Chorus]
Title line
One line that answers it
Title line
One line that lands harder

[Verse 2]
Same shape, the situation has moved

[Pre-Chorus]

[Chorus]

[Bridge]
Four lines, perspective flips

[Chorus]

[Outro]
```

The chorus lines must be *shorter* than the verse lines. That contrast is what
Suno converts into lift.

## Ready-to-run calls

Topline draft, quick:

```json
{
  "idea": "a defiant pop anthem about leaving a job that broke you, big singalong chorus, female vocal",
  "model": "V5_5",
  "max_takes": 2
}
```

Full custom anthem:

```json
{
  "style": "modern pop anthem, sparse verse production, stacked harmony chorus, punchy programmed drums, bright piano, clear female vocal, 120 BPM, euphoric and defiant",
  "lyrics": "[Verse 1]\nI kept the badge inside a drawer\nLike it was proof of something more\nFive years of learning how to shrink\nTo fit a room that wouldn't think\n\n[Pre-Chorus]\nAnd every morning got a little louder\nUntil I couldn't hear myself at all\n\n[Chorus]\nI'm not going back\nNot for the money or the name\nI'm not going back\nAnd I'm not sorry that I changed\n\n[Verse 2]\nThey said the door would never close\nThey said it like they'd made the rules\nI put my coat on anyway\nAnd nobody looked up\n\n[Pre-Chorus]\n\n[Chorus]\n\n[Bridge]\nYou can keep the corner office\nYou can keep the second chance\nI have somewhere else to be\nAnd it isn't here\n\n[Chorus]\n\n[Outro]\nAnd I'm not sorry that I changed",
  "title": "Not Going Back",
  "model": "V5_5",
  "vocal_gender": "f",
  "negative_tags": "lo-fi, muddy mix, spoken word",
  "style_weight": 0.65,
  "weirdness": 0.3
}
```

Stadium version of a take that worked:

```json
{
  "clip_id": "REPLACE_WITH_CLIP_ID",
  "continue_at": 72,
  "style": "stadium pop, wide stereo guitars, gang vocal chorus, four-on-the-floor kick, huge room reverb, 128 BPM, triumphant",
  "title": "Not Going Back (Stadium)",
  "model": "V5_5",
  "audio_weight": 0.7
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Chorus doesn't lift | Verse lines are too short. Lengthen them, shorten the chorus lines. |
| Verse and chorus sound identical | Add `sparse verse production` and `[drums drop out]` at the top of verse 2. |
| Vocal buried | `dry close-mic vocal, vocal forward in the mix` in the style stack. |
| Melody is forgettable | Suno won't fix this from tags. Cut the chorus to one repeated line and re-roll. |
| Sounds cheap | `negative_tags: lo-fi, muddy mix` plus `pristine modern master`. |
| Bridge derails the song | Cut the bridge to two lines, or replace with `[Instrumental]`. |
