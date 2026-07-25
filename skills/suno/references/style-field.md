# The style field

Everything Suno knows about how the track should *sound* comes through this
one field. Treat it as a spec sheet, not prose.

## Shape

```
genre, subgenre or era, lead instrument, supporting instrument,
rhythm/production, vocal description, tempo, mood
```

Five to eight tags. Fewer than four and the render is generic; more than ten
and later tags get ignored — Suno weights the front of the list harder.

Budget: 1000 characters on V4_5, V4_5PLUS, V5, V5_5. Only 200 on V3_5 and V4,
which is roughly twelve tags — the older models are the reason to be terse.

## Vocabulary bank

### Genre and era
`synthwave` `darkwave` `city pop` `neo-soul` `bedroom pop` `shoegaze`
`post-punk` `boom bap` `drill` `trap` `future bass` `deep house` `garage`
`drum and bass` `jungle` `alt-country` `indie folk` `chamber pop` `gospel`
`bossa nova` `afrobeats` `reggaeton` `funk` `disco` `new jack swing`
`grunge` `emo` `metalcore` `math rock` `krautrock` `ambient` `IDM`
Era anchors: `late 70s` `1983` `mid-90s` `Y2K` `early 2010s blog-house`

### Instruments (the highest-leverage tags)
Keys: `Rhodes electric piano` `Wurlitzer` `felt piano` `Hammond organ`
`harpsichord` `Juno-106 pad` `Moog bass` `Prophet-5 brass`
Guitars: `nylon-string guitar` `12-string acoustic` `tremolo surf guitar`
`overdriven Telecaster` `shoegaze wall of guitars` `slide guitar`
Strings/horns: `staccato strings` `cello ostinato` `string swell`
`muted trumpet` `baritone sax` `brass stabs` `french horn`
Rhythm: `808 sub bass` `upright bass` `slap bass` `dusty swung drums`
`four-on-the-floor kick` `breakbeat` `brushed snare` `hand percussion`
`hi-hat rolls` `programmed LinnDrum`
Texture: `tape hiss` `vinyl crackle` `field recording` `choir pad`
`granular texture` `bit-crushed arps`

### Production
`gated reverb` `sidechained pad` `tape saturation` `analog warmth`
`lo-fi filtered` `wide stereo` `dry close-mic` `cathedral reverb`
`heavy compression` `sparse mix` `wall of sound` `bit-crushed`
`vinyl-sampled` `live room bleed` `pristine modern master`

### Vocals
Register: `female alto` `male baritone` `androgynous tenor` `child-like`
Texture: `breathy` `raspy` `gravel-throated` `clear and bell-like` `nasal`
`whispered` `smoky`
Delivery: `conversational` `belted` `half-sung half-spoken` `rapped double-time`
`crooned` `chanted` `shouted gang vocals`
Arrangement: `stacked harmonies` `call and response` `vocoded backing`
`unison octave doubles` `ad-libs in the gaps`

### Tempo and feel
Always give a number: `72 BPM` `96 BPM` `128 BPM` `174 BPM`.
Feel tags that actually land: `swung` `half-time` `driving` `laid back behind
the beat` `rushing` `syncopated` `four-on-the-floor`

### Mood
`melancholic` `defiant` `euphoric` `menacing` `wistful` `tender` `unsettling`
`triumphant` `numb` `restless`
Mood tags are the *least* powerful axis. One is plenty; they can't rescue a
stack with no instruments in it.

## Worked examples

Weak:

```
a sad song about heartbreak with emotional vocals
```

Strong:

```
alt-country ballad, 1998, pedal steel, brushed snare, upright bass,
gravel-throated male baritone, 68 BPM, wistful
```

Weak:

```
energetic electronic dance music, very hype
```

Strong:

```
peak-time tech house, rolling Moog bassline, filtered disco loop,
four-on-the-floor kick, clipped vocal chop, sidechained pad, 126 BPM,
euphoric
```

## Negative tags

`negative_tags` removes far more reliably than positive tags add. Use it when
the render keeps drifting somewhere you don't want:

| Problem | negative_tags |
|---------|---------------|
| Keeps adding rock drums to a folk track | `drum kit, electric guitar, distortion` |
| Vocals too aggressive | `screaming, shouting, aggressive delivery` |
| Too clean for a lo-fi brief | `pristine master, modern pop production` |
| Wandering into EDM | `synth lead, four-on-the-floor, drop` |
| Unwanted rap sections | `rapping, spoken word` |

Keep it to three or four tags. A long negative list starves the render.

## Weights

- `style_weight` — 0.6–0.75 is the useful band. Push to 0.85 when the style is
  being ignored; drop to 0.4 when the render sounds stiff and tag-checklisty.
- `weirdness` — 0.2 for a brief that must land conventionally, 0.5 default,
  0.75+ only when you want structural surprises and can afford re-rolls.
- `audio_weight` — only meaningful on extends and covers. High values hold the
  source clip's character; low values let the continuation drift.

Move one weight at a time, in steps of ~0.15. Smaller steps are noise.
