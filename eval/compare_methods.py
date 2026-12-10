"""Compares the decision methods on the same cases and runbooks.

The model does not always give the same answer. Use --runs to run each method several times.

Usage: python -m eval.compare_methods --runbooks runbooks/v1

Every run is saved. To run only some methods and compare them with the saved runs of the others,
add for example: --methods split
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from eval.report import Run, in_group
from eval.run_eval import METHODS, RESULTS, model_failures, run_cases
from eval.scoring import MEANINGS, Outcome, Result

SAVED = RESULTS / "methods"


def comparison(runs: list[Run]) -> str:
    """Build a Markdown report. Each run covers the same cases with one method."""
    if len({tuple(result.case.id for result in run.results) for run in runs}) > 1:
        raise ValueError("The runs cover different cases. Run every method again.")
    methods = list(dict.fromkeys(run.method for run in runs))
    by_method = [[run for run in runs if run.method == method] for method in methods]
    header = "| | " + " | ".join(f"`{method}`" for method in methods) + " |"
    divider = "|---|" + "---|" * len(methods)

    counts = ", ".join(f"{m} {len(r)}" for m, r in zip(methods, by_method, strict=True))
    sections = [
        "# Method comparison",
        f"Runbooks {runs[0].runbooks}, runs per method: {counts}. Numbers are averages "
        "per run, with the range in parentheses if the runs differed.",
    ]
    for group, meaning in [
        ("test", "harness and split were designed after seeing mistakes here"),
        (
            "fresh",
            "added before harness was built, but split was designed after seeing mistakes here",
        ),
    ]:
        size = len(in_group(runs[0].results, group))
        rows = [header, divider, _row("**Correct**", by_method, group, Outcome.CORRECT)]
        rows += [_row(str(outcome), by_method, group, outcome) for outcome in MEANINGS]
        sections += [f"## {group.capitalize()} group: {size} cases", f"({meaning})"]
        sections.append("\n".join(rows))

    rows = ["| Case | Expected | " + " | ".join(f"`{m}`" for m in methods) + " |"]
    rows.append("|---|---|" + "---|" * len(methods))
    for index, first in enumerate(runs[0].results):
        answers = [[run.results[index] for run in method_runs] for method_runs in by_method]
        correct = [_count(results, Outcome.CORRECT) for results in answers]
        if len(set(correct)) > 1:
            case = first.case
            name = f"{case.id} (doubtful label)" if case.doubtful else case.id
            cells = " | ".join(_answers(results) for results in answers)
            rows.append(f"| {name}, {case.group} | {case.expected_decision} | {cells} |")
    sections += ["## Cases where the methods differ", "\n".join(rows)]
    return "\n\n".join(sections) + "\n"


def _count(results: list[Result], outcome: Outcome) -> int:
    return sum(result.outcome is outcome for result in results)


def _row(title: str, by_method: list[list[Run]], group: str, outcome: Outcome) -> str:
    cells = []
    for runs in by_method:
        counts = [_count(in_group(run.results, group), outcome) for run in runs]
        average = f"{sum(counts) / len(counts):.1f}".removesuffix(".0")
        spread = f" ({min(counts)}-{max(counts)})" if min(counts) != max(counts) else ""
        cells.append(average + spread)
    return f"| {title} | " + " | ".join(cells) + " |"


def _answers(results: list[Result]) -> str:
    """For example: "human_review x2, action RB-006 x1"."""
    counts = Counter(" ".join(filter(None, [r.decision, r.runbook])) for r in results)
    return ", ".join(f"{answer} x{count}" for answer, count in counts.most_common())


def _saved_runs(runbooks: str) -> list[Run]:
    return [
        Run.model_validate_json(path.read_text(encoding="utf-8"))
        for method in METHODS
        for path in sorted(SAVED.glob(f"{runbooks}-{method}-*.json"))
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runbooks", type=Path, required=True, help="e.g. runbooks/v1")
    parser.add_argument("--methods", nargs="+", choices=METHODS, default=METHODS)
    parser.add_argument("--runs", type=int, default=1, help="runs per method")
    args = parser.parse_args()

    failures = 0
    for number in range(1, args.runs + 1):
        for method in args.methods:
            print(f"Run {number} of {args.runs}, method {method}", flush=True)
            run = run_cases(args.runbooks, method)
            failures += model_failures(run)
            path = SAVED / f"{run.runbooks}-{method}-{number}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")

    report = RESULTS / f"{args.runbooks.name}-methods.md"
    report.write_text(comparison(_saved_runs(args.runbooks.name)), encoding="utf-8")
    print(f"\nReport: {report}")

    if failures:
        print(f"The model failed on {failures} cases, so this comparison cannot be trusted.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
