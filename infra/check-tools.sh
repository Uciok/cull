#!/usr/bin/env bash
# Fails unless every k3s-demo tool is installed at (at least) the version it was tested with.
# Homebrew cannot install exact versions, so this is the pin: `make k8s-tools` installs them.
set -euo pipefail

# tool  minimum  command printing the version
checks=(
  "limactl 2.3.1 limactl --version"
  "ansible-playbook 2.22.1 ansible-playbook --version"
  "tofu 1.13.11 tofu version"
  "helm 4.3.3 helm version --short"
  "kubectl 1.36.1 kubectl version --client"
)

ver_ge() { [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -1)" = "$2" ]; }

status=0
for line in "${checks[@]}"; do
  read -r tool min cmd <<<"$line"
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "missing: $tool (>= $min)"; status=1; continue
  fi
  have=$($cmd 2>/dev/null | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
  if ! ver_ge "${have:-0}" "$min"; then
    echo "too old: $tool $have (need >= $min)"; status=1
  fi
done
if [ "$status" -ne 0 ]; then echo "run: make k8s-tools"; fi
exit "$status"
