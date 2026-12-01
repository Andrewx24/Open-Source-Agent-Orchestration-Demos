"""Two specialist agents.

They are deterministic stand-ins for LLM calls so the demo runs offline and the
tests are stable. Each one has a single `run(subtask) -> StateUpdate` method and
sees only the subtask it was handed, never the whole request. To use a real
model, replace the body of `run` and keep the signature. The orchestration code
does not change.
"""

from __future__ import annotations

import re

from .state import Fact, StateUpdate, Subtask

# A tiny knowledge base. In a real system this is a vector store or search API.
KNOWLEDGE_BASE: dict[str, str] = {
    "kb-refunds": "Refunds are issued to the original payment method within 5 business days.",
    "kb-refund-window": "Orders can be refunded within 30 days of delivery.",
    "kb-shipping": "Standard shipping takes 3 to 7 business days; express takes 1 to 2.",
    "kb-intl": "International orders ship to 40 countries and may incur customs fees.",
    "kb-password": "Passwords can be reset from the sign-in page using 'Forgot password'.",
    "kb-2fa": "Two-factor authentication can be enabled under Settings > Security.",
}

_STOPWORDS = {
    "a", "an", "the", "is", "are", "do", "does", "how", "what", "when", "can",
    "i", "my", "to", "of", "for", "in", "on", "and", "or", "it", "be", "long",
}


def _tokens(text: str) -> set[str]:
    words = {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOPWORDS}
    # Very small stemmer so "refunded" matches "refund".
    return {re.sub(r"(ed|ing|s)$", "", w) for w in words}


class ResearcherAgent:
    """Finds facts relevant to one subtask. Owns: `facts`."""

    name = "researcher"

    def __init__(self, knowledge_base: dict[str, str] | None = None, top_k: int = 2):
        self.kb = knowledge_base if knowledge_base is not None else KNOWLEDGE_BASE
        self.top_k = top_k

    def run(self, subtask: Subtask) -> StateUpdate:
        query = _tokens(subtask.question)
        known = {f.source_id for f in subtask.facts}
        scored = sorted(
            (
                (len(query & _tokens(text)), source_id, text)
                for source_id, text in self.kb.items()
                if source_id not in known
            ),
            key=lambda item: (-item[0], item[1]),
        )
        hits = tuple(Fact(sid, text) for score, sid, text in scored[: self.top_k] if score > 0)
        note = f"found {len(hits)} fact(s)" if hits else "no relevant facts found"
        return StateUpdate(agent="researcher", subtask_id=subtask.id, new_facts=hits, note=note)


class WriterAgent:
    """Drafts an answer to one subtask from its facts. Owns: `draft`, `cited_sources`."""

    name = "writer"

    def run(self, subtask: Subtask) -> StateUpdate:
        if not subtask.facts:
            return StateUpdate(
                agent="writer",
                subtask_id=subtask.id,
                draft="I could not find information about that. A human agent will follow up.",
                cited_sources=(),
                note="no facts available; wrote a fallback answer",
            )
        draft = " ".join(f"{fact.text} [{fact.source_id}]" for fact in subtask.facts)
        return StateUpdate(
            agent="writer",
            subtask_id=subtask.id,
            draft=draft,
            cited_sources=tuple(f.source_id for f in subtask.facts),
            note=f"drafted answer citing {len(subtask.facts)} source(s)",
        )
