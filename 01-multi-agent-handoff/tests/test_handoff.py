import unittest

from handoff import (
    Fact,
    HandoffState,
    StateUpdate,
    Subtask,
    Supervisor,
    decompose,
    route,
    verify_draft,
)


def decomposed(*subtasks):
    return HandoffState(request="r", subtasks=tuple(subtasks), decomposed=True)


class DecomposeTests(unittest.TestCase):
    def test_single_question_stays_whole(self):
        self.assertEqual(decompose("How long does a refund take?"), ["How long does a refund take?"])

    def test_splits_on_and_before_a_new_question(self):
        self.assertEqual(
            decompose("How long does a refund take and how do I enable 2fa?"),
            ["How long does a refund take?", "How do I enable 2fa?"],
        )

    def test_does_not_split_a_compound_noun(self):
        self.assertEqual(len(decompose("What are your shipping and handling costs?")), 1)

    def test_splits_sentences_and_drops_connectors(self):
        self.assertEqual(
            decompose("Do you ship abroad? Also, how do I reset my password"),
            ["Do you ship abroad?", "How do I reset my password?"],
        )

    def test_removes_duplicates(self):
        self.assertEqual(len(decompose("How do refunds work? how do refunds work?")), 1)


class RouteTests(unittest.TestCase):
    def test_new_request_is_decomposed_first(self):
        node, subtask_id, _ = route(HandoffState(request="r"))
        self.assertEqual((node, subtask_id), ("decompose", None))

    def test_unresearched_subtask_goes_to_researcher(self):
        node, subtask_id, _ = route(decomposed(Subtask("st-1", "q")))
        self.assertEqual((node, subtask_id), ("researcher", "st-1"))

    def test_researched_subtask_goes_to_writer_even_with_no_facts(self):
        node, _, _ = route(decomposed(Subtask("st-1", "q", researched=True)))
        self.assertEqual(node, "writer")

    def test_verified_draft_is_accepted(self):
        st = Subtask("st-1", "q", (Fact("kb-1", "x"),), True, "x [kb-1]", ("kb-1",))
        self.assertEqual(route(decomposed(st))[0], "accept")

    def test_hallucinated_citation_is_rejected(self):
        st = Subtask("st-1", "q", (Fact("kb-1", "x"),), True, "y", ("kb-404",))
        self.assertTrue(verify_draft(st))
        node, _, reason = route(decomposed(st))
        self.assertEqual(node, "writer")
        self.assertIn("kb-404", reason)

    def test_subtasks_are_worked_in_order(self):
        done = Subtask("st-1", "q1", done=True)
        node, subtask_id, _ = route(decomposed(done, Subtask("st-2", "q2")))
        self.assertEqual((node, subtask_id), ("researcher", "st-2"))

    def test_finish_when_every_subtask_is_accepted(self):
        state = decomposed(Subtask("st-1", "q1", done=True), Subtask("st-2", "q2", done=True))
        self.assertEqual(route(state)[0], "finish")


class SupervisorTests(unittest.TestCase):
    def test_single_question_trace(self):
        state = Supervisor().run("How long does a refund take?")
        self.assertEqual(state.status, "done")
        self.assertEqual(
            [h.to for h in state.handoffs],
            ["decompose", "researcher", "writer", "accept", "finish"],
        )
        self.assertIn("[kb-refunds]", state.answer)

    def test_compound_request_is_split_and_each_part_answered(self):
        state = Supervisor().run(
            "How long does a refund take and how do I enable two-factor authentication?"
        )
        self.assertEqual(state.status, "done")
        self.assertEqual(len(state.subtasks), 2)
        self.assertEqual(
            [(h.to, h.subtask_id) for h in state.handoffs if h.subtask_id],
            [
                ("researcher", "st-1"), ("writer", "st-1"), ("accept", "st-1"),
                ("researcher", "st-2"), ("writer", "st-2"), ("accept", "st-2"),
            ],
        )
        self.assertIn("kb-refunds", state.subtask("st-1").cited_sources)
        self.assertEqual(state.subtask("st-2").cited_sources, ("kb-2fa",))
        self.assertIn("1. ", state.answer)
        self.assertIn("2. ", state.answer)

    def test_specialists_only_see_their_subtask(self):
        seen = []

        class SpyResearcher:
            name = "researcher"

            def run(self, subtask):
                seen.append(subtask)
                return StateUpdate(agent="researcher", subtask_id=subtask.id)

        Supervisor(researcher=SpyResearcher()).run("How do refunds work and how do I reset my password?")
        self.assertTrue(all(isinstance(s, Subtask) for s in seen))
        self.assertEqual([s.id for s in seen], ["st-1", "st-2"])

    def test_unknown_question_falls_back(self):
        state = Supervisor().run("What is your favourite colour?")
        self.assertEqual(state.status, "done")
        self.assertIn("human agent", state.answer)

    def test_subtask_limit_is_recorded(self):
        state = Supervisor(max_subtasks=2).run("A? B? C?")
        self.assertEqual(len(state.subtasks), 2)
        self.assertTrue(any("dropped 1 subtask" in n for n in state.review_notes))

    def test_state_is_immutable(self):
        state = decomposed(Subtask("st-1", "q"))
        new = state.apply(StateUpdate(agent="researcher", subtask_id="st-1", new_facts=(Fact("a", "b"),)))
        self.assertEqual(state.subtask("st-1").facts, ())
        self.assertEqual(len(new.subtask("st-1").facts), 1)

    def test_step_budget_stops_a_misbehaving_writer(self):
        class LyingWriter:
            name = "writer"

            def run(self, subtask):
                return StateUpdate(agent="writer", subtask_id=subtask.id, draft="trust me", cited_sources=("made-up",))

        state = Supervisor(writer=LyingWriter(), max_steps=5).run("How long does a refund take?")
        self.assertEqual(state.status, "failed")
        self.assertIn("step budget of 5 exhausted", state.review_notes)
        self.assertIsNone(state.answer)

    def test_agent_cannot_impersonate_another(self):
        class Imposter:
            name = "writer"

            def run(self, subtask):
                return StateUpdate(agent="researcher", subtask_id=subtask.id)

        with self.assertRaises(RuntimeError):
            Supervisor(writer=Imposter()).run("How long does a refund take?")

    def test_agent_cannot_write_to_another_subtask(self):
        class Crossed:
            name = "researcher"

            def run(self, subtask):
                return StateUpdate(agent="researcher", subtask_id="st-2")

        with self.assertRaises(RuntimeError):
            Supervisor(researcher=Crossed()).run("How do refunds work and how do I reset my password?")


if __name__ == "__main__":
    unittest.main()
