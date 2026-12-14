# cull — project conventions

Local photo-culling pipeline (Sony ARW -> keep/maybe/reject -> Lightroom Classic XMP).
Roadmap and decisions: `docs/adr/`, milestone plans in `docs/superpowers/plans/`.

## Hard rules
- Originals are never modified, moved or deleted. Open source files read-only.
- Never overwrite an existing `.xmp` (always open with mode `"x"`).
- No network calls with photo data. No paid APIs/services, nothing requiring registration.
- No photos of people in the repo. Tests generate synthetic images at runtime.
- Thresholds live in config (`config.example.toml`), never hard-coded in logic.

## Conventions
- English for code, comments, commits, docs. Conventional Commits, small commits.
- TDD for scoring and decision logic: failing test first.
- Python 3.12 via `uv`; `src/` layout; pure functions for scoring, thin adapters for I/O
  (rawpy, exiftool, YuNet/MediaPipe).
- Decision reasons are human-readable with numbers, e.g. `sharpness 12.3 < 40.0`.

## Commands
- `make install` — sync deps
- `make test` — pytest
- `make lint` — ruff + ruff format --check + mypy (strict)
- `make models` — download the face models, YuNet + MediaPipe (once)
- `make test-db` — throwaway Postgres; tests need `CULL_TEST_DATABASE_URL` (it prints it)
- `make up` / `down` / `logs` / `ps` — docker compose stack (`deploy/compose/compose.yaml`)
- `make eval` — evaluation report on reviewed (exported) folders; needs the stack running
- `make vision-trial PHOTOS=... MODELS="a b"` — compare local vision models (report in `out/`)
- `make k8s-up` / `k8s-down` / `k8s-status` — the k3s demo (Lima + Ansible + OpenTofu + Helm)
- `make ui-install` / `ui-dev` / `ui-test` — Vue UI in `ui/` (Node 22 via npx; local Node may differ)

## Services (M2)
- `cull.api` (FastAPI) and `cull.worker` (Dramatiq) share the core; one image (ADR 0007).
- Schema changes only via Alembic (`migrations/`); never create tables by hand.
- Series/decision logic lives once, in `cull.pipeline.finalize`; the worker must reuse it.
- Photos mounted read-only at `/photos`; only the api port is published, on 127.0.0.1.

## Review UI (M3)
- `ui/` is a separate Vue 3 + Vite + TS app and image (nginx, proxies `/api/` to the api).
- Review logic stays in pure, tested modules (`ui/src/review/`); views stay thin.
- Export writes `.xmp` next to photos only through the api's `/export` mount, create-only
  (ADR 0008). The worker never gets a writable mount.

## Observability (M4)
- Configs live in `deploy/compose/{prometheus,loki,alloy,grafana}`; dashboards and the alert
  are provisioned files, never edited only in the Grafana UI.
- Metric labels never carry photo ids or paths; per-photo detail goes to JSON logs (`cull.logs`).
- Worker code must not import `prometheus_client` at module level (multiprocess mode, ADR 0009).
- Application metric definitions (stuck, decisions, corrections) are tested code in
  `cull.api.metrics`, not SQL/PromQL only.

## CI/CD and evaluation (M5)
- `ci.yml` = checks (PRs, `workflow_call`); `release.yml` = publishing. Only release build/publish
  jobs get `packages: write` (ADR 0010).
- Pin every action by commit SHA (`# vX.Y.Z` comment) and Trivy/actionlint images by digest.
  Never reference a bare tag.
- `ci.yml` job ids are required checks on `main`: never rename them.
- Images are tagged only after Trivy passes on their digest. Fix fixable CRITICALs by bumping the
  base image first; `.trivyignore` entries need a reason and an `exp:` date.
- Eval counting lives in `cull.evaluation.report` (pure, tested). Real eval data never goes to CI
  or the repo; CI uses only `cull.evaluation.synthetic`.
- Export sets `jobs.reviewed_at`; evaluation reads only reviewed jobs (ADR 0011).

## k3s demo (M6)
- Layers: Lima (VM) → Ansible (k3s) → OpenTofu (Helm releases) → charts in `deploy/helm/` (ADR 0012).
- Images are pinned by digest in `infra/tofu/images.auto.tfvars`; never deploy a bare tag.
- No `/export` mount and no writable photo mount in the cluster; `CULL_EXPORT_ENABLED=false`.
  `deploy/helm/check.sh` enforces it (CI job `k8s-config`).
- Dashboards and the alert are edited only in `deploy/compose/grafana/`; the cluster reuses them.
- Pin k3s, chart versions, providers (lock file) and the Ubuntu image; tool minimums live in
  `infra/check-tools.sh`.

## Photo descriptions (M7)
- Photos go only to Ollama on this machine. Every call goes through `cull.vision.VisionClient`,
  which checks the address and refuses cloud models before each photo (ADR 0013).
- Descriptions never touch labels, overrides or `reviewed_at`.
- `cull.worker.vision` stays light (no MediaPipe, no RAW): the api imports it. Its queue and
  compose service are separate from the analysis worker.
- Tests use a fake Ollama. Trial reports contain photos: they stay in `out/`, never in the repo.
