from pydantic import BaseModel

from app.schemas import Decision, MethodName, Source
from eval.metrics import accuracy, average_f1, decision_metrics
from eval.scoring import MEANINGS, Outcome, Result


class Run(BaseModel):
    runbooks: str
    method: MethodName
    chat_model: str
    embedding_model: str
    results: list[Result]
    # What was evaluated, so that the release gate can tell when the results are out of date.
    fingerprint: str = ""


def to_markdown(run: Run) -> str:
    test = in_group(run.results, "test")
    tune = in_group(run.results, "tune")
    fresh = in_group(run.results, "fresh")
    sections = [
        f"# Evaluation: runbooks {run.runbooks}, method {run.method}",
        f"Models: `{run.chat_model}` and `{run.embedding_model}`",
        f"**Test score: {_fraction(test)}.** The tune group scored {_fraction(tune)}, "
        f"and the fresh group scored {_fraction(fresh)}.",
        "Everything below is about the test group, except the list of mistakes.",
        "## By correct decision",
        "Rules answer well-known healthy events without the model, so they are shown apart.",
        _decision_table(test),
        "## Metrics",
        _metrics_table(test),
        "## Mistakes by type",
        _mistake_table(test),
        "## Search",
        _search_summary(test),
        "## All mistakes",
        _mistake_list(run.results),
    ]
    return "\n\n".join(sections) + "\n"


def in_group(results: list[Result], group: str) -> list[Result]:
    return [result for result in results if result.case.group == group]


def _correct(results: list[Result]) -> int:
    return sum(result.outcome is Outcome.CORRECT for result in results)


def _fraction(results: list[Result]) -> str:
    if not results:
        return "no cases"
    correct = _correct(results)
    return f"{correct} of {len(results)} ({correct / len(results):.0%})"


def _decision_table(results: list[Result]) -> str:
    rows = ["| Correct decision | Answered by a rule | Answered by the model | Total |"]
    rows.append("|---|---|---|---|")
    for decision in Decision:
        cases = [result for result in results if result.case.expected_decision is decision]
        rule = [result for result in cases if result.source is Source.RULE]
        model = [result for result in cases if result.source is not Source.RULE]
        rows.append(
            f"| `{decision}` | {_fraction(rule)} | {_fraction(model)} | {_fraction(cases)} |"
        )
    return "\n".join(rows)


def _metrics_table(results: list[Result]) -> str:
    rows = ["| Decision | Precision | Recall | F1 |", "|---|---|---|---|"]
    for decision in Decision:
        metrics = decision_metrics(results, decision)
        rows.append(
            f"| `{decision}` | {metrics.precision:.0%} | {metrics.recall:.0%} | {metrics.f1:.3f} |"
        )
    summary = f"Accuracy: {accuracy(results):.0%}. Average F1: {average_f1(results):.3f}."
    return "\n".join(rows) + "\n\n" + summary


def _mistake_table(results: list[Result]) -> str:
    rows = ["| Mistake | Meaning | Count |", "|---|---|---|"]
    for outcome, meaning in MEANINGS.items():
        count = sum(result.outcome is outcome for result in results)
        rows.append(f"| {outcome} | {meaning} | {count} |")
    return "\n".join(rows)


def _search_summary(results: list[Result]) -> str:
    cases = [result for result in results if result.case.expected_runbook]
    found = sum(result.case.expected_runbook in result.retrieved for result in cases)
    return f"The search found the correct runbook in {found} of {len(cases)} cases that need one."


def _mistake_list(results: list[Result]) -> str:
    mistakes = [result for result in results if result.outcome is not Outcome.CORRECT]
    if not mistakes:
        return "None."
    order = list(MEANINGS)
    mistakes.sort(key=lambda result: (order.index(result.outcome), result.case.id))
    rows = ["| Case | Group | Mistake | Expected | Got | Decided by | Explanation |"]
    rows.append("|---|---|---|---|---|---|---|")
    for result in mistakes:
        case = result.case
        name = f"{case.id} (doubtful label)" if case.doubtful else case.id
        expected = _answer(case.expected_decision, case.expected_runbook)
        got = _answer(result.decision, result.runbook)
        # Model text goes into a table cell, so it must not break the table.
        explanation = " ".join(result.explanation.split()).replace("|", "\\|")
        rows.append(
            f"| {name} | {case.group} | {result.outcome} | {expected} | {got} "
            f"| {result.source} | {explanation} |"
        )
    return "\n".join(rows)


def _answer(decision: Decision, runbook: str | None) -> str:
    return f"{decision} {runbook}" if runbook else str(decision)
