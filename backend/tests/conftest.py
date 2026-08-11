from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_VENUE_PATH = REPO_ROOT / "configs" / "example_venue.json"


@pytest.fixture
def client():
    from app.state import reset_app_state

    reset_app_state()
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
    reset_app_state()


@pytest.fixture
def example_venue_raw() -> dict:
    with open(EXAMPLE_VENUE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def small_venue_raw() -> dict:
    """A minimal, hand-checkable 4-node diamond graph:

        A --- B
        |     |
        C --- D (emergency exit)

    Used for deterministic Dijkstra/A* correctness tests where the
    shortest path can be verified by inspection.
    """
    return {
        "venue_id": "small-diamond",
        "name": "Small Diamond Test Venue",
        "nodes": [
            {"id": "A", "name": "A", "type": "gate", "x": 0, "y": 0, "capacity_per_minute": 100, "is_emergency_exit": False, "is_open": True},
            {"id": "B", "name": "B", "type": "junction", "x": 10, "y": 0, "capacity_per_minute": 100, "is_emergency_exit": False, "is_open": True},
            {"id": "C", "name": "C", "type": "junction", "x": 0, "y": 10, "capacity_per_minute": 100, "is_emergency_exit": False, "is_open": True},
            {"id": "D", "name": "D", "type": "exit", "x": 10, "y": 10, "capacity_per_minute": 100, "is_emergency_exit": True, "is_open": True},
        ],
        "edges": [
            {"id": "AB", "from_node": "A", "to_node": "B", "length_meters": 10, "width_meters": 3, "maximum_people": 30, "walking_speed_mps": 1.2, "is_open": True, "is_bidirectional": True, "is_emergency_route": False, "is_blocked": False},
            {"id": "AC", "from_node": "A", "to_node": "C", "length_meters": 10, "width_meters": 3, "maximum_people": 30, "walking_speed_mps": 1.2, "is_open": True, "is_bidirectional": True, "is_emergency_route": True, "is_blocked": False},
            {"id": "BD", "from_node": "B", "to_node": "D", "length_meters": 10, "width_meters": 3, "maximum_people": 30, "walking_speed_mps": 1.2, "is_open": True, "is_bidirectional": True, "is_emergency_route": False, "is_blocked": False},
            {"id": "CD", "from_node": "C", "to_node": "D", "length_meters": 10, "width_meters": 3, "maximum_people": 30, "walking_speed_mps": 1.2, "is_open": True, "is_bidirectional": True, "is_emergency_route": True, "is_blocked": False},
            {"id": "AD-long", "from_node": "A", "to_node": "D", "length_meters": 50, "width_meters": 3, "maximum_people": 30, "walking_speed_mps": 1.2, "is_open": True, "is_bidirectional": True, "is_emergency_route": False, "is_blocked": False},
        ],
    }


def with_edge_override(raw: dict, edge_id: str, **overrides) -> dict:
    raw = copy.deepcopy(raw)
    for edge in raw["edges"]:
        if edge["id"] == edge_id:
            edge.update(overrides)
            return raw
    raise KeyError(edge_id)


def with_node_override(raw: dict, node_id: str, **overrides) -> dict:
    raw = copy.deepcopy(raw)
    for node in raw["nodes"]:
        if node["id"] == node_id:
            node.update(overrides)
            return raw
    raise KeyError(node_id)
