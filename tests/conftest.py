from pathlib import Path
from typing import Literal

import pytest

from app.runbooks import Runbook, load_runbooks
from app.schemas import Decision, LogEvent, ModelAnswer
from app.triage import TriageService

RUNBOOK_DIR = Path(__file__).parent.parent / "runbooks" / "v1"

# Counted as vector dimensions, so that text about the same topic gets similar vectors.
_KEYWORDS = ["temp", "power supply", "psu", "file system", "domain", "link", "network", "boot"]


class FakeModels:
    """Stands in for the NVIDIA models. Set `answer` or `error` to choose its behavior."""

    def __init__(self) -> None:
        self.answer = ModelAnswer(
            decision=Decision.HUMAN_REVIEW, runbook_id=None, explanation="Not sure."
        )
        self.error: Exception | None = None
        self.proposals = 0
        self.seen_runbooks: list[str] = []

    def embed(self, texts: list[str], kind: Literal["query", "passage"]) -> list[list[float]]:
        # The extra 0.1 keeps vectors away from zero, which cannot be normalized.
        return [[text.lower().count(word) + 0.1 for word in _KEYWORDS] for text in texts]

    def propose(self, event: LogEvent, runbooks: list[Runbook]) -> ModelAnswer:
        self.proposals += 1
        self.seen_runbooks = [runbook.id for runbook in runbooks]
        if self.error is not None:
            raise self.error
        return self.answer


@pytest.fixture
def models() -> FakeModels:
    return FakeModels()


@pytest.fixture
def service(models: FakeModels) -> TriageService:
    return TriageService(load_runbooks(RUNBOOK_DIR), models, runbooks_per_event=2)
