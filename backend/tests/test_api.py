from __future__ import annotations


def test_get_venue_returns_loaded_document(client):
    response = client.get("/api/v1/venue")
    assert response.status_code == 200
    body = response.json()
    assert body["venue_id"] == "demo-arena-01"
    assert len(body["nodes"]) > 0


def test_validate_venue_accepts_valid_document(client, example_venue_raw):
    response = client.post("/api/v1/venue/validate", json=example_venue_raw)
    assert response.status_code == 200
    assert response.json()["valid"] is True


def test_validate_venue_rejects_invalid_document(client, small_venue_raw):
    from tests.conftest import with_edge_override

    bad = with_edge_override(small_venue_raw, "AB", to_node="does-not-exist")
    response = client.post("/api/v1/venue/validate", json=bad)
    assert response.status_code == 422


def test_zones_empty_before_any_analysis(client):
    response = client.get("/api/v1/zones")
    assert response.status_code == 200
    assert response.json() == []


def test_unknown_zone_returns_404(client):
    response = client.get("/api/v1/zones/does-not-exist")
    assert response.status_code == 404


def test_routes_recommend_returns_a_route(client):
    response = client.post(
        "/api/v1/routes/recommend",
        json={"origin_node_id": "gate-a", "destination_node_id": "exit-main", "algorithm": "dijkstra"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True
    assert len(body["routes"]) == 1
    assert body["routes"][0]["origin_node_id"] == "gate-a"


def test_routes_recommend_no_route_is_structured_not_500(client):
    response = client.post(
        "/api/v1/routes/recommend",
        json={"origin_node_id": "gate-a", "destination_node_id": "does-not-exist"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert body["no_route"]["recommend_manual_intervention"] is True


def test_emergency_route_request(client):
    response = client.post(
        "/api/v1/routes/recommend",
        json={"origin_node_id": "gate-a", "route_kind": "emergency_evacuation"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True
    assert body["routes"][0]["route_kind"] == "emergency_evacuation"


def test_analyze_simulated_end_to_end(client):
    config = {
        "duration_seconds": 60,
        "tick_seconds": 5,
        "seed": 11,
        "sources": [{"node_id": "gate-a", "arrival_rate_per_minute": 200}],
        "destinations": [{"node_id": "exit-main", "weight": 1.0}],
    }
    response = client.post("/api/v1/analyze/simulated", json=config)
    assert response.status_code == 200
    body = response.json()
    assert body["result_summary"]["total_spawned"] > 0
    assert isinstance(body["zone_states"], list)

    zones_response = client.get("/api/v1/zones")
    assert len(zones_response.json()) > 0


def test_analyze_simulated_rejects_unknown_node(client):
    config = {
        "sources": [{"node_id": "not-a-real-node", "arrival_rate_per_minute": 10}],
        "destinations": [{"node_id": "exit-main"}],
    }
    response = client.post("/api/v1/analyze/simulated", json=config)
    assert response.status_code == 422


def test_recommendation_approval_flow(client):
    config = {
        "duration_seconds": 60,
        "tick_seconds": 5,
        "seed": 3,
        "sources": [{"node_id": "gate-a", "arrival_rate_per_minute": 400}],
        "destinations": [{"node_id": "exit-main", "weight": 1.0}],
    }
    client.post("/api/v1/analyze/simulated", json=config)

    recs = client.get("/api/v1/recommendations").json()
    assert len(recs) > 0
    action_id = recs[0]["id"]
    assert recs[0]["approval_status"] == "pending"

    approve_response = client.post(
        f"/api/v1/recommendations/{action_id}/approve",
        json={"operator_id": "op-1", "note": "looks fine"},
    )
    assert approve_response.status_code == 200
    assert approve_response.json()["approval_status"] == "approved"
    assert approve_response.json()["approved_by"] == "op-1"

    pending = client.get("/api/v1/recommendations", params={"approval_status": "pending"}).json()
    assert action_id not in [a["id"] for a in pending]


def test_reject_recommendation(client):
    config = {
        "sources": [{"node_id": "gate-a", "arrival_rate_per_minute": 400}],
        "destinations": [{"node_id": "exit-main", "weight": 1.0}],
        "duration_seconds": 30,
        "tick_seconds": 5,
        "seed": 9,
    }
    client.post("/api/v1/analyze/simulated", json=config)
    recs = client.get("/api/v1/recommendations").json()
    action_id = recs[0]["id"]
    response = client.post(
        f"/api/v1/recommendations/{action_id}/reject", json={"operator_id": "op-2"}
    )
    assert response.status_code == 200
    assert response.json()["approval_status"] == "rejected"


def test_approve_unknown_recommendation_returns_404(client):
    response = client.post(
        "/api/v1/recommendations/not-a-real-id/approve", json={"operator_id": "op-1"}
    )
    assert response.status_code == 404


def test_metrics_endpoint(client):
    response = client.get("/api/v1/metrics")
    assert response.status_code == 200
    body = response.json()
    assert "model" in body
    assert "inference_latency_ms" in body


def test_hf_token_never_exposed_in_health_or_metrics(client):
    health_text = client.get("/health").text
    metrics_text = client.get("/api/v1/metrics").text
    assert "hf_token" not in health_text.lower()
    assert "hf_token" not in metrics_text.lower()


def test_analyze_frame_without_upload_uses_configured_synthetic_detector(client):
    response = client.post(
        "/api/v1/analyze/frame",
        params={"camera_id": "cam-gate-a"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["zone_id"] == "gate-a"
    assert body["detector"]["is_real"] is False


def test_analyze_frame_unknown_camera_without_zone_id_is_400(client):
    response = client.post("/api/v1/analyze/frame", params={"camera_id": "not-configured-cam"})
    assert response.status_code == 400


def test_openapi_docs_available(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "paths" in response.json()


def test_websocket_updates_sends_snapshot_on_connect(client):
    with client.websocket_connect("/api/v1/ws/updates") as ws:
        data = ws.receive_json()
        assert data["event_type"] == "snapshot"
        assert data["venue_id"] == "demo-arena-01"
        assert "payload" in data


def test_manual_override_closes_edge_and_affects_routing(client):
    before = client.post(
        "/api/v1/routes/recommend",
        json={"origin_node_id": "gate-a", "destination_node_id": "exit-main"},
    ).json()
    used_edge = before["routes"][0]["route_edge_ids"][0]

    override_response = client.post(
        "/api/v1/venue/override",
        json={
            "target_type": "edge",
            "target_id": used_edge,
            "is_blocked": True,
            "operator_id": "op-override",
            "note": "physically blocked, reported by staff",
        },
    )
    assert override_response.status_code == 200
    assert override_response.json()["applied"] is True

    after = client.post(
        "/api/v1/routes/recommend",
        json={"origin_node_id": "gate-a", "destination_node_id": "exit-main"},
    ).json()
    if after["available"]:
        assert used_edge not in after["routes"][0]["route_edge_ids"]


def test_manual_override_unknown_target_is_404(client):
    response = client.post(
        "/api/v1/venue/override",
        json={"target_type": "node", "target_id": "not-a-node", "is_open": False, "operator_id": "op-1"},
    )
    assert response.status_code == 404


def test_websocket_broadcasts_after_simulated_analysis(client):
    with client.websocket_connect("/api/v1/ws/updates") as ws:
        ws.receive_json()  # initial snapshot
        config = {
            "sources": [{"node_id": "gate-a", "arrival_rate_per_minute": 300}],
            "destinations": [{"node_id": "exit-main", "weight": 1.0}],
            "duration_seconds": 30,
            "tick_seconds": 5,
            "seed": 42,
        }
        client.post("/api/v1/analyze/simulated", json=config)
        event = ws.receive_json()
        assert event["event_type"] == "simulation_complete"
