"""Enumerations shared across schemas and services.

Kept separate from schemas.py so services can import lightweight enums
without pulling in Pydantic model definitions.
"""

from enum import Enum


class NodeType(str, Enum):
    GATE = "gate"
    CORRIDOR = "corridor"
    JUNCTION = "junction"
    STAIR = "stair"
    EXIT = "exit"
    CONCESSION = "concession"
    CHECKPOINT = "checkpoint"
    WAITING_AREA = "waiting_area"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# Ordinal order for comparisons/hysteresis (index = severity rank).
RISK_LEVEL_ORDER: list[RiskLevel] = [
    RiskLevel.LOW,
    RiskLevel.MEDIUM,
    RiskLevel.HIGH,
    RiskLevel.CRITICAL,
]


class DataQuality(str, Enum):
    GOOD = "good"
    DEGRADED = "degraded"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


class ActionType(str, Enum):
    DEPLOY_STAFF = "deploy_staff"
    OPEN_ROUTE = "open_route"
    RESTRICT_ROUTE = "restrict_route"
    SLOW_INFLOW = "slow_inflow"
    DISPLAY_MESSAGE = "display_message"
    REQUEST_MANUAL_VERIFICATION = "request_manual_verification"
    NO_ACTION = "no_action"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class Priority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RouteKind(str, Enum):
    """Normal congestion routing and emergency evacuation routing are kept
    as separate request/response paths throughout the routing service —
    they must never share a code path that could let congestion-optimized
    logic silently select an evacuation route, or vice versa."""

    CONGESTION = "congestion"
    EMERGENCY_EVACUATION = "emergency_evacuation"


# Fallback zone area (m^2) used when a VenueNode has no explicit
# metadata["area_square_meters"]. These are rough, documented placeholders
# for the demo venue only — real deployments must supply measured areas per
# node via metadata, reviewed by venue operations staff.
DEFAULT_ZONE_AREA_SQUARE_METERS: dict[NodeType, float] = {
    NodeType.GATE: 25.0,
    NodeType.CORRIDOR: 40.0,
    NodeType.JUNCTION: 35.0,
    NodeType.STAIR: 20.0,
    NodeType.EXIT: 30.0,
    NodeType.CONCESSION: 20.0,
    NodeType.CHECKPOINT: 15.0,
    NodeType.WAITING_AREA: 120.0,
}

# Typical achievable pedestrian flow per meter of effective width, in
# people/second, used to derive a per-edge throughput cap from
# width_meters. Widely-cited pedestrian planning figure (~1.33 ped/m/s at
# free flow); treated here as a configurable approximation, not a
# validated capacity-engineering figure for any specific venue.
PEDESTRIAN_FLOW_PER_METER_WIDTH_PER_SECOND = 1.33
