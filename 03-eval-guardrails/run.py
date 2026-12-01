"""Run the evaluation and exit non-zero if any threshold is missed.

    python run.py                    # print the report
    python run.py --report out.md    # also write it to a file (CI uploads this)
    python run.py --json out.json    # machine-readable metrics and per-case results
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from evalguard.agent import RuleBasedTriageAgent
from evalguard.evaluate import check_thresholds, load_thresholds, render_markdown, run_eval


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", type=Path, help="write the Markdown report here")
    parser.add_argument("--json", type=Path, help="write metrics and per-case results here")
    args = parser.parse_args(argv)

    agent = RuleBasedTriageAgent()
    metrics, results = run_eval(agent)
    failures = check_thresholds(metrics, load_thresholds())
    report = render_markdown(agent.name, metrics, failures, results)
    print(report)

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "agent": agent.name,
            "metrics": metrics,
            "failures": failures,
            "cases": [{**asdict(r), "passed": r.passed} for r in results],
        }
        args.json.write_text(json.dumps(payload, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
