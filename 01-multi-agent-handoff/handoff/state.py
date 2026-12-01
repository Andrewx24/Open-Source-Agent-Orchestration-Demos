"""Explicit, typed state that is handed between agents.

The whole point of this demo: agents never share hidden memory. Everything an
agent knows arrives in a `HandoffState`, and everything it produces leaves as a
`StateUpdate`. The supervisor is the only component that merges updates into
state, so every transition is visible in the trace.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

AgentName = Literal["researcher", "writer"]
Route = Literal["researcher", "writer", "finish"]


@dataclass(frozen=True)
class Fact:
    """A single retrieved fact, with the id of the source it came from."""

    source_id: str
    text: str


@dataclass(frozen=True)
class Handoff:
    """One recorded transfer of control: who, to whom, and why."""

    step: int
    from_agent: str
    to_agent: str
    reason: str


@dataclass(frozen=True)
class HandoffState:
    """The complete, immutable state passed between supervisor and specialists."""

    question: str
    facts: tuple[Fact, ...] = ()
    draft: str | None = None
    cited_sources: tuple[str, ...] = ()
    review_notes: tuple[str, ...] = ()
    handoffs: tuple[Handoff, ...] = ()
    step: int = 0
    status: Literal["running", "done", "failed"] = "running"

    def apply(self, update: "StateUpdate") -> "HandoffState":
        """Return a new state with the update merged in. State is never mutated."""
        return replace(
            self,
            facts=self.facts + update.new_facts,
            draft=update.draft if update.draft is not None else self.draft,
            cited_sources=(
                update.cited_sources
                if update.cited_sources is not None
                else self.cited_sources
            ),
        )


@dataclass(frozen=True)
class StateUpdate:
    """What a specialist returns. It may only touch the fields it owns."""

    agent: AgentName
    new_facts: tuple[Fact, ...] = ()
    draft: str | None = None
    cited_sources: tuple[str, ...] | None = None
    note: str = ""
