# Open Source Agent Orchestration Demos

Three small, focused demos. Each one proves a single AI orchestration pattern that matters for reliability. Every demo is a standalone folder: clone the repo, `cd` into one folder and run one command. There are no dependencies beyond Python 3.10 or newer, and no API keys are needed.

| Demo | Pattern | What it proves | Run |
| --- | --- | --- | --- |
| [01 · Multi-agent handoff](01-multi-agent-handoff/README.md) | Supervisor decomposes a request + two specialists | Explicit decomposition, scoped typed state, pure routing, recorded handoffs, verification before accepting, bounded loops | `python run.py` |
| [02 · MCP tool contracts](02-mcp-tool-contracts/README.md) | MCP server + validating client | Schemas enforced on both sides, typed errors, dry-run defaults, idempotency, approval thresholds | `python run.py` |
| [03 · Evaluation + guardrails](03-eval-guardrails/README.md) | Eval harness + send/escalate/block guardrails | Labeled-set scoring, a zero-tolerance safety gate, CI that fails on regression | `python run.py` |

## Quick start

```bash
git clone https://github.com/Andrewx24/Open-Source-Agent-Orchestration-Demos.git
```

```bash
cd Open-Source-Agent-Orchestration-Demos/01-multi-agent-handoff && python run.py
```

To run every demo and every test suite from the repository root:

```bash
make all
```

## How the demos fit together

```mermaid
flowchart LR
    subgraph D1[01 · Who acts next?]
      S[Supervisor<br/>decomposes the request] --> R[Researcher]
      S --> W[Writer]
    end
    subgraph D2[02 · How does an agent touch the world?]
      C[Client] -- "MCP tools/call<br/>schema-checked" --> M[MCP server]
    end
    subgraph D3[03 · Is the output good and safe?]
      A[Agent] --> G[Guardrails] --> E[Eval harness + CI gate]
    end
    D1 -. "specialists call tools through" .-> D2
    D2 -. "outputs are scored and gated by" .-> D3
```

A production agent system needs all three layers:

1. **Orchestration** ([demo 1](01-multi-agent-handoff/README.md)): how a request is split up, who acts next, with what state, and when to stop.
2. **Tool boundaries** ([demo 2](02-mcp-tool-contracts/README.md)): what an agent can do in the world, and what it is never allowed to do on its own.
3. **Evaluation and guardrails** ([demo 3](03-eval-guardrails/README.md)): how you know it works, and what happens when it does not.

## Packaging standards

Every demo follows the same rules, so a reviewer knows where to look:

- A **"What this proves"** section at the top of its README.
- An **architecture diagram** (Mermaid, rendered by GitHub).
- **One-command run**: `python run.py`, plus `python -m unittest discover -s tests` for the tests.
- **A license in every demo folder** as well as at the root, so a single demo copied on its own is still clearly MIT-licensed.
- **No third-party dependencies.** The agents are deterministic stand-ins for LLM calls, so results are reproducible and CI needs no secrets. Each README explains where to plug in a real model.
- **Tests that check behaviour**, not only that the code runs. Each suite includes a misbehaving agent or client to show that the safeguards fire.
- **CI** in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs every demo, every test suite and the evaluation gate on Python 3.10 to 3.13.

## License

[MIT](LICENSE). Each demo folder also carries its own copy of the license.
