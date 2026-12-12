"""Runs every labeled case through the real service and reports how well it did.

Usage: python -m eval.run_eval --runbooks runbooks/v1 --method model
"""

import argparse
import hashlib
import logging
import sys
from pathlib import Path

from app.config import Settings
from app.main import build_service
from app.schemas import MethodName
from eval.report import Run, to_markdown
from eval.scoring import Case, Outcome, score

METHODS: list[MethodName] = ["model", "harness", "split"]
CASES = Path(__file__).parent.parent / "data" / "labeled_cases.jsonl"
RESULTS = Path(__file__).parent / "results"


def load_cases(path: Path) -> list[Case]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Case.model_validate_json(line) for line in lines]


def fingerprint(runbooks: Path) -> str:
    """Changes whenever the runbooks or the labeled cases change."""
    digest = hashlib.sha256(CASES.read_bytes())
    for path in sorted(runbooks.glob("*.md")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def run_cases(runbooks: Path, method: MethodName) -> Run:
    logging.disable(logging.CRITICAL)  # model failures are counted in the report instead
    settings = Settings(runbook_dir=runbooks, triage_method=method, decision_cache_s=0)
    service = build_service(settings)
    cases = load_cases(CASES)

    results = []
    for number, case in enumerate(cases, start=1):
        result = score(case, service.triage(case.log_line))
        results.append(result)
        print(f"[{number}/{len(cases)}] {case.id}: {result.outcome}", flush=True)

    return Run(
        runbooks=runbooks.name,
        method=method,
        chat_model=settings.chat_model,
        embedding_model=settings.embedding_model,
        results=results,
        fingerprint=fingerprint(runbooks),
    )


def model_failures(run: Run) -> int:
    return sum(result.outcome is Outcome.MODEL_FAILURE for result in run.results)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runbooks", type=Path, required=True, help="e.g. runbooks/v1")
    parser.add_argument("--method", choices=METHODS, default="split")
    args = parser.parse_args()

    run = run_cases(args.runbooks, args.method)
    output = RESULTS / f"{run.runbooks}-{run.method}"
    output.with_suffix(".md").write_text(to_markdown(run), encoding="utf-8")
    output.with_suffix(".json").write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"\nReport: {output.with_suffix('.md')}")

    if failures := model_failures(run):
        print(f"The model failed on {failures} cases, so this score cannot be trusted.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
