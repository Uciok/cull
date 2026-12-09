# M3 — review UI design

Status: approaches chosen, builder check done, pending user approval · 2026-12-09

## Intent

The photographer culls every event in Lightroom Classic today. He imports everything, goes
through every frame on the keyboard and presses `6` (red label) on the ones he likes. Then he
reviews the red ones a second time. The tiring part is the number of near-identical burst
frames.

M3 moves that first cull **before** Lightroom:

1. Copy the SD card to a folder.
2. In the cull UI, pick the folder and start the analysis.
3. Review on the keyboard, with bursts collapsed into one decision each.
4. Press **Export**: `.xmp` sidecars are written next to the photos.
5. Import into Lightroom. Photos arrive already labelled red (keep) or yellow (maybe).

Success means the review is faster than his Lightroom pass, mostly because a 7-frame burst is
one decision instead of seven, and nothing he decided gets lost on the way into Lightroom.
It is also the visible front of an AI DevOps portfolio project. The UI ships as its own
container and CI job.

## Goals

- Start a job from the UI by browsing folders under `PHOTOS_DIR`; see its progress live.
- **Loupe mode (E):** one large preview at a time. Bursts are one item, with a strip of their
  frames. The automatic reasons and metrics show next to the photo. Lightroom-like keys.
- **Grid mode (G):** thumbnails, with bursts stacked as one tile with a frame count. Used for
  the second pass, e.g. filter "keep", and for checking what the machine rejected.
- Filters: effective label (keep / maybe / reject / all), reason category, "changed by me".
- Manual decisions saved immediately through the existing `PATCH /photos/{id}` (they belong to
  the file and survive re-runs, per M2).
- **Export** writes Lightroom-readable sidecars next to the photos and reports what it wrote and
  what it skipped.

## Non-goals

- Editing, rating beyond the label mapping, or any metadata other than what `render_xmp` writes.
- Writing to Lightroom's catalog. Multi-user, auth, mobile layout.
- Deleting or moving rejected photos. The UI never touches photo files except creating `.xmp`.

## Anti-goals (failure even if it "works")

- Any modification of an existing file in the photo folder. Export only **creates** `.xmp`
  files and never overwrites one, not even a sidecar cull wrote itself (user decision; ADR 0001
  and the CLAUDE.md hard rule stand unchanged).
- A keypress that changes a decision without visible feedback, or a decision lost because the
  request failed silently.
- A UI that needs the mouse for the main loop.
- UI reachable from outside the Mac (only `127.0.0.1`).

## Approaches considered

**Screen layout:** loupe + burst strip (A), grid with stacked bursts (B), or both, switched with
keys as in Lightroom (C). **User chose C.**

**Delivery:**

| | A. Separate `ui` container (chosen) | B. Served by FastAPI from the Python image |
|---|---|---|
| Runtime | nginx serving the static Vite build; proxies `/api/` to the api | `StaticFiles` in the api |
| Image | own image, tens of MB | Node build stage added to the 1.65 GB Python image |
| CI / deploy | own CI job; own k3s deployment + ingress in M6 | rebuilt with every backend change |

**User chose A.** Front and back are built, tested, scanned and deployed independently, which is
also the point of the portfolio. Server-rendered HTML (e.g. HTMX) was ruled out: the roadmap
names Vue, and keyboard-driven review needs client-side state anyway.

## Design

### Workflow change (user decision)

Cull runs before the Lightroom import. README and the UI's empty state say so. Sidecars written
after an import would need *Read Metadata from Files*, which replaces catalog metadata.

### Keyboard (loupe and grid)

| Key | Action |
|---|---|
| `6` / `7` / `8` | keep / maybe / reject for the current frame, then advance to the next item (loupe) |
| `0` | clear my decision (back to the automatic one) |
| `←` / `→` | previous / next item (in grid: move selection) |
| `↑` / `↓` | previous / next frame inside the current burst (loupe) / row (grid) |
| `E` / `G` / `Space` | loupe / grid / toggle |
| `Shift+6` | keep this frame **in addition to** the burst's other keepers |

**Burst rule (confirmed by the user).** A burst should end with one keeper, so plain `6` on a
frame makes it keep and turns every other frame of the same burst whose effective label is keep
into maybe. These are saved as ordinary overrides: they are the photographer's choice of one
frame over the others, show up under "changed by me" and count as his decisions in M5.
`Shift+6` keeps the frame without demoting the others. `0` clears the override of the current
frame only; it does not restore siblings demoted earlier.

The whole keypress (the frame plus its demoted siblings) is saved **atomically** with one call
(`POST /overrides`, below): either all of it is stored or none of it, with a visible error and
rollback in the UI.

### Screens

1. **Start:** folder browser under `PHOTOS_DIR` (one level at a time, breadcrumb), button
   "Analizuj ten folder", list of recent jobs with status and counts.
2. **Job progress:** `done/total` polled every 2 s; opens the review when `done`.
3. **Review:** top bar with folder name, label counts as filter chips, reason filter, position
   `412 / 1240`, Export button. Loupe or grid below. A side panel shows the automatic label and
   reasons, the metrics, burst size and time span, and the manual label if set.
4. **Export result:** written, skipped because a sidecar already exists, skipped because the
   photo errored with no manual decision. Each skipped file is listed.

Items are ordered by capture time (then path). A burst is ordered the same way, with the
automatic best frame shown first in loupe.

**Filters and bursts (assistant's call).** Filters apply to frames. A burst is shown when at
least one of its frames matches, and only the matching frames are stepped through (loupe) or
counted on its tile (grid). The tile's cover is the burst's current keeper if it matches,
otherwise the first matching frame. The position counter (`412 / 1240`) counts items after
filtering. So the second pass, with filter "keep", shows exactly the chosen frames.

### API additions (FastAPI, TDD)

- `GET /folders?path=<rel>`: subfolders of a folder under the photos root (hidden ones skipped),
  each with the number of photos a job on it would analyse. The count is recursive and uses the
  same `discover()` as jobs (a RAW+JPG pair counts once), so the number shown is what
  "Analizuj" will process. Same path validation as `POST /jobs`; the root itself may be listed.
- `POST /overrides`: body `{"changes": [{"photo_id": ..., "label": "keep"|"maybe"|"reject"|null}]}`,
  applied in one transaction (all or nothing). Returns the updated photos. Used for every UI
  decision; `PATCH /photos/{id}` stays for single changes and curl.
- `GET /photos` gains `order=captured` (capture time, then path). The UI loads a whole job
  through the existing pagination (≤ 500 per page) and groups bursts by `series_id` on the
  client. A 3000-photo job is about 1–2 MB of JSON, fine on localhost.
- `POST /jobs/{id}/export` → `{written, skipped_exists, skipped_error, files: [...]}`.
  Only for jobs in status `done` (`409` otherwise).

### Export

- The api gets a **second mount of the same folder, writable, at `/export`**. Reads keep using
  `/photos:ro`; only the export code writes, and only through `/export`. The worker stays
  read-only.
- One sidecar per photo: `<name>.xmp` next to it, as the CLI's `--sidecars` does.
  - Label and rating come from the **effective** label, using the job's config snapshot (`xmp`
    styles).
  - Reasons are the automatic ones, plus `manual: <label>` when overridden.
  - Errored photos without a manual decision are skipped, as in the CLI.
- **Never overwrite (user decision).** Sidecars are created with mode `"x"` through the existing
  `write_xmp`. Any existing `.xmp` is skipped and listed, including one an earlier export wrote.
  To export a corrected decision again, the photographer deletes that `.xmp` by hand. The UI
  says this in the export result, and the export button's confirmation states that export is
  one-shot per file. ADR 0008 records the writable `/export` mount and this behaviour.

### Frontend stack

Vue 3 + Vite + TypeScript, Vue Router, no UI component library: a dark, Lightroom-like theme
with own CSS. State is held in composables; a store library is optional, the builder decides.
Previews of the next two items are prefetched. Decision changes are optimistic, with a visible
error and rollback if the request fails. Quality gates: ESLint, `vue-tsc` type-check, Vitest for
logic (burst grouping, keyboard reducer, filters). Lives in `ui/`.

### Containers and CI

- `ui/Dockerfile`: `node:22-alpine` build stage, then pinned `nginx:alpine` serving `dist/`, with
  `/api/` proxied to `api:8000` and SPA fallback. Compose service `ui` on `127.0.0.1:8080`;
  the api stays on `127.0.0.1:8000` for curl and Swagger.
- `make up` prints the UI URL. `make ui-dev` runs the Vite dev server with a proxy to the api.
- CI: new job `ui` (npm ci, lint, type-check, test, build); the `image` job builds both images.

## Decided by the user

- Export writes sidecars next to the photos (option A).
- Cull runs before the Lightroom import.
- Both modes, loupe and grid, switched by keys (layout C).
- Separate `ui` container served by nginx (delivery A).
- Export never overwrites any existing `.xmp`, even one cull wrote.
- Burst rule: `6` keeps one frame and demotes the burst's other keepers to maybe; `Shift+6` adds
  a keeper; `0` clears the current frame only.

## Assistant's calls (to confirm while reading)

- Filters apply to frames; bursts shown if any frame matches.
- Folder counts are recursive, matching what a job analyses.
- Atomic `POST /overrides` for multi-frame keypresses.
- The writable `/export` mount on the api only.
- UI on port 8080; the api stays published for curl and Swagger.

## Left to the builder

- Visual details within the dark Lightroom-like direction, component structure, store choice.
- Prefetch depth, polling interval tuning, pagination size used by the UI.
- nginx config details, cache headers for built assets.
