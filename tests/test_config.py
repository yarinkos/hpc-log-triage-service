from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("RUNBOOK_DIR", "runbooks/v2")
    monkeypatch.setenv("TRIAGE_METHOD", "harness")
    settings = Settings()
    assert settings.port == 9000
    assert settings.runbook_dir == Path("runbooks/v2")
    assert settings.triage_method == "harness"


@pytest.mark.parametrize(("name", "value"), [("PORT", "0"), ("TRIAGE_METHOD", "magic")])
def test_invalid_settings_are_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


def test_the_api_key_is_never_printed(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "very-secret")
    assert "very-secret" not in repr(Settings())
