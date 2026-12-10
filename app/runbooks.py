from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Runbook:
    id: str
    version: int
    title: str
    components: frozenset[str]
    body: str
    action: str

    def as_text(self) -> str:
        return f"{self.title}\n\n{self.body}"


def load_runbooks(directory: Path) -> list[Runbook]:
    runbooks = [_parse(path) for path in sorted(directory.glob("*.md"))]
    if not runbooks:
        raise ValueError(f"No runbooks found in {directory}")
    ids = [runbook.id for runbook in runbooks]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate runbook IDs in {directory}")
    return runbooks


def _parse(path: Path) -> Runbook:
    try:
        _, header, body = path.read_text(encoding="utf-8").split("---\n", 2)
        meta = yaml.safe_load(header)
        _, action = body.split("## Action\n", 1)
        return Runbook(
            id=meta["id"],
            version=int(meta["version"]),
            title=meta["title"],
            components=frozenset(meta["components"]),
            body=body.strip(),
            action=action.split("\n## ", 1)[0].strip(),
        )
    except (ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError(f"Invalid runbook {path}: {error}") from error
