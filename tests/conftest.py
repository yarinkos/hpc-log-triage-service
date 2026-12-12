import re
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import BaseModel

from app.limits import DecisionCache, ModelGate
from app.methods import ModelMethod
from app.observability import MeasuredModels, Metrics, Recorder
from app.runbooks import load_runbooks
from app.schemas import Decision, Proposal
from app.triage import TriageService

RUNBOOK_DIR = Path(__file__).parent.parent / "runbooks" / "v1"

# Counted as vector dimensions, so that text about the same topic gets similar vectors.
_KEYWORDS = ["temp", "power supply", "psu", "file system", "domain", "link", "network", "boot"]


class FakeModels:
    """Stands in for the NVIDIA models. Set `answer` or `error` to choose its behavior."""

    def __init__(self) -> None:
        self.answer: BaseModel = Proposal(
            decision=Decision.HUMAN_REVIEW, runbook_id=None, explanation="Not sure."
        )
        self.error: Exception | None = None
        self.questions = 0
        self.seen_runbooks: list[str] = []

    def embed(self, texts: list[str], kind: Literal["query", "passage"]) -> list[list[float]]:
        # The extra 0.1 keeps vectors away from zero, which cannot be normalized.
        return [[text.lower().count(word) + 0.1 for word in _KEYWORDS] for text in texts]

    def ask(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> str:
        self.questions += 1
        self.seen_runbooks = re.findall(r"^Runbook (RB-\d+):", user_prompt, re.MULTILINE)
        if self.error is not None:
            raise self.error
        return self.answer.model_dump_json()


@pytest.fixture
def models() -> FakeModels:
    return FakeModels()


@pytest.fixture
def metrics() -> Metrics:
    return Metrics()


@pytest.fixture
def service(models: FakeModels, metrics: Metrics) -> TriageService:
    measured = MeasuredModels(models, metrics)
    running = {
        "chat_model": "chat-model",
        "embedding_model": "embedding-model",
        "method": "model",
        "runbook_set": "v1",
    }
    return TriageService(
        runbooks=load_runbooks(RUNBOOK_DIR),
        models=measured,
        method=ModelMethod(measured),
        recorder=Recorder(metrics, running),
        runbooks_per_event=2,
        metrics=metrics,
        cache=DecisionCache(seconds=0, size=10),
        gate=ModelGate(limit=8, metrics=metrics),
    )
