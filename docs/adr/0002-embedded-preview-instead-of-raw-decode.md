# ADR 0002: Score the embedded JPEG preview, not a full RAW decode

**Status:** accepted · 2026-12-09

## Context
A Sony a7 III ARW is ~24 MP. Demosaicing it takes hundreds of ms and a lot of memory per file;
an event has 1–3k frames. Every ARW already contains a camera-rendered JPEG preview
(about 1616×1080).

## Decision
Extract the embedded preview with `rawpy.extract_thumb()` and run every metric on it. All
sharpness measurements are taken after resizing to a 1600 px long edge, so thresholds don't
depend on the camera or the input size.

## Consequences
- Throughput is bounded by JPEG decode, roughly an order of magnitude faster than demosaicing.
- Fine focus errors visible only at 100 % on the full sensor can be missed; thresholds are
  calibrated against the user's own selection to compensate.
- An ARW without an embedded JPEG is reported as an error, not silently skipped.
