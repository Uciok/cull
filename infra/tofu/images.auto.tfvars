# Images the demo runs, pinned by digest so every `make k8s-up` gets the same bytes.
# Bump deliberately: docker buildx imagetools inspect ghcr.io/uciok/cull:sha-<commit>
cull_image = "ghcr.io/uciok/cull@sha256:137d89b9af2989a3bea714f230e57459db9948af96995de00d98e51d6bab37de"
ui_image   = "ghcr.io/uciok/cull-ui@sha256:8340833f958717bb184533206bcfeaf9aae5bfa82b273fd98207d1f4421324a0"
