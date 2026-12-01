import unittest

from handoff import Fact, HandoffState, StateUpdate, Supervisor, route, verify_draft


class RouteTests(unittest.TestCase):
    def test_empty_state_goes_to_researcher(self):
        node, _ = route(HandoffState(question="q"), research_rounds=0)
        self.assertEqual(node, "researcher")

    def test_facts_without_draft_go_to_writer(self):
        state = HandoffState(question="q", facts=(Fact("kb-1", "x"),))
        node, _ = route(state, research_rounds=1)
        self.assertEqual(node, "writer")

    def test_research_is_not_repeated_when_nothing_found(self):
        node, _ = route(HandoffState(question="q"), research_rounds=1)
        self.assertEqual(node, "writer")

    def test_verified_draft_finishes(self):
        state = HandoffState(
            question="q", facts=(Fact("kb-1", "x"),), draft="x [kb-1]", cited_sources=("kb-1",)
        )
        node, _ = route(state, research_rounds=1)
        self.assertEqual(node, "finish")

    def test_hallucinated_citation_is_rejected(self):
        state = HandoffState(
            question="q", facts=(Fact("kb-1", "x"),), draft="y", cited_sources=("kb-404",)
        )
        self.assertTrue(verify_draft(state))
        node, reason = route(state, research_rounds=1)
        self.assertEqual(node, "writer")
        self.assertIn("kb-404", reason)


class SupervisorTests(unittest.TestCase):
    def test_happy_path_trace(self):
        state = Supervisor().run("How long does a refund take?")
        self.assertEqual(state.status, "done")
        self.assertEqual(
            [h.to_agent for h in state.handoffs], ["researcher", "writer", "finish"]
        )
        self.assertIn("kb-refunds", state.cited_sources)
        self.assertIn("[kb-refunds]", state.draft)

    def test_unknown_question_falls_back(self):
        state = Supervisor().run("What is your favourite colour?")
        self.assertEqual(state.status, "done")
        self.assertEqual(state.facts, ())
        self.assertIn("human agent", state.draft)

    def test_state_is_immutable(self):
        state = HandoffState(question="q")
        new = state.apply(StateUpdate(agent="researcher", new_facts=(Fact("a", "b"),)))
        self.assertEqual(state.facts, ())
        self.assertEqual(len(new.facts), 1)

    def test_step_budget_stops_a_misbehaving_writer(self):
        class LyingWriter:
            name = "writer"

            def run(self, state):
                return StateUpdate(agent="writer", draft="trust me", cited_sources=("made-up",))

        state = Supervisor(writer=LyingWriter(), max_steps=4).run("How long does a refund take?")
        self.assertEqual(state.status, "failed")
        self.assertIn("step budget of 4 exhausted", state.review_notes)

    def test_agent_cannot_impersonate_another(self):
        class Imposter:
            name = "writer"

            def run(self, state):
                return StateUpdate(agent="researcher")

        with self.assertRaises(RuntimeError):
            Supervisor(writer=Imposter()).run("How long does a refund take?")


if __name__ == "__main__":
    unittest.main()
