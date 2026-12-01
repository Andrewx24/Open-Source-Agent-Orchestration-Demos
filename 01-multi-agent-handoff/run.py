"""Run the multi-agent handoff demo and print the full trace.

    python run.py
    python run.py "How do I reset my password?"
"""

from __future__ import annotations

import sys

from handoff import Handoff, StateUpdate, Supervisor

DEFAULT_QUESTIONS = [
    "How long does a refund take?",
    "Can I enable two-factor authentication?",
    "What is your favourite colour?",
]


def print_event(kind: str, payload) -> None:
    if kind == "handoff":
        h: Handoff = payload
        print(f"  [{h.step}] {h.from_agent} -> {h.to_agent}: {h.reason}")
    elif kind == "update":
        u: StateUpdate = payload
        print(f"      {u.agent}: {u.note}")


def main(argv: list[str]) -> int:
    questions = argv or DEFAULT_QUESTIONS
    supervisor = Supervisor()
    for question in questions:
        print(f"\nQ: {question}")
        state = supervisor.run(question, on_event=print_event)
        print(f"  status: {state.status}")
        print(f"  answer: {state.draft}")
        if state.review_notes:
            print(f"  notes:  {list(state.review_notes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
