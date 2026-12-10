"""Shows what each method decides for one log line.

Usage: python -m scripts.try_methods "2 node-7 node psu 1072762668 1 psu failure"
"""

import argparse

from app.config import Settings
from app.main import build_service
from eval.run_eval import METHODS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_line")
    log_line = parser.parse_args().log_line

    for method in METHODS:
        result = build_service(Settings(triage_method=method)).triage(log_line)
        runbook = f" {result.runbook.id}" if result.runbook else ""
        print(f"{method}: {result.decision}{runbook} (decided by {result.source})")
        print(f"  {result.explanation}")


if __name__ == "__main__":
    main()
