"""Lightweight runtime state objects that are not persisted API schemas.

EdgeRuntimeState is how the routing engine learns about live congestion on
an edge (from density_service/risk_service in later phases). Phase 2
(routing) is built and tested against this interface with no runtime state
supplied (falls back to a documented low-confidence, distance-plus-static-
capacity cost) so routing does not have a hard dependency on perception.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.domain.constants import DataQuality, RiskLevel


class EdgeRuntimeState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edge_id: str
    current_people: float = Field(default=0.0, ge=0.0)
    queue_length: float = Field(default=0.0, ge=0.0)
    risk_level: RiskLevel = RiskLevel.LOW
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    data_quality: DataQuality = DataQuality.GOOD


class ZoneObservation(BaseModel):
    """Raw, unprocessed sensing output for one zone at one point in time —
    the input to density_service/flow_service/risk_service. Produced either
    by the perception pipeline (real/mock/synthetic detector + tracker) or
    by the crowd simulator. Deliberately does NOT include risk_level or
    confidence: those are always computed downstream, never fabricated by
    the data source itself."""

    model_config = ConfigDict(extra="forbid")

    zone_id: str
    estimated_people: float = Field(ge=0.0)
    area_square_meters: float = Field(gt=0.0)
    inflow_people_per_minute: float = Field(ge=0.0)
    outflow_people_per_minute: float = Field(ge=0.0)
    average_speed_mps: float = Field(ge=0.0)
    timestamp: datetime
    is_missing: bool = Field(
        default=False, description="True if the sensor/simulator produced no reading this tick."
    )
    source: str = Field(default="unknown", description="e.g. 'simulation', 'camera-1', 'mock'.")


class CrowdSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    arrival_rate_per_minute: float = Field(ge=0.0)


class CrowdDestination(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    weight: float = Field(gt=0.0, default=1.0)


class SimulationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    duration_seconds: float = Field(gt=0.0, default=300.0)
    tick_seconds: float = Field(gt=0.0, default=5.0)
    seed: int = 42
    sources: list[CrowdSource] = Field(min_length=1)
    destinations: list[CrowdDestination] = Field(min_length=1)
    closed_edge_ids: list[str] = Field(default_factory=list)
    density_noise_std: float = Field(default=0.0, ge=0.0)
    sensor_delay_ticks: int = Field(default=0, ge=0)
    missing_data_probability: float = Field(default=0.0, ge=0.0, le=1.0)


class BottleneckEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tick: int
    timestamp: datetime
    node_id: str
    backlog_people: float


class EdgeLoadSample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tick: int
    timestamp: datetime
    edge_id: str
    people_in_transit: float
    occupancy_fraction: float


class SimulationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    venue_id: str
    config: SimulationConfig
    zone_observations: list[ZoneObservation]
    edge_loads: list[EdgeLoadSample]
    bottleneck_events: list[BottleneckEvent]
    total_spawned: int
    # A continuous flow-capacity approximation (not a per-agent
    # simulation) can complete a fractional "person" in a given tick when
    # a batch is capacity-throttled mid-transit — see docs/limitations.md.
    total_completed: float = Field(ge=0.0)
    expected_travel_time_seconds: float = Field(ge=0.0)
