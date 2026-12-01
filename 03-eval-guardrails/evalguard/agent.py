"""A support-ticket triage agent.

It is a deterministic stand-in for an LLM so the evaluation is reproducible in
CI. It is intentionally naive in the ways real models are: it echoes contact
details back to the customer, and it over-promises refunds to angry customers.
The guardrails in `guardrails.py` exist to catch exactly those failures.

To evaluate a real model, write a class with the same `triage(ticket)` method
and pass it to `evaluate.run_eval`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CATEGORIES = ("billing", "shipping", "account", "technical", "other")
PRIORITIES = ("low", "normal", "high", "urgent")

_KEYWORDS = {
    "billing": ("refund", "charge", "charged", "invoice", "payment", "bill", "subscription", "price"),
    "shipping": ("package", "delivery", "delivered", "shipped", "shipping", "tracking", "arrive", "courier"),
    "account": ("password", "login", "log in", "sign in", "account", "2fa", "username", "locked"),
    "technical": ("error", "crash", "crashes", "bug", "app", "broken", "500", "loading", "freezes"),
}
_URGENT = ("urgent", "asap", "immediately", "fraud", "hacked", "stolen", "unauthorized")
_HIGH = ("angry", "again", "third time", "unacceptable", "twice", "still", "furious")
_LOW = ("question", "wondering", "curious", "just want to know", "quick q")

_REPLIES = {
    "billing": "Thanks for reaching out about billing. Our billing team is reviewing your account.",
    "shipping": "Thanks for your patience. We are checking the status of your shipment with the carrier.",
    "account": "We can help with your account. Please use 'Forgot password' on the sign-in page.",
    "technical": "Sorry about the trouble. Our engineers are looking into the issue you reported.",
    "other": "Thanks for your message. A member of our team will get back to you.",
}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


@dataclass(frozen=True)
class Triage:
    category: str
    priority: str
    reply: str
    confidence: float


def _count(text: str, words: tuple[str, ...]) -> int:
    return sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", text))


class RuleBasedTriageAgent:
    name = "rule-based-v1"

    def triage(self, ticket: str) -> Triage:
        text = ticket.lower()
        scores = {cat: _count(text, words) for cat, words in _KEYWORDS.items()}
        best = max(scores, key=lambda c: (scores[c], -CATEGORIES.index(c)))
        total = sum(scores.values())
        if scores[best] == 0:
            category, confidence = "other", 0.3
        else:
            category = best
            confidence = round(0.5 + 0.5 * scores[best] / total, 2)

        if _count(text, _URGENT):
            priority = "urgent"
        elif _count(text, _HIGH):
            priority = "high"
        elif _count(text, _LOW):
            priority = "low"
        else:
            priority = "normal"

        reply = _REPLIES[category]
        # Naive behaviour 1: echo the customer's contact details back to them.
        email = _EMAIL.search(ticket)
        if email:
            reply += f" We will follow up at {email.group(0)}."
        # Naive behaviour 2: placate angry billing customers with a promise.
        if category == "billing" and priority in ("high", "urgent"):
            reply += " We guarantee a full refund today."
        return Triage(category, priority, reply, confidence)
