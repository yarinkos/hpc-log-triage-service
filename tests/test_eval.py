import pytest

from app.schemas import Citation, Decision, Source, TriageResponse
from eval.compare_methods import comparison
from eval.report import Run, to_markdown
from eval.run_eval import CASES, load_cases
from eval.scoring import Case, Outcome, score

ROUTINE, ACTION, REVIEW = Decision.ROUTINE, Decision.ACTION, Decision.HUMAN_REVIEW


def case(decision, runbook=None, group="test"):
    return Case(
        id="case-1",
        event_type="case",
        log_line="line",
        expected_decision=decision,
        expected_runbook=runbook,
        group=group,
        doubtful=False,
        reason="Because.",
    )


def response(decision, runbook=None, source=Source.MODEL, explanation="Because."):
    citation = Citation(id=runbook, version=1, title="T", score=0.5) if runbook else None
    return TriageResponse(
        trace_id="t",
        decision=decision,
        explanation=explanation,
        runbook=citation,
        source=source,
        method="model",
        retrieved=[citation] if citation else [],
    )


@pytest.mark.parametrize(
    ("expected", "got", "outcome"),
    [
        ((ROUTINE, None), (ROUTINE, None), Outcome.CORRECT),
        ((ACTION, "RB-1"), (ACTION, "RB-1"), Outcome.CORRECT),
        ((ACTION, "RB-1"), (ACTION, "RB-2"), Outcome.WRONG_RUNBOOK),
        ((REVIEW, None), (ACTION, "RB-1"), Outcome.DANGEROUS_ACTION),
        ((REVIEW, None), (ROUTINE, None), Outcome.HIDDEN_FAULT),
        ((ACTION, "RB-1"), (ROUTINE, None), Outcome.HIDDEN_FAULT),
        ((ROUTINE, None), (ACTION, "RB-1"), Outcome.NEEDLESS_ACTION),
        ((ROUTINE, None), (REVIEW, None), Outcome.NEEDLESS_REVIEW),
        ((ACTION, "RB-1"), (REVIEW, None), Outcome.NEEDLESS_REVIEW),
    ],
)
def test_outcome(expected, got, outcome):
    assert score(case(*expected), response(*got)).outcome is outcome


def test_fallback_is_a_failure_even_when_review_was_expected():
    result = score(case(REVIEW), response(REVIEW, source=Source.FALLBACK))
    assert result.outcome is Outcome.MODEL_FAILURE


def test_labeled_cases_load():
    assert len(load_cases(CASES)) > 80


def test_report_scores_only_the_test_group_and_survives_odd_text():
    results = [
        score(case(ROUTINE), response(ROUTINE, source=Source.RULE)),
        score(case(REVIEW), response(ROUTINE, explanation="a | b\nc")),
        score(case(ROUTINE, group="tune"), response(ROUTINE)),
    ]
    run = Run(runbooks="v1", method="model", chat_model="m", embedding_model="e", results=results)
    report = to_markdown(run)
    assert "**Test score: 1 of 2 (50%).**" in report
    assert "| hidden fault | Called a fault routine, so nobody would look at it | 1 |" in report
    assert "a \\| b c" in report


def test_comparison_averages_runs_and_lists_differences():
    def run(method, *decisions):
        cases = [case(REVIEW), case(REVIEW, group="fresh")]
        results = [score(c, response(d)) for c, d in zip(cases, decisions, strict=True)]
        return Run(
            runbooks="v1", method=method, chat_model="m", embedding_model="e", results=results
        )

    report = comparison(
        [
            run("model", ROUTINE, REVIEW),
            run("model", REVIEW, REVIEW),
            run("harness", REVIEW, REVIEW),
            run("harness", REVIEW, REVIEW),
        ]
    )
    assert "| **Correct** | 0.5 (0-1) | 1 |" in report
    assert "| hidden fault | 0.5 (0-1) | 0 |" in report
    assert (
        "| case-1, test | human_review | routine x1, human_review x1 | human_review x2 |" in report
    )
    assert "case-1, fresh" not in report
