"""Picks real log lines for each event type in data/labels.yaml.

Usage: python -m scripts.build_labeled_cases --log path/to/HPC.log
"""

import argparse
import json
import random
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from app.parser import parse_line
from app.schemas import LogEvent

DATA_DIR = Path(__file__).parent.parent / "data"
LINES_PER_TYPE = 2
SEED = 7


def build_cases(labels: list[dict[str, Any]], lines: Iterable[str]) -> list[dict[str, Any]]:
    found = _find_lines(labels, lines)
    missing = [label["id"] for label in labels if not found[label["id"]]]
    if missing:
        raise ValueError(f"No log lines match: {', '.join(missing)}")

    cases = []
    for label in labels:
        for number, line in enumerate(_pick(label["id"], found[label["id"]]), start=1):
            cases.append(
                {
                    "id": f"{label['id']}-{number}",
                    "event_type": label["id"],
                    "log_line": line,
                    "expected_decision": label["decision"],
                    "expected_runbook": label.get("runbook"),
                    "group": label["group"],
                    "doubtful": label.get("doubtful", False),
                    "reason": label["reason"],
                }
            )
    return cases


def _find_lines(labels: list[dict[str, Any]], lines: Iterable[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {label["id"]: [] for label in labels}
    for line in lines:
        line = line.strip()
        event = parse_line(line)
        if event is None:
            continue
        matching = [label["id"] for label in labels if _matches(label["match"], event)]
        if len(matching) > 1:
            raise ValueError(f"Line matches several types {matching}: {line}")
        if matching:
            found[matching[0]].append(line)
    return found


def _matches(match: dict[str, str], event: LogEvent) -> bool:
    return (
        event.component == match["component"]
        and event.state == match["state"]
        and re.fullmatch(match["content"], event.content.strip()) is not None
    )


def _pick(event_type: str, lines: list[str]) -> list[str]:
    """Pick lines at random, but the same ones every time, from different nodes if possible."""
    shuffled = random.Random(f"{SEED}:{event_type}").sample(lines, len(lines))
    by_node: dict[str, str] = {}
    for line in shuffled:
        event = parse_line(line)
        assert event is not None
        by_node.setdefault(event.node, line)
    first_per_node = list(by_node.values())
    others = [line for line in shuffled if line not in first_per_node[:LINES_PER_TYPE]]
    return (first_per_node[:LINES_PER_TYPE] + others)[:LINES_PER_TYPE]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True, help="path to HPC.log")
    args = parser.parse_args()

    labels = yaml.safe_load((DATA_DIR / "labels.yaml").read_text(encoding="utf-8"))
    with args.log.open(encoding="utf-8", errors="replace") as log:
        cases = build_cases(labels, log)

    output = DATA_DIR / "labeled_cases.jsonl"
    output.write_text("".join(json.dumps(case) + "\n" for case in cases), encoding="utf-8")
    print(f"Wrote {len(cases)} cases to {output}")


if __name__ == "__main__":
    main()
