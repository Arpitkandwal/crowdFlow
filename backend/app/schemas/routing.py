"""Routing-layer schemas: RouteRecommendation and request models."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.domain.constants import RiskLevel, RouteKind


class RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin_node_id: str = Field(min_length=1)
    destination_node_id: Optional[str] = Field(
        default=None,
        description=(
            "If omitted for an emergency evacuation request, the nearest "
            "verified-open emergency exit is chosen automatically."
        ),
    )
    route_kind: RouteKind = RouteKind.CONGESTION
    algorithm: str = Field(default="dijkstra", pattern="^(dijkstra|astar)$")
    top_k: int = Field(default=1, ge=1, le=5)


class RouteRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin_node_id: str
    destination_node_id: str
    route_node_ids: list[str]
    route_edge_ids: list[str]
    estimated_time_seconds: float = Field(ge=0.0)
    estimated_distance_meters: float = Field(ge=0.0)
    estimated_congestion: float = Field(ge=0.0)
    risk_level: RiskLevel
    confidence: float = Field(ge=0.0, le=1.0)
    explanation: str
    generated_at: datetime
    requires_operator_approval: bool = True
    route_kind: RouteKind = RouteKind.CONGESTION


class NoRouteAvailable(BaseModel):
    """Structured, explicit failure response — returned instead of ever
    fabricating a route through a closed, blocked, or unverified path."""

    model_config = ConfigDict(extra="forbid")

    origin_node_id: str
    destination_node_id: Optional[str]
    reason: str
    recommend_manual_intervention: bool = True
    generated_at: datetime
