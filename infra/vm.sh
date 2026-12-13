#!/usr/bin/env bash
# Creates or starts the k3s demo VM with the right photos mounted (called by `make k8s-vm`).
# PHOTOS_DIR is read from the environment, never expanded by make: any folder name is safe.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
vm=cull

if [ -n "${PHOTOS_DIR:-}" ]; then
  # Lima would silently create a missing folder on the Mac and mount it empty.
  if [ ! -d "$PHOTOS_DIR" ]; then
    echo "PHOTOS_DIR is not a folder: $PHOTOS_DIR" >&2
    exit 1
  fi
  photos="$(cd -- "$PHOTOS_DIR" && pwd)"
else
  photos="$root/out/demo-photos"
  (cd "$root" && uv run python -m cull.evaluation demo-set --out "$photos")
fi

if limactl list -q 2>/dev/null | grep -qx "$vm"; then
  # The mounts are fixed when the VM is created. Never show other photos than the ones asked for.
  mounted="$(limactl list --format '{{.Config.Param.photos}}' "$vm")"
  if [ "$mounted" != "$photos" ]; then
    echo "The demo VM already exists with other photos mounted:" >&2
    echo "  mounted: $mounted" >&2
    echo "  wanted:  $photos" >&2
    echo "run: make k8s-down" >&2
    exit 1
  fi
  exec limactl start --tty=false "$vm"
fi

exec limactl start --tty=false --name="$vm" \
  --param="photos=$photos" --param="models=$root/models" \
  "$root/infra/lima/cull.yaml"
