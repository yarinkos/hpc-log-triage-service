"""Checks the real NVIDIA client against canned HTTP responses. No network is used."""

import json

import httpx
from openai import OpenAI
from pydantic import SecretStr

from app.config import Settings
from app.models import NvidiaModels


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


def test_prompts_are_sent():
    models, requests = client_returning("{}")
    assert models.ask("the rules", "the event", {"type": "object"}) == "{}"
    assert [message["content"] for message in requests[0]["messages"]] == ["the rules", "the event"]


def test_missing_content_is_an_empty_answer():
    models, _ = client_returning(None)
    assert models.ask("the rules", "the event", {}) == ""
