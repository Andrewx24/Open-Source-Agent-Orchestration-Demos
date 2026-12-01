# Demo 1: Multi-agent handoff

A supervisor routes a customer question between two specialists, a **researcher** and a **writer**. They hand work to each other through one explicit, typed state object.

Part of [Open Source Agent Orchestration Demos](../README.md). See also: [Demo 2: MCP tool contracts](../02-mcp-tool-contracts/README.md) · [Demo 3: Evaluation + guardrails](../03-eval-guardrails/README.md)

## What this proves

- **State is explicit.** Agents share no hidden memory. Each one receives a frozen `HandoffState` and returns a `StateUpdate` that may touch only the fields it owns.
- **Routing is a pure function.** `route(state)` decides the next agent from state alone, so every branch is unit-tested without running any agent.
- **Every handoff is recorded with a reason**, so a failed run can be explained from its trace.
- **The supervisor verifies before it finishes.** A draft that cites sources that are not in state is sent back to the writer. A specialist cannot declare the run done.
- **Runaway loops are bounded** by a step budget. The run ends as `failed`, not as an infinite loop.

## Run it

Needs Python 3.10 or newer. There are no dependencies.

```bash
python run.py
```

Ask your own question:

```bash
python run.py "How long does shipping take?"
```

Run the tests:

```bash
python -m unittest discover -s tests -v
```

Sample output:

```text
Q: How long does a refund take?
  [1] supervisor -> researcher: no facts yet; gather evidence first
      researcher: found 2 fact(s)
  [2] supervisor -> writer: evidence gathered; draft an answer
      writer: drafted answer citing 2 source(s)
  [3] supervisor -> finish: draft verified against facts in state
  status: done
  answer: Orders can be refunded within 30 days of delivery. [kb-refund-window] Refunds are issued ...
```

## Architecture

```mermaid
flowchart LR
    Q([question]) --> S{Supervisor<br/>route&#40;state&#41;}
    S -- "no facts yet" --> R[Researcher<br/>owns: facts]
    S -- "needs a draft, or draft rejected" --> W[Writer<br/>owns: draft, cited_sources]
    R -- StateUpdate --> S
    W -- StateUpdate --> S
    S -- "draft verified" --> F([done])
    S -- "step budget exhausted" --> X([failed])
```

| File | Role |
| --- | --- |
| [`handoff/state.py`](handoff/state.py) | `HandoffState`, `StateUpdate`, `Handoff`: the contract between agents |
| [`handoff/supervisor.py`](handoff/supervisor.py) | `route`, `verify_draft` and the run loop |
| [`handoff/agents.py`](handoff/agents.py) | The two specialists: deterministic stand-ins for LLM calls |
| [`tests/test_handoff.py`](tests/test_handoff.py) | Routing, verification, immutability, step budget and impersonation tests |

## The pattern

A **supervisor with specialists** splits a task into roles. Each role gets a narrow prompt and toolset, and one coordinator decides who acts next. This is the same shape as a LangGraph graph with a conditional edge out of a supervisor node. Here it is written in about 100 lines so that nothing is hidden by a framework.

The design choices that matter for reliability:

1. **One owner per field.** The researcher can add facts but cannot write the answer. The writer can draft but cannot add facts. So an answer can only cite evidence that a different step actually retrieved.
2. **Merges happen in one place.** Only the supervisor calls `state.apply(update)`. It also checks that an update came from the agent it called.
3. **Verification belongs to the coordinator, not the worker.** The writer's claim that it cited sources is checked against state before the run ends.

### When to use it

- The task has distinct phases with different skills or tools, such as retrieve then write, or plan then execute.
- You need an audit trail of who did what and why.
- You want to swap one specialist, for example a better retriever, without touching the others.

### When not to use it

- One prompt with a couple of tools already solves the task. Extra agents add latency and more places to fail.
- The steps are a fixed pipeline with no decisions. A plain function chain is simpler.

## Using a real model

Each agent has one method, `run(state) -> StateUpdate`. Replace its body with an LLM call, for example a Claude call that is given `state.question` and `state.facts`, and parse the response into a `StateUpdate`. The supervisor, the routing and the tests of the orchestration logic stay the same.
