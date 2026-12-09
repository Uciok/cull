# ADR 0004: YuNet for detection, MediaPipe blendshapes for closed eyes

**Status:** accepted · 2026-12-09 · supersedes the EAR approach from the M1 plan

## Context
The first version ran MediaPipe Face Landmarker on the whole frame and judged eyes with the Eye
Aspect Ratio (EAR). On real photos it found **0 faces in 29 travel shots** with people in them:
the landmarker's built-in detector is short-range (selfie distance), while faces in event
frames are 70–130 px wide. EAR also reads a smile or a squint as a closed eye.

Face-region sharpness was also used for the decision. Real sharp portraits scored 18–35 on the
face against a frame threshold of 40, so every one of them was rejected: skin is smooth by nature.

## Decision
- **Detection:** OpenCV YuNet (`FaceDetectorYN`, ~230 KB ONNX, MIT licence) on the frame
  downscaled to a 2400 px long edge, score ≥ 0.85 (architecture false positives scored 0.74–0.77).
- **Eyes:** MediaPipe Face Landmarker on a square crop of each face (≥ 40 px) with
  `output_face_blendshapes`; an eye is closed when `eyeBlink` > 0.6. Open eyes measured
  0.0–0.5. Smaller faces get no eye verdict and never count as closed.
- **Sharpness:** the decision uses the frame metric (sharpest 3×3 tile). Face sharpness is
  reported (`face_sharpness`) but not used, until it is calibrated on a real culled event.
- Default sharpness thresholds lowered to 10 / 25 (sharp low-light portraits: 37–69;
  simulated missed focus: ~2). Provisional until the M5 evaluation.

## Consequences
- Two models instead of one (`make models`), both local and free.
- Missed focus on a person against a sharp background is not caught yet; this is the first
  thing to calibrate with `face_sharpness` once there is labelled event data.
