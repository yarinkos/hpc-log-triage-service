import pytest
from fastapi.testclient import TestClient

from app.main import create_app

HEALTHY = "3 node-7 node status 1072762668 1 running"


@pytest.fixture
def client(service):
    return TestClient(create_app(service))


def test_health(client):
    assert client.get("/healthz").status_code == 200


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
