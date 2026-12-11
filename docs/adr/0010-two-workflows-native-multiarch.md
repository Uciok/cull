# ADR 0010: Checks and publishing are separate workflows; native multi-arch; scan before tag

**Status:** accepted · 2026-12-11

## Context
M5 publishes the `cull` and `cull-ui` images to GHCR for the MacBook (arm64), the M6 k3s VM
(arm64) and a possible PC node (amd64). Publishing needs `packages: write`. PR runs execute code
from the PR branch, so they should hold no write rights. In March 2026 the `trivy-action` and
`setup-trivy` tags and the Trivy 0.69.4–0.69.6 releases were hijacked (GHSA-69fq-xp46-6x23).
Anyone who pulled a tag in that window ran credential-stealing code.

## Decision
- **Two workflows.**
  - `ci.yml` runs on PRs and is callable (`workflow_call`). It holds only `contents: read`
    and runs lint/tests, UI, the observability configs, the image build with a Trivy scan, and
    the synthetic eval.
  - `release.yml` runs on push to `main` and on `v*` tags. Its first job calls `ci.yml`, so a red
    commit never publishes. Only its build and publish jobs get `packages: write`.
- **Native per-arch builds.** amd64 builds on `ubuntu-24.04` and arm64 on `ubuntu-24.04-arm`.
  There is no QEMU emulation, which would be several times slower. Both runners are free for
  public repos.
- **Push by digest, scan, then tag.**
  - Each per-arch image is pushed without a tag, and Trivy scans that digest.
  - Only when both pass does `buildx imagetools create` make the multi-arch manifest with its
    tags: `main` and `sha-<short>` on main; `X.Y.Z` and `latest` on `vX.Y.Z`.
  - A vulnerable image is never reachable by tag.
- **Trivy policy.**
  - The build fails on CRITICAL vulnerabilities that have a fix (`--ignore-unfixed`): an
    unfixable upstream CVE must not block every build forever.
  - The first fix is a newer base image tag. This happened in M5: `nginx:1.29-alpine` carried a
    fixable critical brotli CVE, so we moved to 1.30.
  - Only then may `.trivyignore` be used: one CVE per line, with a reason and an `exp:` date, so
    an ignore cannot outlive its reason.
- **Pinning.** Every action is pinned by commit SHA (with a version comment). Trivy and
  actionlint images are pinned by digest. A tag can be moved; a digest cannot.
- **Attestations.** buildx attaches an SBOM and SLSA provenance (`mode=max`) to every image.
- **Public packages.** Both GHCR packages are public, so k3s pulls them without a registry
  secret and anyone can inspect them. The images contain only code and libraries: no models,
  photos or secrets.

## Consequences
- `ci.yml` runs once per PR and once inside each release; it no longer runs on its own on
  `main` pushes.
- The job ids of `ci.yml` are required status checks on `main`; renaming one blocks merges until
  the ruleset is updated.
- Pinned SHAs and digests go stale; bumping them is a deliberate, reviewed change.
- Signing with cosign and automated dependency updates are left for later.
