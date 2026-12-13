# infra — the k3s demo (M6)

Each layer does one job (ADR 0012):

| Layer | Path | Job |
|---|---|---|
| Lima | `infra/lima/cull.yaml` | Ubuntu arm64 VM; photos and models mounted read-only |
| Ansible | `infra/ansible/` | provisions the VM: k3s, kubeconfig back to the Mac |
| OpenTofu | `infra/tofu/` | what runs in the cluster: Helm releases, secrets |
| Helm | `deploy/helm/` | how cull is packaged (`cull-data`, `cull`) |

`make k8s-up` runs them in that order; `make k8s-down` deletes the VM and all state.
`infra/check-tools.sh` holds the tool versions the demo was tested with.
