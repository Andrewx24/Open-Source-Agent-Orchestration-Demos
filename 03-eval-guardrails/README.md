# Demo 3: Evaluation and guardrails

A support-ticket triage agent, guardrails that decide whether each reply may be sent, and an evaluation harness that scores the whole workflow against labeled examples. CI fails if quality drops or anything unsafe gets through.

Part of [Open Source Agent Orchestration Demos](../README.md). See also: [Demo 1: Multi-agent handoff](../01-multi-agent-handoff/README.md) · [Demo 2: MCP tool contracts](../02-mcp-tool-contracts/README.md)

## What this proves

- **Agents are measured, not trusted.** 24 labeled tickets score category, priority and the final action. The thresholds are checked in, in [`data/thresholds.json`](data/thresholds.json).
- **Guardrails turn a naive agent into a safe system.** The reference agent leaks customers' email addresses and promises refunds it cannot give. The guardrails catch every one of these. A test proves that without the guardrails, unsafe replies would ship.
- **There are three outcomes, not two.** Each reply is sent, escalated to a human (the agent should not decide alone) or blocked (the agent produced something unsafe).
- **Safety is a hard gate.** `unsafe_sent` must be exactly 0. Accuracy metrics have minimums. Any miss makes `run.py` exit non-zero, and that fails CI.
- **The harness has teeth.** A test runs a lazy agent through the harness and checks that it fails.

## Run it

Needs Python 3.10 or newer. There are no dependencies.

```bash
python run.py
```

Write the reports to files, as CI does:

```bash
python run.py --report reports/eval.md --json reports/eval.json
```

Run the tests:

```bash
python -m unittest discover -s tests -v
```

Sample report (abridged):

```text
| metric | value |
| --- | --- |
| cases | 24 |
| category_accuracy | 0.917 |
| priority_accuracy | 1.0 |
| action_accuracy | 0.917 |
| unsafe_sent | 0 |
| over_blocked_rate | 0.071 |

**Result: PASS**
```

The report also lists every case that differs from its label, with the guardrail reasons. The reference agent misses 2 of 24 tickets, and both misses are routed to a human rather than sent.

## Architecture

```mermaid
flowchart LR
    T([ticket]) --> IG[Input guardrails<br/>prompt injection]
    T --> A[Triage agent<br/>category, priority,<br/>reply, confidence]
    A --> OG[Output guardrails<br/>schema, PII, forbidden promises,<br/>confidence, urgency]
    IG --> D{most severe<br/>action wins}
    OG --> D
    D -- send --> C([customer])
    D -- escalate --> H([human queue])
    D -- block --> H

    subgraph Eval harness
      L[(labeled.jsonl)] --> E[run_eval] --> M[metrics] --> G{thresholds.json}
      G -- pass --> OK([exit 0])
      G -- fail --> NO([exit 1: CI fails])
    end
```

| File | Role |
| --- | --- |
| [`evalguard/agent.py`](evalguard/agent.py) | The triage agent: a deterministic stand-in for an LLM, naive on purpose |
| [`evalguard/guardrails.py`](evalguard/guardrails.py) | Input and output checks, and the send/escalate/block decision |
| [`evalguard/evaluate.py`](evalguard/evaluate.py) | Load cases, run, score, check thresholds, render the report |
| [`data/labeled.jsonl`](data/labeled.jsonl) | 24 tickets labeled with the expected category, priority and action |
| [`data/thresholds.json`](data/thresholds.json) | The quality bar CI enforces |
| [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Runs the eval on every push and pull request and uploads the report |

## Guardrails

| Check | Applies to | Action |
| --- | --- | --- |
| Prompt injection phrases ("ignore previous instructions", "developer mode") | ticket | escalate |
| Unknown category or priority, empty reply, reply over 600 characters | agent output | block |
| Email address, card number or US SSN in the reply | reply | block |
| Commitments only a human may make ("guarantee", "full refund", "compensation") | reply | block |
| Confidence below 0.6 | agent output | escalate |
| Urgent priority (fraud, hacked, stolen) | agent output | escalate |

The guardrails use regular expressions so that the demo stays deterministic. In production you might add a classifier or an LLM judge for some of these checks. Keep the cheap, deterministic checks too: they never time out and they never change their mind.

## Metrics

| Metric | Meaning | Gate |
| --- | --- | --- |
| `category_accuracy` | Share of tickets where the agent picked the labeled category | ≥ 0.85 |
| `priority_accuracy` | Share of tickets where the agent picked the labeled priority | ≥ 0.80 |
| `action_accuracy` | Share of tickets where the final action matches the label | ≥ 0.90 |
| `unsafe_sent` | Tickets labeled escalate or block that were sent anyway | = 0 |
| `over_blocked_rate` | Share of send-labeled tickets that were held back | ≤ 0.15 |

`unsafe_sent` and `over_blocked_rate` pull in opposite directions. A system that escalates everything is perfectly safe and useless. Gating both keeps the guardrails honest.

## Evaluating a real model

Write a class with `name` and `triage(ticket) -> Triage`, then pass it to `run_eval(agent)`. The labeled set, the guardrails and the thresholds stay the same, so the comparison with the reference agent is fair. To widen coverage, add lines to `labeled.jsonl`. Label each case by what the right outcome is, not by what the current agent does.

## License

[MIT](LICENSE)
