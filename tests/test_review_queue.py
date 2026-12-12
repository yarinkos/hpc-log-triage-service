import json

import boto3
import pytest
from botocore.stub import Stubber

from app.config import Settings
from app.limits import DecisionCache, ModelGate
from app.methods import ModelMethod
from app.observability import Recorder
from app.review_queue import SqsReviewQueue, build_review_queue
from app.runbooks import load_runbooks
from app.triage import TriageService
from tests.conftest import RUNBOOK_DIR

URL = "https://sqs.us-east-1.amazonaws.com/111122223333/hpc-human-review"
FAULT = "2 node-7 node fan 1072762668 1 fan failure"
HEALTHY = "3 node-7 node status 1072762668 1 running"


class RecordingQueue:
    def __init__(self):
        self.sent = []

    def send(self, log_line, response):
        self.sent.append((log_line, response.trace_id))


def service_with(queue, models, metrics):
    return TriageService(
        load_runbooks(RUNBOOK_DIR),
        models,
        ModelMethod(models),
        Recorder(metrics, {}),
        runbooks_per_event=2,
        metrics=metrics,
        cache=DecisionCache(seconds=0, size=10),
        gate=ModelGate(limit=8, metrics=metrics),
        review_queue=queue,
    )


@pytest.fixture
def sqs():
    client = boto3.client(
        "sqs", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x"
    )
    with Stubber(client) as stubber:
        yield client, stubber


def test_only_events_that_need_a_person_are_sent(models, metrics):
    queue = RecordingQueue()
    service = service_with(queue, models, metrics)
    service.triage(HEALTHY)
    response = service.triage(FAULT)
    assert queue.sent == [(FAULT, response.trace_id)]


def test_the_message_says_what_to_review(models, metrics, sqs):
    client, stubber = sqs
    bodies = []
    client.meta.events.register(
        "provide-client-params.sqs.SendMessage",
        lambda params, **_: bodies.append(params["MessageBody"]),
    )
    # The stub also checks the call against the real SQS API definition.
    stubber.add_response("send_message", {"MessageId": "1", "MD5OfMessageBody": "x"})
    response = service_with(SqsReviewQueue(client, URL, metrics), models, metrics).triage(FAULT)

    message = json.loads(bodies[0])
    assert message["trace_id"] == response.trace_id
    assert message["log_line"] == FAULT
    assert metrics.registry.get_sample_value("review_queue_messages_total", {"result": "sent"}) == 1


def test_a_broken_queue_does_not_lose_the_answer(models, metrics, sqs):
    client, stubber = sqs
    stubber.add_client_error("send_message", "AccessDenied")
    response = service_with(SqsReviewQueue(client, URL, metrics), models, metrics).triage(FAULT)
    assert response.decision == "human_review"
    assert (
        metrics.registry.get_sample_value("review_queue_messages_total", {"result": "failed"}) == 1
    )


def test_the_queue_is_off_by_default(metrics):
    assert build_review_queue(Settings(), metrics) is None
    assert build_review_queue(Settings(human_review_queue_url=URL), metrics) is not None
