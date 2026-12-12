"""Predicts whether a fault that needs a person will resolve by itself within 30 minutes.

An engineer could use this to decide which event in the review queue to look at first. It must
never remove an event from the queue.

Nobody labeled this data. The log itself shows how each fault ended: "not responding" followed
by "running" resolved, and followed by "configured out" did not.

Usage: python -m ml.resolution_model --log path/to/HPC.log
"""

import argparse
import math
import re
from bisect import bisect_left
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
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

            later = by_source[source][position[source] : position[source] + 200]
            resolved = how_it_ended(fault, event.time, later)
            # Near the end of the log we cannot see how a fault ended.
            if event.time + HORIZON <= end_of_log:
                examples.append(Example(event.time, fault, history, resolved))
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


class ResolutionHead(nn.Module):
    """A small trainable head. Its inputs are a frozen text embedding and the fault's history."""

    def __init__(self, embedding_size: int, history_size: int) -> None:
        super().__init__()
        # Squeeze the long embedding first, so that it does not drown out the short history.
        self.text = nn.Linear(embedding_size, 16)
        self.head = nn.Sequential(
            nn.Linear(16 + history_size, 64),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.Linear(32, 1),
        )

    def forward(self, embedding: torch.Tensor, history: torch.Tensor) -> torch.Tensor:
        """Returns logits. Apply a sigmoid to get the probability of resolving."""
        combined = torch.cat([torch.relu(self.text(embedding)), history], dim=1)
        logits: torch.Tensor = self.head(combined).squeeze(1)
        return logits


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


def to_data(
    examples: list[Example], embeddings: dict[str, list[float]], mean: np.ndarray, std: np.ndarray
) -> Data:
    history = (np.array([example.history for example in examples]) - mean) / std
    return Data(
        examples,
        torch.tensor([embeddings[e.fault.text] for e in examples], dtype=torch.float32),
        torch.tensor(history, dtype=torch.float32),
        torch.tensor([e.resolved for e in examples], dtype=torch.float32),
    )


def split_by_time(examples: list[Example]) -> tuple[list[Example], list[Example], list[Example]]:
    """Train on the oldest 70%, tune on the next 10% and test on the newest 20%.

    A random split would put near copies of the same incident on both sides.
    """
    times = sorted(example.time for example in examples)
    first, second = times[int(len(times) * 0.7)], times[int(len(times) * 0.8)]
    # Drop faults whose 30 minutes run into the next part.
    train = [e for e in examples if e.time + HORIZON < first]
    tune = [e for e in examples if first <= e.time and e.time + HORIZON < second]
    test = [e for e in examples if second <= e.time]
    return train, tune, test


def train_head(train: Data, tune: Data, epochs: int = 30, seed: int = 7) -> ResolutionHead:
    torch.manual_seed(seed)
    model = ResolutionHead(train.embedding.shape[1], train.history.shape[1])
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-2)
    loss_function = nn.BCEWithLogitsLoss()
    best_loss, best_weights = float("inf"), model.state_dict()
    for _ in range(epochs):
        model.train()
        for batch in torch.randperm(len(train.examples)).split(512):
            optimizer.zero_grad()
            logits = model(train.embedding[batch], train.history[batch])
            loss_function(logits, train.resolved[batch]).backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            loss = loss_function(model(tune.embedding, tune.history), tune.resolved).item()
        if loss < best_loss:  # keep the version that does best on data it was not trained on
            best_loss = loss
            best_weights = {name: value.clone() for name, value in model.state_dict().items()}
    model.load_state_dict(best_weights)
    model.eval()
    return model


def predict(model: ResolutionHead, data: Data) -> np.ndarray:
    with torch.no_grad():
        probabilities: np.ndarray = torch.sigmoid(model(data.embedding, data.history)).numpy()
    return probabilities


def rule_predictions(train: list[Example], test: list[Example]) -> np.ndarray:
    """The simple rule to beat: how often did this type of fault resolve in the past?"""
    rates = {}
    for fault in FAULTS:
        endings = [e.resolved for e in train if e.fault == fault]
        rates[fault] = sum(endings) / len(endings) if endings else 0.5
    return np.array([rates[e.fault] for e in test])


def logistic_predictions(train: Data, test: Data) -> np.ndarray:
    """A classic model with the same information, but no neural network."""

    def inputs(data: Data) -> np.ndarray:
        types = np.eye(len(FAULTS))[[FAULTS.index(e.fault) for e in data.examples]]
        return np.hstack([types, data.history.numpy()])

    model = LogisticRegression(max_iter=2000).fit(inputs(train), train.resolved.numpy())
    probabilities: np.ndarray = model.predict_proba(inputs(test))[:, 1]
    return probabilities


def report(test: list[Example], predictions: dict[str, np.ndarray], trained_on: int) -> str:
    resolved = np.array([e.resolved for e in test])
    lines = [
        "# Will a fault resolve by itself?",
        "",
        "Made by `python -m ml.resolution_model`. The model predicts whether a fault that needs a "
        "person will resolve by itself within 30 minutes.",
        "",
        f"It was trained on the oldest {trained_on:,} faults in the log, and tested on the newest "
        f"{len(test):,}. Of the test faults, {resolved.mean():.0%} resolved by themselves.",
        "",
        "## How well it tells the two apart",
        "",
        "The score is ROC AUC: 0.5 is guessing, and 1 is perfect.",
        "",
        "| Faults | " + " | ".join(predictions) + " |",
        "|---|" + "---|" * len(predictions),
    ]

    def row(name: str, chosen: np.ndarray) -> str:
        scores = [f"{roc_auc_score(resolved[chosen], p[chosen]):.2f}" for p in predictions.values()]
        return f"| {name} ({chosen.sum():,}) | " + " | ".join(scores) + " |"

    lines.append(row("**All**", np.ones(len(test), dtype=bool)))
    for fault in FAULTS:
        chosen = np.array([e.fault == fault for e in test])
        if len(set(resolved[chosen])) == 2:  # the score needs both endings
            lines.append(row(f"`{fault.text}`", chosen))

    lines += [
        "",
        "## What it means for the review queue",
        "",
        "| The neural head says | Faults | How often it was right |",
        "|---|---|---|",
    ]
    head = list(predictions.values())[-1]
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

    model = train_head(train, tune)
    torch.save(
        {"weights": model.state_dict(), "mean": mean.tolist(), "std": std.tolist()},
        FOLDER / "model.pt",
    )
    text = report(
        parts[2],
        {
            "Simple rule": rule_predictions(parts[0], parts[2]),
            "Logistic regression": logistic_predictions(train, test),
            "Neural head": predict(model, test),
        },
        trained_on=len(parts[0]),
    )
    (FOLDER / "report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
