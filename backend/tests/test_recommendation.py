from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.domain.constants import ActionType, ApprovalStatus, DataQuality, RiskLevel, RouteKind
from app.schemas.detection import ZoneState
from app.schemas.routing import RouteRecommendation
from app.services.recommendation_service import generate_recommendations


def _zone_state(**overrides) -> ZoneState:
    defaults = dict(
        zone_id="zone-a",
        estimated_people=50.0,
        area_square_meters=10.0,
        density_people_per_square_meter=5.0,
        inflow_people_per_minute=20.0,
        outflow_people_per_minute=5.0,
        average_speed_mps=0.2,
        risk_level=RiskLevel.CRITICAL,
        confidence=0.9,
        timestamp=datetime.now(timezone.utc),
        data_quality=DataQuality.GOOD,
        contributing_factors=["density 5.00 people/m^2"],
    )
    defaults.update(overrides)
    return ZoneState(**defaults)


def _route(**overrides) -> RouteRecommendation:
    defaults = dict(
        origin_node_id="zone-a",
        destination_node_id="exit-main",
        route_node_ids=["zone-a", "exit-main"],
        route_edge_ids=["e1"],
        estimated_time_seconds=30.0,
        estimated_distance_meters=20.0,
        estimated_congestion=0.2,
        risk_level=RiskLevel.LOW,
        confidence=0.8,
        explanation="test route",
        generated_at=datetime.now(timezone.utc),
        requires_operator_approval=True,
        route_kind=RouteKind.CONGESTION,
    )
    defaults.update(overrides)
    return RouteRecommendation(**defaults)


def test_high_risk_with_alternate_route_deploys_staff_and_opens_route():
    actions = generate_recommendations(_zone_state(), alternate_route=_route())
    action_types = {a.action_type for a in actions}
    assert ActionType.DEPLOY_STAFF in action_types
    assert ActionType.OPEN_ROUTE in action_types
    assert all(a.approval_status == ApprovalStatus.PENDING for a in actions)


def test_high_risk_without_alternate_route_slows_inflow_and_requests_verification():
    actions = generate_recommendations(_zone_state(), alternate_route=None)
    action_types = {a.action_type for a in actions}
    assert ActionType.SLOW_INFLOW in action_types
    assert ActionType.REQUEST_MANUAL_VERIFICATION in action_types
    assert ActionType.OPEN_ROUTE not in action_types


def test_stale_data_never_issues_directive_action():
    actions = generate_recommendations(_zone_state(data_quality=DataQuality.STALE), alternate_route=_route())
    assert len(actions) == 1
    assert actions[0].action_type == ActionType.REQUEST_MANUAL_VERIFICATION


def test_low_confidence_falls_back_to_manual_verification():
    actions = generate_recommendations(_zone_state(confidence=0.1), min_confidence_for_action=0.55)
    assert len(actions) == 1
    assert actions[0].action_type == ActionType.REQUEST_MANUAL_VERIFICATION


def test_medium_risk_is_advisory_only():
    actions = generate_recommendations(_zone_state(risk_level=RiskLevel.MEDIUM))
    assert len(actions) == 1
    assert actions[0].action_type == ActionType.DISPLAY_MESSAGE


def test_low_risk_yields_no_action():
    actions = generate_recommendations(_zone_state(risk_level=RiskLevel.LOW))
    assert len(actions) == 1
    assert actions[0].action_type == ActionType.NO_ACTION


def test_every_action_has_full_explanation_fields():
    actions = generate_recommendations(_zone_state(), alternate_route=_route())
    for action in actions:
        assert action.detected_summary
        assert action.expected_effect
        assert action.operator_should_verify
        assert action.reason
