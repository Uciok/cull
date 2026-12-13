#!/usr/bin/env bash
# Static checks of the k3s demo charts; run locally and in CI (k8s-config job).
set -euo pipefail
cd "$(dirname "$0")"

K8S_VERSION="${K8S_VERSION:-1.37.0}"  # the pinned k3s minor (infra/ansible/roles/k3s)
render() {
  helm template cull-data ./cull-data --namespace cull
  helm template cull ./cull --namespace cull --set-string configToml='# empty'
}

helm lint ./cull-data ./cull
render | kubeconform -strict -summary -kubernetes-version "$K8S_VERSION"
render | uv run --quiet --no-project --with pyyaml==6.0.2 python check_render.py
