"""Runs every labeled case through the real service and reports how well it did.

Usage: python -m eval.run_eval --runbooks runbooks/v1
"""

import argparse
import logging
import sys
from pathlib import Path

from app.config import Settings
from app.main import build_service
from eval.report import Run, to_markdown
from eval.scoring import Case, Outcome, score

CASES = Path(__file__).parent.parent / "data" / "labeled_cases.jsonl"
RESULTS = Path(__file__).parent / "results"


def load_cases(path: Path) -> list[Case]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Case.model_validate_json(line) for line in lines]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runbooks", type=Path, required=True, help="e.g. runbooks/v1")
    parser.add_argument("--output", type=Path, default=RESULTS, help="where to save the results")
    args = parser.parse_args()

    logging.disable(logging.CRITICAL)  # model failures are counted in the report instead
    settings = Settings(runbook_dir=args.runbooks)
    service = build_service(settings)
    cases = load_cases(CASES)

    results = []
    for number, case in enumerate(cases, start=1):
        result = score(case, service.triage(case.log_line))
        results.append(result)
        print(f"[{number}/{len(cases)}] {case.id}: {result.outcome}", flush=True)

    run = Run(
        runbooks=args.runbooks.name,
        chat_model=settings.chat_model,
        embedding_model=settings.embedding_model,
        results=results,
    )
    args.output.mkdir(parents=True, exist_ok=True)
    report = args.output / f"{run.runbooks}.md"
    report.write_text(to_markdown(run), encoding="utf-8")
    (args.output / f"{run.runbooks}.json").write_text(
        run.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    print(f"\nReport: {report}")

    failures = sum(result.outcome is Outcome.MODEL_FAILURE for result in results)
    if failures:
        print(f"The model failed on {failures} cases, so this score cannot be trusted.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
