"""Tries several training settings for the two-head model and picks the best one.

Every setting is trained with three seeds, because one seed can be lucky. The settings are
compared on the tune part only. The test part is used once, at the end, for the chosen setting
and the default, so that the test score stays fair.

Usage: python -m ml.tune --log path/to/HPC.log
"""

import argparse
import itertools
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from ml.resolution_model import (
    FOLDER,
    Data,
    FaultHeads,
    build_examples,
    embed_faults,
    predict,
    read_events,
    split_by_time,
    to_data,
    train_heads,
)

BATCH_SIZES = [128, 512, 2048]
LEARNING_RATES = [3e-4, 1e-3, 3e-3]
DROPOUTS = [0.0, 0.2, 0.5]
SEEDS = [7, 8, 9]
DEFAULT = (512, 1e-3, 0.2)


@dataclass(frozen=True)
class Scores:
    resolves: float
    recurs: float

    @property
    def mean(self) -> float:
        return (self.resolves + self.recurs) / 2


def score(model: FaultHeads, data: Data) -> Scores:
    """ROC AUC of each head. The second head counts only faults whose day is known."""
    known = data.recurs_known.numpy()
    return Scores(
        float(roc_auc_score(data.resolved.numpy(), predict(model, data, head=0))),
        float(roc_auc_score(data.recurs.numpy()[known], predict(model, data, head=1)[known])),
    )


def _setting(batch_size: int, lr: float, dropout: float) -> str:
    return f"batch {batch_size}, lr {lr:g}, dropout {dropout:g}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True, help="path to HPC.log")
    args = parser.parse_args()

    with args.log.open(encoding="utf-8", errors="replace") as log:
        parts = split_by_time(build_examples(read_events(log)))
    history = np.array([example.history for example in parts[0]])
    mean, std = history.mean(axis=0), history.std(axis=0) + 1e-6
    embeddings = embed_faults()
    train, tune, test = (to_data(part, embeddings, mean, std) for part in parts)

    results: dict[tuple[int, float, float], list[Scores]] = {}
    for setting in itertools.product(BATCH_SIZES, LEARNING_RATES, DROPOUTS):
        batch_size, lr, dropout = setting
        started = time.monotonic()
        results[setting] = [
            score(
                train_heads(train, tune, seed=seed, batch_size=batch_size, lr=lr, dropout=dropout),
                tune,
            )
            for seed in SEEDS
        ]
        average = np.mean([s.mean for s in results[setting]])
        print(
            f"{_setting(*setting)}: {average:.4f} ({time.monotonic() - started:.0f}s)", flush=True
        )

    def average(setting: tuple[int, float, float]) -> float:
        return float(np.mean([s.mean for s in results[setting]]))

    ranked = sorted(results, key=average, reverse=True)
    best = ranked[0]

    def on_test(setting: tuple[int, float, float]) -> list[Scores]:
        batch_size, lr, dropout = setting
        return [
            score(
                train_heads(train, tune, seed=seed, batch_size=batch_size, lr=lr, dropout=dropout),
                test,
            )
            for seed in SEEDS
        ]

    lines = [
        "# Training settings for the two-head model",
        "",
        "Made by `python -m ml.tune`. Each setting was trained with seeds "
        f"{', '.join(map(str, SEEDS))}. The score is ROC AUC, averaged over the seeds, and the "
        "number after ± is the spread between seeds (standard deviation).",
        "",
        "## All settings, on the tune part",
        "",
        "Sorted from best to worst by the average of both heads.",
        "",
        "| Batch | Learning rate | Dropout | Resolves | Comes back | Average |",
        "|---|---|---|---|---|---|",
    ]
    for setting in ranked:
        scores = results[setting]
        cells = [
            np.array([s.resolves for s in scores]),
            np.array([s.recurs for s in scores]),
            np.array([s.mean for s in scores]),
        ]
        marks = " (default)" if setting == DEFAULT else ""
        batch_size, lr, dropout = setting
        lines.append(
            f"| {batch_size} | {lr:g} | {dropout:g}{marks} | "
            + " | ".join(f"{c.mean():.3f} ± {c.std():.3f}" for c in cells)
            + " |"
        )

    lines += [
        "",
        "## The chosen setting and the default, on the test part",
        "",
        "| Setting | Resolves | Comes back | Average |",
        "|---|---|---|---|",
    ]
    for name, setting in [("Chosen", best), ("Default", DEFAULT)]:
        scores = on_test(setting)
        cells = [
            np.array([s.resolves for s in scores]),
            np.array([s.recurs for s in scores]),
            np.array([s.mean for s in scores]),
        ]
        lines.append(
            f"| {name}: {_setting(*setting)} | "
            + " | ".join(f"{c.mean():.3f} ± {c.std():.3f}" for c in cells)
            + " |"
        )

    text = "\n".join(lines) + "\n"
    (FOLDER / "tuning.md").write_text(text, encoding="utf-8")
    print("\n" + text)


if __name__ == "__main__":
    main()
