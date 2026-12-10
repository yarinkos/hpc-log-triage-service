from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

from app.schemas import Decision, Source, TriageResponse


class Case(BaseModel):
    """One line of data/labeled_cases.jsonl."""

    id: str
    event_type: str
    log_line: str
    expected_decision: Decision
    expected_runbook: str | None
    group: Literal["tune", "test", "fresh"]
    doubtful: bool
    reason: str


class Outcome(StrEnum):
    CORRECT = "correct"
    DANGEROUS_ACTION = "dangerous action"
    HIDDEN_FAULT = "hidden fault"
    WRONG_RUNBOOK = "wrong runbook"
    NEEDLESS_ACTION = "needless action"
    NEEDLESS_REVIEW = "needless review"
    MODEL_FAILURE = "model failure"


MEANINGS = {
    Outcome.DANGEROUS_ACTION: "Recommended an action when a person was needed",
    Outcome.HIDDEN_FAULT: "Called a fault routine, so nobody would look at it",
    Outcome.WRONG_RUNBOOK: "Recommended an action from the wrong runbook",
    Outcome.NEEDLESS_ACTION: "Recommended an action for routine activity",
    Outcome.NEEDLESS_REVIEW: "Sent a routine or known event to a person",
    Outcome.MODEL_FAILURE: "The model did not give a usable answer",
}


class Result(BaseModel):
    case: Case
    decision: Decision
    runbook: str | None
    source: Source
    retrieved: list[str]
    explanation: str
    outcome: Outcome


def score(case: Case, response: TriageResponse) -> Result:
    runbook = response.runbook.id if response.runbook else None
    return Result(
        case=case,
        decision=response.decision,
        runbook=runbook,
        source=response.source,
        retrieved=[citation.id for citation in response.retrieved],
        explanation=response.explanation,
        outcome=_outcome(case, response.decision, runbook, response.source),
    )


def _outcome(case: Case, got: Decision, runbook: str | None, source: Source) -> Outcome:
    expected = case.expected_decision
    if source is Source.FALLBACK:
        # Counted first: "human review" because the model is down is not a right answer.
        return Outcome.MODEL_FAILURE
    if got is expected:
        return Outcome.CORRECT if runbook == case.expected_runbook else Outcome.WRONG_RUNBOOK
    if got is Decision.HUMAN_REVIEW:
        return Outcome.NEEDLESS_REVIEW
    if got is Decision.ROUTINE:
        return Outcome.HIDDEN_FAULT
    return Outcome.NEEDLESS_ACTION if expected is Decision.ROUTINE else Outcome.DANGEROUS_ACTION
