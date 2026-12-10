import pytest

from app.runbooks import load_runbooks
from tests.conftest import RUNBOOK_DIR


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_all_runbooks_load(version):
    runbooks = load_runbooks(RUNBOOK_DIR.parent / version)
    assert [runbook.id for runbook in runbooks] == [f"RB-00{n}" for n in range(1, 7)]
    assert all(runbook.action and runbook.components for runbook in runbooks)


def test_missing_directory_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="No runbooks"):
        load_runbooks(tmp_path / "nothing")


def test_runbook_without_an_action_is_an_error(tmp_path):
    (tmp_path / "bad.md").write_text(
        "---\nid: RB-9\nversion: 1\ntitle: T\ncomponents: [node]\n---\nNo action here.\n"
    )
    with pytest.raises(ValueError, match="bad.md"):
        load_runbooks(tmp_path)
