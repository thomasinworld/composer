# Ambient / Drone — ACE-Step style pack

## Sound signature

Texture-first music with no beat and no song arc: sustained pads, granular
washes, field-recording air, and harmonics that swell and dissolve over
minutes. ACE-Step renders space words (cavernous, underwater, open field)
very literally and handles slow evolution beautifully at long durations —
but its training data is song-shaped, so left unguarded it will sneak in
drums, a bassline, or a verse/chorus arc. Every caption must actively
suppress rhythm; this pack is as much about what to leave out as put in.

## Parameters

| Param | Guidance |
|-------|----------|
| bpm | 40–75, sweet spot **60**. No beat will render, but the planner uses it as a breathing pace — lower = more glacial swells |
| Keys | Minor for weight: `D minor`, `A minor`, `C# minor`. `C major` or `F major` for light meditation/sleep drones |
| Duration | **180–600s** — this style is the one place long renders shine. Vibe-check drafts still 15s |
| Vocals | Instrumental-leaning. Voice only as texture: wordless, distant, reverb-washed — never lyrics-forward |

## Caption formula

`ambient drone, <2-3 sustained sources>, <1 field-recording layer>, beatless, <space word>, <emotion word>, slowly evolving`

Minimal:

```
ambient drone, warm sustained synth pads, beatless, vast open space, peaceful
```

Rich:

```
ambient drone, deep analog synth swells, bowed guitar overtones, distant rain field recording, beatless, cathedral reverb, wide stereo, melancholic and weightless, slowly evolving, no drums
```

Adventurous — at the far end, drop the genre label entirely and go full
metaphor (the abstract-prompting path):

```
sounds like sunlight moving slowly across a cold concrete hall, granular smears of choir and tape hiss, hollow cavernous air, no rhythm, no pulse, glacial swells that bloom and dissolve into silence, enveloping and infinite
```

## Vocabulary bank

| Dimension | Words that pull toward this style |
|-----------|-----------------------------------|
| Instruments | sustained synth pads, bowed guitar, low cello drone, tape loops, granular choir, singing bowls, glass harmonics, distant piano notes, shortwave static |
| Textures | granular, gauzy, smeared, glassy, hazy, hollow, grainy, crystalline, tape-saturated |
| Emotion | weightless, meditative, serene, mournful, awe, longing, desolate, tranquil |
| Space/production | cavernous reverb, cathedral, open field, underwater, wide stereo, distant, enveloping, infinite, submerged |
| Movement | swelling, drifting, breathing, dissolving, unfurling, hovering, glacial, blooming |

Movement words are the danger zone: the ones above imply slow continuous
change. Never use pulsing, driving, stuttering, jittery, churning, or
rhythmic — each one invites percussion.

## Lyric blueprint

Usually instrumental — omit `lyrics` entirely. If the user wants a voice,
add `distant wordless female vocal, reverb-washed` (or `low male hum`) to
the caption instead of writing lyrics: actual words snap the model back
into song structure and kill the drone.

## Ready-to-run calls

1 — 15s instrumental vibe check:

```json
{
  "prompt": "ambient drone, warm evolving synth pads, granular wash, beatless, vast open space, weightless",
  "duration": 15
}
```

2 — full render, params pinned from the draft's metadata:

```json
{
  "prompt": "ambient drone, deep sustained analog pads, granular texture wash, distant rain field recording, glassy overtones drifting in and out, beatless, slowly evolving, cavernous reverb, wide stereo, meditative and weightless, no drums, no vocals",
  "duration": 360,
  "bpm": 60,
  "key": "D minor",
  "filename": "cavern-of-rain",
  "title": "Cavern of Rain"
}
```

3 — auto mode, when the user wants to be surprised:

```json
{
  "idea": "a ten-minute beatless drone for deep sleep, like lying inside a warm humming power station at night",
  "duration": 600
}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Drums or a bassline appear | Say it three ways: `beatless, no drums, no percussion` — one negation alone is not enough; also audit for sneaky movement words (`pulsing`, `driving`) |
| Track builds to a climax / feels like a song | Remove structure words entirely (`build`, `drop`, `intro`); add `static harmony, continuous, no chorus` and lengthen duration — arcs shrink as duration grows |
| Muddy low end from stacked drones | Cut to 2 sustained sources max, add `spacious low end, glassy overtones` so energy moves upward |
| Too static, user is bored | Add exactly one slow movement word (`swelling`, `blooming`) or one sparse foreground element (`distant piano notes`) — not more, or it tips into song territory |
