"""Single place that decides which PeopleDetector implementation to build,
based on Settings (MODEL_PROVIDER env var). Real vs mock/synthetic
selection is explicit and logged — a failed real-model load is a hard
error here, never a silent fallback to mock (per the safety spec: "never
silently switch from a real model to a mock model in production")."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.config import Settings, get_settings
from app.services.detector_service import (
    DetectorLoadError,
    MockDetector,
    ModelInfo,
    PeopleDetector,
    SyntheticDetector,
    UltralyticsYoloDetector,
)

logger = logging.getLogger("crowdflow.model_registry")


class ModelLoadError(RuntimeError):
    pass


class ModelRegistry:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._detector: PeopleDetector | None = None

    def build_detector(self) -> PeopleDetector:
        provider = self.settings.model_provider

        if provider == "mock":
            detector: PeopleDetector = MockDetector()
        elif provider == "synthetic":
            detector = SyntheticDetector()
        elif provider == "ultralytics":
            try:
                yolo = UltralyticsYoloDetector(
                    model_name=self.settings.model_name,
                    device=self.settings.device,
                    confidence_threshold=self.settings.confidence_threshold,
                    image_size=self.settings.image_size,
                    revision=self.settings.model_revision,
                )
                yolo.warm_up()
                detector = yolo
            except DetectorLoadError as exc:
                raise ModelLoadError(
                    f"MODEL_PROVIDER=ultralytics but the real model failed to load: {exc}. "
                    f"Refusing to silently fall back to a mock detector — set MODEL_PROVIDER=mock "
                    f"or MODEL_PROVIDER=synthetic explicitly if that is what you want."
                ) from exc
        else:
            raise ValueError(f"unknown MODEL_PROVIDER '{provider}'")

        info = detector.model_info
        logger.info(
            "model_loaded",
            extra={
                "provider": info.provider,
                "model_name": info.model_name,
                "revision": info.revision,
                "device": info.device,
                "is_real": info.is_real,
                "warm_up_ms": info.warm_up_ms,
                # HF token is never logged, even masked, from this path.
            },
        )
        self._detector = detector
        return detector

    def current_model_info(self) -> ModelInfo | None:
        return self._detector.model_info if self._detector else None
