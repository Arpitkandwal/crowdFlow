"""Deterministic synthetic crowd simulator.

Produces per-tick ZoneObservations, edge load samples, and bottleneck
events for a venue graph, without requiring any real camera footage or
model. Used for the demo, and for reproducible tests (fixed seed => byte-
identical output).

Model (documented simplification — see docs/limitations.md):

- People spawn at configured source nodes following a seeded Poisson
  process, are assigned a destination by seeded weighted random choice,
  and follow the static shortest-distance path computed once at the start
  of the run (no dynamic mid-journey rerouting — a real deployment would
  feed recommendation_service's live output back in; that closed loop is
  out of scope for this synthetic model).
- Each node enforces a throughput cap (node.capacity_per_minute). Each
  edge enforces both an occupancy cap (maximum_people) and a flow-rate cap
  derived from width_meters. When people cannot be forwarded because a cap
  is hit, they remain queued at the node and a BottleneckEvent is recorded
  — this is how congestion/backlog emerges, not scripted.
- Travel time per edge is length_meters / effective_speed, where
  effective_speed degrades with current occupancy (same slowdown model
  used by routing_service, applied independently here since the simulator
  must not import routing internals).
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Optional

import networkx as nx
import numpy as np

from app.domain.constants import DEFAULT_ZONE_AREA_SQUARE_METERS, PEDESTRIAN_FLOW_PER_METER_WIDTH_PER_SECOND
from app.domain.models import (
    BottleneckEvent,
    CrowdDestination,
    CrowdSource,
    EdgeLoadSample,
    SimulationConfig,
    SimulationResult,
    ZoneObservation,
)
from app.schemas.venue import VenueEdge, VenueNode
from app.services.graph_service import VenueGraph


class SimulationError(ValueError):
    pass


def _zone_area(node: VenueNode) -> float:
    if node.metadata and "area_square_meters" in node.metadata:
        return float(node.metadata["area_square_meters"])
    return DEFAULT_ZONE_AREA_SQUARE_METERS[node.type]


def _effective_speed(edge: VenueEdge, occupancy_fraction: float) -> float:
    slowdown = max(0.3, 1.0 - min(1.5, occupancy_fraction) * 0.7)
    return edge.walking_speed_mps * slowdown


def _edge_flow_cap_per_tick(edge: VenueEdge, tick_seconds: float) -> float:
    return edge.width_meters * PEDESTRIAN_FLOW_PER_METER_WIDTH_PER_SECOND * tick_seconds


class _EdgeChoice:
    """Picks, for each (node, edge_to) pair present in the walkable graph,
    a single representative VenueEdge (lowest length) to move people along
    — mirrors routing_service's parallel-edge collapsing but kept local so
    the simulator has no dependency on routing_service internals."""

    def __init__(self, venue_graph: VenueGraph, closed_edge_ids: set[str]):
        multi = venue_graph.walkable_subgraph()
        self.graph = nx.DiGraph()
        self.graph.add_nodes_from(multi.nodes(data=True))
        for u, v, key, data in multi.edges(keys=True, data=True):
            edge: VenueEdge = data["data"]
            if edge.id in closed_edge_ids:
                continue
            existing = self.graph.get_edge_data(u, v)
            if existing is None or edge.length_meters < existing["edge"].length_meters:
                self.graph.add_edge(u, v, weight=edge.length_meters, edge=edge)

    def edge_between(self, u: str, v: str) -> Optional[VenueEdge]:
        data = self.graph.get_edge_data(u, v)
        return data["edge"] if data else None

    def next_hop_table(self, destination: str) -> dict[str, Optional[str]]:
        """next_hop[node] = the node to move toward next when heading to
        `destination`, or None if unreachable or already there."""
        if destination not in self.graph:
            return {}
        reversed_graph = self.graph.reverse(copy=True)
        try:
            paths_from_dest = nx.single_source_dijkstra_path(reversed_graph, destination, weight="weight")
        except nx.NodeNotFound:
            return {}
        table: dict[str, Optional[str]] = {}
        for node, path_from_dest in paths_from_dest.items():
            path_to_dest = list(reversed(path_from_dest))
            table[node] = path_to_dest[1] if len(path_to_dest) >= 2 else None
        return table


def run_simulation(venue_graph: VenueGraph, config: SimulationConfig) -> SimulationResult:
    for source in config.sources:
        if source.node_id not in venue_graph.nodes_by_id:
            raise SimulationError(f"unknown source node_id '{source.node_id}'")
    for destination in config.destinations:
        if destination.node_id not in venue_graph.nodes_by_id:
            raise SimulationError(f"unknown destination node_id '{destination.node_id}'")

    rng = np.random.default_rng(config.seed)
    tick_seconds = config.tick_seconds
    num_ticks = max(1, int(round(config.duration_seconds / tick_seconds)))
    base_time = datetime.now(timezone.utc)

    edge_choice = _EdgeChoice(venue_graph, set(config.closed_edge_ids))
    next_hop_tables = {d.node_id: edge_choice.next_hop_table(d.node_id) for d in config.destinations}
    destination_weights = np.array([d.weight for d in config.destinations], dtype=float)
    destination_weights /= destination_weights.sum()
    destination_ids = [d.node_id for d in config.destinations]

    # node_queue[node_id][destination_id] = deque of [spawn_tick, count]
    node_queue: dict[str, dict[str, deque]] = {
        n.id: {} for n in venue_graph.document.nodes
    }
    # edge_transit[edge_id] = list of [arrival_tick, count, spawn_tick, destination_id]
    edge_transit: dict[str, list[list]] = {e.id: [] for e in venue_graph.document.edges}

    zone_observations: list[ZoneObservation] = []
    edge_loads: list[EdgeLoadSample] = []
    bottleneck_events: list[BottleneckEvent] = []
    total_spawned = 0
    total_completed = 0
    total_travel_ticks_weighted = 0.0

    node_ids = list(venue_graph.nodes_by_id.keys())

    for tick in range(num_ticks):
        real_time = base_time + timedelta(seconds=tick * tick_seconds)
        reported_time = real_time - timedelta(seconds=config.sensor_delay_ticks * tick_seconds)

        # 1. Arrivals from edges land in the destination node's queue (or
        #    complete the trip if that node is their final destination).
        inflow_this_tick: dict[str, float] = {n: 0.0 for n in node_ids}
        outflow_this_tick: dict[str, float] = {n: 0.0 for n in node_ids}

        for edge in venue_graph.document.edges:
            transit = edge_transit[edge.id]
            still_in_transit = []
            for entry in transit:
                arrival_tick, count, spawn_tick, destination_id = entry
                if arrival_tick == tick:
                    arrived_node = edge.to_node
                    inflow_this_tick[arrived_node] = inflow_this_tick.get(arrived_node, 0.0) + count
                    if arrived_node == destination_id:
                        total_completed += count
                        outflow_this_tick[arrived_node] = outflow_this_tick.get(arrived_node, 0.0) + count
                        total_travel_ticks_weighted += count * (tick - spawn_tick)
                    else:
                        node_queue[arrived_node].setdefault(destination_id, deque()).append(
                            [spawn_tick, count]
                        )
                else:
                    still_in_transit.append(entry)
            edge_transit[edge.id] = still_in_transit

        # 2. Spawn new arrivals at sources (seeded Poisson + weighted destination choice).
        for source in config.sources:
            expected = source.arrival_rate_per_minute * (tick_seconds / 60.0)
            spawned = int(rng.poisson(expected)) if expected > 0 else 0
            if spawned <= 0:
                continue
            dest_choice_counts = rng.multinomial(spawned, destination_weights)
            for destination_id, count in zip(destination_ids, dest_choice_counts):
                count = int(count)
                if count <= 0 or destination_id == source.node_id:
                    continue
                node_queue[source.node_id].setdefault(destination_id, deque()).append([tick, count])
                total_spawned += count

        # 3. Node departures: forward queued people along the next hop,
        #    respecting node throughput cap and edge occupancy/flow caps.
        for node_id in node_ids:
            node = venue_graph.node(node_id)
            node_capacity_remaining = node.capacity_per_minute * (tick_seconds / 60.0)

            for destination_id, queue in node_queue[node_id].items():
                if node_capacity_remaining <= 0:
                    break
                next_hop = next_hop_tables.get(destination_id, {}).get(node_id)
                if next_hop is None:
                    continue  # unreachable or already at destination (shouldn't queue here)
                edge = edge_choice.edge_between(node_id, next_hop)
                if edge is None:
                    continue

                current_occupancy = sum(e[1] for e in edge_transit[edge.id])
                occupancy_fraction = current_occupancy / edge.maximum_people
                edge_capacity_remaining = max(0.0, edge.maximum_people - current_occupancy)
                flow_cap = _edge_flow_cap_per_tick(edge, tick_seconds)
                available_this_edge = min(edge_capacity_remaining, flow_cap)

                remaining_queue: deque = deque()
                while queue:
                    spawn_tick, count = queue.popleft()
                    sendable = min(count, node_capacity_remaining, available_this_edge)
                    sendable = max(0.0, sendable)
                    if sendable > 0:
                        speed = _effective_speed(edge, occupancy_fraction)
                        travel_ticks = max(1, round((edge.length_meters / speed) / tick_seconds))
                        edge_transit[edge.id].append(
                            [tick + travel_ticks, sendable, spawn_tick, destination_id]
                        )
                        outflow_this_tick[node_id] = outflow_this_tick.get(node_id, 0.0) + sendable
                        node_capacity_remaining -= sendable
                        available_this_edge -= sendable
                    leftover = count - sendable
                    if leftover > 0:
                        remaining_queue.append([spawn_tick, leftover])
                        # Could not fully clear this batch — record backlog.
                        bottleneck_events.append(
                            BottleneckEvent(
                                tick=tick,
                                timestamp=reported_time,
                                node_id=node_id,
                                backlog_people=leftover,
                            )
                        )
                    if node_capacity_remaining <= 0 or available_this_edge <= 0:
                        # push any untouched batches back unchanged
                        remaining_queue.extend(queue)
                        queue.clear()
                        break
                node_queue[node_id][destination_id] = remaining_queue

        # 4. Emit zone observations (one per node-zone) for this tick.
        for node_id in node_ids:
            node = venue_graph.node(node_id)
            queued_people = sum(
                sum(c for _, c in dq) for dq in node_queue[node_id].values()
            )
            area = _zone_area(node)

            is_missing = bool(rng.random() < config.missing_data_probability)
            noise = float(rng.normal(0.0, config.density_noise_std)) if config.density_noise_std > 0 else 0.0
            observed_people = max(0.0, queued_people + noise) if not is_missing else 0.0

            avg_speed = 0.0
            incident_speeds = []
            for edge in venue_graph.document.edges:
                if edge.from_node == node_id or edge.to_node == node_id:
                    occ = sum(e[1] for e in edge_transit[edge.id])
                    frac = occ / edge.maximum_people
                    incident_speeds.append(_effective_speed(edge, frac))
            if incident_speeds:
                avg_speed = sum(incident_speeds) / len(incident_speeds)

            zone_observations.append(
                ZoneObservation(
                    zone_id=node_id,
                    estimated_people=observed_people,
                    area_square_meters=area,
                    inflow_people_per_minute=inflow_this_tick.get(node_id, 0.0) * (60.0 / tick_seconds),
                    outflow_people_per_minute=outflow_this_tick.get(node_id, 0.0) * (60.0 / tick_seconds),
                    average_speed_mps=avg_speed,
                    timestamp=reported_time,
                    is_missing=is_missing,
                    source="simulation",
                )
            )

        # 5. Edge load samples.
        for edge in venue_graph.document.edges:
            occ = sum(e[1] for e in edge_transit[edge.id])
            edge_loads.append(
                EdgeLoadSample(
                    tick=tick,
                    timestamp=reported_time,
                    edge_id=edge.id,
                    people_in_transit=occ,
                    occupancy_fraction=min(1.0, occ / edge.maximum_people),
                )
            )

    expected_travel_time = (
        (total_travel_ticks_weighted / total_completed) * tick_seconds if total_completed > 0 else 0.0
    )

    return SimulationResult(
        venue_id=venue_graph.document.venue_id,
        config=config,
        zone_observations=zone_observations,
        edge_loads=edge_loads,
        bottleneck_events=bottleneck_events,
        total_spawned=total_spawned,
        total_completed=total_completed,
        expected_travel_time_seconds=expected_travel_time,
    )
