# ADR 0012: k3s demo built in layers — Lima, Ansible, OpenTofu, Helm

**Status:** accepted · 2026-12-11

## Context
cull runs daily on docker compose. M6 adds a second environment that shows the same
application on real Kubernetes, built only from code in the repo, for a portfolio demo. The
user's scope is "show and tear down": one command builds it, one removes it. It runs on the same
16 GB MacBook as compose and Lightroom, so it is an alternative to compose, not a companion.

## Decision
- **Four layers, one job each.**
  - **Lima** creates an Ubuntu arm64 VM (`vz`, virtiofs) from `infra/lima/cull.yaml`. It mounts
    the photos and models folders read-only and forwards only 6443, 18080 and 13000 to the Mac's
    127.0.0.1.
  - **Ansible** provisions the host: it checks the mounts are read-only, installs a pinned k3s
    (Traefik off) and writes the kubeconfig back. It is idempotent: a second run reports
    `changed=0`.
  - **OpenTofu** owns what runs in the cluster:
    - the namespace and a generated Postgres password (`random_password`, never in the repo);
    - four Helm releases, in order: `cull-data`, `cull`, `prometheus`, `grafana`.
  - **Helm** packages cull: `deploy/helm/cull-data` (Postgres, Redis, SeaweedFS) and
    `deploy/helm/cull` (migrate hook, api, worker, ui).
- **Rejected alternatives.**
  - All in Ansible (`kubernetes.core.helm`): no IaC layer left to show.
  - OpenTofu creating the VM: no mature free Lima provider, only scripts in `local-exec`.
- **Two charts.** The migrate Job is a `pre-install` hook, and Helm runs hooks before a release's
  own resources. Postgres therefore lives in an earlier release, mirroring compose's
  `depends_on`.
- **No Bitnami.** Since 2025, Bitnami charts and images are free only as `latest`. The data
  services are small StatefulSets on the same official images as compose.
- **Images by digest** (`infra/tofu/images.auto.tfvars`), so every `make k8s-up` runs the same
  bytes. A tofu validation rejects tag-only references.
- **Read-only photos, no export.**
  - No pod mounts the photos writable or has an `/export` mount.
  - The app runs with `CULL_EXPORT_ENABLED=false` and answers export with a clear 403.
  - `deploy/helm/check_render.py` enforces both in CI.
- **Observability lite.**
  - Prometheus (server only) and Grafana, with the same dashboard JSONs and stuck alert files
    as compose.
  - The datasource is per environment, with the same uid `prometheus`.
  - No Loki or Alloy: logs come from `kubectl logs`, which saves about 1 GB.
  - Prometheus's default scrape jobs are disabled, so each pod is scraped once.
- **Exposure** only on the Mac's 127.0.0.1: k3s ServiceLB, then Lima's port forwarding. The
  ports differ from compose's (18080, 13000).

## Consequences
- `make k8s-up` takes a few minutes the first time (Ubuntu image, k3s, image pulls) and needs
  about 6 GiB of RAM. Do not run it next to `make up`.
- Data lives on the VM disk and dies with `make k8s-down`. There is no upgrade path by design.
- The app images must be published and public in GHCR before the demo can pull them. Moving the
  demo to a newer image is a reviewed digest bump.
