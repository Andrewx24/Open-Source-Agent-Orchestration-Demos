"""The supervisor: routes work between specialists and owns all state merges.

Control flow is a small state machine, the same shape a LangGraph graph with a
conditional edge would have:

    supervisor --(needs facts)--> researcher --> supervisor
    supervisor --(needs draft)--> writer     --> supervisor
    supervisor --(draft verified)--> finish

Reliability properties this demonstrates:
  * Routing is a pure function of state (`route`), so it is unit-testable.
  * Every handoff is recorded with a reason.
  * A step budget stops runaway loops.
  * The supervisor verifies the writer's citations against facts in state
    before accepting the answer. Specialists cannot mark the run as done.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Protocol

from .agents import ResearcherAgent, WriterAgent
from .state import Handoff, HandoffState, Route, StateUpdate


class Agent(Protocol):
    name: str

    def run(self, state: HandoffState) -> StateUpdate: ...


def verify_draft(state: HandoffState) -> list[str]:
    """Return problems with the current draft; an empty list means it is accepted."""
    problems: list[str] = []
    if not state.draft:
        problems.append("no draft")
        return problems
    known = {f.source_id for f in state.facts}
    unknown = [s for s in state.cited_sources if s not in known]
    if unknown:
        problems.append(f"cites sources not in state: {unknown}")
    if state.facts and not state.cited_sources:
        problems.append("facts were available but none were cited")
    return problems


def route(state: HandoffState, research_rounds: int) -> tuple[Route, str]:
    """Decide the next node. Pure function of state, so it is easy to test."""
    if not state.facts and research_rounds == 0:
        return "researcher", "no facts yet; gather evidence first"
    if state.draft is None:
        return "writer", "evidence gathered; draft an answer"
    problems = verify_draft(state)
    if problems:
        return "writer", "draft rejected: " + "; ".join(problems)
    return "finish", "draft verified against facts in state"


class Supervisor:
    def __init__(
        self,
        researcher: Agent | None = None,
        writer: Agent | None = None,
        max_steps: int = 6,
    ):
        self.agents: dict[str, Agent] = {
            "researcher": researcher or ResearcherAgent(),
            "writer": writer or WriterAgent(),
        }
        self.max_steps = max_steps

    def run(self, question: str, on_event=None) -> HandoffState:
        state = HandoffState(question=question)
        research_rounds = 0
        emit = on_event or (lambda kind, payload: None)

        while state.step < self.max_steps:
            next_node, reason = route(state, research_rounds)
            state = replace(
                state,
                step=state.step + 1,
                handoffs=state.handoffs
                + (Handoff(state.step + 1, "supervisor", next_node, reason),),
            )
            emit("handoff", state.handoffs[-1])

            if next_node == "finish":
                return replace(state, status="done")

            update = self.agents[next_node].run(state)
            if update.agent != next_node:
                raise RuntimeError(
                    f"agent {next_node!r} returned an update labelled {update.agent!r}"
                )
            if next_node == "researcher":
                research_rounds += 1
            state = state.apply(update)
            if next_node == "writer":
                # A fresh draft invalidates earlier review notes.
                problems = verify_draft(state)
                state = replace(state, review_notes=tuple(problems))
            emit("update", update)

        return replace(
            state,
            status="failed",
            review_notes=state.review_notes + (f"step budget of {self.max_steps} exhausted",),
        )
