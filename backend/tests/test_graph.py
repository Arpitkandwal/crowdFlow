from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from app.schemas.venue import VenueGraphDocument
from app.services.graph_service import VenueGraph, VenueGraphError
from tests.conftest import with_edge_override, with_node_override


def test_valid_venue_loads(example_venue_raw):
    graph = VenueGraph.from_dict(example_venue_raw)
    assert graph.node("gate-a").id == "gate-a"
    assert len(graph.emergency_exits()) >= 1


def test_edge_referencing_unknown_node_rejected(small_venue_raw):
    bad = copy.deepcopy(small_venue_raw)
    bad["edges"][0]["to_node"] = "does-not-exist"
    with pytest.raises(ValidationError):
        VenueGraphDocument(**bad)


def test_duplicate_node_id_rejected(small_venue_raw):
    bad = copy.deepcopy(small_venue_raw)
    bad["nodes"].append(dict(bad["nodes"][0]))
    with pytest.raises(ValidationError):
        VenueGraphDocument(**bad)


def test_duplicate_edge_id_rejected(small_venue_raw):
    bad = copy.deepcopy(small_venue_raw)
    bad["edges"].append(dict(bad["edges"][0]))
    with pytest.raises(ValidationError):
        VenueGraphDocument(**bad)


def test_non_positive_length_rejected(small_venue_raw):
    bad = with_edge_override(small_venue_raw, "AB", length_meters=0)
    with pytest.raises(ValidationError):
        VenueGraphDocument(**bad)


def test_non_positive_capacity_rejected(small_venue_raw):
    bad = with_node_override(small_venue_raw, "A", capacity_per_minute=-5)
    with pytest.raises(ValidationError):
        VenueGraphDocument(**bad)


def test_non_finite_coordinate_rejected(small_venue_raw):
    bad = with_node_override(small_venue_raw, "A", x=float("nan"))
    with pytest.raises(ValidationError):
        VenueGraphDocument(**bad)


def test_venue_without_emergency_exit_rejected(small_venue_raw):
    bad = with_node_override(small_venue_raw, "D", is_emergency_exit=False)
    with pytest.raises(ValidationError):
        VenueGraphDocument(**bad)


def test_disconnected_graph_detected(small_venue_raw):
    bad = copy.deepcopy(small_venue_raw)
    bad["nodes"].append(
        {"id": "island", "name": "Island", "type": "junction", "x": 999, "y": 999,
         "capacity_per_minute": 10, "is_emergency_exit": False, "is_open": True}
    )
    with pytest.raises(VenueGraphError, match="disconnected"):
        VenueGraph.from_dict(bad)


def test_closed_edge_excluded_from_walkable_subgraph(small_venue_raw):
    raw = with_edge_override(small_venue_raw, "AB", is_open=False)
    graph = VenueGraph.from_dict(raw)
    walkable = graph.walkable_subgraph()
    assert not walkable.has_edge("A", "B")
    # full graph still contains it, for visualization/admin purposes
    assert graph.full_graph().has_edge("A", "B")


def test_blocked_edge_excluded_from_walkable_subgraph(small_venue_raw):
    raw = with_edge_override(small_venue_raw, "AB", is_blocked=True)
    graph = VenueGraph.from_dict(raw)
    walkable = graph.walkable_subgraph()
    assert not walkable.has_edge("A", "B")


def test_closed_node_removes_incident_edges_from_walkable_subgraph(small_venue_raw):
    raw = with_node_override(small_venue_raw, "B", is_open=False)
    graph = VenueGraph.from_dict(raw)
    walkable = graph.walkable_subgraph()
    assert not walkable.has_edge("A", "B")
    assert not walkable.has_edge("B", "D")


def test_emergency_only_subgraph_excludes_non_emergency_edges(small_venue_raw):
    graph = VenueGraph.from_dict(small_venue_raw)
    emergency = graph.walkable_subgraph(emergency_only=True)
    assert emergency.has_edge("A", "C")  # AC is_emergency_route=True
    assert not emergency.has_edge("A", "B")  # AB is_emergency_route=False


def test_bidirectional_edge_creates_both_directions(small_venue_raw):
    graph = VenueGraph.from_dict(small_venue_raw)
    walkable = graph.walkable_subgraph()
    assert walkable.has_edge("A", "B")
    assert walkable.has_edge("B", "A")


def test_unidirectional_edge_creates_only_one_direction(small_venue_raw):
    raw = with_edge_override(small_venue_raw, "AB", is_bidirectional=False)
    graph = VenueGraph.from_dict(raw)
    walkable = graph.walkable_subgraph()
    assert walkable.has_edge("A", "B")
    assert not walkable.has_edge("B", "A")
