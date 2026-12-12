"""Keeps calls to the model in check: reuse recent decisions, and cap calls in progress."""

import time
from collections import OrderedDict
from collections.abc import Callable
from threading import BoundedSemaphore, Lock

from app.observability import Metrics
from app.schemas import LogEvent, TriageResponse

type CacheKey = tuple[str, str, str]


class Overloaded(Exception):
    """Too many events are already waiting for the model. The caller should retry soon."""


class DecisionCache:
    """Remembers recent decisions about identical events, for a few minutes.

    Events count as identical when the component, state and content match exactly. The node is
    not part of the key, so the same fault on many nodes needs only one model call. Numbers in
    the content are kept, because "41C" and "90C" may deserve different answers.
    """

    def __init__(
        self, seconds: float, size: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._seconds = seconds
        self._size = size
        self._clock = clock
        self._entries: OrderedDict[CacheKey, tuple[float, TriageResponse]] = OrderedDict()
        self._lock = Lock()

    @staticmethod
    def key(event: LogEvent) -> CacheKey:
        return event.component, event.state, event.content.strip()

    def get(self, key: CacheKey) -> TriageResponse | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            stored, response = entry
            if self._clock() - stored > self._seconds:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return response

    def put(self, key: CacheKey, response: TriageResponse) -> None:
        if self._seconds <= 0:
            return
        with self._lock:
            self._entries[key] = (self._clock(), response)
            self._entries.move_to_end(key)
            while len(self._entries) > self._size:
                self._entries.popitem(last=False)  # forget the one used longest ago


class ModelGate:
    """Lets at most a fixed number of events use the model at the same time, in this pod."""

    def __init__(self, limit: int, metrics: Metrics) -> None:
        self._slots = BoundedSemaphore(limit)
        self._metrics = metrics
        metrics.model_slots_total.set(limit)

    def enter(self) -> None:
        if not self._slots.acquire(blocking=False):
            raise Overloaded
        self._metrics.model_slots_busy.inc()

    def leave(self) -> None:
        self._metrics.model_slots_busy.dec()
        self._slots.release()
