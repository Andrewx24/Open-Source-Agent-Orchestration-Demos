"""Run the multi-agent handoff demo and print the full trace.

    python run.py
    python run.py "How do I reset my password and how long does shipping take?"
"""

from __future__ import annotations

import sys

from handoff import Handoff, StateUpdate, Supervisor

DEFAULT_REQUESTS = [
    "How long does a refund take and how do I enable two-factor authentication?",
    "Do you ship internationally? Also, what is your favourite colour?",
]


def print_event(kind: str, payload) -> None:
    if kind == "handoff":
        h: Handoff = payload
        target = f"{h.to} ({h.subtask_id})" if h.subtask_id else h.to
        print(f"  [{h.step:>2}] supervisor -> {target}: {h.reason}")
    elif kind == "subtasks":
        for st in payload:
            print(f"         {st.id}: {st.question}")
    elif kind == "update":
        u: StateUpdate = payload
        print(f"         {u.agent}: {u.note}")


def main(argv: list[str]) -> int:
    requests = argv or DEFAULT_REQUESTS
    supervisor = Supervisor()
    for request in requests:
        print(f"\nRequest: {request}")
        state = supervisor.run(request, on_event=print_event)
        print(f"  status: {state.status}")
        print("  answer:")
        for line in (state.answer or "").splitlines():
            print(f"    {line}")
        if state.review_notes:
            print(f"  notes:  {list(state.review_notes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
