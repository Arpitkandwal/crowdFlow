from __future__ import annotations

import pytest

from app.domain.models import CrowdDestination, CrowdSource, SimulationConfig
from app.services.graph_service import VenueGraph
from app.simulation.synthetic_crowd import SimulationError, run_simulation
from tests.conftest import with_edge_override


@pytest.fixture
def small_graph(small_venue_raw):
    return VenueGraph.from_dict(small_venue_raw)


def _config(**overrides) -> SimulationConfig:
    defaults = dict(
        duration_seconds=30.0,
        tick_seconds=5.0,
        seed=7,
        sources=[CrowdSource(node_id="A", arrival_rate_per_minute=30.0)],
        destinations=[CrowdDestination(node_id="D", weight=1.0)],
    )
    defaults.update(overrides)
    return SimulationConfig(**defaults)


def test_simulation_is_deterministic_given_same_seed(small_graph):
    result_a = run_simulation(small_graph, _config(seed=123))
    result_b = run_simulation(small_graph, _config(seed=123))
    assert result_a.total_spawned == result_b.total_spawned
    assert result_a.total_completed == result_b.total_completed
    assert [o.estimated_people for o in result_a.zone_observations] == [
        o.estimated_people for o in result_b.zone_observations
    ]


def test_different_seeds_can_produce_different_results(small_graph):
    result_a = run_simulation(small_graph, _config(seed=1))
    result_b = run_simulation(small_graph, _config(seed=999))
    spawned_a = [o.estimated_people for o in result_a.zone_observations]
    spawned_b = [o.estimated_people for o in result_b.zone_observations]
    assert spawned_a != spawned_b or result_a.total_spawned != result_b.total_spawned


def test_simulation_spawns_and_completes_people(small_graph):
    result = run_simulation(small_graph, _config(duration_seconds=120.0))
    assert result.total_spawned > 0
    assert result.total_completed >= 0
    assert result.expected_travel_time_seconds >= 0.0


def test_simulation_produces_zone_observations_for_every_node_every_tick(small_graph):
    result = run_simulation(small_graph, _config(duration_seconds=15.0, tick_seconds=5.0))
    num_ticks = 3
    assert len(result.zone_observations) == num_ticks * len(small_graph.nodes_by_id)


def test_simulation_respects_closed_edges(small_graph):
    result = run_simulation(small_graph, _config(closed_edge_ids=["AC", "CD"], duration_seconds=60))
    used_edge_ids = {load.edge_id for load in result.edge_loads if load.people_in_transit > 0}
    assert "AC" not in used_edge_ids
    assert "CD" not in used_edge_ids


def test_simulation_rejects_unknown_source_node(small_graph):
    bad_config = _config(sources=[CrowdSource(node_id="not-a-node", arrival_rate_per_minute=10)])
    with pytest.raises(SimulationError):
        run_simulation(small_graph, bad_config)


def test_high_arrival_rate_produces_bottleneck_events(small_venue_raw):
    # Shrink the bottleneck edge's capacity so a heavy arrival rate is
    # guaranteed to exceed it and produce backlog.
    raw = with_edge_override(small_venue_raw, "AB", maximum_people=2, width_meters=0.5)
    raw = with_edge_override(raw, "AC", maximum_people=2, width_meters=0.5)
    graph = VenueGraph.from_dict(raw)
    config = _config(
        sources=[CrowdSource(node_id="A", arrival_rate_per_minute=600.0)],
        duration_seconds=30.0,
    )
    result = run_simulation(graph, config)
    assert len(result.bottleneck_events) > 0


def test_missing_data_probability_marks_some_observations_missing(small_graph):
    result = run_simulation(small_graph, _config(missing_data_probability=1.0, duration_seconds=15.0))
    assert all(o.is_missing for o in result.zone_observations)


def test_zero_missing_data_probability_marks_no_observations_missing(small_graph):
    result = run_simulation(small_graph, _config(missing_data_probability=0.0, duration_seconds=15.0))
    assert not any(o.is_missing for o in result.zone_observations)
