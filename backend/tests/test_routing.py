from __future__ import annotations

import pytest

from app.domain.constants import RiskLevel, RouteKind
from app.domain.models import EdgeRuntimeState
from app.services.graph_service import VenueGraph
from app.services.routing_service import (
    NoRouteFoundError,
    compute_congestion_route,
    compute_emergency_route,
    edge_cost,
    to_no_route_response,
)
from tests.conftest import with_edge_override, with_node_override


@pytest.fixture
def small_graph(small_venue_raw):
    return VenueGraph.from_dict(small_venue_raw)


def test_dijkstra_prefers_short_path_over_long_direct_edge(small_graph):
    [route] = compute_congestion_route(small_graph, "A", "D", algorithm="dijkstra")
    assert route.route_node_ids[0] == "A"
    assert route.route_node_ids[-1] == "D"
    # AD-long (50m) must never be chosen over the two 20m two-hop paths
    assert "AD-long" not in route.route_edge_ids
    assert route.estimated_distance_meters == pytest.approx(20.0)


def test_dijkstra_route_edge_ids_reconstruct_path(small_graph):
    [route] = compute_congestion_route(small_graph, "A", "D", algorithm="dijkstra")
    assert len(route.route_edge_ids) == len(route.route_node_ids) - 1


def test_astar_consistent_with_dijkstra_when_tie_broken(small_graph):
    # Give AC/CD extra live load so the A-C-D path is strictly worse than
    # A-B-D, producing a unique optimum both algorithms must agree on.
    edge_states = {
        "AC": EdgeRuntimeState(edge_id="AC", current_people=25, risk_level=RiskLevel.HIGH),
        "CD": EdgeRuntimeState(edge_id="CD", current_people=25, risk_level=RiskLevel.HIGH),
    }
    [dijkstra_route] = compute_congestion_route(
        small_graph, "A", "D", algorithm="dijkstra", edge_states=edge_states
    )
    [astar_route] = compute_congestion_route(
        small_graph, "A", "D", algorithm="astar", edge_states=edge_states
    )
    assert dijkstra_route.route_node_ids == astar_route.route_node_ids
    assert dijkstra_route.route_edge_ids == ["AB", "BD"]


def test_closed_edge_excluded_from_route(small_graph, small_venue_raw):
    raw = with_edge_override(small_venue_raw, "AB", is_open=False)
    graph = VenueGraph.from_dict(raw)
    [route] = compute_congestion_route(graph, "A", "D")
    assert "AB" not in route.route_edge_ids


def test_blocked_edge_excluded_from_route(small_graph, small_venue_raw):
    raw = with_edge_override(small_venue_raw, "AB", is_blocked=True)
    graph = VenueGraph.from_dict(raw)
    [route] = compute_congestion_route(graph, "A", "D")
    assert "AB" not in route.route_edge_ids


def test_no_route_when_all_paths_closed(small_venue_raw):
    raw = small_venue_raw
    for edge_id in ["AB", "AC", "BD", "CD", "AD-long"]:
        raw = with_edge_override(raw, edge_id, is_open=False)
    graph = VenueGraph.from_dict(raw)
    with pytest.raises(NoRouteFoundError):
        compute_congestion_route(graph, "A", "D")


def test_no_route_response_is_structured_and_recommends_manual_intervention(small_venue_raw):
    raw = small_venue_raw
    for edge_id in ["AB", "AC", "BD", "CD", "AD-long"]:
        raw = with_edge_override(raw, edge_id, is_open=False)
    graph = VenueGraph.from_dict(raw)
    with pytest.raises(NoRouteFoundError) as excinfo:
        compute_congestion_route(graph, "A", "D")
    response = to_no_route_response(excinfo.value)
    assert response.recommend_manual_intervention is True
    assert response.origin_node_id == "A"


def test_unknown_destination_raises_no_route_error(small_graph):
    with pytest.raises(NoRouteFoundError):
        compute_congestion_route(small_graph, "A", "does-not-exist")


def test_top_k_returns_multiple_distinct_routes(small_graph):
    routes = compute_congestion_route(small_graph, "A", "D", top_k=3)
    assert len(routes) >= 2
    node_paths = [tuple(r.route_node_ids) for r in routes]
    assert len(set(node_paths)) == len(node_paths)


def test_emergency_route_only_uses_emergency_edges(small_graph):
    route = compute_emergency_route(small_graph, "A")
    assert route.route_kind == RouteKind.EMERGENCY_EVACUATION
    assert set(route.route_edge_ids).issubset({"AC", "CD"})
    assert route.destination_node_id == "D"


def test_emergency_route_rejects_non_emergency_exit_destination(small_graph):
    with pytest.raises(NoRouteFoundError):
        compute_emergency_route(small_graph, "A", destination="B")


def test_emergency_route_fails_safely_when_no_open_exit(small_venue_raw):
    raw = with_node_override(small_venue_raw, "D", is_open=False)
    # D is closed; but our schema requires at least one is_emergency_exit
    # node — it can still be marked is_emergency_exit while closed, and the
    # graph must refuse to route people toward it.
    graph = VenueGraph.from_dict(raw)
    with pytest.raises(NoRouteFoundError):
        compute_emergency_route(graph, "A")


def test_high_density_runtime_increases_edge_cost(small_graph):
    edge = small_graph.edge("AB")
    low = edge_cost(edge, EdgeRuntimeState(edge_id="AB", current_people=1))
    high = edge_cost(edge, EdgeRuntimeState(edge_id="AB", current_people=29, risk_level=RiskLevel.CRITICAL))
    assert high > low


def test_route_requires_operator_approval_by_default(small_graph):
    [route] = compute_congestion_route(small_graph, "A", "D")
    assert route.requires_operator_approval is True


def test_route_without_runtime_data_has_reduced_confidence_and_says_so(small_graph):
    [route] = compute_congestion_route(small_graph, "A", "D")
    assert route.confidence < 0.5
    assert "No live crowd-density data" in route.explanation


def test_changing_edge_weights_over_time_can_flip_the_chosen_route(small_graph):
    # A-B-D and A-C-D are equal-distance; as AB/BD get congested, the
    # engine must switch to A-C-D even though nothing about the static
    # graph changed — this is what "not pure shortest-distance routing"
    # buys us.
    [route_before] = compute_congestion_route(small_graph, "A", "D")
    assert route_before.route_edge_ids in (["AB", "BD"], ["AC", "CD"])

    congested_side = route_before.route_edge_ids
    edge_states = {
        edge_id: EdgeRuntimeState(edge_id=edge_id, current_people=29, risk_level=RiskLevel.CRITICAL)
        for edge_id in congested_side
    }
    [route_after] = compute_congestion_route(small_graph, "A", "D", edge_states=edge_states)

    assert route_after.route_edge_ids != congested_side
    assert route_after.route_edge_ids in (["AB", "BD"], ["AC", "CD"])
