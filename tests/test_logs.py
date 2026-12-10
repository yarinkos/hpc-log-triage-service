import io
import json

import pytest

from app.observability import configure_logging, describe_error, logger
from app.schemas import Decision, Proposal

HEALTHY = "3 node-7 node status 1072762668 1 running"
DISK_FULL = "1 node-D7 clusterfilesystem fdmn.full 1072762668 1 ServerFileSystem domain is full"


@pytest.fixture
def read_logs():
    saved = logger.handlers, logger.level, logger.propagate
    stream = io.StringIO()
    configure_logging(stream)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    logger.handlers, logger.level, logger.propagate = saved


def test_the_trace_id_in_the_response_finds_the_decision_in_the_log(service, models, read_logs):
    models.answer = Proposal(
        decision=Decision.ACTION, runbook_id="RB-003", explanation="The disk is full."
    )
    response = service.triage(DISK_FULL)
    (entry,) = read_logs()
    assert entry["trace_id"] == response.trace_id
    assert entry["log_line"] == DISK_FULL
    assert (entry["decision"], entry["source"], entry["runbook"]) == ("action", "model", "RB-003")
    assert entry["model_answers"] == {"decision": "action", "runbook_id": "RB-003"}
    assert "RB-003" in entry["retrieved"]
    assert (entry["chat_model"], entry["runbook_set"]) == ("chat-model", "v1")
    assert entry["level"] == "INFO"


def test_the_log_shows_what_the_model_said_when_the_guardrail_steps_in(service, models, read_logs):
    models.answer = Proposal(decision=Decision.ACTION, runbook_id="RB-999", explanation="Made up.")
    service.triage(DISK_FULL)
    (entry,) = read_logs()
    assert (entry["decision"], entry["source"]) == ("human_review", "guardrail")
    assert entry["model_answers"]["runbook_id"] == "RB-999"


def test_a_model_failure_is_logged_without_its_message(service, models, read_logs):
    models.error = RuntimeError("secret account details")
    service.triage(DISK_FULL)
    (entry,) = read_logs()
    assert (entry["level"], entry["error"]) == ("ERROR", "RuntimeError")
    assert "secret" not in json.dumps(entry)


def test_every_decision_is_logged_once(service, read_logs):
    service.triage(HEALTHY)
    service.triage("not an HPC log line")
    assert [entry["source"] for entry in read_logs()] == ["rule", "guardrail"]


def test_a_log_event_cannot_forge_log_lines(service, read_logs):
    service.triage('bad line\n{"decision": "routine"}')
    assert len(read_logs()) == 1


def test_http_errors_show_the_status():
    class ApiError(Exception):
        status_code = 429

    assert describe_error(ApiError("details")) == "ApiError 429"
