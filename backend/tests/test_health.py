from __future__ import annotations


def test_health_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "venue_id" in body
    assert body["model_is_real"] is False  # default MODEL_PROVIDER=synthetic in tests
