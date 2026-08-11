"""In-process application state: the venue graph, latest zone/edge
readings, the operator-action store, the active detector, and connected
WebSocket clients.

This is an in-memory MVP store (documented in docs/limitations.md) — a
production deployment would back this with a real database and a proper
pub/sub layer instead of a Python list of live WebSocket connections.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import WebSocket

from app.config import Settings, get_settings, get_thresholds
from app.domain.constants import RISK_LEVEL_ORDER, DataQuality, RiskLevel
from app.domain.models import EdgeRuntimeState, SimulationResult
from app.schemas.detection import ZoneState
from app.schemas.recommendation import OperatorAction
from app.services.detector_service import PeopleDetector
from app.services.graph_service import VenueGraph
from app.services.model_registry import ModelRegistry
from app.services.risk_service import RiskEngine
from app.services.tracking_service import CentroidTracker

logger = logging.getLogger("crowdflow.state")


class AppState:
    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.venue_graph = VenueGraph.from_json_file(self.settings.venue_config_path)
        self.risk_engine = RiskEngine(thresholds=get_thresholds())
        self.zone_states: dict[str, ZoneState] = {}
        self.edge_runtime_states: dict[str, EdgeRuntimeState] = {}
        self.operator_actions: dict[str, OperatorAction] = {}
        self.model_registry = ModelRegistry(self.settings)
        self.detector: PeopleDetector = self.model_registry.build_detector()
        self.tracker = CentroidTracker()
        self.inference_latencies_ms: list[float] = []
        self.last_simulation_result: Optional[SimulationResult] = None
        self.websocket_clients: list[WebSocket] = []
        self.request_count = 0

    def record_inference_latency(self, ms: float) -> None:
        self.inference_latencies_ms.append(ms)
        if len(self.inference_latencies_ms) > 500:
            self.inference_latencies_ms = self.inference_latencies_ms[-500:]

    def upsert_zone_state(self, state: ZoneState) -> None:
        self.zone_states[state.zone_id] = state
        self._refresh_edge_states_from_zones()

    def _refresh_edge_states_from_zones(self) -> None:
        """Approximates edge congestion from the risk/density of the zones
        (nodes) at either end of the edge. This is a documented
        simplification for the perception-driven path — the simulator's
        edge_loads (set_edge_states_from_simulation) are exact and take
        precedence whenever both are available for an edge."""
        capacity_cfg = get_thresholds()["capacity"]
        for edge in self.venue_graph.document.edges:
            if edge.id in self.edge_runtime_states and self.edge_runtime_states[edge.id].data_quality == DataQuality.GOOD:
                # Prefer a still-fresh simulation-derived reading over the
                # coarse zone-average approximation.
                continue
            from_state = self.zone_states.get(edge.from_node)
            to_state = self.zone_states.get(edge.to_node)
            candidates = [s for s in (from_state, to_state) if s is not None]
            if not candidates:
                continue

            worst_risk = max((RISK_LEVEL_ORDER.index(s.risk_level) for s in candidates))
            avg_confidence = sum(s.confidence for s in candidates) / len(candidates)
            avg_people = sum(s.estimated_people for s in candidates) / len(candidates)
            worst_quality_rank = max(
                (list(DataQuality).index(s.data_quality) for s in candidates)
            )

            self.edge_runtime_states[edge.id] = EdgeRuntimeState(
                edge_id=edge.id,
                current_people=avg_people / 2.0,  # rough proxy, documented approximation
                queue_length=0.0,
                risk_level=RISK_LEVEL_ORDER[worst_risk],
                confidence=avg_confidence * 0.7,  # confidence penalty for the approximation itself
                data_quality=list(DataQuality)[worst_quality_rank],
            )

    def set_edge_states_from_simulation(self, result: SimulationResult) -> None:
        if not result.edge_loads:
            return
        last_tick = max(load.tick for load in result.edge_loads)
        capacity_cfg = get_thresholds()["capacity"]
        for load in result.edge_loads:
            if load.tick != last_tick:
                continue
            if load.occupancy_fraction >= capacity_cfg["edge_capacity_critical_fraction"]:
                risk_level = RiskLevel.CRITICAL
            elif load.occupancy_fraction >= capacity_cfg["edge_capacity_warning_fraction"]:
                risk_level = RiskLevel.HIGH
            elif load.occupancy_fraction >= 0.4:
                risk_level = RiskLevel.MEDIUM
            else:
                risk_level = RiskLevel.LOW
            self.edge_runtime_states[load.edge_id] = EdgeRuntimeState(
                edge_id=load.edge_id,
                current_people=load.people_in_transit,
                queue_length=0.0,
                risk_level=risk_level,
                confidence=0.75,
                data_quality=DataQuality.GOOD,
            )

    async def broadcast(self, event_type: str, payload: dict) -> None:
        if not self.websocket_clients:
            return
        envelope = {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "venue_id": self.venue_graph.document.venue_id,
            "data_quality": _overall_data_quality(self.zone_states),
            "model_version": f"{self.detector.model_info.provider}:{self.detector.model_info.model_name}@{self.detector.model_info.revision}",
            "payload": payload,
        }
        dead_clients = []
        for client in self.websocket_clients:
            try:
                await client.send_json(envelope)
            except Exception:
                dead_clients.append(client)
        for client in dead_clients:
            self.websocket_clients.remove(client)


def _overall_data_quality(zone_states: dict[str, ZoneState]) -> str:
    if not zone_states:
        return DataQuality.UNAVAILABLE.value
    order = list(DataQuality)
    worst = max((order.index(s.data_quality) for s in zone_states.values()))
    return order[worst].value


_app_state: Optional[AppState] = None


def get_app_state() -> AppState:
    global _app_state
    if _app_state is None:
        _app_state = AppState()
    return _app_state


def reset_app_state() -> None:
    """Test-only hook to force AppState to be rebuilt (e.g. after changing
    env vars / settings between test cases)."""
    global _app_state
    _app_state = None
