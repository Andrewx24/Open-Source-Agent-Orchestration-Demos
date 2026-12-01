"""Supervisor + two specialists with explicit state handoff."""

from .agents import ResearcherAgent, WriterAgent
from .state import Fact, Handoff, HandoffState, StateUpdate
from .supervisor import Supervisor, route, verify_draft

__all__ = [
    "Fact",
    "Handoff",
    "HandoffState",
    "ResearcherAgent",
    "StateUpdate",
    "Supervisor",
    "WriterAgent",
    "route",
    "verify_draft",
]
