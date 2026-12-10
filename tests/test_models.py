"""Checks the real NVIDIA client against canned HTTP responses. No network is used."""

import json

import httpx
import pytest
from openai import OpenAI
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.models import NvidiaModels
from app.runbooks import load_runbooks
from app.schemas import Decision, LogEvent
from tests.conftest import RUNBOOK_DIR

EVENT = LogEvent(node="n", component="node", state="psu", content="psu failure")


def client_returning(content):
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        message = {"role": "assistant", "content": content}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        body = {"id": "1", "object": "chat.completion", "created": 1, "model": "m"}
        return httpx.Response(200, json={**body, "choices": [choice]})

    models = NvidiaModels(Settings(nvidia_api_key=SecretStr("test")))
    transport = httpx.Client(transport=httpx.MockTransport(handle))
    models._client = OpenAI(base_url="http://test", api_key="test", http_client=transport)
    return models, requests


def test_prompt_contains_the_event_and_runbooks():
    models, requests = client_returning(
        '{"explanation": "Failed.", "decision": "action", "runbook_id": "RB-002"}'
    )
    answer = models.propose(EVENT, load_runbooks(RUNBOOK_DIR)[:2])
    assert answer.decision is Decision.ACTION
    prompt = requests[0]["messages"][1]["content"]
    assert "psu failure" in prompt
    assert "RB-001" in prompt and "RB-002" in prompt


@pytest.mark.parametrize("content", [None, "", "not json", '{"decision": "maybe"}'])
def test_bad_model_output_is_an_error(content):
    models, _ = client_returning(content)
    with pytest.raises(ValidationError):
        models.propose(EVENT, [])
