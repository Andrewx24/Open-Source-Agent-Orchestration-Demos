"""Explicit, typed state that is handed between agents.

The whole point of this demo: agents never share hidden memory. The supervisor
owns one `HandoffState` for the whole request. It splits the request into
`Subtask`s and hands a specialist exactly one subtask at a time. The specialist
returns a `StateUpdate` for that subtask, and only the supervisor merges it
back. Every transition is recorded as a `Handoff`, so the trace shows who did
what, for which subtask, and why.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

AgentName = Literal["researcher", "writer"]
Route = Literal["decompose", "researcher", "writer", "accept", "finish"]


@dataclass(frozen=True)
class Fact:
    """A single retrieved fact, with the id of the source it came from."""

    source_id: str
    text: str


@dataclass(frozen=True)
class Subtask:
    """One part of the request. This is all a specialist ever sees."""

    id: str
    question: str
    facts: tuple[Fact, ...] = ()
    researched: bool = False
    draft: str | None = None
    cited_sources: tuple[str, ...] = ()
    done: bool = False


@dataclass(frozen=True)
class Handoff:
    """One recorded transfer of control: to which node, for which subtask, and why."""

    step: int
    to: Route
    subtask_id: str | None
    reason: str


@dataclass(frozen=True)
class StateUpdate:
    """What a specialist returns. It may only touch the fields its role owns."""

    agent: AgentName
    subtask_id: str
    new_facts: tuple[Fact, ...] = ()
    draft: str | None = None
    cited_sources: tuple[str, ...] | None = None
    note: str = ""


@dataclass(frozen=True)
class HandoffState:
    """The complete, immutable state of one request."""

    request: str
    subtasks: tuple[Subtask, ...] = ()
    decomposed: bool = False
    handoffs: tuple[Handoff, ...] = ()
    review_notes: tuple[str, ...] = ()
    answer: str | None = None
    step: int = 0
    status: Literal["running", "done", "failed"] = "running"

    def subtask(self, subtask_id: str) -> Subtask:
        for st in self.subtasks:
            if st.id == subtask_id:
                return st
        raise KeyError(subtask_id)

    def with_subtask(self, updated: Subtask) -> "HandoffState":
        return replace(
            self,
            subtasks=tuple(updated if st.id == updated.id else st for st in self.subtasks),
        )

    def apply(self, update: StateUpdate) -> "HandoffState":
        """Return a new state with the update merged into its subtask. Never mutates."""
        st = self.subtask(update.subtask_id)
        if update.agent == "researcher":
            st = replace(st, facts=st.facts + update.new_facts, researched=True)
        elif update.agent == "writer":
            st = replace(
                st,
                draft=update.draft,
                cited_sources=update.cited_sources if update.cited_sources is not None else (),
            )
        return self.with_subtask(st)
