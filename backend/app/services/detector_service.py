"""PeopleDetector interface and three adapters:

- MockDetector: returns a fixed, caller-supplied list of detections.
  Used in tests — fully deterministic, no model, no camera.
- SyntheticDetector: generates plausible-looking but explicitly synthetic
  detections from a seeded RNG. Used for the demo when no camera/model is
  available. Every Detection it returns is generated data, not a real
  prediction — callers (API layer) must label it "Simulation only" in any
  UI, and detector metadata makes this explicit (see ModelInfo.is_real).
- UltralyticsYoloDetector: the real adapter, wrapping the Ultralytics YOLO
  library. Lazily imports torch/ultralytics so the rest of the system
  (routing, simulation, risk, API) works without those heavy dependencies
  installed. Never falls back to a mock silently — a load failure raises
  DetectorLoadError.
"""

from __future__ import annotations

import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional, Protocol

import numpy as np

from app.schemas.detection import BoundingBox, Detection


class DetectorLoadError(RuntimeError):
    """Raised when a real detector's model/library cannot be loaded. This
    is intentionally never caught-and-silently-mocked inside this module —
    see model_registry.ModelRegistry for the single place that decides
    whether a load failure is fatal (production) or falls back (explicit
    dev opt-in only)."""


@dataclass
class ModelInfo:
    provider: str
    model_name: str
    revision: str
    device: str
    is_real: bool  # False for mock/synthetic — must drive "Simulation only" UI labeling
    loaded_at: datetime
    warm_up_ms: Optional[float] = None


class PeopleDetector(Protocol):
    def detect(self, frame: Optional[np.ndarray]) -> list[Detection]: ...

    @property
    def model_info(self) -> ModelInfo: ...

    @property
    def last_inference_ms(self) -> Optional[float]: ...


class _BaseDetector(ABC):
    def __init__(self) -> None:
        self._last_inference_ms: Optional[float] = None

    @abstractmethod
    def detect(self, frame: Optional[np.ndarray]) -> list[Detection]: ...

    @property
    @abstractmethod
    def model_info(self) -> ModelInfo: ...

    @property
    def last_inference_ms(self) -> Optional[float]:
        return self._last_inference_ms

    def _time_it(self, fn, *args, **kwargs):
        start = time.perf_counter()
        result = fn(*args, **kwargs)
        self._last_inference_ms = (time.perf_counter() - start) * 1000.0
        return result


class MockDetector(_BaseDetector):
    """Returns a fixed set of detections regardless of input frame. The
    caller supplies exactly what they want detected — this adapter does no
    generation of its own, so tests stay fully deterministic."""

    def __init__(self, fixed_detections: Optional[list[Detection]] = None, camera_id: str = "mock-cam-1"):
        super().__init__()
        self.camera_id = camera_id
        self._fixed_detections = fixed_detections or []
        self._loaded_at = datetime.now(timezone.utc)

    def detect(self, frame: Optional[np.ndarray]) -> list[Detection]:
        def _run():
            now = datetime.now(timezone.utc)
            return [d.model_copy(update={"timestamp": now}) for d in self._fixed_detections]

        return self._time_it(_run)

    @property
    def model_info(self) -> ModelInfo:
        return ModelInfo(
            provider="mock",
            model_name="mock-fixed-detections",
            revision="n/a",
            device="cpu",
            is_real=False,
            loaded_at=self._loaded_at,
        )


class SyntheticDetector(_BaseDetector):
    """Seeded-random plausible detections for demo use without a camera."""

    def __init__(
        self,
        seed: int = 42,
        camera_id: str = "synthetic-cam-1",
        frame_width: int = 1920,
        frame_height: int = 1080,
        people_count_range: tuple[int, int] = (0, 15),
    ):
        super().__init__()
        self.camera_id = camera_id
        self._rng = np.random.default_rng(seed)
        self._frame_width = frame_width
        self._frame_height = frame_height
        self._people_count_range = people_count_range
        self._loaded_at = datetime.now(timezone.utc)

    def detect(self, frame: Optional[np.ndarray]) -> list[Detection]:
        def _run():
            count = int(self._rng.integers(self._people_count_range[0], self._people_count_range[1] + 1))
            detections = []
            now = datetime.now(timezone.utc)
            for _ in range(count):
                box_w = float(self._rng.uniform(30, 90))
                box_h = float(self._rng.uniform(60, 180))
                x1 = float(self._rng.uniform(0, max(1.0, self._frame_width - box_w)))
                y1 = float(self._rng.uniform(0, max(1.0, self._frame_height - box_h)))
                detections.append(
                    Detection(
                        track_id=None,
                        class_name="person",
                        confidence=float(self._rng.uniform(0.45, 0.98)),
                        bounding_box=BoundingBox(x1=x1, y1=y1, x2=x1 + box_w, y2=y1 + box_h),
                        timestamp=now,
                        camera_id=self.camera_id,
                        zone_id=None,
                    )
                )
            return detections

        return self._time_it(_run)

    @property
    def model_info(self) -> ModelInfo:
        return ModelInfo(
            provider="synthetic",
            model_name="synthetic-rng-detector",
            revision="n/a",
            device="cpu",
            is_real=False,
            loaded_at=self._loaded_at,
        )


class UltralyticsYoloDetector(_BaseDetector):
    """Real detector adapter over the Ultralytics YOLO library.

    `model_name` may be a local weights path (recommended — nothing is
    downloaded) or an Ultralytics model alias (e.g. 'yolov8n.pt'), in which
    case Ultralytics will download that specific small checkpoint itself on
    first use. This class does not perform any additional automatic
    downloads beyond that; see docs/model-card.md.
    """

    def __init__(
        self,
        model_name: str,
        device: str = "auto",
        confidence_threshold: float = 0.4,
        image_size: int = 640,
        revision: str = "main",
        camera_id: str = "yolo-cam-1",
        person_class_names: tuple[str, ...] = ("person",),
    ):
        super().__init__()
        try:
            import torch  # noqa: F401
            from ultralytics import YOLO
        except ImportError as exc:
            raise DetectorLoadError(
                "ultralytics/torch are not installed. Install backend/requirements-ml.txt "
                "to use the real YOLO detector, or set MODEL_PROVIDER=mock|synthetic."
            ) from exc

        self.camera_id = camera_id
        self.confidence_threshold = confidence_threshold
        self.image_size = image_size
        self._person_class_names = set(person_class_names)
        self._revision = revision
        self._device = self._resolve_device(device)

        try:
            self._model = YOLO(model_name)
        except Exception as exc:  # ultralytics raises broad exceptions on load failure
            raise DetectorLoadError(f"failed to load YOLO model '{model_name}': {exc}") from exc

        self._model_name = model_name
        self._loaded_at = datetime.now(timezone.utc)
        self._warm_up_ms: Optional[float] = None

    @staticmethod
    def _resolve_device(device: str) -> str:
        if device != "auto":
            return device
        try:
            import torch

            return "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            return "cpu"

    def warm_up(self) -> None:
        dummy = np.zeros((self.image_size, self.image_size, 3), dtype=np.uint8)
        start = time.perf_counter()
        self._model.predict(
            source=dummy,
            device=self._device,
            imgsz=self.image_size,
            conf=self.confidence_threshold,
            verbose=False,
        )
        self._warm_up_ms = (time.perf_counter() - start) * 1000.0

    def detect(self, frame: Optional[np.ndarray]) -> list[Detection]:
        if frame is None:
            raise ValueError("UltralyticsYoloDetector.detect requires a real frame (got None)")

        def _run():
            results = self._model.predict(
                source=frame,
                device=self._device,
                imgsz=self.image_size,
                conf=self.confidence_threshold,
                verbose=False,
            )
            now = datetime.now(timezone.utc)
            detections: list[Detection] = []
            for result in results:
                names = result.names
                for box in result.boxes:
                    class_id = int(box.cls[0])
                    class_name = names.get(class_id, str(class_id)) if isinstance(names, dict) else str(class_id)
                    if class_name not in self._person_class_names:
                        continue
                    confidence = float(box.conf[0])
                    if confidence < self.confidence_threshold:
                        continue  # explicit confidence filtering, in addition to the model's own conf gate
                    x1, y1, x2, y2 = [float(v) for v in box.xyxy[0]]
                    detections.append(
                        Detection(
                            track_id=None,
                            class_name=class_name,
                            confidence=confidence,
                            bounding_box=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
                            timestamp=now,
                            camera_id=self.camera_id,
                            zone_id=None,
                        )
                    )
            return detections

        return self._time_it(_run)

    @property
    def model_info(self) -> ModelInfo:
        return ModelInfo(
            provider="ultralytics",
            model_name=self._model_name,
            revision=self._revision,
            device=self._device,
            is_real=True,
            loaded_at=self._loaded_at,
            warm_up_ms=self._warm_up_ms,
        )
