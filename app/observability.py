"""Logs explain single decisions. Metrics show whether the whole service is healthy."""

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Literal, TextIO

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from app.models import Models, Vector
from app.schemas import TriageResponse

logger = logging.getLogger("triage")

_SECONDS = (0.01, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30)


class Metrics:
    """Each instance has its own registry, so that tests do not affect each other."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.decisions = Counter(
            "triage_decisions",
            "Decisions made, by decision and by what made it",
            ["decision", "source"],
            registry=self.registry,
        )
        self.duration = Histogram(
            "triage_duration_seconds",
            "Time to triage one event",
            buckets=_SECONDS,
            registry=self.registry,
        )
        self.model_call_duration = Histogram(
            "model_call_duration_seconds",
            "Time of one call to the NVIDIA API",
            ["call"],
            buckets=_SECONDS,
            registry=self.registry,
        )
        self.model_call_failures = Counter(
            "model_call_failures",
            "Failed calls to the NVIDIA API",
            ["call", "error"],
            registry=self.registry,
        )
        self.review_queue_messages = Counter(
            "review_queue_messages",
            "Events sent to the human review queue, if it is on",
            ["result"],
            registry=self.registry,
        )
        self.cache_lookups = Counter(
            "decision_cache_lookups",
            "Events that needed the model, by whether a recent decision was reused",
            ["result"],
            registry=self.registry,
        )
        self.rejected = Counter(
            "triage_rejected",
            "Events refused with HTTP 429, because the model was busy",
            registry=self.registry,
        )
        self.model_slots_busy = Gauge(
            "model_slots_busy",
            "Events using the model right now. Autoscaling adds pods when this is high.",
            registry=self.registry,
        )
        self.model_slots_total = Gauge(
            "model_slots_total",
            "Events that may use the model at the same time (MAX_MODEL_EVENTS)",
            registry=self.registry,
        )
        self.info = Gauge(
            "triage_info",
            "What is running. Always 1.",
            ["chat_model", "embedding_model", "method", "runbook_set"],
            registry=self.registry,
        )


class MeasuredModels:
    """Wraps the models to time every call and count failures."""

    def __init__(self, models: Models, metrics: Metrics) -> None:
        self._models = models
        self._metrics = metrics

    def embed(self, texts: list[str], kind: Literal["query", "passage"]) -> list[Vector]:
        with self._measure("embed"):
            return self._models.embed(texts, kind)

    def ask(self, system_prompt: str, user_prompt: str, schema: dict[str, Any]) -> str:
        with self._measure("chat"):
            return self._models.ask(system_prompt, user_prompt, schema)

    @contextmanager
    def _measure(self, call: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        except Exception as error:
            self._metrics.model_call_failures.labels(call, type(error).__name__).inc()
            raise
        finally:
            self._metrics.model_call_duration.labels(call).observe(time.perf_counter() - started)


class Recorder:
    """Records every decision in the log and in the metrics."""

    def __init__(self, metrics: Metrics, running: dict[str, str]) -> None:
        """`running` names the models, method and runbooks in use."""
        self._metrics = metrics
        self._running = running
        if running:
            metrics.info.labels(**running).set(1)

    def record(
        self,
        log_line: str,
        response: TriageResponse,
        model_answers: dict[str, str | None],
        error: Exception | None,
        seconds: float,
    ) -> None:
        self._metrics.decisions.labels(response.decision, response.source).inc()
        self._metrics.duration.observe(seconds)
        logger.log(
            logging.ERROR if error else logging.INFO,
            "triage_decision",
            extra={
                "fields": {
                    "trace_id": response.trace_id,
                    "log_line": log_line,
                    "decision": response.decision,
                    "source": response.source,
                    "cached": response.cached,
                    "runbook": response.runbook.id if response.runbook else None,
                    "retrieved": {match.id: match.score for match in response.retrieved},
                    "model_answers": model_answers,
                    "explanation": response.explanation,
                    "error": describe_error(error) if error else None,
                    "duration_ms": round(seconds * 1000),
                    **self._running,
                }
            },
        )


def describe_error(error: Exception) -> str:
    """The type and HTTP status only. Messages from the API can contain account details."""
    status = getattr(error, "status_code", None)
    return f"{type(error).__name__} {status}" if status else type(error).__name__


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # JSON escapes line breaks, so a log event cannot forge extra lines in our own log.
        return json.dumps(
            {
                "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "message": record.getMessage(),
                **getattr(record, "fields", {}),
            }
        )


def configure_logging(stream: TextIO) -> None:
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
