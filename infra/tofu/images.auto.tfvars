# Images the demo runs, pinned by digest so every `make k8s-up` gets the same bytes.
# Bump deliberately: docker buildx imagetools inspect ghcr.io/uciok/cull:sha-<commit>
cull_image = "ghcr.io/uciok/cull@sha256:17ea9114b03a110e8b6d0296a6dc711b6dbde35ed3ee0b71284fcbb13f32dec3"
ui_image   = "ghcr.io/uciok/cull-ui@sha256:9a47d18cd61c0a7d9b4d30f880d3cbea4558aab778fac4893757055174447309"
