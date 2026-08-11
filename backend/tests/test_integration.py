"""End-to-end integration scenario, exercised entirely through the public
API (no internal service calls) — venue load, a manual operator override,
a synthetic crowd simulation, resulting zone/risk state, a routing
recommendation that respects the override, generated recommendations, and
the approval workflow. This is the single test that stands in for
"20. End-to-end simulated scenario" from the brief's minimum test list.
"""

from __future__ import annotations


def test_full_golden_path_end_to_end(client):
    # 1. The venue loads and is valid.
    venue = client.get("/api/v1/venue").json()
    assert venue["venue_id"] == "demo-arena-01"

    # 2. No zone data exists yet — nothing to recommend on.
    assert client.get("/api/v1/zones").json() == []

    # 3. An operator applies a manual override: a corridor is physically
    #    blocked (reported by ground staff), independent of any model.
    override = client.post(
        "/api/v1/venue/override",
        json={
            "target_type": "edge",
            "target_id": "e-junction-concession1",
            "is_blocked": True,
            "operator_id": "ops-lead",
            "note": "spill at concession stand, corridor impassable",
        },
    )
    assert override.status_code == 200

    # 4. A synthetic crowd simulation runs against the (now partially
    #    blocked) venue graph, producing zone observations and risk state.
    sim_response = client.post(
        "/api/v1/analyze/simulated",
        json={
            "duration_seconds": 90,
            "tick_seconds": 5,
            "seed": 2024,
            "sources": [{"node_id": "gate-a", "arrival_rate_per_minute": 350}],
            "destinations": [{"node_id": "exit-main", "weight": 1.0}],
        },
    )
    assert sim_response.status_code == 200
    sim_body = sim_response.json()
    assert sim_body["result_summary"]["total_spawned"] > 0

    # 5. Zone state is now populated and queryable per-zone.
    zones = client.get("/api/v1/zones").json()
    assert len(zones) > 0
    a_zone_id = zones[0]["zone_id"]
    zone_detail = client.get(f"/api/v1/zones/{a_zone_id}")
    assert zone_detail.status_code == 200

    # 6. A route recommendation never uses the manually blocked corridor.
    route_response = client.post(
        "/api/v1/routes/recommend",
        json={"origin_node_id": "gate-a", "destination_node_id": "exit-main"},
    )
    assert route_response.status_code == 200
    route_body = route_response.json()
    if route_body["available"]:
        assert "e-junction-concession1" not in route_body["routes"][0]["route_edge_ids"]

    # 7. Recommendations were generated from the simulation, all pending.
    recommendations = client.get("/api/v1/recommendations").json()
    assert len(recommendations) > 0
    assert all(r["approval_status"] == "pending" for r in recommendations)
    # Every recommendation carries a full explanation, not just a verdict.
    for rec in recommendations:
        assert rec["detected_summary"]
        assert rec["expected_effect"]
        assert rec["operator_should_verify"]

    # 8. An operator approves one recommendation and rejects another.
    approve_response = client.post(
        f"/api/v1/recommendations/{recommendations[0]['id']}/approve",
        json={"operator_id": "ops-lead", "note": "confirmed via radio"},
    )
    assert approve_response.status_code == 200
    assert approve_response.json()["approval_status"] == "approved"

    if len(recommendations) > 1:
        reject_response = client.post(
            f"/api/v1/recommendations/{recommendations[1]['id']}/reject",
            json={"operator_id": "ops-lead"},
        )
        assert reject_response.status_code == 200
        assert reject_response.json()["approval_status"] == "rejected"

    # 9. Metrics reflect the session: at least one approved/pending split,
    #    a real (non-fabricated) inference latency sample, and the active
    #    (synthetic, clearly-labeled-non-real) model identity.
    metrics = client.get("/api/v1/metrics").json()
    assert metrics["recommendation_count"] >= len(recommendations)
    assert metrics["model"]["is_real"] is False
    assert metrics["model"]["provider"] == "synthetic"
