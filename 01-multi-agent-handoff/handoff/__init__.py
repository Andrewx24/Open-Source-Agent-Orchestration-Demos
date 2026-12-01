"""Supervisor + two specialists with explicit state handoff."""

from .agents import ResearcherAgent, WriterAgent
from .state import Fact, Handoff, HandoffState, StateUpdate, Subtask
from .supervisor import Supervisor, decompose, route, verify_draft

__all__ = [
    "Fact",
    "Handoff",
    "HandoffState",
    "ResearcherAgent",
    "StateUpdate",
    "Subtask",
    "Supervisor",
    "WriterAgent",
    "decompose",
    "route",
    "verify_draft",
]
