import json

import pytest
from pydantic import ValidationError

from app.methods import HarnessMethod, ModelMethod, SplitMethod, build_method
from app.runbooks import load_runbooks
from app.schemas import Decision, LogEvent
from tests.conftest import RUNBOOK_DIR

EVENT = LogEvent(node="n", component="node", state="psu", content="psu failure")


class OneAnswer:
    def __init__(self, answer):
        self.answer = answer
        self.user_prompt = ""

    def ask(self, system_prompt, user_prompt, schema):
        self.user_prompt = user_prompt
        return self.answer


def test_prompt_contains_the_event_and_runbooks():
    models = OneAnswer('{"explanation": "Failed.", "decision": "action", "runbook_id": "RB-002"}')
    proposal = ModelMethod(models).propose(EVENT, load_runbooks(RUNBOOK_DIR)[:2])
    assert (proposal.decision, proposal.runbook_id) == (Decision.ACTION, "RB-002")
    assert "psu failure" in models.user_prompt
    assert "Runbook RB-001" in models.user_prompt and "Runbook RB-002" in models.user_prompt


@pytest.mark.parametrize(
    ("is_fault", "runbook", "decision"),
    [
        ("no", None, Decision.ROUTINE),
        ("no", "RB-002", Decision.ROUTINE),
        ("yes", "RB-002", Decision.ACTION),
        ("yes", None, Decision.HUMAN_REVIEW),
        ("unsure", None, Decision.HUMAN_REVIEW),
        ("unsure", "RB-002", Decision.HUMAN_REVIEW),
    ],
)
def test_harness_makes_the_decision(is_fault, runbook, decision):
    answer = {"explanation": "Because.", "is_fault": is_fault, "runbook_id": runbook}
    proposal = HarnessMethod(OneAnswer(json.dumps(answer))).propose(EVENT, [])
    assert proposal.decision is decision
    assert (proposal.runbook_id is not None) == (decision is Decision.ACTION)


@pytest.mark.parametrize("method", [ModelMethod, HarnessMethod, SplitMethod])
@pytest.mark.parametrize("answer", ["", "not json", '{"decision": "maybe", "is_fault": "maybe"}'])
def test_bad_model_output_is_an_error(method, answer):
    with pytest.raises(ValidationError):
        method(OneAnswer(answer)).propose(EVENT, [])


@pytest.mark.parametrize("name", ["model", "harness", "split"])
def test_methods_are_chosen_by_name(name):
    assert build_method(name, OneAnswer("")).name == name


class SeparateAnswers:
    """Answers the two questions of the split method, and records what each one showed."""

    def __init__(self, is_fault, runbook_id):
        self.answers = {
            "is_fault": {"explanation": "About the event.", "is_fault": is_fault},
            "runbook_id": {"explanation": "About the runbook.", "runbook_id": runbook_id},
        }
        self.prompts = {}

    def ask(self, system_prompt, user_prompt, schema):
        question = next(name for name in self.answers if name in schema["properties"])
        self.prompts[question] = user_prompt
        return json.dumps(self.answers[question])


@pytest.mark.parametrize(
    ("is_fault", "runbook", "decision"),
    [
        ("yes", "RB-002", Decision.ACTION),
        ("yes", None, Decision.HUMAN_REVIEW),
        ("no", None, Decision.ROUTINE),
        ("no", "RB-002", Decision.HUMAN_REVIEW),
        ("unsure", "RB-002", Decision.HUMAN_REVIEW),
        ("unsure", None, Decision.HUMAN_REVIEW),
    ],
)
def test_split_makes_the_decision(is_fault, runbook, decision):
    proposal = SplitMethod(SeparateAnswers(is_fault, runbook)).propose(EVENT, [])
    assert proposal.decision is decision
    assert (proposal.runbook_id is not None) == (decision is Decision.ACTION)


def test_split_does_not_show_runbooks_when_asking_about_the_fault():
    models = SeparateAnswers("yes", "RB-002")
    SplitMethod(models).propose(EVENT, load_runbooks(RUNBOOK_DIR)[:2])
    assert "psu failure" in models.prompts["is_fault"]
    assert "RB-00" not in models.prompts["is_fault"]
    assert "RB-002" in models.prompts["runbook_id"]
