import pytest

from app.schemas import Decision
from eval.metrics import accuracy, average_f1, decision_metrics
from eval.scoring import score
from tests.test_eval import case, response

ROUTINE, ACTION, REVIEW = Decision.ROUTINE, Decision.ACTION, Decision.HUMAN_REVIEW


def results(*pairs):
    return [score(case(expected), response(got)) for expected, got in pairs]


# Four cases need a person. The service sends three to a person, and two of those are right.
SAMPLE = results((REVIEW, REVIEW), (REVIEW, REVIEW), (REVIEW, ROUTINE), (REVIEW, ACTION),
                 (ROUTINE, REVIEW))  # fmt: skip


def test_precision_recall_and_f1():
    metrics = decision_metrics(SAMPLE, REVIEW)
    assert metrics.precision == pytest.approx(2 / 3)
    assert metrics.recall == pytest.approx(2 / 4)
    assert metrics.f1 == pytest.approx(4 / 7)


def test_accuracy_and_average_f1():
    assert accuracy(SAMPLE) == pytest.approx(2 / 5)
    assert average_f1(SAMPLE) == pytest.approx((0 + 0 + 4 / 7) / 3)


def test_no_cases_do_not_divide_by_zero():
    assert accuracy([]) == 0
    assert average_f1([]) == 0
