import pytest

from app.parser import parse_line


def test_normal_line():
    event = parse_line("2560336 gige4 gige temperature 1073217844 1 critical")
    assert event is not None
    assert event.model_dump() == {
        "node": "gige4",
        "component": "gige",
        "state": "temperature",
        "content": "critical",
    }


@pytest.mark.parametrize(
    ("line", "node", "component"),
    [
        (
            "460903 resourcemgmtdaeomon node-25 server subsys 1145552216 1 failed to configure",
            "resourcemgmtdaeomon node-25",
            "server",
        ),
        (
            "12  clusterfilesystem fdmn.full 1145552216 1 domain is full",
            "unknown",
            "clusterfilesystem",
        ),
        ("91065 gige4 gige temperature 15.560 1 normal", "gige4", "gige"),
        ("2313342 full partition status 1061583461 -1 running", "full", "partition"),
    ],
    ids=["two-word node", "missing node", "decimal time", "negative flag"],
)
def test_unusual_lines_from_the_dataset(line, node, component):
    event = parse_line(line)
    assert event is not None
    assert (event.node, event.component) == (node, component)


@pytest.mark.parametrize("line", ["", "hello world", "Dec 10 sshd[1]: Accepted password"])
def test_other_formats_are_rejected(line):
    assert parse_line(line) is None
