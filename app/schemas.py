from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

type MethodName = Literal["model", "harness", "split"]


class Decision(StrEnum):
    ROUTINE = "routine"
    ACTION = "action"
    HUMAN_REVIEW = "human_review"


class Source(StrEnum):
    """Which step of the pipeline made the final decision."""

    RULE = "rule"
    MODEL = "model"
    GUARDRAIL = "guardrail"
    FALLBACK = "fallback"


class LogEvent(BaseModel):
    node: str
    component: str
    state: str
    content: str

    def as_text(self) -> str:
        return f"{self.component} {self.state} {self.content}".strip()


class Proposal(BaseModel):
    """What a method proposes. Guardrails decide whether to accept it."""

    decision: Decision
    runbook_id: str | None
    explanation: str = Field(min_length=1)
    model_answers: dict[str, str | None] = Field(
        default={}, description="What the model said, before our code decided. For the log."
    )


class Citation(BaseModel):
    id: str
    version: int
    title: str
    score: float = Field(description="Similarity between the log line and the runbook")


class TriageRequest(BaseModel):
    log_line: str = Field(min_length=1, max_length=4000)


class TriageResponse(BaseModel):
    trace_id: str
    decision: Decision
    explanation: str
    runbook: Citation | None = None
    recommended_action: str | None = None
    source: Source
    method: MethodName
    cached: bool = Field(default=False, description="Reused a recent decision")
    retrieved: list[Citation] = []
