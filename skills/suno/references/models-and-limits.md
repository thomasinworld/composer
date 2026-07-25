# Models and limits

The `model` parameter accepts these values. The server normalizes common
spellings — `v5`, `4.5+`, `chirp-v5` all resolve — but these are the canonical
strings:

| Model | Character budget (lyrics / style / title) | Character |
|-------|-------------------------------------------|-----------|
| `V5_5` | 5000 / 1000 / 100 | Most realistic vocals, most stable long-form structure |
| `V5` | 5000 / 1000 / 100 | Default. Best musicality-to-speed ratio, up to ~8 min |
| `V4_5PLUS` | 5000 / 1000 / 100 | Denser, richer mixes; slower renders |
| `V4_5` | 5000 / 1000 / 100 | Reliable all-rounder, cheaper |
| `V4` | 3000 / 200 / 80 | Legacy. Tight style budget |
| `V3_5` | 3000 / 200 / 80 | Legacy. Quirkier, occasionally the right texture |

Non-custom mode (`generate_song_auto`) has a single hard limit: **500
characters** for `idea`, on every model. That ceiling is why custom mode
exists — `generate_song` gives you twenty times the room.

The server checks these before spending a call, so an over-long field comes
back as a tool error rather than a failed render.

## What exceeding a limit actually does

If the server didn't check, the gateway would either reject the call outright
(HTTP 413 / envelope code 413) or silently truncate the field mid-word. The
silent truncation is the dangerous one: a style stack cut at 200 characters
loses exactly the tempo and mood tags you put at the end, and the render comes
back generic with no error to explain why. Put your load-bearing tags first.

## Picking a model

- Starting fresh, no strong opinion → `V5`.
- The vocal is the point (a topline, a cover, a singer-forward ballad) →
  `V5_5`.
- Dense arrangement, lots of layers, willing to wait → `V4_5PLUS`.
- Long batch where cost matters → `V4_5`.
- Deliberately retro, degraded, or strange → `V3_5`.

Don't switch models mid-iteration. A render that was working at `V5` will come
back materially different at `V5_5`, and you'll misattribute the change to
whatever else you edited.

## Extends and model consistency

`extend_song` takes its own `model`. Match it to the model that made the
source clip — extending a `V4_5` clip with `V5` produces an audible seam at
the join. The server defaults to `V5` (or `suno_model`), so pass `model`
explicitly when the source came from something else.

## Gateway status codes

The server translates these; this is what they mean when you see them:

| Code | Meaning |
|------|---------|
| 401 | Key rejected — check `suno_api_key` |
| 403 | Key not allowed on this endpoint |
| 404 | Endpoint missing — check `suno_base_url` |
| 413 | Field exceeded the model's budget |
| 429 | Out of credits — top up the gateway account |
| 430 | Too many concurrent calls — retry shortly |
| 455 | Gateway in maintenance |

Task-level states, reported in the tool output:

| Status | Meaning |
|--------|---------|
| `PENDING` | Queued |
| `TEXT_SUCCESS` | Lyrics/plan done, audio still rendering |
| `FIRST_SUCCESS` | Take one is playable; take two still rendering |
| `SUCCESS` | Both takes done |
| `CREATE_TASK_FAILED` | The gateway rejected the request body |
| `GENERATE_AUDIO_FAILED` | Render failed — usually worth one retry |
| `SENSITIVE_WORD_ERROR` | Moderation rejected the text; rephrase |
| `CALLBACK_EXCEPTION` | Webhook delivery failed; the audio may still exist — check `get_song_task` |

## Base URL

Suno has no public first-party API. The server targets the community gateway
schema, which `api.sunoapi.org` and `api.kie.ai` both implement identically:

```env
suno_base_url=https://api.sunoapi.org   # default
suno_base_url=https://api.kie.ai        # same paths, same bodies
```

If a gateway changes its paths, that's a server-side fix in
`src/suno/server.py` — the skill's advice about style, lyrics, and models is
unaffected.
