# Demo 1: Multi-agent handoff

A supervisor splits a customer request into subtasks. For each subtask it hands work to two specialists, a **researcher** and a **writer**, through one explicit, typed state object. When every part is answered, the supervisor combines the answers.

Part of [Open Source Agent Orchestration Demos](../README.md). See also: [Demo 2: MCP tool contracts](../02-mcp-tool-contracts/README.md) · [Demo 3: Evaluation + guardrails](../03-eval-guardrails/README.md)

## What this proves

- **Decomposition is explicit.** The supervisor's first step splits the request into subtasks. The subtasks live in state and appear in the trace, so you can see how the work was divided.
- **State is explicit and scoped.** Agents share no hidden memory. A specialist receives exactly one frozen `Subtask` and returns a `StateUpdate` for that subtask, touching only the fields its role owns.
- **Routing is a pure function.** `route(state)` picks the next agent and subtask from state alone, so every branch is unit-tested without running any agent.
- **Every handoff is recorded** with its subtask id and a reason, so a failed run can be explained from its trace.
- **The supervisor verifies before it accepts.** A draft that cites sources not in its subtask's facts goes back to the writer. A specialist cannot accept its own work, write to another subtask or pose as another agent.
- **Runaway work is bounded.** A step budget ends a looping run as `failed`, and a cap on subtasks is recorded in the trace when it applies.

## Run it

Needs Python 3.10 or newer. There are no dependencies.

```bash
python run.py
```

Ask your own question:

```bash
python run.py "How do I reset my password and how long does shipping take?"
```

Run the tests:

```bash
python -m unittest discover -s tests -v
```

Sample output:

```text
Request: How long does a refund take and how do I enable two-factor authentication?
  [ 1] supervisor -> decompose: split the request into subtasks
         st-1: How long does a refund take?
         st-2: How do I enable two-factor authentication?
  [ 2] supervisor -> researcher (st-1): no facts yet; gather evidence first
         researcher: found 2 fact(s)
  [ 3] supervisor -> writer (st-1): evidence gathered; draft an answer
         writer: drafted answer citing 2 source(s)
  [ 4] supervisor -> accept (st-1): draft verified against this subtask's facts
  [ 5] supervisor -> researcher (st-2): no facts yet; gather evidence first
         researcher: found 1 fact(s)
  [ 6] supervisor -> writer (st-2): evidence gathered; draft an answer
         writer: drafted answer citing 1 source(s)
  [ 7] supervisor -> accept (st-2): draft verified against this subtask's facts
  [ 8] supervisor -> finish: all 2 subtask(s) accepted; combine answers
  status: done
  answer:
    1. How long does a refund take? Orders can be refunded within 30 days of delivery. [kb-refund-window] ...
    2. How do I enable two-factor authentication? Two-factor authentication can be enabled under Settings > Security. [kb-2fa]
```

## Architecture

```mermaid
flowchart LR
    Q([request]) --> D[Supervisor: decompose<br/>request into subtasks]
    D --> S{Supervisor<br/>route&#40;state&#41;}
    S -- "subtask not researched" --> R[Researcher<br/>owns: facts]
    S -- "needs a draft, or draft rejected" --> W[Writer<br/>owns: draft, cited_sources]
    R -- "StateUpdate for that subtask" --> S
    W -- "StateUpdate for that subtask" --> S
    S -- "draft verified" --> A[accept subtask]
    A --> S
    S -- "all subtasks accepted" --> F([combine answers: done])
    S -- "step budget exhausted" --> X([failed])
```

| File | Role |
| --- | --- |
| [`handoff/state.py`](handoff/state.py) | `HandoffState`, `Subtask`, `StateUpdate`, `Handoff`: the contract between agents |
| [`handoff/supervisor.py`](handoff/supervisor.py) | `decompose`, `route`, `verify_draft` and the run loop |
| [`handoff/agents.py`](handoff/agents.py) | The two specialists: deterministic stand-ins for LLM calls |
| [`tests/test_handoff.py`](tests/test_handoff.py) | Decomposition, routing, verification, scoping, immutability and step-budget tests |

## The pattern

A **supervisor with specialists** splits a task into roles. Each role gets a narrow prompt and toolset, and one coordinator decides who acts next. This is the same shape as a LangGraph graph with a conditional edge out of a supervisor node. Here it is written in about 150 lines so that nothing is hidden by a framework.

The design choices that matter for reliability:

1. **Plan, then delegate.** Decomposition is a separate, visible step. A bad split shows up in the trace before any specialist runs, and a planner can be tested on its own.
2. **Least context.** A specialist gets one subtask, not the whole request or the other subtasks' results. Less context means fewer chances to drift, and less data exposed to each call.
3. **One owner per field.** The researcher can add facts but cannot write the answer. The writer can draft but cannot add facts. So an answer can only cite evidence that a different step actually retrieved.
4. **Merges happen in one place.** Only the supervisor calls `state.apply(update)`, after checking that the update came from the agent it called, for the subtask it handed over.
5. **Verification belongs to the coordinator, not the worker.** The writer's citations are checked against the subtask's facts before the subtask is accepted.

### When to use it

- A request has several independent parts, or distinct phases that need different skills or tools, such as retrieve then write.
- You need an audit trail of who did what, for which part of the request, and why.
- You want to swap one specialist, for example a better retriever, without touching the others.

### When not to use it

- One prompt with a couple of tools already solves the task. Extra agents add latency and more places to fail.
- The steps are a fixed pipeline with no decisions. A plain function chain is simpler.

## Using a real model

`decompose(request)` and each agent's `run(subtask) -> StateUpdate` are the only places a model would go. Replace their bodies with LLM calls, for example a Claude call that returns a list of questions, or one that is given `subtask.question` and `subtask.facts`, and parse the response. The supervisor, the routing and the tests of the orchestration logic stay the same.

## License

[MIT](LICENSE)
