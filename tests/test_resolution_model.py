import pytest

# These libraries are large and not installed in CI, where this file is skipped.
pytest.importorskip("torch")
pytest.importorskip("sklearn")

import torch  # noqa: E402

from ml.resolution_model import (  # noqa: E402
    FAULTS,
    HISTORY,
    Event,
    FaultHeads,
    build_examples,
    comes_back,
    how_it_ended,
    read_events,
    split_by_time,
)

NOT_RESPONDING = FAULTS[0]
START = 1_100_000_000.0


def status(minutes, content, node="node-1"):
    return Event(START + minutes * 60, node, "node", "status", content)


@pytest.mark.parametrize(
    ("later", "resolved"),
    [
        ([status(5, "running")], True),
        ([status(5, "configured out"), status(6, "running")], False),
        ([status(5, "unknown"), status(6, "running")], True),
        ([status(31, "running")], False),
        ([], False),
    ],
    ids=["recovers", "gets worse first", "ignores other messages", "too late", "nothing"],
)
def test_how_a_fault_ended(later, resolved):
    assert how_it_ended(NOT_RESPONDING, START, later) is resolved


def test_history_never_uses_the_future():
    past = [status(0, "not responding"), status(2, "running"), status(50, "not responding")]
    recovers = build_examples([*past, status(52, "running"), status(500, "running")])
    fails = build_examples([*past, status(52, "configured out"), status(500, "running")])
    # "configured out" is a fault too, so the second log has one more example at the end.
    assert [e.history for e in recovers] == [e.history for e in fails[:2]]
    assert [e.resolved for e in recovers] == [True, True]
    assert [e.resolved for e in fails[:2]] == [True, False]


def test_faults_at_the_end_of_the_log_are_left_out():
    assert build_examples([status(0, "running"), status(1, "not responding")]) == []


def test_other_nodes_are_counted():
    events = [
        status(0, "not responding", node="node-2"),
        status(1, "not responding", node="node-1"),
        status(500, "running"),
    ]
    first, second = build_examples(events)
    column = HISTORY.index("other nodes with this fault in the last 5 minutes")
    assert first.history[column] == 0
    assert second.history[column] > 0
    assert len(second.history) == len(HISTORY)


def test_repeated_lines_count_once():
    line = "1 node-1 node status 1100000000 1 not responding"
    assert len(read_events([line, line.replace("1 node", "2 node", 1)])) == 1


def test_training_comes_before_testing():
    events = [status(n * 60, "not responding") for n in range(100)]
    train, tune, test = split_by_time(build_examples(events))
    assert train and tune and test
    assert train[-1].time < tune[0].time <= tune[-1].time < test[0].time


@pytest.mark.parametrize(
    ("later", "returns"),
    [
        ([status(5, "running"), status(60, "not responding")], True),
        ([status(5, "not responding"), status(6, "running")], False),
        ([status(5, "running"), status(25 * 60, "not responding")], False),
        ([status(5, "running"), status(60, "configured out")], False),
    ],
    ids=["clears then fails again", "still failing", "after a day", "a different fault"],
)
def test_whether_a_fault_comes_back(later, returns):
    assert comes_back(NOT_RESPONDING, START, later) is returns


def test_a_day_that_the_log_does_not_show_is_unknown():
    events = [status(0, "not responding"), status(5, "running"), status(60, "running")]
    (example,) = build_examples(events)
    assert example.resolved is True
    assert example.recurs is None


def test_a_label_does_not_look_into_the_next_part():
    events = [status(n * 60, "not responding") for n in range(100)]
    events.append(status(100 * 60 + 2 * 24 * 60, "running"))
    train, tune, _ = split_by_time(build_examples(events))
    assert train[0].recurs is not None
    assert train[-1].recurs is None
    assert tune[-1].recurs is None


def test_the_model_gives_two_numbers_per_fault():
    model = FaultHeads(embedding_size=8, history_size=3)
    assert model(torch.zeros(5, 8), torch.zeros(5, 3)).shape == (5, 2)
