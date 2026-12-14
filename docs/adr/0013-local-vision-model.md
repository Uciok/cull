# ADR 0013: Photo descriptions from a local model, with a guard against cloud models

**Status:** accepted · 2026-12-14

## Context
M7 turns a chosen photo into a car make and model and a Polish draft for an Instagram post. The
hard rule is that photos never leave the machine. Ollama runs models on the Mac, but it also
serves cloud models through the same local API: picking the wrong name would send client photos
away without any visible difference.

## Decision
- **Guard in code, before every photo** (`cull.vision`). The endpoint must be `localhost`,
  `127.0.0.1` or `host.docker.internal`. The model must be in Ollama's list without `remote_host`
  or `remote_model`. System proxies are ignored and redirects are not followed. If anything
  cannot be confirmed, nothing is sent. The check runs before every request that carries the
  photo, including the follow-up question. What remains is a gap of milliseconds between the
  check and the request, if someone swaps the model at that moment; `OLLAMA_NO_CLOUD=1` closes it.
- **Ollama runs natively** on macOS for Metal; containers on a Mac get no GPU.
- **Own queue and service** (`vision`, compose profile `gpu`), one photo at a time. An analysis
  started during a batch took as long as without one.
- **"Nie wiem" is enforced by code.** Low confidence removes make and model. If the caption still
  names that car, the model is asked once more without it, and then the result is refused.
- **Nothing waits forever.** The worker leaves a sign of life in Redis every 10 s; without it the
  api says the service is not running. A request whose message was lost becomes an error after
  45 minutes.
- **Stored per file**, like manual decisions. Every request has an id and only the awaited one may
  write, so a late result never replaces an edit, a stop or a newer request.
- **Descriptions never touch decisions**: no labels, overrides or `reviewed_at`.
- **Model: `qwen3.5:4b`**, picked by the user from a trial on 12 of their own photos
  (`make vision-trial`, report kept local), on an M1 with 16 GB:

  | Model | Described | Seconds per photo | Car named | "Nie wiem" |
  |---|---|---|---|---|
  | `qwen3.5:4b` (chosen) | 12/12 | 12 | 4 | 7 |
  | `gemma4:e4b-it-qat` | 12/12 | 7 | 8 | 3 |
  | `qwen3-vl:8b` | 6/12 (3 min limit) | 85 | 1 | 4 |

  The numbers say how often a model names a car, not how often it is right. That was the user's
  judgement from the report.

## Consequences
- Off by default: without `CULL_VISION_MODEL` the buttons are inactive and nothing else changes.
  The k3s demo does not have it.
- If Ollama stops during a batch, the remaining photos end with a readable error within seconds.
- The model needs about 4 GB while it works and is unloaded 2 minutes after the last photo.
- A single "Opisz" during a batch waits for its turn.
