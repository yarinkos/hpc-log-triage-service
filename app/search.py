from dataclasses import dataclass
from threading import Lock

import numpy as np
from numpy.typing import NDArray

from app.models import Models
from app.runbooks import Runbook
from app.schemas import Citation


@dataclass(frozen=True)
class Match:
    runbook: Runbook
    score: float

    def as_citation(self) -> Citation:
        return Citation(
            id=self.runbook.id,
            version=self.runbook.version,
            title=self.runbook.title,
            score=round(self.score, 3),
        )


class RunbookSearch:
    """Finds the runbooks most similar to an event. Vectors are kept in memory."""

    def __init__(self, runbooks: list[Runbook], models: Models) -> None:
        self._runbooks = runbooks
        self._models = models
        self._vectors: NDArray[np.float64] | None = None
        self._lock = Lock()

    def top(self, text: str, count: int) -> list[Match]:
        vectors = self._runbook_vectors()
        query = _normalize(self._models.embed([text], "query"))[0]
        scores = vectors @ query  # cosine similarity, because the vectors are normalized
        best = np.argsort(scores)[::-1][:count]
        return [Match(self._runbooks[i], float(scores[i])) for i in best]

    def _runbook_vectors(self) -> NDArray[np.float64]:
        # Built on first use, so the service can start while the embedding API is down.
        with self._lock:
            if self._vectors is None:
                texts = [runbook.as_text() for runbook in self._runbooks]
                self._vectors = _normalize(self._models.embed(texts, "passage"))
            return self._vectors


def _normalize(vectors: list[list[float]]) -> NDArray[np.float64]:
    array = np.array(vectors, dtype=np.float64)
    normalized: NDArray[np.float64] = array / np.linalg.norm(array, axis=1, keepdims=True)
    return normalized
