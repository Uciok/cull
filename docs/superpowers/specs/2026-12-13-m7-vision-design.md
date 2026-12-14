# M7 — local vision model design

Status: approved by user in conversation · 2026-12-13

## Intent

From a reviewed photo, get the car's make and model and a short Polish draft for an Instagram
post, using a vision model in Ollama on the Mac. It shortens the way from selected photos to a
post, and shows local AI next to the rest of the stack. (The why is our reading; the user
accepted it.)

## What the user approved

- A **"Opisz"** button next to the photo in the review. After some seconds the side panel shows
  the car with a confidence level, and the draft with a **"Kopiuj"** button.
- **"Opisz wybrane"** does the same in the background for every photo marked as keep.
- The result is stored with the photo. The user can edit it or generate it again.
- When the model is not sure about the car, it says "nie wiem" instead of guessing.
- The model never influences keep/maybe/reject.
- Without a running Ollama, cull works as before; only the buttons are inactive.
- 2-3 models are compared on the user's own car photos before one is chosen.

## Non-goals

Publishing to Instagram, tags or captions in XMP, descriptions during analysis, the k3s demo
(the feature stays off there), fine-tuning.

## Anti-goals

- **A photo leaving the Mac.** Ollama also offers cloud models under the same API.
- A guessed car presented as fact.
- Slower analysis or review while descriptions are generated.

## Approaches

1. **Separate queue and worker service, results in Postgres (chosen).** Analysis is never
   blocked, batches survive a page reload, and it reuses Dramatiq. Costs one more small service.
2. The api calls Ollama during the request. Simpler, but "Opisz wybrane" would hang on the
   browser tab and a slow model would hold api threads.
3. The existing worker also takes vision tasks. No new service, but two long descriptions would
   occupy both worker processes and stop an analysis.

## Our calls

- **Ollama runs natively** on macOS (Metal). Containers reach it at
  `http://host.docker.internal:11434`. Docker on a Mac has no GPU.
- **Compose profile `gpu`** (the project spec's name) starts the `vision` service. Without the
  profile and `CULL_VISION_MODEL`, the feature is off.
- **Privacy guard, checked before each photo is sent:**
  - the endpoint host must be `localhost`, `127.0.0.1` or `host.docker.internal`;
  - the model must be in Ollama's local list without `remote_host` or `remote_model`;
  - if either cannot be confirmed, nothing is sent.
- **Answer format:** JSON schema with `car_visible`, `make`, `model`, `confidence`
  (low/medium/high) and `caption`.
- **"Nie wiem" rule, in code, not only in the prompt:** low confidence drops make and model. If
  the caption still names the dropped car, the model is asked once more for a caption without it.
- **Stored per file** (`photo_path`), like manual decisions, so it survives a new analysis.
- **Batch:** keeps that have no finished description. The dialog shows the count first, and a
  running batch can be stopped. Tasks run one at a time, in order.
- **A late result never overwrites** an edit, a stop or a newer request.
- **Memory:** the model is unloaded 2 minutes after the last photo.
- **Metrics:** time per photo and outcomes in Prometheus, with a Grafana panel.
- **CI** uses a fake Ollama. The model trial and its report stay on the Mac in `out/`.
