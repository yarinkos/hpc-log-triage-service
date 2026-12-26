"""Predicts two things about a fault that needs a person, with one model and two heads:

1. Will it resolve by itself within 30 minutes?
2. If it clears, will it come back within a day?

An engineer could use the first to decide which event in the review queue to look at first, and
the second to find sources that keep failing. It must never remove an event from the queue.

Nobody labeled this data. The log itself shows how each fault ended: "not responding" followed
by "running" resolved, and followed by "configured out" did not.

Usage: python -m ml.resolution_model --log path/to/HPC.log
"""

import argparse
import math
import re
from bisect import bisect_left
from collections import defaultdict, deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from torch import nn

from app.config import Settings
from app.models import NvidiaModels
from app.parser import parse_line

MINUTE, HOUR, DAY = 60, 3600, 86400
HORIZON = 30 * MINUTE
FOLDER = Path(__file__).parent


@dataclass(frozen=True)
class Fault:
    """A fault, and the later messages from the same source that tell how it ended."""

    component: str
    state: str
    content: str
    resolved: frozenset[str]
    worse: frozenset[str] = frozenset()

    @property
    def text(self) -> str:
        return f"{self.component} {self.state} {self.content}"


def _fault(
    component: str, state: str, content: str, resolved: Iterable[str], worse: Iterable[str] = ()
) -> Fault:
    return Fault(component, state, content, frozenset(resolved), frozenset(worse))


FAULTS = [
    _fault("node", "status", "not responding", ["running", "active"], ["configured out"]),
    _fault("node", "status", "configured out", ["running", "active"]),
    _fault("gige", "temperature", "warning", ["normal"], ["critical"]),
    _fault("gige", "temperature", "critical", ["normal"]),
    _fault("partition", "status", "blocked", ["running"], ["down"]),
    _fault("switch_module", "error", "Link in reset", ["Link ok"], ["Link error"]),
    _fault("switch_module", "control", "power/control problem", ["power/control ok"]),
    _fault("tserver", "status", "not-responding", ["responding"]),
]


@dataclass(frozen=True, order=True)
class Event:
    time: float
    node: str
    component: str
    state: str
    content: str


@dataclass(frozen=True)
class Example:
    time: float
    fault: Fault
    history: list[float]
    resolved: bool
    recurs: bool | None  # None when the log does not show the whole day after the fault


def read_events(lines: Iterable[str]) -> list[Event]:
    """Events that could be a fault or tell how one ended, in time order, without duplicates."""
    sources = {(fault.component, fault.state) for fault in FAULTS}
    events = set()
    for line in lines:
        parsed = parse_line(line)
        if parsed is None or (parsed.component, parsed.state) not in sources:
            continue
        stamp = re.search(r"\s(\d{9,10})\s+-?[01](?:\s|$)", line)
        if stamp is not None:
            events.add(
                Event(
                    float(stamp[1]),
                    parsed.node,
                    parsed.component,
                    parsed.state,
                    parsed.content.strip(),
                )
            )
    return sorted(events)


def how_it_ended(fault: Fault, start: float, later: Iterable[Event]) -> bool:
    """True if the first decisive message within 30 minutes says that it resolved."""
    for event in later:
        if event.time - start > HORIZON:
            break
        if event.content in fault.resolved:
            return True
        if event.content in fault.worse:
            break
    return False


def comes_back(fault: Fault, start: float, later: Iterable[Event]) -> bool:
    """True if, within a day, the source reports healthy and then the same fault again."""
    cleared = False
    for event in later:
        if event.time - start > DAY:
            break
        if event.content in fault.resolved:
            cleared = True
        elif cleared and event.content == fault.content:
            return True
    return False


@dataclass
class _Source:
    """What is known so far about one node's component."""

    faults: list[float] = field(default_factory=list)
    endings: list[tuple[float, bool]] = field(default_factory=list)  # (when known, resolved)
    last: Event | None = None


HISTORY = [
    "same fault here in the last hour",
    "same fault here in the last day",
    "time since the last fault here",
    "time since the last message here",
    "last message here was healthy",
    "last message here was this fault",
    "no message here before",
    "share of past faults here that resolved",
    "number of past faults here",
    "other nodes with this fault in the last 5 minutes",
    "other nodes with this fault in the last hour",
    "hour of day (sin)",
    "hour of day (cos)",
    "weekend",
]


def build_examples(events: list[Event]) -> list[Example]:
    by_source: dict[tuple[str, str, str], list[Event]] = defaultdict(list)
    for event in events:
        by_source[(event.node, event.component, event.state)].append(event)
    faults = {(fault.component, fault.state, fault.content): fault for fault in FAULTS}
    end_of_log = events[-1].time if events else 0.0

    examples = []
    known: dict[tuple[str, str, str, str], _Source] = defaultdict(_Source)
    last_message: dict[tuple[str, str, str], Event] = {}
    recent: dict[Fault, deque[tuple[float, str]]] = defaultdict(deque)
    position: dict[tuple[str, str, str], int] = defaultdict(int)

    for event in events:
        source = (event.node, event.component, event.state)
        position[source] += 1
        fault = faults.get((event.component, event.state, event.content))
        if fault is not None:
            past = known[(*source, event.content)]
            window = recent[fault]
            while window and event.time - window[0][0] > HOUR:
                window.popleft()
            # Only what was already known at this moment. Using anything later would be cheating.
            history = _history(event, fault, past, last_message.get(source), window)

            same_source = by_source[source]
            start = position[source]
            resolved = how_it_ended(fault, event.time, same_source[start : start + 200])
            # Near the end of the log we cannot see how a fault ended.
            if event.time + HORIZON <= end_of_log:
                recurs = None
                if event.time + DAY <= end_of_log:
                    later = (same_source[i] for i in range(start, len(same_source)))
                    recurs = comes_back(fault, event.time, later)
                examples.append(Example(event.time, fault, history, resolved, recurs))
            past.faults.append(event.time)
            past.endings.append((event.time + HORIZON, resolved))
            window.append((event.time, event.node))
        last_message[source] = event
    return examples


def _history(
    event: Event,
    fault: Fault,
    past: _Source,
    last: Event | None,
    window: deque[tuple[float, str]],
) -> list[float]:
    now = event.time

    def since(time: float | None) -> float:
        return math.log1p(now - time) if time is not None else math.log1p(30 * DAY)

    def count(seconds: float) -> float:
        return math.log1p(len(past.faults) - bisect_left(past.faults, now - seconds))

    endings = [resolved for when, resolved in past.endings[-50:] if when <= now]
    hour = 2 * math.pi * (now % DAY) / DAY
    others = {node for _, node in window if node != event.node}
    others_now = {node for time, node in window if node != event.node and now - time <= 300}
    return [
        count(HOUR),
        count(DAY),
        since(past.faults[-1] if past.faults else None),
        since(last.time if last else None),
        float(last is not None and last.content in fault.resolved),
        float(last is not None and last.content == fault.content),
        float(last is None),
        (sum(endings) + 1) / (len(endings) + 2),
        math.log1p(len(past.faults)),
        math.log1p(len(others_now)),
        math.log1p(len(others)),
        math.sin(hour),
        math.cos(hour),
        float(int(now // DAY + 4) % 7 in (0, 6)),
    ]


class FaultHeads(nn.Module):
    """A shared trunk with two small heads on top. Its inputs are a frozen text embedding and
    the fault's history. The first head predicts resolving, and the second predicts coming back.
    """

    def __init__(self, embedding_size: int, history_size: int, dropout: float = 0.2) -> None:
        super().__init__()
        # Squeeze the long embedding first, so that it does not drown out the short history.
        self.text = nn.Linear(embedding_size, 16)
        self.trunk = nn.Sequential(
            nn.Linear(16 + history_size, 64),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(64, 32),
            nn.ReLU(),
        )
        self.resolves = nn.Linear(32, 1)
        self.recurs = nn.Linear(32, 1)

    def forward(self, embedding: torch.Tensor, history: torch.Tensor) -> torch.Tensor:
        """Returns logits, one column per head. Apply a sigmoid to get probabilities."""
        shared = self.trunk(torch.cat([torch.relu(self.text(embedding)), history], dim=1))
        return torch.cat([self.resolves(shared), self.recurs(shared)], dim=1)


def embed_faults() -> dict[str, list[float]]:
    """There are only a few different texts, so embed each once and keep the result."""
    cache = FOLDER / "embeddings.npz"
    texts = [fault.text for fault in FAULTS]
    if cache.exists():
        saved = np.load(cache)
        if list(saved["texts"]) == texts:
            return dict(zip(texts, saved["vectors"].tolist(), strict=True))
    vectors = NvidiaModels(Settings()).embed(texts, "passage")
    np.savez_compressed(cache, texts=np.array(texts), vectors=np.array(vectors, dtype=np.float32))
    return dict(zip(texts, vectors, strict=True))


@dataclass(frozen=True)
class Data:
    examples: list[Example]
    embedding: torch.Tensor
    history: torch.Tensor
    resolved: torch.Tensor
    recurs: torch.Tensor
    recurs_known: torch.Tensor


def to_data(
    examples: list[Example], embeddings: dict[str, list[float]], mean: np.ndarray, std: np.ndarray
) -> Data:
    history = (np.array([example.history for example in examples]) - mean) / std
    return Data(
        examples,
        torch.tensor([embeddings[e.fault.text] for e in examples], dtype=torch.float32),
        torch.tensor(history, dtype=torch.float32),
        torch.tensor([e.resolved for e in examples], dtype=torch.float32),
        torch.tensor([bool(e.recurs) for e in examples], dtype=torch.float32),
        torch.tensor([e.recurs is not None for e in examples]),
    )


def split_by_time(examples: list[Example]) -> tuple[list[Example], list[Example], list[Example]]:
    """Train on the oldest 70%, tune on the next 10% and test on the newest 20%.

    A random split would put near copies of the same incident on both sides.
    """
    times = sorted(example.time for example in examples)
    first, second = times[int(len(times) * 0.7)], times[int(len(times) * 0.8)]

    def within(example: Example, end: float) -> Example:
        # A label must not look into the next part. Forget a day that runs into it.
        if example.time + DAY < end:
            return example
        return replace(example, recurs=None)

    # Drop faults whose 30 minutes run into the next part.
    train = [within(e, first) for e in examples if e.time + HORIZON < first]
    tune = [within(e, second) for e in examples if first <= e.time and e.time + HORIZON < second]
    test = [e for e in examples if second <= e.time]
    return train, tune, test


def _loss(
    logits: torch.Tensor, data: Data, rows: torch.Tensor, weights: Sequence[float]
) -> torch.Tensor:
    """The weighted sum of both heads' losses. A fault without a known ending of the day does
    not count for the second head."""
    bce = nn.functional.binary_cross_entropy_with_logits
    total = weights[0] * bce(logits[:, 0], data.resolved[rows])
    known = data.recurs_known[rows]
    if weights[1] and known.any():
        total = total + weights[1] * bce(logits[known, 1], data.recurs[rows][known])
    return total


def train_heads(
    train: Data,
    tune: Data,
    weights: Sequence[float] = (1.0, 1.0),
    epochs: int = 30,
    seed: int = 7,
    batch_size: int = 512,
    lr: float = 1e-3,
    dropout: float = 0.2,
) -> FaultHeads:
    """weights (1, 0) trains only the first head, (0, 1) only the second, and (1, 1) both."""
    torch.manual_seed(seed)
    model = FaultHeads(train.embedding.shape[1], train.history.shape[1], dropout)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    everything = torch.arange(len(tune.examples))
    best_loss, best_weights = float("inf"), model.state_dict()
    for _ in range(epochs):
        model.train()
        for batch in torch.randperm(len(train.examples)).split(batch_size):
            optimizer.zero_grad()
            logits = model(train.embedding[batch], train.history[batch])
            _loss(logits, train, batch, weights).backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            logits = model(tune.embedding, tune.history)
            loss = _loss(logits, tune, everything, weights).item()
        if loss < best_loss:  # keep the version that does best on data it was not trained on
            best_loss = loss
            best_weights = {name: value.clone() for name, value in model.state_dict().items()}
    model.load_state_dict(best_weights)
    model.eval()
    return model


def predict(model: FaultHeads, data: Data, head: int) -> np.ndarray:
    with torch.no_grad():
        logits = model(data.embedding, data.history)[:, head]
        probabilities: np.ndarray = torch.sigmoid(logits).numpy()
    return probabilities


Target = Callable[[Example], bool | None]


def resolves(example: Example) -> bool:
    return example.resolved


def recurs(example: Example) -> bool | None:
    return example.recurs


def rule_predictions(train: list[Example], test: list[Example], target: Target) -> np.ndarray:
    """The simple rule to beat: how often did this type of fault end this way in the past?"""
    rates = {}
    for fault in FAULTS:
        endings = [target(e) for e in train if e.fault == fault and target(e) is not None]
        rates[fault] = sum(map(bool, endings)) / len(endings) if endings else 0.5
    return np.array([rates[e.fault] for e in test])


def logistic_predictions(train: Data, test: Data, target: Target) -> np.ndarray:
    """A classic model with the same information, but no neural network."""

    def inputs(data: Data) -> np.ndarray:
        types = np.eye(len(FAULTS))[[FAULTS.index(e.fault) for e in data.examples]]
        return np.hstack([types, data.history.numpy()])

    known = np.array([target(e) is not None for e in train.examples])
    labels = np.array([bool(target(e)) for e in train.examples])
    model = LogisticRegression(max_iter=2000).fit(inputs(train)[known], labels[known])
    probabilities: np.ndarray = model.predict_proba(inputs(test))[:, 1]
    return probabilities


def _scores(
    title: str, test: list[Example], target: Target, predictions: dict[str, np.ndarray]
) -> list[str]:
    known = np.array([target(e) is not None for e in test])
    truth = np.array([bool(target(e)) for e in test])
    lines = [
        f"## {title}",
        "",
        f"{known.sum():,} test faults, and {truth[known].mean():.0%} of them did.",
        "",
        "| Faults | " + " | ".join(predictions) + " |",
        "|---|" + "---|" * len(predictions),
    ]

    def row(name: str, chosen: np.ndarray) -> str:
        chosen = chosen & known
        scores = [f"{roc_auc_score(truth[chosen], p[chosen]):.2f}" for p in predictions.values()]
        return f"| {name} ({chosen.sum():,}) | " + " | ".join(scores) + " |"

    lines.append(row("**All**", np.ones(len(test), dtype=bool)))
    for fault in FAULTS:
        chosen = np.array([e.fault == fault for e in test])
        if len(set(truth[chosen & known])) == 2:  # the score needs both endings
            lines.append(row(f"`{fault.text}`", chosen))
    return [*lines, ""]


def report(
    test: list[Example],
    predictions: dict[str, dict[str, np.ndarray]],
    trained_on: int,
) -> str:
    lines = [
        "# Will a fault resolve by itself, and will it come back?",
        "",
        "Made by `python -m ml.resolution_model`. One model with a shared trunk and two heads:",
        "",
        "1. Will the fault resolve by itself within 30 minutes?",
        "2. If it clears, will the same fault come back on the same source within a day?",
        "",
        f"It was trained on the oldest {trained_on:,} faults in the log, and tested on the "
        f"newest {len(test):,}. The score is ROC AUC: 0.5 is guessing, and 1 is perfect.",
        "",
        "*One head* is the same network trained on one question only. *Two heads* is trained "
        "on both at once, so the trunk is shared.",
        "",
    ]
    lines += _scores(
        "1. Will it resolve by itself within 30 minutes?", test, resolves, predictions["resolves"]
    )
    lines += _scores(
        "2. Will it come back within a day after it cleared?", test, recurs, predictions["recurs"]
    )

    resolved = np.array([e.resolved for e in test])
    lines += [
        "## What the first head means for the review queue",
        "",
        "| Two heads says | Faults | How often it was right |",
        "|---|---|---|",
    ]
    head = predictions["resolves"]["Two heads"]
    for name, chosen, right in [
        ("Very unlikely to resolve (10% or less): look first", head <= 0.1, ~resolved),
        ("Very likely to resolve (90% or more): look last", head >= 0.9, resolved),
    ]:
        accuracy = f"{right[chosen].mean():.0%}" if chosen.any() else "-"
        lines.append(f"| {name} | {chosen.mean():.0%} ({chosen.sum():,}) | {accuracy} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True, help="path to HPC.log")
    args = parser.parse_args()

    with args.log.open(encoding="utf-8", errors="replace") as log:
        examples = build_examples(read_events(log))
    parts = split_by_time(examples)

    history = np.array([example.history for example in parts[0]])
    mean, std = history.mean(axis=0), history.std(axis=0) + 1e-6
    embeddings = embed_faults()
    train, tune, test = (to_data(part, embeddings, mean, std) for part in parts)

    first_only = train_heads(train, tune, weights=(1.0, 0.0))
    second_only = train_heads(train, tune, weights=(0.0, 1.0))
    both = train_heads(train, tune, weights=(1.0, 1.0))
    torch.save(
        {"weights": both.state_dict(), "mean": mean.tolist(), "std": std.tolist()},
        FOLDER / "model.pt",
    )
    predictions = {
        "resolves": {
            "Simple rule": rule_predictions(parts[0], parts[2], resolves),
            "Logistic regression": logistic_predictions(train, test, resolves),
            "One head": predict(first_only, test, head=0),
            "Two heads": predict(both, test, head=0),
        },
        "recurs": {
            "Simple rule": rule_predictions(parts[0], parts[2], recurs),
            "Logistic regression": logistic_predictions(train, test, recurs),
            "One head": predict(second_only, test, head=1),
            "Two heads": predict(both, test, head=1),
        },
    }
    text = report(parts[2], predictions, trained_on=len(parts[0]))
    (FOLDER / "report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
