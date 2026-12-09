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
| M2 — API + queue + workers (docker compose) | planned |
| M3 — Vue review UI | planned |
| M4 — Prometheus / Grafana / Loki | planned |
| M5 — Full CI/CD + evaluation | planned |
| M6 — k3s + Ansible + OpenTofu | planned |
| M7 — Local vision model (Ollama) | planned |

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

## Development

```bash
make test    # pytest (synthetic fixtures only, no real photos in the repo)
make lint    # ruff + ruff format --check + mypy --strict
```

Architecture decisions live in [`docs/adr/`](docs/adr/).
