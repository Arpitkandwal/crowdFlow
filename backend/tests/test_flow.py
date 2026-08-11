from __future__ import annotations

from datetime import datetime, timezone

from app.domain.models import ZoneObservation
from app.services import flow_service


def _observation(**overrides) -> ZoneObservation:
    defaults = dict(
        zone_id="zone-1",
        estimated_people=5.0,
        area_square_meters=10.0,
        inflow_people_per_minute=10.0,
        outflow_people_per_minute=4.0,
        average_speed_mps=1.0,
        timestamp=datetime.now(timezone.utc),
        is_missing=False,
    )
    defaults.update(overrides)
    return ZoneObservation(**defaults)


def test_net_flow_is_inflow_minus_outflow():
    obs = _observation(inflow_people_per_minute=10.0, outflow_people_per_minute=4.0)
    assert flow_service.net_flow_per_minute(obs) == 6.0


def test_net_flow_can_be_negative_when_draining():
    obs = _observation(inflow_people_per_minute=2.0, outflow_people_per_minute=9.0)
    assert flow_service.net_flow_per_minute(obs) == -7.0


def test_imbalance_detected_above_threshold():
    obs = _observation(inflow_people_per_minute=10.0, outflow_people_per_minute=4.0)
    assert flow_service.is_inflow_outflow_imbalanced(obs, imbalance_threshold=5.0) is True


def test_imbalance_not_detected_below_threshold():
    obs = _observation(inflow_people_per_minute=10.0, outflow_people_per_minute=4.0)
    assert flow_service.is_inflow_outflow_imbalanced(obs, imbalance_threshold=10.0) is False


def test_low_speed_detected():
    obs = _observation(average_speed_mps=0.1)
    assert flow_service.is_speed_critically_low(obs, low_speed_mps=0.3) is True


def test_low_speed_not_flagged_when_missing_data():
    obs = _observation(average_speed_mps=0.0, is_missing=True)
    assert flow_service.is_speed_critically_low(obs, low_speed_mps=0.3) is False


def test_normal_speed_not_flagged():
    obs = _observation(average_speed_mps=1.4)
    assert flow_service.is_speed_critically_low(obs, low_speed_mps=0.3) is False
