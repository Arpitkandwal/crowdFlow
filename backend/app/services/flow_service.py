"""Flow (inflow/outflow) calculations from a raw ZoneObservation.

Directional flow estimation (a vector/angle) requires trajectory data from
multi-frame tracking, which the node-level zone model used by the MVP does
not carry — dominant_direction is therefore always left unset here. This is
recorded as a known limitation in docs/limitations.md rather than faked.
"""

from __future__ import annotations

from app.domain.models import ZoneObservation


def net_flow_per_minute(observation: ZoneObservation) -> float:
    """Positive => zone is filling up faster than it's draining."""
    return observation.inflow_people_per_minute - observation.outflow_people_per_minute


def is_inflow_outflow_imbalanced(observation: ZoneObservation, imbalance_threshold: float) -> bool:
    return net_flow_per_minute(observation) > imbalance_threshold


def is_speed_critically_low(observation: ZoneObservation, low_speed_mps: float) -> bool:
    return not observation.is_missing and observation.average_speed_mps < low_speed_mps
