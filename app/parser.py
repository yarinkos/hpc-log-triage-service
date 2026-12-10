import re

from app.schemas import LogEvent

# <id> <node> <component> <state> <time> <flag> <content>
# The node is missing on some lines, and is two words on others.
_LINE = re.compile(
    r"^\d+\s+"
    r"(?:(?P<node>\S.*?)\s+)?"
    r"(?P<component>\S+)\s+"
    r"(?P<state>\S+)\s+"
    r"\d+(?:\.\d+)?\s+"
    r"-?[01]"
    r"(?:\s+(?P<content>.*))?$"
)


def parse_line(line: str) -> LogEvent | None:
    """Return the event, or None if the line is not in the HPC log format."""
    match = _LINE.match(line.strip())
    if match is None:
        return None
    return LogEvent(
        node=match["node"] or "unknown",
        component=match["component"],
        state=match["state"],
        content=match["content"] or "",
    )
