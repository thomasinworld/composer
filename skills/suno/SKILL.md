---
name: suno
description: >-
  Generate real, playable songs with Suno through the `suno` MCP server —
  custom-mode style tags, structured lyrics, two takes per call, and extends
  that grow a sketch into a full arrangement. Use this skill whenever the user
  asks for Suno specifically ("make this in Suno", "a Suno prompt", "v5",
  "v4.5+", "extend that clip"), or wants a vocal-forward, radio-shaped song —
  a chorus, a hook, a topline, a full track with verses. Also use it for
  writing Suno-style style-of-music tags, structure-tagged lyrics, negative
  tags, or lyrics-only drafts. If the user wants a fully open-weight model or
  long instrumental beds instead, prefer the ace-music skill.
---

# Suno

Suno is the strongest commercial text-to-song model available through
composer: coherent song structure, convincing lead vocals, and a real chorus
that lands. This skill drives the `suno` MCP server.

Two things to internalize before you write anything:

1. **The style field is a tag stack, not a sentence.** Comma-separated
   attributes. `dark synthwave, analog arps, breathy female vocal, gated
   reverb drums, 110 BPM, cinematic` beats "a dark and moody synthwave song
   that feels cinematic" every time.
2. **Every call returns two takes.** They differ, sometimes a lot. Listen to
   both, pick the one with the better hook, and `extend_song` *that* clip_id.
   Regenerating from scratch throws away the take you already liked.

## Tools

| Tool | Use it for |
|------|-----------|
| `generate_song` | The main event. You write `style`, `lyrics`, `title`. Full control. |
| `generate_song_auto` | One line, Suno writes everything. Fast vibe-finding. Max 500 chars. |
| `extend_song` | Continue a take past `continue_at` — how you get past the first minute. |
| `write_lyrics` | Lyrics only, no audio. Draft and edit words before spending a render. |
| `get_song_task` | Collect a task started with `wait=false`, or one that timed out. |
| `check_credits` | Credits left on the key. Check before a batch. |
| `list_songs` | What's already on disk, newest first. |
| `play_song` / `stop_playback` | Play a track through the speakers (macOS). |

### generate_song parameters

| Param | Notes |
|-------|-------|
| `style` | **Required.** Comma-separated tags. 1000 chars on v4.5+, 200 on v3.5/v4. |
| `lyrics` | Structure-tagged lyrics. 5000 chars on v4.5+, 3000 on v3.5/v4. Omit → instrumental. |
| `title` | Derived from the first style tag if omitted. |
| `instrumental` | Defaults to true when no lyrics are given, false when they are. |
| `model` | `V3_5`, `V4`, `V4_5`, `V4_5PLUS`, `V5`, `V5_5`. Default `V5`. |
| `negative_tags` | What to steer away from: `heavy metal, screaming, lo-fi hiss`. |
| `vocal_gender` | `m` or `f`. Omit to let Suno pick. |
| `style_weight` | 0–1. How literally the tags are obeyed. Start 0.6–0.75. |
| `weirdness` | 0–1. Creativity. Above ~0.8 structure starts falling apart. |
| `audio_weight` | 0–1. How closely a reference/extended clip is followed. |
| `max_takes` | Save fewer than the two takes returned. |
| `wait` / `timeout` | `wait=false` returns a task_id immediately. Default timeout 420s. |
| `filename` / `artist` / `play` | Output path, ID3 artist, auto-play take 1. |

Ranges are enforced server-side — an out-of-range `style_weight` or an
over-long `style` for the chosen model comes back as a tool error, not a
wasted render.

## The style field

Stack five to eight tags across these axes, roughly in this order:

```
genre, subgenre/era, lead instrument, rhythm/production, vocal, tempo, mood
```

Concretely:

```
neo-soul, 90s, Rhodes electric piano, dusty swung drums, warm upright bass,
smoky female alto, 78 BPM, intimate and late-night
```

What earns its place:

- **Instruments** — the single highest-leverage tag type. "Rhodes electric
  piano" changes the render more than "soulful" ever will.
- **Production verbs** — `gated reverb`, `sidechained pad`, `tape saturation`,
  `dry close-mic vocal`, `wide stereo guitars`.
- **Vocal description** — range, texture, delivery: `breathy female alto`,
  `gravel-throated male baritone`, `stacked gang vocals on the chorus`.
- **Tempo** — a number. `110 BPM` is obeyed far more reliably than "mid-tempo".

What wastes characters:

- Sentences and connective tissue ("a song that feels like…").
- Named artists — moderation rejects many of them, and the ones that pass
  mostly produce a weaker generic version. Describe the *sound* instead.
- Contradictions (`minimal, maximalist wall of sound`) — Suno picks one at
  random and you can't tell which.

Full treatment, including a vocabulary bank per axis:
`references/style-field.md`.

## Lyrics

Structure tags are how you control arrangement. Suno respects them:

```
[Intro]

[Verse 1]
Four lines, concrete images, no abstractions

[Pre-Chorus]
Two lines that lift

[Chorus]
The title line, twice, plus two lines that answer it

[Verse 2]
Same shape as verse 1, one detail moved forward

[Chorus]

[Bridge]
Change the perspective or the harmony

[Chorus]

[Outro]
```

Rules that hold up:

- **Blank line between sections.** Suno reads the whitespace.
- Performance tags go inline: `[whispered]`, `[belted]`, `[half-time]`,
  `[drums drop out]`, `[key change]`.
- The title line belongs in the chorus, ideally as the first or last line.
- Four to six syllables per line for fast genres, eight to twelve for ballads.
- No stage directions in parentheses — Suno may sing them.

More, including per-section engineering and the meta-tag list:
`references/lyrics-and-tags.md`.

## Model picker

| Model | Reach for it when |
|-------|-------------------|
| `V5` | Default. Best musicality-to-speed ratio, up to ~8 min. |
| `V5_5` | Most realistic vocals and the most stable long structures. |
| `V4_5PLUS` | Richer, denser mixes; slower. Good for maximal arrangements. |
| `V4_5` | Solid all-rounder, wide style budget, cheaper. |
| `V4` | Legacy. Short field budgets (200 style / 3000 lyrics / 80 title). |
| `V3_5` | Legacy, quirky. Occasionally the right weird texture. |

Field budgets by model and the failure each one produces when exceeded:
`references/models-and-limits.md`.

## Workflow

1. **Find the vibe.** `generate_song_auto` with the user's own words, or
   `generate_song` with a short style stack. Cheap, fast, disposable.
2. **Draft the words.** `write_lyrics` if the user hasn't supplied any — it
   costs no render and you can edit the result before committing.
3. **Commit.** `generate_song` with the finished style stack, lyrics, title,
   and `vocal_gender`. Report both takes back with their clip_ids.
4. **Pick and grow.** Play both if you can. `extend_song` the better clip_id
   with `continue_at` set a few seconds before its last strong downbeat.
   A steered extend needs `continue_at`, `style`, and `title` together —
   pass all three, or pass none and let Suno continue on its own terms.
5. **Iterate on one axis at a time.** Change the style *or* the lyrics *or*
   the weights between renders. Change three and you learn nothing.

When the user says "more like X, less like Y", `negative_tags` is the tool for
the "less" half — it's a much sharper instrument than adding more positive
tags.

## Failure modes

| Symptom | Fix |
|---------|-----|
| Vocals ignore the melody you wanted | You can't specify melody. Constrain it indirectly: tempo, genre, `[belted]`/`[whispered]`, syllable count per line. |
| Chorus doesn't lift | Add contrast tags (`stacked harmonies`, `full band enters`) and make the chorus lines shorter than the verse lines. |
| Structure collapses after 90s | Lower `weirdness`, or generate a tight 60s and `extend_song` it in stages. |
| Style is ignored | Too many tags, or contradictions. Cut to six. Raise `style_weight` to ~0.8. |
| `SENSITIVE_WORD_ERROR` | An artist name or explicit lyric tripped moderation. Rephrase; describe the sound, not the singer. |
| Generic, characterless render | No instrument or production tags. Add three. |
| Two takes both bad | The style stack is the problem, not the seed. Rewrite it before re-rolling. |
| Task times out | `wait=false` plus `get_song_task` later, or raise `timeout`. |
| Out of credits (429) | `check_credits` before batches. |

## Style packs

Per-genre packs with a ready-made style stack, parameter defaults, a lyric
blueprint, and three ready-to-run calls:

| Pack | Covers |
|------|--------|
| `synthwave.md` | Retro-futurist synth, neon, night driving |
| `pop-anthem.md` | Radio pop, stadium chorus, topline-first writing |
| `trap-hiphop.md` | 808s, hi-hat rolls, flow and cadence |
| `indie-folk.md` | Acoustic, close-mic intimacy, storytelling |
| `house-edm.md` | Four-on-the-floor, drops, festival energy |
| `cinematic-score.md` | Orchestral, trailer builds, instrumental beds |

Read the matching pack before writing the style field. If nothing matches,
build the stack from `references/style-field.md`.
