import time
from uuid import uuid4

from app.limits import DecisionCache, ModelGate, Overloaded
from app.methods import Method
from app.models import Models
from app.observability import Metrics, Recorder
from app.parser import parse_line
from app.review_queue import ReviewQueue
from app.routine import is_routine
from app.runbooks import Runbook
from app.schemas import Decision, LogEvent, Proposal, Source, TriageResponse
from app.search import Match, RunbookSearch


class TriageService:
    """The model proposes, the code enforces. Anything uncertain goes to a person."""

    def __init__(
        self,
        runbooks: list[Runbook],
        models: Models,
        method: Method,
        recorder: Recorder,
        runbooks_per_event: int,
        metrics: Metrics,
        cache: DecisionCache,
        gate: ModelGate,
        review_queue: ReviewQueue | None = None,
    ) -> None:
        self._metrics = metrics
        self._cache = cache
        self._gate = gate
        self._review_queue = review_queue
        self._recorder = recorder
        self._method = method
        self._search = RunbookSearch(runbooks, models)
        self._runbooks_per_event = runbooks_per_event

    def triage(self, log_line: str) -> TriageResponse:
        """Raises Overloaded if the model is busy, so that the caller can retry later."""
        started = time.perf_counter()
        try:
            response, model_answers, error = self._decide(uuid4().hex, log_line)
        except Overloaded:
            self._metrics.rejected.inc()
            raise
        seconds = time.perf_counter() - started
        self._recorder.record(log_line, response, model_answers, error, seconds)
        if self._review_queue is not None and response.decision is Decision.HUMAN_REVIEW:
            self._review_queue.send(log_line, response)
        return response

    def _decide(
        self, trace_id: str, log_line: str
    ) -> tuple[TriageResponse, dict[str, str | None], Exception | None]:
        """Return the response, what the model said, and the error if the model failed."""
        event = parse_line(log_line)

        if event is None:
            response = TriageResponse(
                trace_id=trace_id,
                decision=Decision.HUMAN_REVIEW,
                explanation="The line is not in the expected HPC log format.",
                method=self._method.name,
                source=Source.GUARDRAIL,
            )
            return response, {}, None

        if is_routine(event):
            response = TriageResponse(
                trace_id=trace_id,
                decision=Decision.ROUTINE,
                explanation="The event matches a known healthy pattern.",
                method=self._method.name,
                source=Source.RULE,
            )
            return response, {}, None

        # Rules come first because they cost nothing. The cache only saves model calls.
        key = DecisionCache.key(event)
        if (earlier := self._cache.get(key)) is not None:
            self._metrics.cache_lookups.labels("hit").inc()
            return earlier.model_copy(update={"trace_id": trace_id, "cached": True}), {}, None
        self._metrics.cache_lookups.labels("miss").inc()

        self._gate.enter()
        try:
            matches = self._search.top(event.as_text(), self._runbooks_per_event)
            proposal = self._method.propose(event, [match.runbook for match in matches])
        except Exception as error:
            # Broad on purpose: whatever went wrong, the engineer still needs an answer.
            response = TriageResponse(
                trace_id=trace_id,
                decision=Decision.HUMAN_REVIEW,
                explanation="The AI analysis is unavailable, so a person should review this event.",
                method=self._method.name,
                source=Source.FALLBACK,
            )
            return response, {}, error
        finally:
            self._gate.leave()

        response = self._enforce(trace_id, event, proposal, matches)
        # A failed model call is not remembered, so the next identical event tries again.
        self._cache.put(key, response)
        return response, proposal.model_answers, None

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
