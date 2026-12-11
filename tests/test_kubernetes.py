"""Keeps the Kubernetes files in step with the code. CI checks that they are valid."""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).parent.parent
K8S = ROOT / "deploy" / "k8s"


def load(name):
    return yaml.safe_load((K8S / name).read_text())


POD = load("deployment.yaml")["spec"]["template"]["spec"]
CONTAINER = POD["containers"][0]
CONFIG = dict(
    literal.split("=", 1)
    for literal in load("kustomization.yaml")["configMapGenerator"][0]["literals"]
)


def test_the_config_is_valid(monkeypatch):
    for name, value in CONFIG.items():
        assert name.lower() in Settings.model_fields
        monkeypatch.setenv(name, value)
    Settings()


def test_the_image_contains_the_configured_runbooks():
    runbooks = CONFIG["RUNBOOK_DIR"]
    assert f"COPY {runbooks} {runbooks}\n" in (ROOT / "Dockerfile").read_text()
    assert Settings().runbook_dir == Path(runbooks)


def test_the_image_tag_matches_the_project_version():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert load("kustomization.yaml")["images"][0]["newTag"] == project["project"]["version"]


def test_pods_get_enough_time_to_shut_down():
    sleep = int(CONTAINER["lifecycle"]["preStop"]["exec"]["command"][1])
    assert POD["terminationGracePeriodSeconds"] > sleep + int(CONFIG["SHUTDOWN_TIMEOUT_S"])


@pytest.mark.parametrize("probe", ["startupProbe", "livenessProbe", "readinessProbe"])
def test_probes_call_real_endpoints(service, metrics, probe):
    app = create_app(service, metrics, has_api_key=True)
    assert CONTAINER[probe]["httpGet"]["path"] in app.openapi()["paths"]


def test_the_user_is_the_same_as_in_the_image():
    user = re.search(r"^USER (\d+):", (ROOT / "Dockerfile").read_text(), re.MULTILINE)
    assert user is not None
    assert POD["securityContext"]["runAsUser"] == int(user[1])


def test_the_pod_and_the_example_agree_on_the_secret():
    secret = load("secret.example.yaml")
    reference = CONTAINER["env"][0]["valueFrom"]["secretKeyRef"]
    assert reference["name"] == secret["metadata"]["name"]
    assert secret["stringData"] == {reference["key"]: "replace-me"}
