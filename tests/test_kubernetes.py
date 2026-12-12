"""Keeps the Kubernetes files in step with the code. CI checks that they are valid."""

import json
import re
import tomllib
from pathlib import Path

import pytest
import yaml

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).parent.parent
K8S = ROOT / "deploy" / "k8s"
AWS = ROOT / "deploy" / "aws"
KEDA = ROOT / "deploy" / "keda"


def load(name, folder=K8S):
    return yaml.safe_load((folder / name).read_text())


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


def test_the_aws_files_agree_with_each_other(monkeypatch):
    config = load("kustomization.yaml", AWS)["configMapGenerator"][0]["literals"]
    for literal in config:
        name, value = literal.split("=", 1)
        monkeypatch.setenv(name, value)
    settings = Settings()

    account, queue = settings.human_review_queue_url.split("/")[-2:]
    assert queue == load("queue.yaml", AWS)["spec"]["queueName"]

    permissions = (AWS / "permissions.yaml").read_text()
    service_account, role, association = yaml.safe_load_all(permissions)
    policy = json.loads(role["spec"]["inlinePolicies"]["send-to-review-queue"])
    assert policy["Statement"][0]["Action"] == "sqs:SendMessage"
    assert policy["Statement"][0]["Resource"] == (
        f"arn:aws:sqs:{settings.aws_region}:{account}:{queue}"
    )
    json.loads(role["spec"]["assumeRolePolicyDocument"])
    assert association["spec"]["serviceAccount"] == service_account["metadata"]["name"]
    assert association["spec"]["roleRef"]["from"]["name"] == role["metadata"]["name"]


def test_autoscaling_matches_the_model_limit():
    scaling = load("scaledobject.yaml", KEDA)["spec"]
    trigger = scaling["triggers"][0]["metadata"]
    slots = int(CONFIG["MAX_MODEL_EVENTS"])
    assert float(trigger["threshold"]) == pytest.approx(0.7 * slots)
    assert "model_slots_busy" in trigger["query"]
    assert scaling["minReplicaCount"] == load("deployment.yaml")["spec"]["replicas"]
    assert scaling["scaleTargetRef"]["name"] == load("deployment.yaml")["metadata"]["name"]


def test_the_disruption_budget_protects_the_deployment():
    budget = load("pdb.yaml")["spec"]
    deployment = load("deployment.yaml")["spec"]
    assert budget["selector"]["matchLabels"] == deployment["selector"]["matchLabels"]
    assert budget["maxUnavailable"] < deployment["replicas"]
