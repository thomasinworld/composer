# Cinematic score

## Sound signature

Instrumental, dynamic, and built on a single idea that grows. A trailer cue is
three minutes of one motif getting louder and more crowded. An underscore is
the opposite: a texture that never resolves and stays out of the way of
dialogue.

Decide which one you're making before you write the style field. They share
almost no tags.

## Style field

Trailer build:

```
cinematic trailer score, low string ostinato, taiko drums, brass swell,
choir on the final hit, rising tension, 90 BPM, epic and foreboding
```

Underscore:

```
film underscore, sustained string pad, felt piano, sparse arrangement,
no percussion, unresolved harmony, 60 BPM, uneasy
```

Variants:

- **Emotional/drama** — `solo cello, felt piano, string swell, warm room, 64
  BPM, aching`.
- **Sci-fi** — `analog synth drone, granular texture, sub bass pulse, metallic
  percussion, 70 BPM, cold and vast`.
- **Adventure** — `full orchestra, soaring french horn theme, snare rolls,
  timpani, 110 BPM, triumphant`.

## Parameters

| Param | Value | Why |
|-------|-------|-----|
| `model` | `V4_5PLUS` | Densest orchestral layering |
| `instrumental` | `true` | Always, unless the brief specifically wants a choir with words |
| `style_weight` | 0.7 | Hold the instrumentation; leave room for dynamics |
| `weirdness` | 0.25 for trailers, 0.5 for sci-fi textures | Trailers are formulaic; textures benefit from strangeness |
| `negative_tags` | `drum kit, electric guitar, vocals, pop structure` | The most common drift is toward a rock track |

## Lyric blueprint

None — these are instrumentals. Shape the arrangement through the style field
instead:

- `sparse first thirty seconds, full orchestra from the halfway point`
- `single motif repeated, each pass adding a layer`
- `sudden silence before the final hit`

If the brief wants a wordless choir, put it in the style (`wordless choir as
texture`), not in lyrics.

## Ready-to-run calls

Trailer cue:

```json
{
  "style": "cinematic trailer score, low string ostinato, taiko drums, brass swell, wordless choir on the final hit, sparse first thirty seconds, full orchestra from the halfway point, 90 BPM, epic and foreboding",
  "title": "Ascent",
  "instrumental": true,
  "model": "V4_5PLUS",
  "style_weight": 0.7,
  "weirdness": 0.25,
  "negative_tags": "drum kit, electric guitar, vocals, pop structure",
  "max_takes": 2
}
```

Underscore bed for dialogue:

```json
{
  "style": "film underscore, sustained string pad, felt piano, sparse arrangement, no percussion, unresolved harmony, stays out of the way, 60 BPM, uneasy",
  "title": "Waiting Room",
  "instrumental": true,
  "model": "V4_5PLUS",
  "style_weight": 0.65,
  "negative_tags": "drums, melody lead, resolution"
}
```

Escalating the trailer cue into its final act:

```json
{
  "clip_id": "REPLACE_WITH_CLIP_ID",
  "continue_at": 66,
  "style": "cinematic trailer score, full orchestra, brass hits, timpani, choir, sudden silence before the final hit, 92 BPM, overwhelming",
  "title": "Ascent (Final Act)",
  "model": "V4_5PLUS",
  "audio_weight": 0.8
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| A rock band shows up | `negative_tags: drum kit, electric guitar`. This is the single most common failure. |
| Vocals appear in an instrumental | Set `instrumental: true` explicitly and negative-tag `vocals`. |
| No dynamic arc — loud from bar one | Put the arc in the style: `sparse first thirty seconds, full orchestra from the halfway point`. |
| Underscore is too melodic to sit under dialogue | Add `no melody lead, unresolved harmony, stays out of the way`. |
| Sounds like MIDI mockup | `warm room, live orchestra, section bleed` and drop `programmed`. |
| Cue ends abruptly | Ask for `long decay ending` or extend and let the tail resolve. |
