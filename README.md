# cull

Local, privacy-first photo culling for event and automotive shoots. `cull` scans a folder of
Sony ARW (or JPG) files, scores each frame for sharpness, exposure, closed eyes and burst
duplicates, and decides **keep / maybe / reject** with a human-readable reason, e.g.
`reject: sharpness 12.3 < 40.0`. Decisions land in XMP sidecars that Lightroom Classic imports
as color labels and star ratings.

Photos never leave the machine and originals are never modified.

## Status

| Milestone | State |
|---|---|
| M1 — CLI MVP (`cull ./folder` → JSON/CSV + XMP) | ✅ code · ⏳ calibration on a real event |
| M2 — API + queue + workers (docker compose) | ✅ `make up` |
| M3 — Vue review UI | ✅ `make up` → http://127.0.0.1:8080 |
| M4 — Prometheus / Grafana / Loki | ✅ `make up` → http://127.0.0.1:3000 |
| M5 — Full CI/CD + evaluation | ✅ images on GHCR · `make eval` |
| M6 — k3s + Ansible + OpenTofu | ✅ `make k8s-up` → http://127.0.0.1:18080 |
| M7 — Local vision model (Ollama) | ✅ "Opisz" in the review UI |

## How it works

1. **Preview** — the camera-embedded JPEG is pulled from the ARW (no RAW decode).
2. **Quality** — Laplacian-variance sharpness (sharpest tile of a 3×3 grid, so a sharp subject
   on a blurred background still counts as sharp) and clipped highlights / crushed shadows.
3. **Faces & eyes** — OpenCV YuNet finds faces (small ones too), MediaPipe blink blendshapes
   on each face crop decide whether the eyes are closed. Face sharpness is reported.
4. **Bursts** — frames within 2 s with similar perceptual hashes form a series; the best frame
   (open eyes first, then sharpness) is kept, the rest become `maybe`.
5. **Decision** — thresholds from `config.example.toml`; every triggered rule is listed.

## Install

```bash
brew install exiftool        # or: apt install libimage-exiftool-perl
uv sync
make models                  # one-time download of the face models (YuNet + MediaPipe)
```

## Usage

```bash
uv run cull ~/Pictures/2026-05-01-event                 # outputs to ~/Pictures/2026-05-01-event-cull/
uv run cull ./event --out ./out --config config.toml
uv run cull ./event --sidecars                          # .xmp next to the ARWs, never overwriting
```

Outputs: `report.json`, `report.csv`, and `xmp/` (mirrors the input tree).

### Lightroom Classic

Default mapping (configurable): keep → **Red** label + ★★★, maybe → **Yellow** + ★★,
reject → ★. With `--sidecars`, run `cull` **before importing** the folder into Lightroom:
the sidecars are picked up on import. Existing `.xmp` files are never touched.

> ⚠️ *Metadata → Read Metadata from Files* on photos already in the catalog replaces their
> catalog metadata with the sidecar's content. Only use it on photos you have not edited yet.

## Run as services

Same analysis, as a local stack: FastAPI, Dramatiq workers on Redis, Postgres, SeaweedFS.
Needs Docker (Docker Desktop or Colima).

```bash
make up          # first run: creates .env from .env.example and downloads the face models
make ps          # status;  make logs  to follow;  make down  to stop
```

cull sees your home folder as `Mac`, **read-only**. Only the `.xmp` export writes, and it never
overwrites a file. External disks are not mounted on purpose: Docker Desktop would keep them busy
and a card could no longer be ejected, so copy the card to the Mac first. Jobs take paths under these, e.g.
`Mac/Pictures/2026-05-01-event`. Only the API is published, on `127.0.0.1:8000`.

```bash
curl -X POST 127.0.0.1:8000/jobs -H 'content-type: application/json' \
     -d '{"path": "Mac/Pictures/2026-05-01-event"}'          # -> {"id": "..."}
curl 127.0.0.1:8000/jobs/<id>                               # status, done/total, counts
curl '127.0.0.1:8000/photos?job_id=<id>&label=reject'       # decisions with reasons
curl -X PATCH 127.0.0.1:8000/photos/<photo-id> \
     -H 'content-type: application/json' -d '{"manual_label": "keep"}'
```

Interactive docs: <http://127.0.0.1:8000/docs>. A manual decision belongs to the file, not to
the job: re-running the same folder keeps your corrections. Thumbnails and previews are served
at `/photos/<id>/thumbnail` and `/preview`.

## Review in the browser

`make up` also starts the review UI at <http://127.0.0.1:8080>. The intended order for an event:

1. Copy the SD card into a folder anywhere in your home folder.
2. In the UI pick the folder and press **Analizuj**; the review opens when the analysis is done.
   Quicker: in Finder, Option + right-click the folder → **Copy as Pathname**, then paste it into
   the field above the folder list and press Enter.
3. Go through the photos on the keyboard. A burst of near-identical frames is one item.
4. Press **Eksportuj do Lightrooma**: a `.xmp` is created next to each photo.
5. Import the folder into Lightroom Classic. Keepers arrive with a red label, maybes yellow.

| Key | Action |
|---|---|
| `6` / `7` / `8` | keep / maybe / reject, then the next photo |
| `Shift+6` | keep this burst frame too (plain `6` leaves one keeper per burst) |
| `0` | back to the automatic decision |
| `←` `→` | previous / next photo or burst |
| `↑` `↓` | frame within a burst (grid: row) |
| `E` / `G` / `Space` | loupe / grid / toggle |

Export never overwrites an existing `.xmp`, including one from an earlier export: delete it by
hand to export that photo again ([ADR 0008](docs/adr/0008-export-next-to-photos.md)).

UI development: `make ui-install`, then `make ui-dev` (Vite on <http://localhost:5173>, proxying
`/api` to the running api) and `make ui-test`. These run on Node 22 LTS via `npx`.

## Photo descriptions

In the review, **Opisz** asks a vision model on your Mac for the car in the photo and a
one-sentence Polish draft for an Instagram post. **Opisz wybrane** does it in the background for every kept
photo. You can edit, copy and regenerate the text. It never changes keep/maybe/reject.

Off by default. To turn it on, with [Ollama](https://ollama.com) installed and running:

```bash
ollama pull qwen3.5:4b
```

Set `COMPOSE_PROFILES=gpu` and `CULL_VISION_MODEL=qwen3.5:4b` in `.env`, then run `make up`.
(To turn it off again, clear both and run `make down` and `make up`.)

Photos stay on the machine: cull refuses any address other than this computer and any Ollama
*cloud* model, before every photo. As a second lock you can switch off Ollama's cloud
features altogether by starting it with `OLLAMA_NO_CLOUD=1`. When the model is not sure about the car, the panel says
"nie wiem". Expect about 12 s per photo on an M1. To compare other models on your own photos:

```bash
make vision-trial PHOTOS="/path/to/folder" MODELS="model-a model-b"   # report in out/, local only
```

Details: [ADR 0013](docs/adr/0013-local-vision-model.md).

## Observability

`make up` also starts Prometheus, Grafana, Loki and Alloy. Open Grafana at
<http://127.0.0.1:3000> (local only, no login). The dashboards are provisioned from
`deploy/compose/grafana/`:

- **cull: przetwarzanie** — photos per minute, queue, time per analysis stage (preview,
  analysis, faces, thumbnails, storage, record), task errors and retries, API latency.
- **cull: decyzje** — keep/maybe/reject before and after your corrections, which automatic
  decisions you changed, jobs by state.
- **cull: logi** — all containers' logs. Paste a job id into *Szukaj* to see that job's lines;
  our services log JSON with `job_id` / `photo_id`.

The alert **Zawieszona analiza** turns red in Grafana when analyses are waiting but nothing has
progressed for `CULL_STUCK_AFTER_MINUTES` (default 10). It notifies nothing outside Grafana. The
raw metrics are at `http://127.0.0.1:8000/metrics` (see [ADR 0009](docs/adr/0009-self-instrumented-metrics.md)).

## Evaluation

How often is cull wrong compared with you? Review a folder in the UI, correct what you disagree
with, then **export the XMP**. Exporting marks the folder as reviewed, and a photo you did not
correct counts as agreement. Then, with the stack running:

```bash
make eval    # prints the report and saves out/eval-<date>.md (stays on this machine)
```

The report lists **rescued rejects** first (cull said reject, you kept it: the error that can
lose a photo), then **rejected keeps** (cull kept what you rejected), the confusion matrix,
per-label precision/recall and the overall agreement. It never changes thresholds; tune
`config.toml` yourself. Details and the blind spot: [ADR 0011](docs/adr/0011-ground-truth-from-ui-corrections.md).

## CI/CD

- **`ci.yml`** runs on every PR: lint and tests (with Postgres), UI checks, observability config
  checks, the image build with a Trivy scan, and the synthetic evaluation. Trivy fails the build
  on fixable CRITICAL vulnerabilities. The eval fails if cull rejects a photo it should keep, or
  if agreement on the synthetic set drops below `eval/baseline.json`. These checks are required to
  merge into `main`.
- **`release.yml`** runs on `main` and on `v*` tags. It re-runs the checks, builds each
  architecture on its own native runner, pushes by digest, scans each digest, and only then tags
  a multi-arch image with an SBOM and provenance:

```bash
docker pull ghcr.io/uciok/cull:main      # api, worker, migrations (linux/arm64 + linux/amd64)
docker pull ghcr.io/uciok/cull-ui:main   # review UI
```

Tags: `main` and `sha-<commit>` for every merge; `X.Y.Z` and `latest` for a `vX.Y.Z` tag.
Actions are pinned by commit SHA and Trivy by digest ([ADR 0010](docs/adr/0010-two-workflows-native-multiarch.md)).

## Kubernetes demo (k3s)

A throwaway environment that runs the same cull on real Kubernetes, built entirely from code:
a Lima VM (Ubuntu arm64), k3s provisioned by Ansible, and cull + Prometheus + Grafana deployed by
OpenTofu as Helm releases. Daily work stays on compose. See [ADR 0012](docs/adr/0012-k3s-demo-layers.md).

```bash
make k8s-tools   # once: lima, ansible, opentofu, helm, kubeconform, ansible-lint (Homebrew)
make k8s-up      # VM + k3s + deploy; prints the URLs
make k8s-status  # pods
make k8s-down    # deletes the VM and all its data
```

- UI: <http://127.0.0.1:18080>, Grafana: <http://127.0.0.1:13000>. Other ports than compose, so
  both can be configured at once, but do not run both: the VM takes about 6 GiB of RAM.
- By default it analyses a generated demo set (no people; safe to show on screen). To use your own
  folder: `PHOTOS_DIR="/path/to/photos" make k8s-up`. The folder is mounted read-only, and
  changing it needs `make k8s-down` first.
- XMP export is disabled here (photos are read-only in the cluster); export from compose.
- The images come from GHCR, pinned by digest in `infra/tofu/images.auto.tfvars`; the `cull` and
  `cull-ui` packages must be public.

## Development

```bash
make test    # pytest (synthetic fixtures only, no real photos in the repo)
make lint    # ruff + ruff format --check + mypy --strict
make test-db # throwaway Postgres for the DB tests; export the URL it prints
```

DB-backed tests (jobs, worker, API) run only when `CULL_TEST_DATABASE_URL` is set and are
skipped with that reason otherwise; CI always runs them against Postgres.

Architecture decisions live in [`docs/adr/`](docs/adr/).
