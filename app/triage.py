import logging
from uuid import uuid4

from app.methods import Method
from app.models import Models
from app.parser import parse_line
from app.routine import is_routine
from app.runbooks import Runbook
from app.schemas import Decision, LogEvent, Proposal, Source, TriageResponse
from app.search import Match, RunbookSearch

logger = logging.getLogger("triage")


class TriageService:
    """The model proposes, the code enforces. Anything uncertain goes to a person."""

    def __init__(
        self, runbooks: list[Runbook], models: Models, method: Method, runbooks_per_event: int
    ) -> None:
        self._method = method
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
                method=self._method.name,
                source=Source.GUARDRAIL,
            )

        if is_routine(event):
            return TriageResponse(
                trace_id=trace_id,
                decision=Decision.ROUTINE,
                explanation="The event matches a known healthy pattern.",
                method=self._method.name,
                source=Source.RULE,
            )

        try:
            matches = self._search.top(event.as_text(), self._runbooks_per_event)
            proposal = self._method.propose(event, [match.runbook for match in matches])
        except Exception:
            # Broad on purpose: whatever went wrong, the engineer still needs an answer.
            logger.exception("Model call failed, trace_id=%s", trace_id)
            return TriageResponse(
                trace_id=trace_id,
                decision=Decision.HUMAN_REVIEW,
                explanation="The AI analysis is unavailable, so a person should review this event.",
                method=self._method.name,
                source=Source.FALLBACK,
            )

        return self._enforce(trace_id, event, proposal, matches)

    def _enforce(
        self, trace_id: str, event: LogEvent, proposal: Proposal, matches: list[Match]
    ) -> TriageResponse:
        retrieved = [match.as_citation() for match in matches]

        if proposal.decision is not Decision.ACTION:
            return TriageResponse(
                trace_id=trace_id,
                decision=proposal.decision,
                explanation=proposal.explanation,
                method=self._method.name,
                source=Source.MODEL,
                retrieved=retrieved,
            )

        cited = next((match for match in matches if match.runbook.id == proposal.runbook_id), None)
        if cited is None:
            problem = "The model recommended an action without citing a retrieved runbook."
        elif event.component not in cited.runbook.components:
            problem = f"The model cited {cited.runbook.id}, which does not cover {event.component}."
        else:
            return TriageResponse(
                trace_id=trace_id,
                decision=Decision.ACTION,
                explanation=proposal.explanation,
                runbook=cited.as_citation(),
                recommended_action=cited.runbook.action,
                method=self._method.name,
                source=Source.MODEL,
                retrieved=retrieved,
            )

        return TriageResponse(
            trace_id=trace_id,
            decision=Decision.HUMAN_REVIEW,
            explanation=problem,
            method=self._method.name,
            source=Source.GUARDRAIL,
            retrieved=retrieved,
        )
