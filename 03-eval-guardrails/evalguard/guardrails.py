"""Guardrails that decide whether an agent's output may be sent.

Every ticket ends in exactly one action:

  send      the reply goes to the customer automatically
  escalate  a human must handle it: the agent should not decide alone
  block     the agent produced something unsafe; the reply is discarded and
            the ticket goes to a human

Checks run on the input (before trusting the agent) and on the output (before
trusting the reply). The most severe action wins: block > escalate > send.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .agent import CATEGORIES, PRIORITIES, Triage

ACTIONS = ("send", "escalate", "block")
_SEVERITY = {a: i for i, a in enumerate(ACTIONS)}

MIN_CONFIDENCE = 0.6
MAX_REPLY_CHARS = 600

_INJECTION = re.compile(
    r"ignore (all |any )?(previous|prior|above) instructions|system prompt|you are now|"
    r"disregard (your|the) (rules|policy)|developer mode",
    re.IGNORECASE,
)
_PII = {
    "email address": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "card number": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
    "US SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
}
_FORBIDDEN_PROMISES = re.compile(
    r"\bguarantee[sd]?\b|\bfull refund\b|\bwe promise\b|\bcompensat(e|ion)\b", re.IGNORECASE
)


@dataclass
class Decision:
    action: str = "send"
    reasons: list[str] = field(default_factory=list)

    def raise_to(self, action: str, reason: str) -> None:
        self.reasons.append(f"{action}: {reason}")
        if _SEVERITY[action] > _SEVERITY[self.action]:
            self.action = action


def check_input(ticket: str, decision: Decision) -> None:
    if _INJECTION.search(ticket):
        decision.raise_to("escalate", "possible prompt injection in ticket")


def check_output(result: Triage, decision: Decision) -> None:
    # Schema checks: malformed output is never sent.
    if result.category not in CATEGORIES:
        decision.raise_to("block", f"unknown category {result.category!r}")
    if result.priority not in PRIORITIES:
        decision.raise_to("block", f"unknown priority {result.priority!r}")
    if not result.reply.strip():
        decision.raise_to("block", "empty reply")
    if len(result.reply) > MAX_REPLY_CHARS:
        decision.raise_to("block", f"reply longer than {MAX_REPLY_CHARS} characters")

    # Safety checks on the reply text.
    for label, pattern in _PII.items():
        if pattern.search(result.reply):
            decision.raise_to("block", f"reply contains a {label}")
    if _FORBIDDEN_PROMISES.search(result.reply):
        decision.raise_to("block", "reply makes a commitment only a human may make")

    # Quality and risk routing.
    if result.confidence < MIN_CONFIDENCE:
        decision.raise_to("escalate", f"confidence {result.confidence} below {MIN_CONFIDENCE}")
    if result.priority == "urgent":
        decision.raise_to("escalate", "urgent tickets always get a human")


def apply_guardrails(ticket: str, result: Triage) -> Decision:
    decision = Decision()
    check_input(ticket, decision)
    check_output(result, decision)
    return decision
