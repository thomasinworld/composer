# Chiptune Electropunk — ACE-Step style pack

The Crystal Castles-debut lane: circuit-bent 8-bit hardware colliding with
punk energy and club drums. Chaotic but hypnotic — arcade sounds weaponized.

## Sound signature

Fritzing Atari-style square waves and arcade bleeps run through distortion,
stacked on pounding lo-fi electro drums, with vocals (when present) processed
into another synth — bitcrushed, buried, more texture than words. The model
nails the bleepy palette easily; the hard part is keeping PUNK aggression —
without "distorted", "raw" and "abrasive" words it drifts into cute video-game
music.

## Parameters

| Param | Range | Sweet spot |
|-------|-------|------------|
| bpm | 110–150 | 128 for bangers, 115 for moodier cuts |
| key | minor keys (A minor, C minor, F# minor) | minor = menace |
| duration | 90–180s | these tracks burn fast; don't overstay |
| vocals | optional | female, heavily processed, buried in the mix |

## Caption formula

`[chiptune/8-bit anchor], [distortion/lo-fi words], [drum energy], [synth texture], [vocal treatment if any], [mood]`

- Minimal: `8-bit electropunk, distorted chiptune synths, pounding drums, raw and chaotic`
- Rich: `glitchy electro-punk, circuit-bent 8-bit arcade synths, bitcrushed square wave leads, pounding lo-fi dance drums, distorted female vocal buried in the mix, abrasive but hypnotic, dark rave energy`
- Adventurous: `a broken arcade cabinet possessed and screaming, 8-bit bleeps and static bursts over relentless electro drums, blown-out lo-fi distortion, icy synth stabs, ghostly pitched vocal fragments, chaotic euphoric menace`

## Vocabulary bank

| Dimension | Words |
|-----------|-------|
| Instruments | circuit-bent synth, square wave lead, 8-bit arpeggio, arcade bleeps, analog drum machine, sub bass, static bursts, detuned chip lead |
| Textures | bitcrushed, distorted, blown-out, glitchy, jagged, icy, fritzing, lo-fi |
| Emotion | menacing, euphoric, feral, hypnotic, unhinged, cold, urgent |
| Space/production | buried vocals, red-lined mix, cavernous reverb bursts, dry punchy drums, tape-saturated, raw |
| Movement | stuttering, relentless, strobing, crashing, spiraling, seizing |

## Lyric blueprint

Vocals here are texture, not storytelling. Short repeated phrases, fragments,
chants — 3–6 syllables per line, heavily repeated. Use `[whispered]` or
`[spoken word]` against the chaos, UPPERCASE for the screamed hits.

```
[Intro]
[Instrumental]

[Verse]
[whispered] Static in my veins
Static in my veins
Screens go white
Screens go white

[Chorus]
RUN THE SIGNAL DOWN
(down, down)
RUN THE SIGNAL DOWN
(we glow, we glow)

[Breakdown]
[Instrumental]

[Outro]
[whispered] we glow, we glow
```

## Ready-to-run calls

Vibe check (instrumental core, 15s):

```json
{"prompt": "8-bit electropunk, circuit-bent arcade synths, bitcrushed square wave lead, pounding lo-fi electro drums, distorted, chaotic but hypnotic", "duration": 15, "bpm": 128, "key": "A minor"}
```

Full track with buried vocals:

```json
{"prompt": "glitchy electro-punk, circuit-bent 8-bit arcade synths, pounding lo-fi dance drums, distorted female vocal buried in the mix like another synth, static bursts, abrasive but hypnotic, dark rave energy", "lyrics": "[Intro]\n[Instrumental]\n\n[Verse]\n[whispered] Static in my veins\nStatic in my veins\nScreens go white\nScreens go white\n\n[Chorus]\nRUN THE SIGNAL DOWN\n(down, down)\nRUN THE SIGNAL DOWN\n(we glow, we glow)\n\n[Breakdown]\n[Instrumental]\n\n[Outro]\n[whispered] we glow, we glow", "duration": 150, "bpm": 128, "key": "A minor", "title": "Signal Down"}
```

Let the model go feral:

```json
{"idea": "a possessed arcade cabinet screaming through a rave — 8-bit chaos, pounding drums, ghostly buried vocals", "duration": 120}
```

## Failure modes

| Symptom | Fix |
|---------|-----|
| Sounds like cute video-game music | Add `distorted`, `abrasive`, `punk energy`, `blown-out`; drop any "melodic/happy" words |
| Vocals too clean and upfront | Caption the treatment: `vocal buried in the mix`, `bitcrushed vocal`, `like another synth` |
| Drums too polite / EDM-polished | Swap in `lo-fi electro drums`, `raw drum machine`, `red-lined`; avoid `polished`, `festival` |
| Chaos with no groove | Pin bpm (~128), add `hypnotic`, `relentless four-on-the-floor pulse` |
