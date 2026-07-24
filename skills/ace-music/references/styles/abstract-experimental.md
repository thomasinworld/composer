# Abstract / Experimental — ACE-Step style pack

## Sound signature

Gallery sound-art: pieces built from texture, space, and movement rather than
songs. The model genuinely maps abstract concepts to musical parameters —
"lines" become melodic contours, "shapes" chord voicings, "colors" timbral
variation, "fragments" rhythmic cutting, "space" reverb and ambience — so
metaphor is the primary control surface here. Its failure direction is
gravity: any word with genre associations ("beat", "pads", "ambient") drags
the output toward that genre's conventions, and captions that are all stasis
produce eventless wallpaper.

## Parameters

| Param | Guidance |
|-------|----------|
| bpm | Omit on first pass — let the planner infer, then pin what it reports. If pinning blind: 50–90, sweet spot ~60 |
| key | Minor or omit entirely; `F# minor`, `C minor` for darker material. Major keys fight the uncanny mood |
| duration | 30–120s. These are pieces, not tracks — 15s vibe-check drafts, 60–90s finals |
| vocals | Instrumental-leaning. If a voice appears, it should be one texture among others, not a lead |

## Caption formula

This pack breaks the "genre label first" rule: use NO genre labels at all —
texture, space, movement, emotion, and metaphor words do all the work.

`<texture material>, <movement word(s)>, like <non-musical metaphor>, <space/place>, <emotion>, <art-concept word>`

Minimal:
`hollow metallic textures, slowly rotating, vast empty room, unresolved`

Rich:
`granular smears of sound, stuttering and dissolving, like a photograph left out in the rain, cavernous space narrowing to a tiny room, tender unease, painterly`

Adventurous:
`a sculpture made of radio static and bowed glass, sounds folding into themselves like wet origami, colors bleeding at the edges, the elegance of a corrupted video file, gallery silence between gestures, post-conceptual collage of chopped fragments`

Escalate by adding clauses, not synonyms — each comma-separated clause maps to
a distinct musical parameter. Between takes, iterate on the metaphor, not the
genre or the params: swap "wet origami" for "shattered mirror" and re-listen.

## Vocabulary bank

| Row | Words |
|-----|-------|
| Instruments | prepared piano, bowed metal, granular synth, tape loops, contact-mic scrapes, glass harmonics, detuned strings, music box, feedback tones |
| Textures | glitchy, hollow, grainy, brittle, smeared, powdery, corroded, glassy, splintered, waxy |
| Emotion | unease, wonder, disquiet, weightless, solemn, uncanny, tender, vertiginous, disorienting but beautiful |
| Space/production | cathedral, tiny room, open field, museum hush, databent, raw, lo-fi hiss, close-mic'd, wide stereo |
| Movement | stuttering, swirling, jittery, dissolving, folding, drifting, colliding, unspooling, flickering |

## Lyric blueprint

Usually instrumental. If a voice is wanted, pass 3–5 sparse `[spoken word]`
fragments — single images, no rhyme, blank lines between them — so the voice
reads as another material in the collage rather than a song vocal.

## Ready-to-run calls

15s instrumental vibe check:

```json
{
  "prompt": "hollow metallic textures, slowly rotating, vast empty room, unresolved",
  "duration": 15,
  "play": true
}
```

Full piece, params pinned from the draft's reported metadata:

```json
{
  "prompt": "granular smears of sound, stuttering and dissolving, like a photograph left out in the rain, cavernous space narrowing to a tiny room, tender unease, painterly, instrumental, no vocals",
  "bpm": 62,
  "key": "F# minor",
  "duration": 90,
  "filename": "photograph-in-rain",
  "title": "Photograph in Rain",
  "play": true
}
```

Auto mode, when the user wants to be surprised:

```json
{
  "idea": "a gallery sound-art piece that feels like a slide projector jamming mid-image: frozen color, mechanical clicks, rising heat",
  "duration": 60
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Output collapses into a recognizable genre (chill pads, a steady beat) | Hunt down and delete every word with genre gravity — "beat", "pads", "ambient", "drone", instrument-plus-groove pairings — and replace with material metaphors |
| Static wallpaper, nothing happens | Add collision and interruption words (`colliding`, `stuttering`, `gestures interrupted by silence`); keep `thinking: true` so the planner writes actual events |
| Chaotic noise soup | Cut back to ONE material metaphor, add space words (`museum hush`, `vast empty room`), pin a slow bpm (~60) |
| Metaphor seems ignored, output too literal | Metaphors shape timbre only when anchored: lead the caption with concrete texture words, put the `like a ...` clause second |
