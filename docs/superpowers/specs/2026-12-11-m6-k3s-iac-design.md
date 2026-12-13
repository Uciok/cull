# M6 — k3s + Ansible + OpenTofu design

Status: approved by user · 2026-12-11

## Intent

cull runs every day on docker compose (`make up`). M6 adds a second, **demo** environment that
shows the same application on real Kubernetes, built entirely from code in the repo. It is a
portfolio piece for an AI DevOps role. On a screen share it has to show:

- host provisioning (Ansible against a real Linux VM);
- infrastructure as code (OpenTofu);
- packaging (our own Helm chart);
- pulling the signed-off images that M5 publishes to GHCR.

User decision: **"show and tear down"**. One command builds the environment, one command removes
it completely. Daily work stays on compose.

## Goals

- `make k8s-up` creates a Lima VM (Ubuntu arm64) and provisions k3s with Ansible. OpenTofu then
  deploys cull, Prometheus and Grafana. It ends by printing the UI and Grafana URLs.
- `make k8s-down` deletes the VM and all its data: nothing keeps running. *(Builder call.)*
  - It removes `out/k8s/`, the OpenTofu state, and the VM's Lima directory.
  - It keeps, as harmless caches: `out/demo-photos` (regenerated on demand), `infra/tofu/.terraform/`
    (provider cache) and Lima's image cache in `~/Library/Caches/lima`.
- **Photos (user decision "demo + PHOTOS_DIR"):**
  - By default the cluster analyzes a generated demo set: synthetic images with no people, safe
    to show on screen.
  - `PHOTOS_DIR=/path make k8s-up` mounts the user's own folder instead.
  - Photos are always read-only.
- The images come from GHCR (`ghcr.io/uciok/cull`, `cull-ui`) and are pulled anonymously.
- Prometheus and Grafana in the cluster use the same dashboards and alert files as compose, from
  `deploy/compose/grafana/`. The Loki-based logs dashboard is left out (see Non-goals).
- CI statically validates all new infrastructure code.

## Non-goals

- Persistence, backups, upgrades in place, or moving data between compose and k3s. Data lives on
  the VM disk and dies with it.
- XMP export in k3s. Photos are read-only everywhere in the cluster. The api in k3s answers export
  requests with a clear "export is disabled in this environment" error, and the UI shows it.
  Export stays a compose feature (ADR 0008).
- Loki and Alloy in the cluster. Logs are shown with `kubectl logs`. This saves about 1 GB RAM.
- kube-prometheus-stack, ingress controllers, TLS, multi-node, HA, GPU.
- Running both environments at once. k3s and compose are alternatives (16 GB RAM).
- A CI job that boots a cluster. CI validates statically; the end-to-end proof is `make k8s-up`.

## Anti-goals

- Anything reachable from the network. Services are exposed only on `127.0.0.1` of the Mac.
- Paid or registration-gated components:
  - no Bitnami charts or images (since 2025 only `latest` is free);
  - no Terraform Cloud;
  - no cloud state backends.
- Writes to the user's photo folder from the cluster.
- Hand steps that are not in the repo. A second `make k8s-up` on a clean Mac must produce the
  same environment.

## Constraints

- **Host:** MacBook M1, 16 GB RAM, macOS. Lima uses `vmType: vz` and `virtiofs` mounts.
- **Free and open source only:** Lima, Ansible, OpenTofu, Helm, k3s, kubeconform, ansible-lint,
  all from Homebrew or pip. Versions are pinned.
- **OpenTofu state** is local and gitignored. Providers: `helm`, `kubernetes`, `random`, from the
  OpenTofu registry, pinned in `.terraform.lock.hcl` (committed).
- **Images:** GHCR packages must be public (the user switches visibility after M5). Until then
  `k8s-up` fails at the image pull with a message that says so.
- **Pinning:** chart versions, the k3s version and the Ubuntu image are pinned, the same rule
  as M5.
- **Host tools (Homebrew), builder call:**
  - Homebrew cannot install exact versions. `make k8s-tools` installs lima, ansible, opentofu and
    helm with brew and prints the versions.
  - `k8s-up` asserts the minimum versions it was tested with (recorded in the Makefile) and
    fails with a clear message if a tool is older or missing.
  - `kubectl` already exists on the Mac and is checked the same way.
  - `kubeconform` is needed only in CI, as a pinned binary with a checksum.
- **Application images, builder call:**
  - The demo pins the images by digest (`ghcr.io/uciok/cull@sha256:…`) in
    `infra/tofu/images.auto.tfvars`, never `main`, so a second `make k8s-up` gets the same
    bytes.
  - Bumping the digest is a deliberate, reviewed change.
  - M6 ships in **two PRs**:
    1. The application changes (export switch, demo-set command). Once merged, `release.yml`
       publishes an image that has them.
    2. The infrastructure, pinned to that image's digest.
- **Code changes follow TDD:** the export switch and the demo-set command.

## Approaches (user chose 1)

1. **Lima → Ansible → OpenTofu → Helm (chosen).**
   - Lima creates the VM from a YAML file.
   - Ansible provisions the host over SSH: k3s, system settings, kubeconfig back to the Mac.
   - OpenTofu manages what runs in the cluster with `helm_release`.
   - Our chart describes the application.
   - Each layer has one responsibility.
2. **Ansible does everything** (`kubernetes.core.helm`). One tool fewer, but there is no IaC
   layer to show. Rejected.
3. **OpenTofu also creates the VM.** There is no mature free Lima provider, so it would be
   scripts in `local-exec`. Rejected.

## Decided parts

### VM (Lima): `infra/lima/cull.yaml`

- Ubuntu 24.04 arm64 cloud image, pinned by URL and digest.
- 4 CPUs, 6 GiB memory, 30 GiB disk.
- Mounts, all `writable: false`:
  - the photos folder (`PHOTOS_DIR`, or the demo set by default);
  - the repo's `models/` folder.
  - Both have fixed paths inside the VM (`/mnt/photos`, `/mnt/models`).
- `PHOTOS_DIR` is passed at create time. Changing it means `k8s-down` and `k8s-up` again (fits
  "show and tear down").
- Port forwarding: Lima forwards guest `127.0.0.1` ports to the Mac's `127.0.0.1`. The k3s API
  (6443) and the service ports below are reached that way.

### Host provisioning (Ansible): `infra/ansible/`

- The inventory is generated from `limactl show-ssh --format=config` (an SSH config file), so
  nothing is hard-coded.
- The `k3s` role:
  - installs a pinned k3s version with the official installer;
  - disables Traefik (`--disable traefik`), keeping ServiceLB;
  - writes `/etc/rancher/k3s/config.yaml`;
  - waits for the node to be Ready;
  - fetches the kubeconfig to `out/k8s/kubeconfig` (gitignored), rewritten to `127.0.0.1`.
- It asserts that both mounts exist and are read-only inside the VM, and fails otherwise.
- Idempotent: a second run reports no changes.

### Cluster contents (OpenTofu): `infra/tofu/`

- Providers `helm`, `kubernetes` and `random`, configured with `out/k8s/kubeconfig`.
- `random_password` for Postgres, stored in a Kubernetes Secret. No passwords live in the repo.
- `helm_release.cull_data` deploys chart `deploy/helm/cull-data` (Postgres, Redis, SeaweedFS)
  into namespace `cull` with `wait = true`.
- `helm_release.cull` deploys chart `deploy/helm/cull` (migrate, api, worker, ui) and
  `depends_on` the data release.
- Why two charts *(builder call)*: the migrate Job is a `pre-install,pre-upgrade` hook, and Helm
  runs hooks before the release's own resources. With Postgres in the same chart, the hook would
  wait for a database that does not exist yet. The split also mirrors compose's `depends_on`.
- `helm_release.prometheus`: `prometheus-community/prometheus`, pinned version, minimal values.
  - Off: alertmanager, pushgateway, node-exporter, kube-state-metrics.
  - It scrapes api `:8000/metrics` and worker `:9191`, with the same targets as
    `deploy/compose/prometheus/prometheus.yml`.
- `helm_release.grafana`: `grafana/grafana`, pinned version.
  - Anonymous Admin, the same as compose.
  - The Prometheus datasource keeps uid `prometheus`, so the dashboards work unchanged.
  - Dashboards and the stuck alert are loaded from the compose files with `file()`, so there is
    one source of truth. *(Builder call: what is shared.)*
    - **Shared as-is:** the dashboard JSONs `przetwarzanie.json` and `decyzje.json`, and
      `alerting/stuck.yaml`.
    - **Environment-neutral wording:** the alert's description is changed to "check that the
      worker is running and Redis is reachable; worker logs: Logi dashboard (compose) or
      `kubectl logs` (k3s)". This is a small M4 edit.
    - **Not shared:** `datasources.yaml`, which is environment config (compose has Loki and the
      `prometheus` host). The k3s datasource is defined in the Grafana chart values with the same
      uid `prometheus`.
    - **Left out:** `logi.json` (needs Loki).

### Our chart: `deploy/helm/cull/`

- **App:**
  - Deployments `api`, `worker` and `ui`.
  - A `migrate` Job as a Helm `pre-install,pre-upgrade` hook.
  - Images, tags and resources come from values. The default tag is `main`.
- **Infra** (in `deploy/helm/cull-data`):
  - StatefulSets `postgres` (`postgres:17-alpine`), `redis` and `seaweedfs`, on the same images
    and tags as compose.
  - Storage: k3s `local-path`, on the VM disk.
- **Service names** match compose (`api`, `postgres`, `redis`, `seaweedfs`), because the UI's
  nginx proxies to `api:8000`.
- **Config:** `config.example.toml` reaches the api as a ConfigMap, passed in by tofu with
  `file()`, because Helm `.Files` cannot read outside the chart.
- **Volumes:**
  - `hostPath` `/mnt/photos` → `/photos` (readOnly) in api and worker;
  - `/mnt/models` → `/models` (readOnly) in worker;
  - no `/export` mount at all.
- **Env:** the same `CULL_*` variables as compose, plus `CULL_EXPORT_ENABLED=false`.
- **Services:**
  - `ui` is `LoadBalancer` (k3s ServiceLB) on port 18080;
  - `grafana` (from its chart values) on 13000;
  - everything else is `ClusterIP`.
- **Ports:** 18080 and 13000 avoid clashing with compose's 8080 and 3000. Lima forwards them to
  the Mac's `127.0.0.1`.
- **Probes:** readiness and liveness on `/healthz` for api, matching compose healthchecks
  elsewhere.

### Application changes (TDD)

- `CULL_EXPORT_ENABLED` setting, default `true`. When it is `false`, `POST /jobs/{id}/export`
  returns 403 with `{"detail": "export is disabled in this environment"}`. It writes nothing and
  does not stamp `reviewed_at`. The UI shows the detail text as its error message.
- `python -m cull.evaluation demo-set --out DIR`:
  - writes the synthetic set into `DIR/Demo/`, in a folder so a job can target it;
  - is idempotent.
  - *(Builder call)* It also writes each image's capture time into its EXIF
    (`DateTimeOriginal`) with exiftool, which is already a cull dependency. The worker reads
    times with exiftool, so in the cluster the burst forms and the labels match the eval's
    expectations: keep, maybe and reject all appear.
  - It writes only its own new files in `out/`; it never touches user photos.
  - `make k8s-up` runs it into `out/demo-photos` when `PHOTOS_DIR` is not set.

### Make targets

- `k8s-tools`: `brew install` of lima, ansible, opentofu and helm. It runs once, after user
  approval, and prints the versions.
- `k8s-up`, in order:
  1. demo set (unless `PHOTOS_DIR` is set);
  2. `limactl start` from the YAML;
  3. `ansible-playbook`;
  4. `tofu init` + `tofu apply -auto-approve`;
  5. wait for the rollouts;
  6. print the URLs.
- `k8s-down`: `limactl delete -f cull`, then remove `out/k8s/` and the OpenTofu state.
- `k8s-status`: `kubectl get pods`.

### CI: new `k8s-config` job in `ci.yml`

- `helm lint`, plus `helm template` piped into `kubeconform -strict` against the k3s Kubernetes
  version.
- `tofu fmt -check` and `tofu validate`, with `-backend=false` and no cluster.
- `ansible-lint` and `ansible-playbook --syntax-check`.
- Lima YAML validated with `limactl validate`, if available on the runner; otherwise a yq schema
  check.
- Tools pinned (actions by SHA, binaries by version + checksum).
- After the first green run, the job is added to the required checks on `main`. That changes repo
  settings, so the exact request is shown to the user first.

## Docs

- ADR 0012: the layer split (Lima / Ansible / OpenTofu / Helm) and why; the demo-only scope; no
  Bitnami; read-only photos; export disabled; observability lite.
- README: a "Kubernetes demo (k3s)" section with the up/down/status commands, the ports, the RAM
  note and the `PHOTOS_DIR` override.
- CLAUDE.md: M6 rules (pinning, no export in k3s, compose files are the one source for
  dashboards).

## Left to the builder

- Exact resource requests and limits (they must fit in 6 GiB with Prometheus and Grafana).
- Chart template layout and helper names.
- How the inventory is generated (script vs Makefile).
- Exact pinned versions, chosen at implementation time and recorded in the plan ledger.
