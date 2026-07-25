---
name: replicate
description: >-
  Run open-weight music models and split tracks into stems via the `replicate`
  MCP server — YuE, ACE-Step, MusicGen, Stable Audio, Riffusion, MiniMax, and
  Demucs behind one key. Use this skill when the user wants stem separation
  ("split the vocals out", "get me the drums", "acapella", "instrumental
  version", "remix this"), melody conditioning (humming or a reference line
  turned into an arrangement), a specific open-weight model by name, an
  Apache-2.0-licensed model for commercial work, or any Replicate model at all
  by slug. Stem separation is the key capability — it is what makes real
  remixing and cross-model mashups possible.
---

# Replicate

One server, many models. Where the other integrations wrap a single service,
this routes to whatever is hosted on Replicate — so new models are a registry
entry, not a new integration.

**Call `list_models` before generating.** The licences genuinely differ and it
matters: MusicGen's weights are CC BY-NC (non-commercial), while ACE-Step and
YuE are Apache 2.0. Tell the user which they're getting if the work is
commercial.

## Tools

| Tool | Use it for |
|------|-----------|
| `separate_stems` | Split a track into vocals / drums / bass / other. The important one. |
| `generate_music` | Text to music on a curated model. |
| `continue_melody` | Melody-conditioned generation — nothing else in composer does this. |
| `run_model` | Any Replicate model by `owner/name` with its own inputs. |
| `get_prediction` | Collect a run started with `wait: false`, or one that timed out. |
| `list_models` | The registry, with licences and per-model capabilities. |
| `list_songs` / `play_song` / `stop_playback` | Housekeeping and playback (macOS). |

Runs take 30 seconds to several minutes. YuE and stem separation are the slow
ones — use `wait: false` and `get_prediction` if you don't want to block.

## Stem separation is the unlock

Everything else in composer generates *finished mixes*. You cannot layer two
finished mixes well — both have drums, bass, and a vocal, and they fight. Stems
break that ceiling:

```
1. generate a song on Suno            → suno_take.mp3
2. generate a bed on ACE-Step         → ace_bed.mp3
3. separate_stems on both             → vocals, drums, bass, other for each
4. mixdesk mix_tracks with align=false on the stems you want
```

Two rules when you do this:

- **`align: false` for stems of the same track.** They already share a grid;
  re-aligning them would stretch them apart. Use `align: true` only when
  combining stems from *different* source tracks.
- **`format: "wav"` when stems are going back into a mix.** mp3 stems stack
  their encoding artefacts.

Useful recipes:

```json
{"path": "song.mp3", "stems": ["vocals"], "format": "wav"}
```
An acapella. Pair it with a bed from another model.

```json
{"path": "song.mp3", "stems": ["drums", "bass"], "format": "wav"}
```
A rhythm section to put someone else's vocal over.

Omit `stems` to keep everything, then decide.

## Picking a model

| Model | Licence | Reach for it when |
|-------|---------|-------------------|
| `ace-step` | Apache 2.0 | Default. Fast, commercial-safe, takes tags + lyrics. |
| `yue` | Apache 2.0 | Full songs with real vocals from lyrics, commercial-safe. Slow — minutes. |
| `stable-audio` | Stability Community | Sound design, textures, atmospheres. Not songs. |
| `musicgen` | **CC BY-NC** | Melody conditioning. Non-commercial only — say so. |
| `riffusion` | MIT | Cheap short loops with a distinctive lo-fi character. |
| `minimax-music` | commercial API | Strong vocals for the money. Not open weights. |

Prompting differs by model: **`ace-step` wants comma-separated tags**, the rest
want prose. Getting this backwards is the most common cause of a bland render.

```json
{"prompt": "lofi hiphop, dusty swung drums, Rhodes electric piano, vinyl crackle, 82 BPM", "model": "ace-step", "seconds": 30}
```

```json
{"prompt": "A spacious ambient drone that slowly brightens, bowed strings and analogue tape haze, no percussion", "model": "stable-audio", "seconds": 45}
```

`seconds` is ignored (with a stderr note) on models that have no duration
input — `list_models` reports which do.

## Melody conditioning

`continue_melody` takes a reference recording and builds an arrangement around
that line. A hummed melody, a phone recording, or a clip from another
generation all work.

```json
{"prompt": "A full indie rock band arrangement — jangly electric guitars, driving drums, warm bass", "melody_path": "hummed_idea.wav", "seconds": 25}
```

`continuation: true` changes the meaning: instead of re-arranging the melody it
continues *from* where the reference stops.

Local files under 24 MB are inlined automatically. Bigger than that, host it and
pass a URL.

## The escape hatch

`run_model` reaches anything on Replicate that isn't curated. Pass the slug and
that model's own input names. Prefix a value with `@` to inline a local file:

```json
{"model": "owner/some-audio-model", "inputs": {"prompt": "a marimba loop", "audio": "@reference.wav"}}
```

Without a version suffix the latest version runs, so nothing rots. Pin with
`owner/name:versionhash` when reproducibility matters.

For a curated model that needs one unusual field, prefer `extra_inputs` on
`generate_music` over dropping to `run_model` — you keep the duration and
lyrics mapping.

## Failure modes

| Symptom | Fix |
|---------|-----|
| HTTP 402 | No payment method on the Replicate account. |
| HTTP 404 on a slug | Typo, or the model was removed. Check `list_models`. |
| HTTP 422 | This model names its inputs differently. Use `run_model` with the real schema, or `extra_inputs`. |
| Render is bland | Wrong prompt style — tags for `ace-step`, prose for the rest. |
| `seconds` had no effect | That model has no duration input. `list_models` says which do. |
| Times out | YuE and stems take minutes. `wait: false` then `get_prediction`. |
| Stems come back out of sync in a mix | You used `align: true`. Stems of one track need `align: false`. |
| File too large to inline | Over 24 MB — host it and pass a URL. |
| Commercial use worry | Check the licence in `list_models`. MusicGen weights are non-commercial. |
