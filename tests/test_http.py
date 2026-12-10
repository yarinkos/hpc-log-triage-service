import pytest
from fastapi.testclient import TestClient

from app.main import create_app

HEALTHY = "3 node-7 node status 1072762668 1 running"


@pytest.fixture
def client(service, metrics):
    return TestClient(create_app(service, metrics, has_api_key=True))


def test_health(client):
    assert client.get("/healthz").status_code == 200


def test_ready_with_an_api_key(client):
    assert client.get("/readyz").status_code == 200


def test_not_ready_without_an_api_key(service, metrics):
    client = TestClient(create_app(service, metrics, has_api_key=False))
    assert client.get("/readyz").status_code == 503
    assert client.get("/healthz").status_code == 200


def test_metrics_count_decisions(client):
    client.post("/triage", json={"log_line": HEALTHY})
    client.post("/triage", json={"log_line": HEALTHY})
    text = client.get("/metrics").text
    assert 'triage_decisions_total{decision="routine",source="rule"} 2.0' in text
    assert "triage_duration_seconds_count 2.0" in text
    assert 'method="model",runbook_set="v1"} 1.0' in text


def test_metrics_count_model_failures(client, models):
    models.error = TimeoutError("too slow")
    client.post("/triage", json={"log_line": "2 node-7 node psu 1072762668 1 psu failure"})
    text = client.get("/metrics").text
    assert 'triage_decisions_total{decision="human_review",source="fallback"} 1.0' in text
    assert 'model_call_failures_total{call="chat",error="TimeoutError"} 1.0' in text
    assert 'model_call_duration_seconds_count{call="embed"} 2.0' in text


def test_triage(client):
    response = client.post("/triage", json={"log_line": HEALTHY})
    assert response.status_code == 200
    assert response.json()["decision"] == "routine"
    assert response.json()["trace_id"]


def test_model_failure_is_still_a_valid_answer(client, models):
    models.error = RuntimeError("API is down")
    response = client.post(
        "/triage", json={"log_line": "2 node-7 node psu 1072762668 1 psu failure"}
    )
    assert response.status_code == 200
    assert response.json()["decision"] == "human_review"


@pytest.mark.parametrize("body", [{}, {"log_line": ""}, {"log_line": "x" * 5000}])
def test_bad_requests_are_rejected(client, body):
    assert client.post("/triage", json=body).status_code == 422
