"""Converts a ZoneState (+ optional alternate route) into OperatorAction(s).

Every action starts approval_status=pending — nothing here is "active"
until an operator approves it via the API (routes_analysis.approve). This
module's only job is to decide *what to suggest and how confidently*; it
never executes anything.

Decision table (mirrors the brief's examples):
- data quality stale/unavailable, or confidence below threshold:
  -> request_manual_verification only (never a directive action).
- risk high/critical + a valid, operator-approvable alternate route exists:
  -> deploy_staff at the zone AND open_route toward the alternative.
- risk high/critical + no valid alternate route:
  -> slow_inflow AND request_manual_verification.
- risk medium:
  -> display_message (advisory, not a directive).
- risk low:
  -> no_action.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app.domain.constants import ActionType, DataQuality, Priority, RiskLevel
from app.schemas.detection import ZoneState
from app.schemas.recommendation import OperatorAction
from app.schemas.routing import RouteRecommendation

_RISK_TO_PRIORITY = {
    RiskLevel.LOW: Priority.LOW,
    RiskLevel.MEDIUM: Priority.MEDIUM,
    RiskLevel.HIGH: Priority.HIGH,
    RiskLevel.CRITICAL: Priority.CRITICAL,
}


def _detected_summary(zone_state: ZoneState) -> str:
    return (
        f"Zone '{zone_state.zone_id}': ~{zone_state.estimated_people:.0f} people, "
        f"density {zone_state.density_people_per_square_meter:.2f} people/m^2, "
        f"risk level '{zone_state.risk_level.value}' (data quality: {zone_state.data_quality.value})."
    )


def _supporting_data(zone_state: ZoneState) -> list[str]:
    data = [
        f"zone_state.timestamp={zone_state.timestamp.isoformat()}",
        f"confidence={zone_state.confidence:.2f}",
        *[f"contributing_factor: {f}" for f in zone_state.contributing_factors],
    ]
    return data


def generate_recommendations(
    zone_state: ZoneState,
    *,
    alternate_route: Optional[RouteRecommendation] = None,
    min_confidence_for_action: float = 0.55,
) -> list[OperatorAction]:
    now = datetime.now(timezone.utc)

    if zone_state.data_quality in (DataQuality.STALE, DataQuality.UNAVAILABLE):
        return [
            OperatorAction(
                action_type=ActionType.REQUEST_MANUAL_VERIFICATION,
                target_zone_id=zone_state.zone_id,
                priority=_RISK_TO_PRIORITY[zone_state.risk_level],
                reason=(
                    f"Zone data quality is '{zone_state.data_quality.value}'; an automated "
                    f"directive would not be trustworthy."
                ),
                confidence=zone_state.confidence,
                created_at=now,
                detected_summary=_detected_summary(zone_state),
                supporting_data=_supporting_data(zone_state),
                expected_effect="An operator manually confirms actual conditions in the zone.",
                operator_should_verify=(
                    zone_state.recommended_verification
                    or "Visually verify crowd conditions in this zone before taking any action."
                ),
            )
        ]

    if zone_state.confidence < min_confidence_for_action:
        return [
            OperatorAction(
                action_type=ActionType.REQUEST_MANUAL_VERIFICATION,
                target_zone_id=zone_state.zone_id,
                priority=_RISK_TO_PRIORITY[zone_state.risk_level],
                reason=(
                    f"Recommendation confidence ({zone_state.confidence:.2f}) is below the "
                    f"configured action threshold ({min_confidence_for_action:.2f})."
                ),
                confidence=zone_state.confidence,
                created_at=now,
                detected_summary=_detected_summary(zone_state),
                supporting_data=_supporting_data(zone_state),
                expected_effect="An operator manually confirms actual conditions before any action is taken.",
                operator_should_verify="Confirm crowd conditions via a secondary source or in person.",
            )
        ]

    if zone_state.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
        actions: list[OperatorAction] = [
            OperatorAction(
                action_type=ActionType.DEPLOY_STAFF,
                target_zone_id=zone_state.zone_id,
                priority=_RISK_TO_PRIORITY[zone_state.risk_level],
                reason=f"Risk level '{zone_state.risk_level.value}' at this zone warrants additional staff presence.",
                confidence=zone_state.confidence,
                created_at=now,
                detected_summary=_detected_summary(zone_state),
                supporting_data=_supporting_data(zone_state),
                expected_effect="Additional staff can manage flow, reassure the crowd, and report conditions in real time.",
                operator_should_verify="Confirm staff availability and current zone access before dispatching.",
            )
        ]
        if alternate_route is not None:
            actions.append(
                OperatorAction(
                    action_type=ActionType.OPEN_ROUTE,
                    target_zone_id=zone_state.zone_id,
                    target_node_id=alternate_route.destination_node_id,
                    priority=_RISK_TO_PRIORITY[zone_state.risk_level],
                    reason="A valid, less-congested alternate route is available from this zone.",
                    confidence=min(zone_state.confidence, alternate_route.confidence),
                    created_at=now,
                    detected_summary=_detected_summary(zone_state),
                    supporting_data=[
                        *_supporting_data(zone_state),
                        f"alternate_route.estimated_congestion={alternate_route.estimated_congestion:.2f}",
                        f"alternate_route.risk_level={alternate_route.risk_level.value}",
                    ],
                    expected_effect="Redirecting flow toward the alternate route reduces pressure on the congested zone.",
                    operator_should_verify=(
                        "Confirm the alternate route is physically clear and staffed before directing "
                        "the public toward it; do not present this as a public instruction until approved."
                    ),
                )
            )
        else:
            actions.append(
                OperatorAction(
                    action_type=ActionType.SLOW_INFLOW,
                    target_zone_id=zone_state.zone_id,
                    priority=_RISK_TO_PRIORITY[zone_state.risk_level],
                    reason="No valid alternate route is currently available; upstream inflow should be reduced.",
                    confidence=zone_state.confidence,
                    created_at=now,
                    detected_summary=_detected_summary(zone_state),
                    supporting_data=_supporting_data(zone_state),
                    expected_effect="Reducing upstream inflow prevents the zone from exceeding safe density further.",
                    operator_should_verify="Confirm which upstream gate(s)/checkpoints can safely metered before acting.",
                )
            )
            actions.append(
                OperatorAction(
                    action_type=ActionType.REQUEST_MANUAL_VERIFICATION,
                    target_zone_id=zone_state.zone_id,
                    priority=_RISK_TO_PRIORITY[zone_state.risk_level],
                    reason="No safe alternate route exists; this situation should be manually assessed.",
                    confidence=zone_state.confidence,
                    created_at=now,
                    detected_summary=_detected_summary(zone_state),
                    supporting_data=_supporting_data(zone_state),
                    expected_effect="An operator determines whether further escalation (e.g. evacuation) is warranted.",
                    operator_should_verify="Assess whether this zone requires emergency-level response.",
                )
            )
        return actions

    if zone_state.risk_level == RiskLevel.MEDIUM:
        return [
            OperatorAction(
                action_type=ActionType.DISPLAY_MESSAGE,
                target_zone_id=zone_state.zone_id,
                priority=Priority.MEDIUM,
                reason="Moderate risk level warrants an advisory message, not a directive action.",
                confidence=zone_state.confidence,
                created_at=now,
                detected_summary=_detected_summary(zone_state),
                supporting_data=_supporting_data(zone_state),
                expected_effect="An informational display can encourage the crowd to redistribute naturally.",
                operator_should_verify="Approve the specific message text before it is displayed.",
            )
        ]

    return [
        OperatorAction(
            action_type=ActionType.NO_ACTION,
            target_zone_id=zone_state.zone_id,
            priority=Priority.LOW,
            reason="Risk level is low; no intervention is currently warranted.",
            confidence=zone_state.confidence,
            created_at=now,
            detected_summary=_detected_summary(zone_state),
            supporting_data=_supporting_data(zone_state),
            expected_effect="No change; zone continues to be monitored.",
            operator_should_verify="No action required unless conditions change.",
        )
    ]
