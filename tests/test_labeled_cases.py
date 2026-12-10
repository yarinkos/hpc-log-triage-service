import json
from collections import Counter
from pathlib import Path

import pytest

from app.parser import parse_line
from app.routine import is_routine
from app.runbooks import load_runbooks
from app.schemas import Decision
from scripts.build_labeled_cases import build_cases
from tests.conftest import RUNBOOK_DIR

CASES = [
    json.loads(line)
    for line in (Path(__file__).parent.parent / "data" / "labeled_cases.jsonl")
    .read_text()
    .splitlines()
]


def test_each_group_has_every_decision():
    seen = Counter((case["group"], case["expected_decision"]) for case in CASES)
    assert set(seen) == {(group, d.value) for group in ("tune", "test", "fresh") for d in Decision}


def test_no_event_type_is_in_both_groups():
    groups = {(case["event_type"], case["group"]) for case in CASES}
    assert len(groups) == len({event_type for event_type, _ in groups})


def test_ids_and_lines_are_unique():
    assert len({case["id"] for case in CASES}) == len(CASES)
    assert len({case["log_line"] for case in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_case_is_consistent(case):
    event = parse_line(case["log_line"])
    assert event is not None
    if case["expected_decision"] == Decision.ACTION:
        runbooks = {runbook.id: runbook for runbook in load_runbooks(RUNBOOK_DIR)}
        # Otherwise the guardrail would always block the correct answer.
        assert event.component in runbooks[case["expected_runbook"]].components
    else:
        assert case["expected_runbook"] is None


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_routine_rules_never_hide_a_fault(case):
    event = parse_line(case["log_line"])
    assert event is not None
    if is_routine(event):
        assert case["expected_decision"] == Decision.ROUTINE


def label(event_type, content):
    match = {"component": "node", "state": "status", "content": content}
    return {
        "id": event_type,
        "match": match,
        "decision": "routine",
        "group": "tune",
        "reason": "Because.",
    }


LINES = [f"{n} node-{n} node status 1072762668 1 running" for n in range(10)]


def test_picks_are_the_same_every_time_and_from_different_nodes():
    labels = [label("up", "running")]
    cases = build_cases(labels, LINES)
    assert cases == build_cases(labels, LINES)
    assert len({case["log_line"] for case in cases}) == 2


def test_a_type_with_no_lines_is_an_error():
    with pytest.raises(ValueError, match="No log lines match: gone"):
        build_cases([label("gone", "missing")], LINES)


def test_overlapping_types_are_an_error():
    with pytest.raises(ValueError, match="several types"):
        build_cases([label("a", "running"), label("b", "run.*")], LINES)
