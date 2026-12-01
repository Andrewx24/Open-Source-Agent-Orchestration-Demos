"""The supervisor: decomposes the request, routes subtasks, owns all state merges.

Control flow is a small state machine, the same shape a LangGraph graph with a
conditional edge out of a supervisor node would have:

    decompose -> for each subtask:
                   researcher -> writer -> accept   (writer again if rejected)
              -> finish (combine the accepted answers)

Reliability properties this demonstrates:
  * Decomposition is explicit: the subtasks are in state and in the trace.
  * Routing is a pure function of state (`route`), so it is unit-testable.
  * Specialists see one subtask, not the whole request, and every handoff is
    recorded with the subtask id and a reason.
  * The supervisor verifies each draft's citations against that subtask's
    facts before accepting it. Specialists cannot accept their own work.
  * A step budget stops runaway loops.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Callable, Protocol

from .agents import ResearcherAgent, WriterAgent
from .state import Handoff, HandoffState, Route, StateUpdate, Subtask

MAX_SUBTASKS = 4

_QUESTION_START = r"(?:how|what|when|where|why|which|who|can|could|do|does|is|are|will|should)\b"


class Agent(Protocol):
    name: str

    def run(self, subtask: Subtask) -> StateUpdate: ...


def decompose(request: str) -> list[str]:
    """Split a request into independent questions.

    A deterministic stand-in for an LLM planning step. It splits on sentence
    ends, and on "and" / "also" when what follows starts a new question.
    """
    parts: list[str] = []
    for sentence in re.split(r"(?<=[?.!;])\s+", request.strip()):
        pieces = re.split(rf"\s*,?\s+(?:and also|and|also)\s+(?={_QUESTION_START})", sentence, flags=re.IGNORECASE)
        for piece in pieces:
            piece = re.sub(r"^(?:and|also|plus)\b,?\s*", "", piece.strip(" ;"), flags=re.IGNORECASE)
            if piece:
                piece = piece[0].upper() + piece[1:]
                if not piece.endswith(("?", ".", "!")):
                    piece += "?"
                if piece.lower() not in (p.lower() for p in parts):
                    parts.append(piece)
    return parts or [request.strip()]


def verify_draft(subtask: Subtask) -> list[str]:
    """Return problems with the subtask's draft; an empty list means it is accepted."""
    if not subtask.draft:
        return ["no draft"]
    problems: list[str] = []
    known = {f.source_id for f in subtask.facts}
    unknown = [s for s in subtask.cited_sources if s not in known]
    if unknown:
        problems.append(f"cites sources not in state: {unknown}")
    if subtask.facts and not subtask.cited_sources:
        problems.append("facts were available but none were cited")
    return problems


def route(state: HandoffState) -> tuple[Route, str | None, str]:
    """Decide the next node and subtask. A pure function of state."""
    if not state.decomposed:
        return "decompose", None, "split the request into subtasks"
    for st in state.subtasks:
        if st.done:
            continue
        if not st.researched:
            return "researcher", st.id, "no facts yet; gather evidence first"
        if st.draft is None:
            return "writer", st.id, "evidence gathered; draft an answer"
        problems = verify_draft(st)
        if problems:
            return "writer", st.id, "draft rejected: " + "; ".join(problems)
        return "accept", st.id, "draft verified against this subtask's facts"
    return "finish", None, f"all {len(state.subtasks)} subtask(s) accepted; combine answers"


def combine(subtasks: tuple[Subtask, ...]) -> str:
    if len(subtasks) == 1:
        return subtasks[0].draft or ""
    return "\n".join(f"{i}. {st.question} {st.draft}" for i, st in enumerate(subtasks, 1))


class Supervisor:
    def __init__(
        self,
        researcher: Agent | None = None,
        writer: Agent | None = None,
        max_steps: int = 20,
        max_subtasks: int = MAX_SUBTASKS,
    ):
        self.agents: dict[str, Agent] = {
            "researcher": researcher or ResearcherAgent(),
            "writer": writer or WriterAgent(),
        }
        self.max_steps = max_steps
        self.max_subtasks = max_subtasks

    def run(
        self, request: str, on_event: Callable[[str, object], None] | None = None
    ) -> HandoffState:
        state = HandoffState(request=request)
        emit = on_event or (lambda kind, payload: None)

        while state.step < self.max_steps:
            node, subtask_id, reason = route(state)
            handoff = Handoff(state.step + 1, node, subtask_id, reason)
            state = replace(state, step=handoff.step, handoffs=state.handoffs + (handoff,))
            emit("handoff", handoff)

            if node == "decompose":
                questions = decompose(state.request)
                kept, dropped = questions[: self.max_subtasks], questions[self.max_subtasks :]
                subtasks = tuple(Subtask(f"st-{i}", q) for i, q in enumerate(kept, 1))
                notes = (f"dropped {len(dropped)} subtask(s) over the limit of {self.max_subtasks}: {dropped}",) if dropped else ()
                state = replace(state, subtasks=subtasks, decomposed=True, review_notes=state.review_notes + notes)
                emit("subtasks", subtasks)
            elif node == "accept":
                state = state.with_subtask(replace(state.subtask(subtask_id), done=True))
            elif node == "finish":
                return replace(state, status="done", answer=combine(state.subtasks))
            else:
                update = self.agents[node].run(state.subtask(subtask_id))
                if update.agent != node or update.subtask_id != subtask_id:
                    raise RuntimeError(
                        f"{node!r} was handed {subtask_id!r} but returned an update "
                        f"from {update.agent!r} for {update.subtask_id!r}"
                    )
                state = state.apply(update)
                if node == "writer":
                    problems = verify_draft(state.subtask(subtask_id))
                    state = replace(
                        state,
                        review_notes=state.review_notes + tuple(f"{subtask_id}: {p}" for p in problems),
                    )
                emit("update", update)

        return replace(
            state,
            status="failed",
            review_notes=state.review_notes + (f"step budget of {self.max_steps} exhausted",),
        )
