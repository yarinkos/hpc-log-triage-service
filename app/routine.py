"""Known healthy patterns. These are answered without calling a model.

Each rule matches the component, the state and the whole content. Matching on single
words is not safe: "configured out" and "inconsistent nodesets ... <ok>" look healthy
but are not. When in doubt, leave a pattern out and let the model decide.
"""

import re

from app.schemas import LogEvent

_NODE = r"node-\w+"

_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    (component, state, re.compile(content))
    for component, state, content in [
        ("node", "status", r"running|active"),
        ("node", "temperature", r"ambient=\d+"),
        ("gige", "temperature", r"normal"),
        ("partition", "status", r"running|starting"),
        ("tserver", "status", r"responding"),
        ("switch_module", "error", r"Link ok"),
        ("switch_module", "bcast-error", r"Link ok"),
        ("switch_module", "control", r"power/control ok"),
        ("boot_cmd", "success", r"Command has completed successfully"),
        ("shutdown_cmd", "success", r"Command has completed successfully"),
        ("action", "start", r"(?:boot|wait|halt)\s+\(command \d+\)"),
        (
            "unix.hw",
            "net.niff.up",
            rf"NIFF: node {_NODE} has detected an available network connection "
            r"on network [\d.]+ via interface \w+",
        ),
        (
            "unix.hw",
            "state_change.available",
            r"Component State Change: Component .+ is in the available state \(HWID=\d+\)",
        ),
    ]
]


def is_routine(event: LogEvent) -> bool:
    return any(
        event.component == component
        and event.state == state
        and content.fullmatch(event.content.strip())
        for component, state, content in _RULES
    )
