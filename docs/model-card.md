# Model Card

## What's actually running by default

**No model is loaded by default.** `MODEL_PROVIDER=synthetic` (the default) uses
`SyntheticDetector` — a seeded-random-number generator producing plausible bounding boxes,
never a real prediction. Every response that touches it is marked `is_real: false` in the API
and labeled "Simulation only" in the dashboard. This was a deliberate choice for this
environment: no camera hardware, no GPU, and no verified checkpoint were available, and the
brief explicitly prohibits presenting fabricated output as a real prediction or pretending a
checkpoint was tested when it wasn't.

## Detector interface

`app/services/detector_service.py` defines `PeopleDetector` with three implementations:

| Adapter | Purpose | `is_real` |
|---|---|---|
| `MockDetector` | Returns exactly the detections the caller supplies. Used in tests. | `false` |
| `SyntheticDetector` | Seeded RNG bounding boxes, for demoing the perception pipeline without a camera. | `false` |
| `UltralyticsYoloDetector` | Real adapter over the [Ultralytics](https://github.com/ultralytics/ultralytics) library. | `true` |

## The real adapter, if you enable it

- **Provider:** Ultralytics (`pip install ultralytics`, in `backend/requirements-ml.txt`).
- **Repository / model name:** configurable via `MODEL_NAME`. Two supported forms:
  1. A **local weights path** (e.g. `MODEL_NAME=/models/yolov8n.pt`) — nothing is downloaded
     by this codebase in this case.
  2. An **Ultralytics model alias** (e.g. `MODEL_NAME=yolov8n.pt`) — Ultralytics itself
     downloads that specific small checkpoint (~6MB for `yolov8n`) from its own release
     assets on first use. This is the *only* automatic download this system performs, and
     only when `MODEL_PROVIDER=ultralytics` is explicitly set.
- **Revision:** `MODEL_REVISION` is recorded in logs and `ModelInfo` for traceability; the
  Ultralytics Python API does not itself pin git-style revisions for release checkpoints the
  way Hugging Face Hub does, so this field is informational unless you supply your own
  versioned local weights path.
- **Task:** person detection (bounding box + confidence). The adapter filters to
  `class_name in {"person"}` by default (configurable via the `person_class_names`
  constructor argument) — venue objects (barriers, signage) are not detected by this model;
  extending detection to venue objects would need either a fine-tuned checkpoint or a
  second model, and is out of scope for this MVP.
- **Input format:** a BGR `numpy.ndarray` frame (OpenCV convention) or an image path.
- **Output format:** `Detection` objects (`bounding_box`, `confidence`, `class_name`,
  `timestamp`, `camera_id`) — the codebase's own schema, not Ultralytics' raw `Results`
  object; the adapter is the translation boundary.
- **License:** Ultralytics YOLOv8 is released under **AGPL-3.0** (or a commercial Ultralytics
  Enterprise license) — anyone deploying this adapter with real Ultralytics weights must
  confirm their license terms are satisfied for their deployment (AGPL has network-use
  copyleft implications for a hosted service). This is a genuine operational decision the
  brief flags explicitly ("record license" and "why it was selected") — it is **not**
  resolved by this repository and must be reviewed before production use.
- **Resource requirements:** CPU-capable for the `n`(ano)/`s`(mall) checkpoints at real-time
  or near-real-time rates on modern hardware; GPU recommended for larger checkpoints or
  higher frame rates. `DEVICE=auto` picks CUDA if `torch.cuda.is_available()`, else CPU.
- **Known limitations:** single-class (person) detection only; no re-identification across
  cameras (see [limitations.md](limitations.md)); accuracy in dense crowds with heavy
  occlusion is a known weak point for generic YOLO checkpoints and would need venue-specific
  fine-tuning for production confidence.
- **Why Ultralytics YOLO instead of a Hugging Face detection model:** the brief requires "a
  YOLO-compatible detector" and explicitly forbids using a Hugging Face model as a detector
  without verifying it's actually suitable, and forbids inventing/assuming compatibility.
  Ultralytics is the reference, actively-maintained YOLO implementation with a stable,
  well-documented Python API — the safest choice that satisfies the requirement without
  fabricating a Hugging Face checkpoint claim.

## Hugging Face usage in this project

None is wired in for the MVP's core detection path, for the reason above. The brief lists
Hugging Face Hub / Transformers / Datasets as optional components for tasks where a
transformer-based approach is "genuinely appropriate" — trajectory forecasting, feature
extraction, dataset prep, or hosting. None of those are implemented in this MVP (Phases 1–7
focus on the deterministic baseline the brief requires before any additional ML). If a future
phase adds trajectory forecasting, that would be the natural place to introduce a Hugging
Face model, with its own model-card entry at that time — not before it's genuinely needed.

## Tracker

`app/services/tracking_service.py`'s `CentroidTracker` is a minimal greedy nearest-centroid
matcher, not a learned re-identification model. It has no "model card" in the ML sense — it's
plain deterministic geometry — but is documented here because the brief's Detection schema
carries a `track_id` that this component assigns. See [limitations.md](limitations.md) for
its known failure modes (occlusion, fast motion, crossing paths).
