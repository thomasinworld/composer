# Synthwave — ACE-Step style pack

## Sound signature

Retro-80s outrun: arpeggiated synth bass locked to a vintage drum machine with
big gated-reverb snares, warm analog polysynth pads overhead, and a neon
night-drive mood — nostalgic, cinematic, slightly melancholy. ACE-Step nails
the arp + pad + gated-snare trinity when the caption names all three
explicitly, but a vague caption drifts toward generic modern EDM or synth-pop;
era words (`retro 80s`, `analog`, `VHS`) are what hold it in period.

## Parameters

| Setting  | Value |
|----------|-------|
| bpm      | 80–118, sweet spot ~100 — pin it, the model likes to speed up |
| Keys     | Minor only: `F# minor`, `A minor`, `C minor`, `E minor` |
| Duration | 15s vibe check → 120–210s final |
| Vocals   | Instrumental-leaning; occasional dreamy female vocal, breathy and reverb-washed |

## Caption formula

`[dark] synthwave, <bass/arp element>, <pad or lead element>, <drum descriptor>, <era/scene>, <emotion>, <space/production>`

Minimal:

```
synthwave, arpeggiated bass, warm analog pads, retro 80s feel
```

Rich:

```
dark synthwave, pulsating arpeggiated bass, warm analog polysynth pads, gated reverb snare, shimmering lead melody, neon-lit highway at midnight, nostalgic, wide stereo
```

Adventurous:

```
synthwave, chrome and neon skyline after rain, arpeggios flickering past like streetlights, gated reverb drums flashing like oncoming headlights, bittersweet euphoria, VHS haze, tape-saturated, endless-highway momentum
```

## Vocabulary bank

| Dimension | Words that pull toward synthwave |
|-----------|----------------------------------|
| Instruments | analog polysynth pads, arpeggiated synth bass, gated reverb snare, vintage drum machine, shimmering lead synth, FM electric piano, chorused clean guitar, tom fills |
| Textures | warm, glassy, hazy, chromed, glossy, saturated, neon-bright, VHS-degraded |
| Emotion | nostalgic, melancholic, wistful, yearning, triumphant, bittersweet, cool detachment |
| Space/production | wide stereo, cavernous gated reverb, tape-saturated, analog warmth, retro 80s production, polished sheen, cinematic |
| Movement | pulsating, driving, arpeggiated, hypnotic, cruising, gliding, surging, relentless |

## Lyric blueprint

Usually instrumental — omit `lyrics` and let the arps carry the melody.
For the occasional vocal cut: add `dreamy female vocal, breathy, reverb-washed`
to the caption, use a sparse skeleton
(`[Intro]` → `[Verse]` → `[Chorus]` → `[Instrumental]` → `[Chorus]` →
`[Outro]`) with 6–8 syllables per line, `[whispered]` verses, `(echoed words)`
in the chorus, and neon/night/drive imagery only — the vocal floats over the
track, it never fronts it.

## Ready-to-run calls

Vibe check — 15s instrumental draft with `generate_song`:

```json
{
  "prompt": "synthwave, arpeggiated bass, warm analog pads, gated reverb drums, retro 80s night drive",
  "duration": 15,
  "play": true
}
```

Full instrumental — bpm/key pinned from the draft's metadata:

```json
{
  "prompt": "dark synthwave, pulsating arpeggiated bass, warm analog polysynth pads, gated reverb snare, shimmering lead melody rising in the final third, neon-lit highway at midnight, nostalgic and cinematic, wide stereo, tape-saturated",
  "duration": 180,
  "bpm": 100,
  "key": "F# minor",
  "thinking": true,
  "filename": "midnight-outrun",
  "title": "Midnight Outrun",
  "play": true
}
```

Auto mode — covers the dreamy-vocal variant:

```json
{
  "idea": "a dreamy 80s synthwave night drive with a soft breathy female vocal about neon city lights fading in the rearview mirror",
  "duration": 150,
  "play": true
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Comes out as modern EDM / synth-pop | Put `synthwave` first; add `retro 80s`, `analog`, `vintage drum machine`; keep `drop` and `festival` out of the caption |
| Drums turn trap or hip-hop flavored | Name the kit: `gated reverb snare, vintage drum machine`; avoid `808s` and `crisp hi-hats` |
| Arps buried under wall-of-pad | Move `arpeggiated bass` to slot 2, add `driving arpeggios`, cut one pad adjective |
| Tempo creeps up into aggressive darksynth | Pin `bpm: 100`; swap `relentless`/`driving` for `cruising`, `hypnotic` |
