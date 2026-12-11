# M5 — CI/CD and evaluation design

Status: approved by user · 2026-12-11

## Intent

cull is a portfolio piece for an AI DevOps role. After M4 it runs, is observable, and is tested
on every PR, but nothing is published and nobody can say how often its decisions are wrong.
M5 adds two things:

1. **Delivery.** A merge to `main` (or a `v*` tag) publishes multi-arch images (arm64 for the
   MacBook and the M6 k3s VM, amd64 for a possible PC node) to GHCR. The images carry an SBOM
   and provenance, and they are scanned by Trivy. A PR cannot merge if its images have a fixable
   CRITICAL vulnerability.
2. **Evaluation.** A report of how cull's automatic decisions compare with the user's own
   decisions. Locally it runs on real reviewed folders (`make eval`). In CI the same counting
   code runs on a synthetic set as a regression gate.

## Goals

- `ci.yml` (PRs and pushes) also builds both images, scans them with Trivy, and runs the
  synthetic eval. Nothing is pushed.
- New `release.yml` (push to `main`, tags `v*`): native per-arch builds, a multi-arch manifest in
  GHCR for `cull` and `cull-ui`, buildx SBOM + provenance attestations, and a Trivy scan of the
  published images.
- Export marks a job as reviewed. `make eval` reports on reviewed folders only.
- The eval report is a confusion matrix plus the two errors that matter, with counts and file
  lists. It shows numbers only and never suggests thresholds.

## Non-goals

- Threshold suggestions or re-scoring with other thresholds. The user wants a report only and
  will tune `config.toml` by hand.
- Reading Lightroom XMP as ground truth. The user has no LrC-culled event, so UI corrections are
  the only source.
- cosign signing, Dependabot/Renovate, and switching compose to pull GHCR images. These are
  later work; M6 is the first consumer of the GHCR images.
- Deploying anywhere. "CD" in M5 means publishing images.

## Anti-goals

- Any real photo path, file name or metric leaving the machine. The local eval report stays on
  disk, gitignored; CI only ever sees the synthetic set.
- Elevated rights on PR workflows. Only `release.yml` gets `packages: write`, and it never runs
  for PRs.
- A Trivy gate that can never be green. Only CRITICAL vulnerabilities that have a fix available
  fail the build.

## Constraints

- Zero cost, no registration. The repo is public, so `ubuntu-24.04-arm` runners, GHCR and Trivy
  are free. The workflows use `GITHUB_TOKEN` only.
- Third-party actions are pinned by commit SHA. Trivy is pinned by version + digest (or the
  action by SHA): its action tags were hijacked in spring 2026.
- Originals are never touched (unchanged). The reviewed mark is a DB write, not a file write.
- Schema changes only via Alembic.
- TDD for the eval counting logic and for the reviewed mark.

## Approaches (CI/CD structure)

1. **Everything in `ci.yml`** with `if:` guards on the publish steps. One file, but every PR run
   is a workflow that holds `packages: write`, and the file fills up with conditions. Rejected.
2. **`ci.yml` for checks + separate `release.yml` for publishing** — **chosen by the user.**
   Least privilege: only the post-merge workflow can write packages. Each file has one job to do.
3. **Single runner with QEMU emulation for arm64.** Several times slower, and native arm64
   runners are free for public repos. Rejected.

## Evaluation: decided parts

### Ground truth (user decision: "export = reviewed")

- New nullable column `jobs.reviewed_at` (Alembic migration 0003).
- `export_job` sets `reviewed_at = now()` on every successful call, so a re-export refreshes it.
  It is set even when every file was skipped because its `.xmp` already exists: the user
  finished reviewing either way.
- The eval set is the photos of reviewed jobs, one row per file (`photo_path`) from its latest
  reviewed job. This is the same per-file dedupe as the M4 decision gauges.
- Truth is the override label if one exists, otherwise the automatic label. A file without an
  override counts as "the user agreed with cull".
- Photos with `status = error` (no automatic label) are left out of the matrix and reported as a
  count.

### Report (user decision: "report only")

- A 3×3 confusion matrix (cull's label × user's label) for keep/maybe/reject.
- Per-label precision and recall, and overall agreement.
- **Rescued rejects**: cull said `reject`, the user said `keep` or `maybe`. This is the only
  error that can lose a photo, so it is shown first, with the file list and each photo's reasons.
- **Rejected keeps**: cull said `keep`, the user said `reject`. This costs review time; shown
  with a file list.
- The scope: how many reviewed folders, how many files, how many errors left out.

### Where it runs

- The counting logic is a pure function in `cull` (pairs of auto/truth labels in, report object
  out), tested with TDD. The DB query that builds the pairs is a thin adapter, tested against
  Postgres like the M4 gauges.
- `make eval` runs the eval module inside the api container of the running compose stack
  (Postgres is not published to the host). It prints Markdown and saves a copy to
  `out/eval-<date>.md`, which is gitignored.
- **CI synthetic eval:**
  - A generator writes synthetic images with known expected labels into a temp dir: sharp,
    blurred, blown out, crushed, a bokeh subject, and a burst of near-identical frames. The best
    frame of the burst is expected to be `keep`, and the rest `maybe` (`series: best is X`), as
    `decide()` does today. M5 does not change any decision rule.
  - The real pipeline runs on them in-process (`cull.pipeline.run` on the uv runner, the same
    path as the CLI), and the same report function compares the result with the expected
    labels. The DB path (`reviewed_at`, the eval query) is covered by Postgres-backed tests
    instead. *(Builder call: in-process is cheap, and the service stack would add no signal
    about decision quality.)*
  - The Markdown report goes to the job's step summary.
  - The job fails on any rescued reject, or if agreement drops below the committed baseline
    (`eval/baseline.json`).

## CI/CD: decided parts

- **Image names:** `ghcr.io/uciok/cull` (api/worker/migrations, ADR 0007) and
  `ghcr.io/uciok/cull-ui`.
- **Tags:**
  - On push to `main`: `main` and `sha-<short>`.
  - On tag `vX.Y.Z`: `X.Y.Z` and `latest`.
  - Tags are generated by `docker/metadata-action`.
- **Publishing only after checks pass.** `ci.yml` becomes a reusable workflow
  (`workflow_call`). `release.yml` runs on push to `main` and on `v*` tags, and its first job
  calls `ci.yml`. The build jobs `needs:` it, so a red commit or tag never publishes. The checks
  job runs with `contents: read`, and only the publish jobs get `packages: write`.
  *(Builder call.)*
- **release.yml flow:**
  - A matrix of `{ubuntu-24.04: linux/amd64, ubuntu-24.04-arm: linux/arm64}` × `{cull, cull-ui}`
    builds each image and pushes it by digest.
  - A merge job creates the multi-arch manifest with `docker buildx imagetools create`. It
    first pushes the manifest by digest only, with no tags.
  - Trivy scans that digest, covering both platforms. Only if the scan passes are the tags
    (`main`, `sha-`, `X.Y.Z`, `latest`) applied to the digest. A vulnerable image is never
    reachable by tag. No SARIF upload, so no `security-events: write`. *(Builder call.)*
  - `permissions: packages: write, contents: read`, and `id-token`/`attestations` only if the
    attestation method needs them.
- **SBOM + provenance:** buildx `--sbom=true --provenance=mode=max` (registry attestations).
- **ci.yml changes:**
  - The existing `image` job keeps its smoke test and gains a Trivy scan of both local images:
    `--severity CRITICAL --ignore-unfixed --exit-code 1`, with a table report in the summary.
  - New `eval` job, which reuses the face-model cache.
- **Escape hatch for unfixable upstream CVEs.** A committed `.trivyignore` holds one CVE id per
  line, each with a reason comment and an `exp:` expiry date (Trivy drops an expired entry, so
  the gate turns red again). First, try a newer base image tag. *(Builder call.)*
- **Trivy DB:** cache the vulnerability DB between runs (`actions/cache`) to avoid rate limits on
  the DB download.

## Repository settings (user decisions)

- **Required checks on `main` (user: yes).** Once the final job names exist, the plan sets a
  ruleset or branch protection on `main` with `gh api`. It requires PRs to pass the `ci.yml`
  checks (lint-test, ui, observability-config, image incl. Trivy, eval). Job names are frozen
  after that. The user approved this setting change; the exact request is shown before it runs.

- **Public GHCR packages (user: yes).** After the first successful release run, the user switches
  `cull` and `cull-ui` to public in the package settings. GitHub allows this only through the UI.
  The plan includes this as a manual step, and the README shows an anonymous `docker pull`. Why:
  M6 k3s pulls without a registry secret, and recruiters can pull and inspect the images.

## Docs

- ADR 0010: two workflows and least privilege; native multi-arch, no QEMU; Trivy gate policy and
  pinning.
- ADR 0011: ground truth = UI corrections on exported folders; what that measures and its blind
  spot (exporting before the review is finished inflates agreement).
- README: CI/CD and Evaluation sections, M5 status. CLAUDE.md: rules for workflows (pinning,
  permissions) and eval (no real data to CI).

## Left to the builder

- Exact synthetic generator layout and the number of images per class.
- Whether the eval CLI is `python -m cull.eval` or a script entry point.
- Markdown formatting of the report.
- How the Trivy DB cache key is built.
