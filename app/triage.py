import logging
from uuid import uuid4

from app.models import Models
from app.parser import parse_line
from app.routine import is_routine
from app.runbooks import Runbook
from app.schemas import Decision, LogEvent, ModelAnswer, Source, TriageResponse
from app.search import Match, RunbookSearch

logger = logging.getLogger("triage")


class TriageService:
    """The model proposes, the code enforces. Anything uncertain goes to a person."""

    def __init__(self, runbooks: list[Runbook], models: Models, runbooks_per_event: int) -> None:
        self._models = models
        self._search = RunbookSearch(runbooks, models)
        self._runbooks_per_event = runbooks_per_event

    def triage(self, log_line: str) -> TriageResponse:
        trace_id = uuid4().hex
        event = parse_line(log_line)

        if event is None:
            return TriageResponse(
                trace_id=trace_id,
                decision=Decision.HUMAN_REVIEW,
                explanation="The line is not in the expected HPC log format.",
                source=Source.GUARDRAIL,
            )

        if is_routine(event):
            return TriageResponse(
                trace_id=trace_id,
                decision=Decision.ROUTINE,
                explanation="The event matches a known healthy pattern.",
                source=Source.RULE,
            )

        try:
            matches = self._search.top(event.as_text(), self._runbooks_per_event)
            answer = self._models.propose(event, [match.runbook for match in matches])
        except Exception:
            # Broad on purpose: whatever went wrong, the engineer still needs an answer.
            logger.exception("Model call failed, trace_id=%s", trace_id)
            return TriageResponse(
                trace_id=trace_id,
                decision=Decision.HUMAN_REVIEW,
                explanation="The AI analysis is unavailable, so a person should review this event.",
                source=Source.FALLBACK,
            )

        return _enforce(trace_id, event, answer, matches)


def _enforce(
    trace_id: str, event: LogEvent, answer: ModelAnswer, matches: list[Match]
) -> TriageResponse:
    retrieved = [match.as_citation() for match in matches]

    if answer.decision is not Decision.ACTION:
        return TriageResponse(
            trace_id=trace_id,
            decision=answer.decision,
            explanation=answer.explanation,
            source=Source.MODEL,
            retrieved=retrieved,
        )

    cited = next((match for match in matches if match.runbook.id == answer.runbook_id), None)
    if cited is None:
        problem = "The model recommended an action without citing a retrieved runbook."
    elif event.component not in cited.runbook.components:
        problem = f"The model cited {cited.runbook.id}, which does not cover {event.component}."
    else:
        return TriageResponse(
            trace_id=trace_id,
            decision=Decision.ACTION,
            explanation=answer.explanation,
            runbook=cited.as_citation(),
            recommended_action=cited.runbook.action,
            source=Source.MODEL,
            retrieved=retrieved,
        )

    return TriageResponse(
        trace_id=trace_id,
        decision=Decision.HUMAN_REVIEW,
        explanation=problem,
        source=Source.GUARDRAIL,
        retrieved=retrieved,
    )
