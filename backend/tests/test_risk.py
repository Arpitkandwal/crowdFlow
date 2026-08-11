from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.config import get_thresholds
from app.domain.constants import DataQuality, RiskLevel
from app.domain.models import ZoneObservation
from app.services.risk_service import RiskEngine


def _observation(**overrides) -> ZoneObservation:
    defaults = dict(
        zone_id="zone-1",
        estimated_people=1.0,
        area_square_meters=10.0,
        inflow_people_per_minute=0.0,
        outflow_people_per_minute=0.0,
        average_speed_mps=1.2,
        timestamp=datetime.now(timezone.utc),
        is_missing=False,
    )
    defaults.update(overrides)
    return ZoneObservation(**defaults)


@pytest.fixture
def engine():
    return RiskEngine(thresholds=get_thresholds())


def test_low_density_yields_low_risk(engine):
    obs = _observation(estimated_people=1.0, area_square_meters=10.0)  # 0.1 people/m^2
    state = engine.evaluate(obs, now=obs.timestamp)
    assert state.risk_level == RiskLevel.LOW
    assert state.data_quality == DataQuality.GOOD


def test_critical_density_yields_critical_risk_on_first_reading(engine):
    obs = _observation(estimated_people=40.0, area_square_meters=10.0)  # 4.0 people/m^2
    state = engine.evaluate(obs, now=obs.timestamp)
    assert state.risk_level == RiskLevel.CRITICAL
    assert "density" in state.contributing_factors[0]


def test_stale_data_does_not_fabricate_a_confident_recommendation(engine):
    old_time = datetime.now(timezone.utc) - timedelta(seconds=120)
    obs = _observation(timestamp=old_time)
    state = engine.evaluate(obs, now=datetime.now(timezone.utc))
    assert state.data_quality == DataQuality.STALE
    assert state.confidence < 0.3
    assert "verify" in state.recommended_verification.lower()


def test_missing_data_does_not_silently_report_low_risk(engine):
    obs = _observation(is_missing=True)
    state = engine.evaluate(obs, now=obs.timestamp)
    assert state.data_quality == DataQuality.UNAVAILABLE
    assert state.confidence < 0.3


def test_hysteresis_prevents_single_tick_flap_upward(engine):
    now = datetime.now(timezone.utc)
    low = _observation(estimated_people=1.0, area_square_meters=10.0, timestamp=now)
    high = _observation(estimated_people=40.0, area_square_meters=10.0, timestamp=now)

    first = engine.evaluate(low, now=now)
    assert first.risk_level == RiskLevel.LOW

    # Single noisy high-density tick should not immediately escalate to
    # critical if ticks_required_to_escalate > 1.
    required = get_thresholds()["hysteresis"]["ticks_required_to_escalate"]
    second = engine.evaluate(high, now=now)
    if required > 1:
        assert second.risk_level == RiskLevel.LOW
    # After enough consecutive high readings, it must escalate.
    final = second
    for _ in range(required + 1):
        final = engine.evaluate(high, now=now)
    assert final.risk_level == RiskLevel.CRITICAL


def test_hysteresis_requires_consecutive_agreement_not_just_count(engine):
    now = datetime.now(timezone.utc)
    low = _observation(estimated_people=1.0, area_square_meters=10.0, timestamp=now)
    high = _observation(estimated_people=40.0, area_square_meters=10.0, timestamp=now)

    engine.evaluate(low, now=now)  # confirms LOW
    engine.evaluate(high, now=now)  # candidate HIGH tick 1
    result = engine.evaluate(low, now=now)  # resets candidate back to LOW
    assert result.risk_level == RiskLevel.LOW


def test_queue_length_alone_can_escalate_risk(engine):
    obs = _observation(estimated_people=100.0, area_square_meters=1000.0)  # low density, huge queue count
    state = engine.evaluate(obs, now=obs.timestamp)
    assert state.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)


def test_route_unavailable_flag_bumps_risk(engine):
    obs = _observation(estimated_people=1.0, area_square_meters=10.0)
    without = RiskEngine(thresholds=get_thresholds()).evaluate(obs, now=obs.timestamp)
    with_flag = RiskEngine(thresholds=get_thresholds()).evaluate(
        obs, now=obs.timestamp, route_unavailable=True
    )
    from app.domain.constants import RISK_LEVEL_ORDER

    assert RISK_LEVEL_ORDER.index(with_flag.risk_level) > RISK_LEVEL_ORDER.index(without.risk_level)


def test_extreme_density_does_not_crash_and_stays_critical(engine):
    # 5000 people in 1 m^2 is physically nonsensical but must be handled
    # gracefully rather than raising or overflowing — robustness against
    # a garbage sensor reading, not a claim this density is realistic.
    obs = _observation(estimated_people=5000.0, area_square_meters=1.0)
    state = engine.evaluate(obs, now=obs.timestamp)
    assert state.risk_level == RiskLevel.CRITICAL
    assert state.density_people_per_square_meter == pytest.approx(5000.0)
