# models/

No model weights are committed to this repository.

- The default (`MODEL_PROVIDER=synthetic`) and test (`MODEL_PROVIDER=mock`) detectors need no
  weights at all.
- To use the real detector, either point `MODEL_NAME` at a local weights file you place in
  this directory (e.g. `models/yolov8n.pt`) — nothing is downloaded automatically in that case
  — or set `MODEL_NAME` to an Ultralytics model alias (e.g. `yolov8n.pt`), which Ultralytics
  downloads itself on first use, cached under Ultralytics' own cache directory, not here.

See [docs/model-card.md](../docs/model-card.md) for the model identity, license, and intended
use to record before deploying any real checkpoint.
