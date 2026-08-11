"""Routing engine: configurable multi-factor edge cost, Dijkstra baseline,
A* optional optimized algorithm, route validation, and top-k alternatives.

Normal congestion routing and emergency evacuation routing are exposed as
two distinct entry points (compute_congestion_route /
compute_emergency_route) that never share a call path, per the safety
requirement to keep them separate. Both always route only through
VenueGraph.walkable_subgraph(...) — closed, blocked, or capacity-exhausted
edges are excluded before any cost is even computed, not merely penalized.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional

import networkx as nx

from app.config import get_thresholds
from app.domain.constants import RISK_LEVEL_ORDER, RiskLevel, RouteKind
from app.domain.models import EdgeRuntimeState
from app.schemas.routing import NoRouteAvailable, RouteRecommendation
from app.schemas.venue import VenueEdge
from app.services.graph_service import VenueGraph, VenueGraphError

# Distance normalization reference: a "typical" long venue corridor, so a
# single edge's distance_cost lands roughly in [0, 1] and cannot dominate
# capacity/risk/queue terms outright. Configurable via thresholds if needed
# later; kept as a documented constant for the MVP.
_DISTANCE_NORMALIZATION_METERS = 100.0

# Below this, we don't have enough runtime data to trust a route's
# confidence beyond a conservative default.
_NO_RUNTIME_DATA_CONFIDENCE = 0.45


class RoutingError(ValueError):
    pass


class NoRouteFoundError(RoutingError):
    def __init__(self, origin: str, destination: Optional[str], reason: str):
        self.origin = origin
        self.destination = destination
        self.reason = reason
        super().__init__(reason)


def _cost_weights() -> dict:
    return get_thresholds()["routing_cost_weights"]


def _capacity_thresholds() -> dict:
    return get_thresholds()["capacity"]


def _queue_thresholds() -> dict:
    return get_thresholds()["queue"]


def edge_cost(
    edge: VenueEdge,
    runtime: Optional[EdgeRuntimeState],
    weights: Optional[dict] = None,
) -> float:
    """edge_cost = distance_cost*w_distance + density_cost*w_density
    + capacity_penalty*w_capacity + queue_delay_cost*w_queue
    + risk_penalty*w_risk + closure_penalty*w_closure

    All terms except distance_cost and closure_penalty are normalized to
    roughly [0, 1] before weighting. closure_penalty is a defensive
    safeguard (should already be excluded upstream by
    VenueGraph.walkable_subgraph) rather than the primary closure
    enforcement mechanism.
    """
    weights = weights or _cost_weights()
    capacity_cfg = _capacity_thresholds()
    queue_cfg = _queue_thresholds()

    distance_cost = edge.length_meters / _DISTANCE_NORMALIZATION_METERS

    closure_penalty = 0.0 if edge.is_walkable else 1.0

    if runtime is None:
        density_cost = 0.0
        capacity_penalty = 0.0
        queue_delay_cost = 0.0
        risk_penalty = 0.0
    else:
        density_cost = min(1.0, runtime.current_people / edge.maximum_people)

        warning_fraction = capacity_cfg["edge_capacity_warning_fraction"]
        critical_fraction = capacity_cfg["edge_capacity_critical_fraction"]
        occupancy_fraction = runtime.current_people / edge.maximum_people
        if occupancy_fraction >= critical_fraction:
            capacity_penalty = 1.0
        elif occupancy_fraction >= warning_fraction:
            span = max(critical_fraction - warning_fraction, 1e-9)
            capacity_penalty = (occupancy_fraction - warning_fraction) / span
        else:
            capacity_penalty = 0.0

        queue_delay_cost = min(1.0, runtime.queue_length / max(queue_cfg["critical_length"], 1))

        risk_index = RISK_LEVEL_ORDER.index(runtime.risk_level)
        risk_penalty = risk_index / (len(RISK_LEVEL_ORDER) - 1)

    return (
        distance_cost * weights["w_distance"]
        + density_cost * weights["w_density"]
        + capacity_penalty * weights["w_capacity"]
        + queue_delay_cost * weights["w_queue"]
        + risk_penalty * weights["w_risk"]
        + closure_penalty * weights["w_closure"]
    )


def _effective_walking_speed(edge: VenueEdge, runtime: Optional[EdgeRuntimeState]) -> float:
    """Congestion slows people down. Linear slowdown model floor at 30% of
    free-flow speed — a documented simplification, not a validated
    pedestrian-dynamics model (see docs/limitations.md)."""
    if runtime is None:
        return edge.walking_speed_mps
    occupancy_fraction = min(1.5, runtime.current_people / edge.maximum_people)
    slowdown = max(0.3, 1.0 - occupancy_fraction * 0.7)
    return edge.walking_speed_mps * slowdown


def _build_weighted_digraph(
    venue_graph: VenueGraph,
    *,
    emergency_only: bool,
    edge_states: dict[str, EdgeRuntimeState],
    weights: Optional[dict] = None,
) -> nx.DiGraph:
    """Collapses the walkable MultiDiGraph into a simple DiGraph, keeping
    (for each direction between two nodes) the lowest-cost parallel edge,
    and stamping 'weight' + 'edge_id' + 'edge' + 'runtime' attributes that
    downstream path reconstruction and route-metric computation rely on."""
    multi = venue_graph.walkable_subgraph(emergency_only=emergency_only)
    g = nx.DiGraph()
    g.add_nodes_from(multi.nodes(data=True))

    for u, v, key, data in multi.edges(keys=True, data=True):
        edge: VenueEdge = data["data"]
        runtime = edge_states.get(edge.id)
        cost = edge_cost(edge, runtime, weights)

        existing = g.get_edge_data(u, v)
        if existing is None or cost < existing["weight"]:
            g.add_edge(u, v, weight=cost, edge_id=edge.id, edge=edge, runtime=runtime)

    return g


def _reconstruct_route(
    g: nx.DiGraph, path_nodes: list[str], route_kind: RouteKind
) -> tuple[list[str], list[str], float, float, float, RiskLevel, float]:
    edge_ids: list[str] = []
    distance_m = 0.0
    time_s = 0.0
    congestion_terms: list[float] = []
    risk_indices: list[int] = []
    confidences: list[float] = []
    any_runtime_missing = False

    for u, v in zip(path_nodes[:-1], path_nodes[1:]):
        data = g.get_edge_data(u, v)
        edge: VenueEdge = data["edge"]
        runtime: Optional[EdgeRuntimeState] = data["runtime"]

        edge_ids.append(edge.id)
        distance_m += edge.length_meters
        time_s += edge.length_meters / _effective_walking_speed(edge, runtime)

        if runtime is None:
            any_runtime_missing = True
            congestion_terms.append(0.0)
            risk_indices.append(0)
        else:
            congestion_terms.append(min(1.0, runtime.current_people / edge.maximum_people))
            risk_indices.append(RISK_LEVEL_ORDER.index(runtime.risk_level))
            confidences.append(runtime.confidence)

    congestion = sum(congestion_terms) / len(congestion_terms) if congestion_terms else 0.0
    risk_level = RISK_LEVEL_ORDER[max(risk_indices)] if risk_indices else RiskLevel.LOW

    if any_runtime_missing or not confidences:
        confidence = _NO_RUNTIME_DATA_CONFIDENCE
    else:
        confidence = sum(confidences) / len(confidences)

    return edge_ids, distance_m, time_s, congestion, risk_level, confidence


def _explanation(
    route_kind: RouteKind, distance_m: float, congestion: float, risk_level: RiskLevel, confidence: float
) -> str:
    kind_label = "emergency evacuation" if route_kind == RouteKind.EMERGENCY_EVACUATION else "normal congestion"
    parts = [
        f"{kind_label.capitalize()} route selected by minimizing a weighted cost of "
        f"distance, live density, capacity headroom, queue delay, and risk "
        f"(not distance alone).",
        f"Total distance ~{distance_m:.0f}m, average edge occupancy ~{congestion * 100:.0f}%, "
        f"peak segment risk level '{risk_level.value}'.",
    ]
    if confidence <= _NO_RUNTIME_DATA_CONFIDENCE:
        parts.append(
            "No live crowd-density data was available for one or more segments; "
            "this route is based on static venue geometry and capacity only — "
            "confirm current conditions before acting on it."
        )
    return " ".join(parts)


def _route_or_raise(
    venue_graph: VenueGraph,
    origin: str,
    destination: str,
    *,
    route_kind: RouteKind,
    algorithm: str,
    emergency_only: bool,
    edge_states: dict[str, EdgeRuntimeState],
    top_k: int,
) -> list[RouteRecommendation]:
    if origin not in venue_graph.nodes_by_id:
        raise NoRouteFoundError(origin, destination, f"unknown origin node '{origin}'")
    if destination not in venue_graph.nodes_by_id:
        raise NoRouteFoundError(origin, destination, f"unknown destination node '{destination}'")

    g = _build_weighted_digraph(venue_graph, emergency_only=emergency_only, edge_states=edge_states)

    if origin not in g or destination not in g or not nx.has_path(g, origin, destination):
        reason = (
            f"no walkable path exists from '{origin}' to '{destination}' given current "
            f"closures/blocks"
            + (" (emergency-route edges only)" if emergency_only else "")
        )
        raise NoRouteFoundError(origin, destination, reason)

    if algorithm == "astar":
        def heuristic(u: str, v: str) -> float:
            un = venue_graph.node(u)
            vn = venue_graph.node(v)
            euclidean = math.hypot(un.x - vn.x, un.y - vn.y)
            return euclidean / _DISTANCE_NORMALIZATION_METERS

        paths = [nx.astar_path(g, origin, destination, heuristic=heuristic, weight="weight")]
    else:
        path_generator = nx.shortest_simple_paths(g, origin, destination, weight="weight")
        paths = []
        for path in path_generator:
            paths.append(path)
            if len(paths) >= top_k:
                break

    recommendations: list[RouteRecommendation] = []
    now = datetime.now(timezone.utc)
    for path in paths:
        edge_ids, distance_m, time_s, congestion, risk_level, confidence = _reconstruct_route(
            g, path, route_kind
        )
        recommendations.append(
            RouteRecommendation(
                origin_node_id=origin,
                destination_node_id=destination,
                route_node_ids=path,
                route_edge_ids=edge_ids,
                estimated_time_seconds=time_s,
                estimated_distance_meters=distance_m,
                estimated_congestion=congestion,
                risk_level=risk_level,
                confidence=confidence,
                explanation=_explanation(route_kind, distance_m, congestion, risk_level, confidence),
                generated_at=now,
                requires_operator_approval=True,
                route_kind=route_kind,
            )
        )
    return recommendations


def compute_congestion_route(
    venue_graph: VenueGraph,
    origin: str,
    destination: str,
    *,
    algorithm: str = "dijkstra",
    edge_states: Optional[dict[str, EdgeRuntimeState]] = None,
    top_k: int = 1,
) -> list[RouteRecommendation]:
    """Normal, non-emergency congestion-aware routing between two nodes."""
    return _route_or_raise(
        venue_graph,
        origin,
        destination,
        route_kind=RouteKind.CONGESTION,
        algorithm=algorithm,
        emergency_only=False,
        edge_states=edge_states or {},
        top_k=top_k,
    )


def compute_emergency_route(
    venue_graph: VenueGraph,
    origin: str,
    destination: Optional[str] = None,
    *,
    algorithm: str = "dijkstra",
    edge_states: Optional[dict[str, EdgeRuntimeState]] = None,
) -> RouteRecommendation:
    """Emergency evacuation routing: restricted to edges flagged
    is_emergency_route=True, leading only to a verified-open emergency
    exit. If destination is omitted, the nearest reachable verified-open
    emergency exit is selected. This path is intentionally isolated from
    compute_congestion_route so congestion-tuned logic can never silently
    select (or de-prioritize) an evacuation route."""
    edge_states = edge_states or {}

    exits = venue_graph.emergency_exits(open_only=True)
    if not exits:
        raise NoRouteFoundError(
            origin, destination, "no verified open emergency exit is available in this venue"
        )

    candidate_destinations = [destination] if destination else [n.id for n in exits]
    if destination and destination not in {n.id for n in exits}:
        raise NoRouteFoundError(
            origin,
            destination,
            f"destination '{destination}' is not a verified open emergency exit; "
            f"refusing to route an evacuation toward it",
        )

    best: Optional[RouteRecommendation] = None
    last_error: Optional[NoRouteFoundError] = None
    for candidate in candidate_destinations:
        try:
            [route] = _route_or_raise(
                venue_graph,
                origin,
                candidate,
                route_kind=RouteKind.EMERGENCY_EVACUATION,
                algorithm=algorithm,
                emergency_only=True,
                edge_states=edge_states,
                top_k=1,
            )
        except NoRouteFoundError as exc:
            last_error = exc
            continue
        if best is None or route.estimated_time_seconds < best.estimated_time_seconds:
            best = route

    if best is None:
        raise last_error or NoRouteFoundError(
            origin, destination, "no evacuation route found to any verified open emergency exit"
        )
    return best


def to_no_route_response(error: NoRouteFoundError) -> NoRouteAvailable:
    return NoRouteAvailable(
        origin_node_id=error.origin,
        destination_node_id=error.destination,
        reason=error.reason,
        recommend_manual_intervention=True,
        generated_at=datetime.now(timezone.utc),
    )
