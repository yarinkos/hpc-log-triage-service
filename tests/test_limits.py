import pytest
from fastapi.testclient import TestClient

from app.limits import DecisionCache, ModelGate, Overloaded
from app.main import create_app
from app.methods import ModelMethod
from app.observability import Recorder
from app.runbooks import load_runbooks
from app.schemas import Decision, LogEvent, Proposal
from app.triage import TriageService
from tests.conftest import RUNBOOK_DIR

FAN = "2 node-7 node fan 1072762668 1 fan failure"
FAN_ELSEWHERE = "9 node-99 node fan 1072799999 1 fan failure"
OTHER_FAN = "3 node-7 node fan 1072762668 1 fan failure ambient=40"
HEALTHY = "4 node-7 node status 1072762668 1 running"


def build(models, metrics, cache_seconds=300, limit=8):
    gate = ModelGate(limit, metrics)
    service = TriageService(
        load_runbooks(RUNBOOK_DIR),
        models,
        ModelMethod(models),
        Recorder(metrics, {}),
        runbooks_per_event=2,
        metrics=metrics,
        cache=DecisionCache(cache_seconds, size=100),
        gate=gate,
    )
    return service, gate


def count(metrics, name, **labels):
    return metrics.registry.get_sample_value(name, labels) or 0


def test_the_same_event_on_another_node_reuses_the_decision(models, metrics):
    service, _ = build(models, metrics)
    first = service.triage(FAN)
    second = service.triage(FAN_ELSEWHERE)
    assert models.questions == 1
    assert (second.decision, second.explanation) == (first.decision, first.explanation)
    assert second.cached and not first.cached
    assert second.trace_id != first.trace_id
    assert count(metrics, "decision_cache_lookups_total", result="hit") == 1


def test_different_content_asks_the_model_again(models, metrics):
    service, _ = build(models, metrics)
    service.triage(FAN)
    service.triage(OTHER_FAN)
    assert models.questions == 2


def test_a_failed_model_call_is_not_remembered(models, metrics):
    service, _ = build(models, metrics)
    models.error = TimeoutError("too slow")
    service.triage(FAN)
    models.error = None
    assert service.triage(FAN).source == "model"
    assert models.questions == 2


def test_cache_entries_expire_and_make_room():
    now = [0.0]
    cache = DecisionCache(seconds=60, size=2, clock=lambda: now[0])
    keys = [
        DecisionCache.key(LogEvent(node="n", component="c", state="s", content=x)) for x in "abc"
    ]
    answer = object()
    for key in keys:
        cache.put(key, answer)  # type: ignore[arg-type]
    assert cache.get(keys[0]) is None  # the oldest made room for the newest
    assert cache.get(keys[2]) is answer
    now[0] = 61
    assert cache.get(keys[2]) is None


def test_the_cache_can_be_turned_off(models, metrics):
    service, _ = build(models, metrics, cache_seconds=0)
    service.triage(FAN)
    service.triage(FAN)
    assert models.questions == 2


def test_a_busy_model_refuses_new_events_with_429(models, metrics):
    service, gate = build(models, metrics, limit=1)
    client = TestClient(create_app(service, metrics, has_api_key=True))
    gate.enter()  # another event is using the model

    response = client.post("/triage", json={"log_line": FAN})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "1"
    assert count(metrics, "triage_rejected_total") == 1

    # Events that do not need the model, and health checks, still get an answer.
    assert client.post("/triage", json={"log_line": HEALTHY}).json()["decision"] == "routine"
    assert client.get("/healthz").status_code == 200
    assert client.get("/metrics").status_code == 200

    gate.leave()
    assert client.post("/triage", json={"log_line": FAN}).status_code == 200


def test_the_slot_is_freed_even_when_the_model_fails(models, metrics):
    service, gate = build(models, metrics, cache_seconds=0, limit=1)
    models.error = RuntimeError("down")
    service.triage(FAN)
    models.error = None
    models.answer = Proposal(decision=Decision.ACTION, runbook_id=None, explanation="x")
    service.triage(FAN)  # would raise Overloaded if the first call had kept the slot
    gate.enter()
    with pytest.raises(Overloaded):
        service.triage(FAN)


def test_busy_slots_are_measured(models, metrics):
    _, gate = build(models, metrics, limit=3)
    assert count(metrics, "model_slots_total") == 3
    gate.enter()
    gate.enter()
    assert count(metrics, "model_slots_busy") == 2
    gate.leave()
    assert count(metrics, "model_slots_busy") == 1
