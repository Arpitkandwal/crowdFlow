"""Density and data-quality calculations from a raw ZoneObservation.

Kept deliberately dumb/transparent: no ML, just arithmetic and the
staleness/coverage rules required by the safety spec ("mark data as stale
when the latest sensor update is too old", "never rely on a single camera
or model when data is missing").
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.domain.constants import DataQuality
from app.domain.models import ZoneObservation


def calculate_density(observation: ZoneObservation) -> float:
    if observation.is_missing:
        return 0.0
    return observation.estimated_people / observation.area_square_meters


def assess_data_quality(
    observation: ZoneObservation,
    *,
    now: datetime | None = None,
    stale_after_seconds: float = 15.0,
    min_camera_coverage_fraction: float = 0.5,
    camera_coverage_fraction: float | None = None,
) -> DataQuality:
    """
    - unavailable: the sensor/simulator produced no reading at all this tick.
    - stale: the most recent reading is older than stale_after_seconds.
    - degraded: a reading exists and is fresh, but camera coverage for the
      zone is below the configured minimum (e.g. only one of two cameras
      covering the zone is reporting) — never silently treated as 'good'.
    - good: fresh reading, adequate coverage.
    """
    if observation.is_missing:
        return DataQuality.UNAVAILABLE

    now = now or datetime.now(timezone.utc)
    age_seconds = (now - observation.timestamp).total_seconds()
    if age_seconds > stale_after_seconds:
        return DataQuality.STALE

    if camera_coverage_fraction is not None and camera_coverage_fraction < min_camera_coverage_fraction:
        return DataQuality.DEGRADED

    return DataQuality.GOOD
