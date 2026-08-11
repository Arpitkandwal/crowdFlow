from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.domain.constants import DataQuality
from app.domain.models import ZoneObservation
from app.services import density_service


def _observation(**overrides) -> ZoneObservation:
    defaults = dict(
        zone_id="zone-1",
        estimated_people=10.0,
        area_square_meters=5.0,
        inflow_people_per_minute=0.0,
        outflow_people_per_minute=0.0,
        average_speed_mps=1.0,
        timestamp=datetime.now(timezone.utc),
        is_missing=False,
    )
    defaults.update(overrides)
    return ZoneObservation(**defaults)


def test_density_is_people_over_area():
    obs = _observation(estimated_people=10.0, area_square_meters=5.0)
    assert density_service.calculate_density(obs) == pytest.approx(2.0)


def test_density_zero_when_missing():
    obs = _observation(is_missing=True)
    assert density_service.calculate_density(obs) == 0.0


def test_data_quality_unavailable_when_missing():
    obs = _observation(is_missing=True)
    quality = density_service.assess_data_quality(obs, now=obs.timestamp)
    assert quality == DataQuality.UNAVAILABLE


def test_data_quality_stale_when_old():
    old_time = datetime.now(timezone.utc) - timedelta(seconds=60)
    obs = _observation(timestamp=old_time)
    quality = density_service.assess_data_quality(
        obs, now=datetime.now(timezone.utc), stale_after_seconds=15.0
    )
    assert quality == DataQuality.STALE


def test_data_quality_good_when_fresh():
    obs = _observation(timestamp=datetime.now(timezone.utc))
    quality = density_service.assess_data_quality(
        obs, now=obs.timestamp, stale_after_seconds=15.0
    )
    assert quality == DataQuality.GOOD


def test_data_quality_degraded_on_low_camera_coverage():
    obs = _observation(timestamp=datetime.now(timezone.utc))
    quality = density_service.assess_data_quality(
        obs,
        now=obs.timestamp,
        stale_after_seconds=15.0,
        camera_coverage_fraction=0.2,
        min_camera_coverage_fraction=0.5,
    )
    assert quality == DataQuality.DEGRADED
