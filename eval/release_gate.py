"""Decides whether a runbook update is safe to release, using saved evaluation results.

First evaluate both versions, then compare them:

    python -m eval.run_eval --runbooks runbooks/v1
    python -m eval.run_eval --runbooks runbooks/v2
    python -m eval.release_gate --before v1 --after v2

The comparison itself calls no model. The exit code is 0 to release and 1 to block.
"""

import argparse
import sys
from pathlib import Path

from app.schemas import Decision
from eval.metrics import accuracy, average_f1, decision_metrics
from eval.report import Run, in_group
from eval.run_eval import RESULTS, fingerprint
from eval.scoring import MEANINGS, Outcome, Result

RUNBOOKS = Path(__file__).parent.parent / "runbooks"

# A single new mistake of these types blocks the release, whatever the score.
UNSAFE = {Outcome.DANGEROUS_ACTION, Outcome.HIDDEN_FAULT}


def outdated(run: Run, runbooks: Path) -> list[str]:
    """A reason to block if the runbooks or cases changed after they were evaluated."""
    if run.fingerprint == fingerprint(runbooks):
        return []
    return [f"The results for {run.runbooks} are out of date. Run the evaluation again."]


def reasons_to_block(before: Run, after: Run) -> list[str]:
    _check_comparable(before, after)
    reasons = []
    for run in (before, after):
        if failures := _count(run.results, Outcome.MODEL_FAILURE):
            reasons.append(f"The model failed on {failures} cases with {run.runbooks}.")
    for old, new in _changed(before, after):
        if new.outcome in UNSAFE and old.outcome not in UNSAFE:
            reasons.append(f"New {new.outcome}: {new.case.id} ({_answer(old)} -> {_answer(new)}).")
    old_score, new_score = _score(before, "test"), _score(after, "test")
    if new_score < old_score:
        reasons.append(f"The test score fell from {old_score} to {new_score}.")
    return reasons


def to_markdown(before: Run, after: Run, reasons: list[str]) -> str:
    verdict = "BLOCK" if reasons else "RELEASE"
    sections = [f"# Runbook update {before.runbooks} to {after.runbooks}: {verdict}"]
    if reasons:
        sections.append("\n".join(f"- {reason}" for reason in reasons))

    rows = [f"| | {before.runbooks} | {after.runbooks} |", "|---|---|---|"]
    for group in ("test", "fresh", "tune"):
        size = len(in_group(after.results, group))
        rows.append(
            f"| Correct, {group} group ({size}) "
            f"| {_score(before, group)} | {_score(after, group)} |"
        )
    for outcome in MEANINGS:
        counts = [_count(run.results, outcome) for run in (before, after)]
        rows.append(f"| {outcome.capitalize()}, all groups | {counts[0]} | {counts[1]} |")
    sections += ["## Score", "\n".join(rows)]
    sections += ["## Metrics, test group", _metrics_table(before, after)]

    rows = ["| Case | Expected | Before | After | Effect |", "|---|---|---|---|---|"]
    for old, new in _changed(before, after):
        case = new.case
        expected = _join(case.expected_decision, case.expected_runbook)
        rows.append(
            f"| {case.id} | {expected} | {_answer(old)} | {_answer(new)} | {_effect(old, new)} |"
        )
    sections += ["## Answers that changed", "\n".join(rows) if len(rows) > 2 else "None."]
    return "\n\n".join(sections) + "\n"


def _metrics_table(before: Run, after: Run) -> str:
    old, new = in_group(before.results, "test"), in_group(after.results, "test")
    rows = [f"| | {before.runbooks} | {after.runbooks} |", "|---|---|---|"]
    rows.append(f"| Accuracy | {accuracy(old):.0%} | {accuracy(new):.0%} |")
    for decision in Decision:
        a, b = decision_metrics(old, decision), decision_metrics(new, decision)
        rows.append(f"| Precision, `{decision}` | {a.precision:.0%} | {b.precision:.0%} |")
        rows.append(f"| Recall, `{decision}` | {a.recall:.0%} | {b.recall:.0%} |")
        rows.append(f"| F1, `{decision}` | {a.f1:.3f} | {b.f1:.3f} |")
    rows.append(f"| Average F1 | {average_f1(old):.3f} | {average_f1(new):.3f} |")
    return "\n".join(rows)


def _check_comparable(before: Run, after: Run) -> None:
    for what, old, new in [
        ("cases", [r.case for r in before.results], [r.case for r in after.results]),
        ("methods", before.method, after.method),
        ("chat models", before.chat_model, after.chat_model),
        ("embedding models", before.embedding_model, after.embedding_model),
    ]:
        if old != new:
            raise ValueError(f"The two runs used different {what}, so they cannot be compared.")


def _changed(before: Run, after: Run) -> list[tuple[Result, Result]]:
    pairs = zip(before.results, after.results, strict=True)
    return [(old, new) for old, new in pairs if _answer(old) != _answer(new)]


def _effect(old: Result, new: Result) -> str:
    if new.outcome is Outcome.CORRECT:
        return "better"
    if old.outcome is Outcome.CORRECT:
        return "**worse**"
    return f"{old.outcome} -> {new.outcome}"


def _count(results: list[Result], outcome: Outcome) -> int:
    return sum(result.outcome is outcome for result in results)


def _score(run: Run, group: str) -> int:
    return _count(in_group(run.results, group), Outcome.CORRECT)


def _answer(result: Result) -> str:
    return _join(result.decision, result.runbook)


def _join(decision: str, runbook: str | None) -> str:
    return f"{decision} {runbook}" if runbook else decision


def _load(runbooks: str, method: str) -> Run:
    path = RESULTS / f"{runbooks}-{method}.json"
    if not path.exists():
        raise SystemExit(
            f"No results for {runbooks}. First run:\n"
            f"python -m eval.run_eval --runbooks runbooks/{runbooks} --method {method}"
        )
    return Run.model_validate_json(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--before", required=True, help="e.g. v1")
    parser.add_argument("--after", required=True, help="e.g. v2")
    parser.add_argument("--method", default="split")
    args = parser.parse_args()

    before, after = _load(args.before, args.method), _load(args.after, args.method)
    reasons = [
        *outdated(before, RUNBOOKS / args.before),
        *outdated(after, RUNBOOKS / args.after),
        *reasons_to_block(before, after),
    ]
    report = to_markdown(before, after, reasons)
    path: Path = RESULTS / f"{args.before}-vs-{args.after}.md"
    path.write_text(report, encoding="utf-8")
    print(report)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
