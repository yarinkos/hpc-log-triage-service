import pytest

from app.schemas import Decision, Source
from eval.release_gate import outdated, reasons_to_block, to_markdown
from eval.report import Run
from eval.run_eval import fingerprint
from eval.scoring import score
from tests.test_eval import case, response

ROUTINE, ACTION, REVIEW = Decision.ROUTINE, Decision.ACTION, Decision.HUMAN_REVIEW
CASES = [case(REVIEW), case(ACTION, "RB-1"), case(ACTION, "RB-1")]
GOOD = [response(REVIEW), response(ACTION, "RB-1"), response(ACTION, "RB-1")]
ALL_REVIEW = [response(REVIEW)] * 3


def run(answers, version="v1", method="split"):
    results = [score(c, answer) for c, answer in zip(CASES, answers, strict=True)]
    return Run(
        runbooks=version, method=method, chat_model="m", embedding_model="e", results=results
    )


def test_an_improvement_is_released():
    before, after = run(ALL_REVIEW), run(GOOD, "v2")
    assert reasons_to_block(before, after) == []
    assert to_markdown(before, after, []).startswith("# Runbook update v1 to v2: RELEASE")


def test_one_new_dangerous_action_blocks_even_if_the_score_rises():
    after = run([response(ACTION, "RB-1"), GOOD[1], GOOD[2]], "v2")
    reasons = reasons_to_block(run(ALL_REVIEW), after)
    assert reasons == ["New dangerous action: case-1 (human_review -> action RB-1)."]
    assert "BLOCK" in to_markdown(run(ALL_REVIEW), after, reasons)


def test_a_new_hidden_fault_blocks():
    after = run([response(ROUTINE), GOOD[1], GOOD[2]], "v2")
    assert any("New hidden fault" in reason for reason in reasons_to_block(run(GOOD), after))


def test_an_old_mistake_does_not_block():
    same_mistake = [response(ACTION, "RB-1"), GOOD[1], GOOD[2]]
    assert reasons_to_block(run(same_mistake), run(same_mistake, "v2")) == []


def test_a_lower_score_blocks():
    assert reasons_to_block(run(GOOD), run(ALL_REVIEW, "v2")) == [
        "The test score fell from 3 to 1."
    ]


def test_model_failures_block():
    failed = [response(REVIEW, source=Source.FALLBACK), GOOD[1], GOOD[2]]
    assert any("model failed" in reason for reason in reasons_to_block(run(GOOD), run(failed)))


def test_runs_with_different_methods_cannot_be_compared():
    with pytest.raises(ValueError, match="different methods"):
        reasons_to_block(run(GOOD), run(GOOD, "v2", method="model"))


def test_results_are_outdated_after_a_runbook_changes(tmp_path):
    runbook = tmp_path / "RB-1.md"
    runbook.write_text("first version")
    evaluated = run(GOOD).model_copy(update={"fingerprint": fingerprint(tmp_path)})
    assert outdated(evaluated, tmp_path) == []

    runbook.write_text("second version")
    assert outdated(evaluated, tmp_path) == [
        "The results for v1 are out of date. Run the evaluation again."
    ]
