#!/usr/bin/env python3
"""End-to-end CLI demo: loads the example venue, runs a deterministic
synthetic crowd simulation, computes risk/recommendations, requests a
route, and prints basic latency numbers for each stage.

Usage:
    cd backend && ../.venv/bin/python ../scripts/run_demo.py
(or, with the backend venv already active: python scripts/run_demo.py)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.domain.models import CrowdDestination, CrowdSource, SimulationConfig  # noqa: E402
from app.services.graph_service import VenueGraph  # noqa: E402
from app.services.recommendation_service import generate_recommendations  # noqa: E402
from app.services.risk_service import RiskEngine  # noqa: E402
from app.services.routing_service import NoRouteFoundError, compute_congestion_route  # noqa: E402
from app.simulation.synthetic_crowd import run_simulation  # noqa: E402


def timed(label: str, fn):
    start = time.perf_counter()
    result = fn()
    elapsed_ms = (time.perf_counter() - start) * 1000
    print(f"[{elapsed_ms:8.2f} ms] {label}")
    return result


def main() -> None:
    venue_path = REPO_ROOT / "configs" / "example_venue.json"
    graph = timed("load + validate venue graph", lambda: VenueGraph.from_json_file(venue_path))
    print(f"  venue_id={graph.document.venue_id} nodes={len(graph.document.nodes)} edges={len(graph.document.edges)}")

    config = SimulationConfig(
        duration_seconds=180,
        tick_seconds=5,
        seed=42,
        sources=[CrowdSource(node_id="gate-a", arrival_rate_per_minute=300)],
        destinations=[CrowdDestination(node_id="exit-main", weight=1.0)],
    )
    result = timed("run synthetic crowd simulation (180s, seed=42)", lambda: run_simulation(graph, config))
    print(
        f"  spawned={result.total_spawned} completed={result.total_completed} "
        f"bottleneck_events={len(result.bottleneck_events)} "
        f"expected_travel_time_s={result.expected_travel_time_seconds:.1f}"
    )

    engine = RiskEngine()
    by_zone: dict[str, list] = {}
    for obs in result.zone_observations:
        by_zone.setdefault(obs.zone_id, []).append(obs)

    def evaluate_all():
        states = {}
        for zone_id, observations in by_zone.items():
            state = None
            for obs in sorted(observations, key=lambda o: o.timestamp):
                state = engine.evaluate(obs, now=obs.timestamp)
            states[zone_id] = state
        return states

    zone_states = timed(f"evaluate risk for {len(by_zone)} zones across all ticks", evaluate_all)

    worst_zone_id = max(zone_states, key=lambda z: zone_states[z].density_people_per_square_meter)
    worst_state = zone_states[worst_zone_id]
    print(f"  highest-density zone: {worst_zone_id} -> risk={worst_state.risk_level.value} "
          f"density={worst_state.density_people_per_square_meter:.2f} confidence={worst_state.confidence:.2f}")

    actions = timed("generate recommendations for highest-density zone", lambda: generate_recommendations(worst_state))
    for action in actions:
        print(f"  -> [{action.priority.value}] {action.action_type.value}: {action.reason}")

    try:
        [route] = timed(
            "compute congestion route gate-a -> exit-main",
            lambda: compute_congestion_route(graph, "gate-a", "exit-main"),
        )
        print(f"  route: {' -> '.join(route.route_node_ids)} ({route.estimated_distance_meters:.0f}m, "
              f"{route.estimated_time_seconds:.0f}s, confidence={route.confidence:.2f})")
    except NoRouteFoundError as exc:
        print(f"  no route available: {exc.reason}")

    print("\nDemo complete. This uses simulated crowd data only — no real camera or model was involved.")


if __name__ == "__main__":
    main()
