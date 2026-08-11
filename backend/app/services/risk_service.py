"""Transparent, configurable, threshold-based risk engine (not ML).

Per the safety spec: thresholds come from configs/thresholds.yaml (not
hard-coded), risk changes are smoothed with hysteresis so a single noisy
tick can't flip the reported level, and stale/missing data never gets
silently treated as a confident "low risk" or used to escalate — it is
flagged and returned with sharply reduced confidence instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from app.config import get_thresholds
from app.domain.constants import RISK_LEVEL_ORDER, DataQuality, RiskLevel
from app.domain.models import ZoneObservation
from app.schemas.detection import ZoneState
from app.services import density_service, flow_service

_STALE_OR_MISSING_CONFIDENCE = 0.15
_GOOD_DATA_CONFIDENCE = 0.9
_DEGRADED_DATA_CONFIDENCE = 0.6


def _bump(level: RiskLevel, n: int = 1) -> RiskLevel:
    idx = RISK_LEVEL_ORDER.index(level)
    return RISK_LEVEL_ORDER[min(len(RISK_LEVEL_ORDER) - 1, idx + n)]


@dataclass
class _ZoneHysteresisState:
    confirmed_level: RiskLevel
    candidate_level: RiskLevel
    candidate_ticks: int = 0


@dataclass
class RiskEngine:
    """Stateful across calls for a given zone_id — construct one instance
    per venue/session and reuse it across ticks so hysteresis works."""

    thresholds: dict = field(default_factory=get_thresholds)
    _state: dict[str, _ZoneHysteresisState] = field(default_factory=dict)

    def evaluate(
        self,
        observation: ZoneObservation,
        *,
        now: Optional[datetime] = None,
        edge_capacity_exceeded: bool = False,
        route_unavailable: bool = False,
    ) -> ZoneState:
        now = now or datetime.now(timezone.utc)
        density = density_service.calculate_density(observation)
        quality = density_service.assess_data_quality(
            observation,
            now=now,
            stale_after_seconds=self.thresholds["staleness"]["stale_after_seconds"],
        )

        if quality in (DataQuality.STALE, DataQuality.UNAVAILABLE):
            last_state = self._state.get(observation.zone_id)
            fallback_level = last_state.confirmed_level if last_state else RiskLevel.LOW
            factor = "stale sensor data" if quality == DataQuality.STALE else "sensor data unavailable"
            return ZoneState(
                zone_id=observation.zone_id,
                estimated_people=observation.estimated_people,
                area_square_meters=observation.area_square_meters,
                density_people_per_square_meter=density,
                inflow_people_per_minute=observation.inflow_people_per_minute,
                outflow_people_per_minute=observation.outflow_people_per_minute,
                average_speed_mps=observation.average_speed_mps,
                dominant_direction=None,
                risk_level=fallback_level,
                confidence=_STALE_OR_MISSING_CONFIDENCE,
                timestamp=observation.timestamp,
                data_quality=quality,
                contributing_factors=[factor],
                recommended_verification=(
                    "Dispatch an operator to verify this zone in person before acting on "
                    "any recommendation — automated data is not currently trustworthy."
                ),
            )

        raw_level, factors = self._raw_risk_level(
            density, observation, edge_capacity_exceeded, route_unavailable
        )
        confirmed_level = self._apply_hysteresis(observation.zone_id, raw_level)
        confidence = _GOOD_DATA_CONFIDENCE if quality == DataQuality.GOOD else _DEGRADED_DATA_CONFIDENCE

        return ZoneState(
            zone_id=observation.zone_id,
            estimated_people=observation.estimated_people,
            area_square_meters=observation.area_square_meters,
            density_people_per_square_meter=density,
            inflow_people_per_minute=observation.inflow_people_per_minute,
            outflow_people_per_minute=observation.outflow_people_per_minute,
            average_speed_mps=observation.average_speed_mps,
            dominant_direction=None,
            risk_level=confirmed_level,
            confidence=confidence,
            timestamp=observation.timestamp,
            data_quality=quality,
            contributing_factors=factors,
            recommended_verification=self._recommended_verification(confirmed_level),
        )

    def _raw_risk_level(
        self,
        density: float,
        observation: ZoneObservation,
        edge_capacity_exceeded: bool,
        route_unavailable: bool,
    ) -> tuple[RiskLevel, list[str]]:
        d = self.thresholds["density"]
        factors: list[str] = []

        if density < d["low_max"]:
            level = RiskLevel.LOW
        elif density < d["medium_max"]:
            level = RiskLevel.MEDIUM
        elif density < d["high_max"]:
            level = RiskLevel.HIGH
        else:
            level = RiskLevel.CRITICAL
        factors.append(f"density {density:.2f} people/m^2")

        flow_cfg = self.thresholds["flow"]
        if flow_service.is_inflow_outflow_imbalanced(observation, flow_cfg["inflow_outflow_imbalance_per_minute"]):
            factors.append("inflow sustained above outflow")
            level = _bump(level)

        if density >= d["low_max"] and flow_service.is_speed_critically_low(
            observation, flow_cfg["low_speed_mps"]
        ):
            factors.append("average speed critically low combined with elevated density")
            level = _bump(level)

        queue_cfg = self.thresholds["queue"]
        if observation.estimated_people >= queue_cfg["critical_length"]:
            factors.append(f"queue/occupancy {observation.estimated_people:.0f} exceeds critical threshold")
            level = _bump(level, 2)
        elif observation.estimated_people >= queue_cfg["warning_length"]:
            factors.append(f"queue/occupancy {observation.estimated_people:.0f} exceeds warning threshold")
            level = _bump(level)

        if edge_capacity_exceeded:
            factors.append("an adjoining route has exceeded capacity")
            level = _bump(level)

        if route_unavailable:
            factors.append("no valid alternate route currently available from this zone")
            level = _bump(level)

        return level, factors

    def _apply_hysteresis(self, zone_id: str, raw_level: RiskLevel) -> RiskLevel:
        hysteresis_cfg = self.thresholds["hysteresis"]
        state = self._state.get(zone_id)
        if state is None:
            # First observation for this zone: confirm immediately rather
            # than forcing an artificial delay before any reading is ever
            # reported.
            self._state[zone_id] = _ZoneHysteresisState(
                confirmed_level=raw_level, candidate_level=raw_level, candidate_ticks=0
            )
            return raw_level

        if raw_level == state.confirmed_level:
            state.candidate_level = raw_level
            state.candidate_ticks = 0
            return state.confirmed_level

        if state.candidate_level == raw_level:
            state.candidate_ticks += 1
        else:
            state.candidate_level = raw_level
            state.candidate_ticks = 1

        idx_raw = RISK_LEVEL_ORDER.index(raw_level)
        idx_confirmed = RISK_LEVEL_ORDER.index(state.confirmed_level)
        required = (
            hysteresis_cfg["ticks_required_to_escalate"]
            if idx_raw > idx_confirmed
            else hysteresis_cfg["ticks_required_to_deescalate"]
        )
        if state.candidate_ticks >= required:
            state.confirmed_level = raw_level
            state.candidate_ticks = 0

        return state.confirmed_level

    @staticmethod
    def _recommended_verification(level: RiskLevel) -> Optional[str]:
        if level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            return "Dispatch on-site staff to visually verify crowd conditions before acting."
        if level == RiskLevel.MEDIUM:
            return "Monitor zone closely; verify with a secondary source if risk escalates."
        return None
