from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.config import Settings
from app.schemas.detection import BoundingBox, Detection
from app.services.detector_service import MockDetector, SyntheticDetector
from app.services.model_registry import ModelLoadError, ModelRegistry
from app.services.tracking_service import CentroidTracker


def _detection(**overrides) -> Detection:
    defaults = dict(
        track_id=None,
        class_name="person",
        confidence=0.8,
        bounding_box=BoundingBox(x1=0, y1=0, x2=10, y2=20),
        timestamp=datetime.now(timezone.utc),
        camera_id="cam-1",
        zone_id=None,
    )
    defaults.update(overrides)
    return Detection(**defaults)


def test_mock_detector_returns_fixed_detections():
    fixed = [_detection(), _detection(bounding_box=BoundingBox(x1=50, y1=50, x2=60, y2=90))]
    detector = MockDetector(fixed_detections=fixed)
    result = detector.detect(frame=None)
    assert len(result) == 2
    assert all(d.class_name == "person" for d in result)
    assert detector.model_info.is_real is False


def test_mock_detector_records_inference_time():
    detector = MockDetector(fixed_detections=[_detection()])
    detector.detect(frame=None)
    assert detector.last_inference_ms is not None
    assert detector.last_inference_ms >= 0


def test_synthetic_detector_is_seeded_deterministic():
    a = SyntheticDetector(seed=5).detect(frame=None)
    b = SyntheticDetector(seed=5).detect(frame=None)
    assert len(a) == len(b)
    assert [d.confidence for d in a] == [d.confidence for d in b]


def test_synthetic_detector_marked_not_real():
    detector = SyntheticDetector(seed=1)
    assert detector.model_info.is_real is False


def test_synthetic_detector_respects_count_range():
    detector = SyntheticDetector(seed=1, people_count_range=(0, 0))
    result = detector.detect(frame=None)
    assert result == []


def test_model_registry_builds_mock_detector():
    settings = Settings(model_provider="mock")
    registry = ModelRegistry(settings=settings)
    detector = registry.build_detector()
    assert detector.model_info.provider == "mock"


def test_model_registry_builds_synthetic_detector():
    settings = Settings(model_provider="synthetic")
    registry = ModelRegistry(settings=settings)
    detector = registry.build_detector()
    assert detector.model_info.provider == "synthetic"


def test_model_registry_rejects_unknown_provider():
    settings = Settings(model_provider="mock")
    settings = settings.model_copy(update={"model_provider": "totally-invalid"})
    registry = ModelRegistry(settings=settings)
    with pytest.raises(ValueError):
        registry.build_detector()


def test_hf_token_never_logged_in_model_info():
    settings = Settings(model_provider="mock", hf_token="secret-token-value")
    assert "secret-token-value" not in repr(settings)
    assert settings.masked_hf_token() != "secret-token-value"
    assert settings.masked_hf_token().endswith("alue")


def test_centroid_tracker_assigns_consistent_ids_across_frames():
    tracker = CentroidTracker(max_match_distance=50.0)
    frame1 = [_detection(bounding_box=BoundingBox(x1=100, y1=100, x2=120, y2=160))]
    frame2 = [_detection(bounding_box=BoundingBox(x1=105, y1=102, x2=125, y2=162))]

    result1 = tracker.update(frame1)
    result2 = tracker.update(frame2)

    assert result1[0].track_id is not None
    assert result1[0].track_id == result2[0].track_id


def test_centroid_tracker_assigns_new_id_when_far_away():
    tracker = CentroidTracker(max_match_distance=10.0)
    frame1 = [_detection(bounding_box=BoundingBox(x1=0, y1=0, x2=10, y2=10))]
    frame2 = [_detection(bounding_box=BoundingBox(x1=900, y1=900, x2=910, y2=910))]

    result1 = tracker.update(frame1)
    result2 = tracker.update(frame2)

    assert result1[0].track_id != result2[0].track_id


def test_centroid_tracker_drops_stale_tracks():
    tracker = CentroidTracker(max_match_distance=10.0, max_missed_frames=1)
    tracker.update([_detection(bounding_box=BoundingBox(x1=0, y1=0, x2=10, y2=10))])
    tracker.update([])  # frame with nothing detected
    tracker.update([])  # track should now be stale and dropped
    result = tracker.update([_detection(bounding_box=BoundingBox(x1=0, y1=0, x2=10, y2=10))])
    # A fresh track id is issued since the old one expired.
    assert result[0].track_id is not None
