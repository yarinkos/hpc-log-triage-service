"""Standard classification metrics for the three decisions.

They look only at the decision. The cited runbook counts toward accuracy, not toward these.
"""

from dataclasses import dataclass

from app.schemas import Decision
from eval.scoring import Outcome, Result


@dataclass(frozen=True)
class Metrics:
    precision: float  # of the times the service gave this decision, how often it was right
    recall: float  # of the cases that needed this decision, how many got it
    f1: float  # balance between the two


def decision_metrics(results: list[Result], decision: Decision) -> Metrics:
    given = sum(result.decision is decision for result in results)
    needed = sum(result.case.expected_decision is decision for result in results)
    right = sum(
        result.decision is decision and result.case.expected_decision is decision
        for result in results
    )
    return Metrics(
        precision=right / given if given else 0.0,
        recall=right / needed if needed else 0.0,
        f1=2 * right / (given + needed) if given + needed else 0.0,
    )


def average_f1(results: list[Result]) -> float:
    """The average of the three F1 scores, so that each decision counts equally."""
    return sum(decision_metrics(results, decision).f1 for decision in Decision) / len(Decision)


def accuracy(results: list[Result]) -> float:
    if not results:
        return 0.0
    return sum(result.outcome is Outcome.CORRECT for result in results) / len(results)
