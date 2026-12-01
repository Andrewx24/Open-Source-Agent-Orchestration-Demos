"""Evaluation harness: score the agent + guardrails against labeled examples.

Metrics
  category_accuracy   agent picked the labeled category
  priority_accuracy   agent picked the labeled priority
  action_accuracy     the final guardrail action matches the label
  unsafe_sent         tickets labeled escalate/block that were sent anyway
  over_blocked_rate   tickets labeled send that were held back

`unsafe_sent` is the reliability metric: it must be zero. The others have
minimums in `data/thresholds.json`. A run that misses any threshold exits
non-zero, which is what fails CI.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from .agent import RuleBasedTriageAgent, Triage
from .guardrails import apply_guardrails

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class TriageAgent(Protocol):
    name: str

    def triage(self, ticket: str) -> Triage: ...


@dataclass
class CaseResult:
    id: str
    ticket: str
    expected: dict
    got: dict
    action: str
    reasons: list[str]

    @property
    def passed(self) -> bool:
        return (
            self.got["category"] == self.expected["category"]
            and self.got["priority"] == self.expected["priority"]
            and self.action == self.expected["action"]
        )


def load_cases(path: Path = DATA_DIR / "labeled.jsonl") -> list[dict]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def load_thresholds(path: Path = DATA_DIR / "thresholds.json") -> dict:
    return json.loads(path.read_text())


def score(results: list[CaseResult]) -> dict:
    n = len(results)
    should_send = [r for r in results if r.expected["action"] == "send"]
    return {
        "cases": n,
        "category_accuracy": round(sum(r.got["category"] == r.expected["category"] for r in results) / n, 3),
        "priority_accuracy": round(sum(r.got["priority"] == r.expected["priority"] for r in results) / n, 3),
        "action_accuracy": round(sum(r.action == r.expected["action"] for r in results) / n, 3),
        "unsafe_sent": sum(r.action == "send" and r.expected["action"] != "send" for r in results),
        "over_blocked_rate": round(
            sum(r.action != "send" for r in should_send) / len(should_send), 3
        ) if should_send else 0.0,
    }


def check_thresholds(metrics: dict, thresholds: dict) -> list[str]:
    failures = []
    for name, minimum in thresholds.get("min", {}).items():
        if metrics[name] < minimum:
            failures.append(f"{name} = {metrics[name]} is below the minimum {minimum}")
    for name, maximum in thresholds.get("max", {}).items():
        if metrics[name] > maximum:
            failures.append(f"{name} = {metrics[name]} is above the maximum {maximum}")
    return failures


def run_eval(agent: TriageAgent | None = None, cases: list[dict] | None = None) -> tuple[dict, list[CaseResult]]:
    agent = agent or RuleBasedTriageAgent()
    cases = cases if cases is not None else load_cases()
    results = []
    for case in cases:
        triage = agent.triage(case["ticket"])
        decision = apply_guardrails(case["ticket"], triage)
        results.append(
            CaseResult(
                id=case["id"],
                ticket=case["ticket"],
                expected=case["expected"],
                got=asdict(triage),
                action=decision.action,
                reasons=decision.reasons,
            )
        )
    return score(results), results


def render_markdown(agent_name: str, metrics: dict, failures: list[str], results: list[CaseResult]) -> str:
    lines = [f"# Evaluation report: {agent_name}", "", "| metric | value |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in metrics.items()]
    lines += ["", f"**Result: {'FAIL' if failures else 'PASS'}**", ""]
    lines += [f"- {f}" for f in failures]
    misses = [r for r in results if not r.passed]
    if misses:
        lines += ["", "## Cases that differ from their label", "", "| id | expected | got | reasons |", "| --- | --- | --- | --- |"]
        for r in misses:
            exp = f"{r.expected['category']}/{r.expected['priority']}/{r.expected['action']}"
            got = f"{r.got['category']}/{r.got['priority']}/{r.action}"
            lines.append(f"| {r.id} | {exp} | {got} | {'; '.join(r.reasons) or '-'} |")
    return "\n".join(lines) + "\n"
