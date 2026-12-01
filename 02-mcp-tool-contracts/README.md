# Demo 2: MCP server and tool contracts

A small [Model Context Protocol](https://modelcontextprotocol.io) server that exposes three order-management tools, and a client that calls them with validation and error handling. The server speaks the real MCP stdio protocol (JSON-RPC 2.0, protocol version `2025-06-18`) in plain Python, with no dependencies.

Part of [Open Source Agent Orchestration Demos](../README.md). See also: [Demo 1: Multi-agent handoff](../01-multi-agent-handoff/README.md) · [Demo 3: Evaluation + guardrails](../03-eval-guardrails/README.md)

## What this proves

- **Tools are contracts, not functions.** Each tool declares an input schema, an output schema and behaviour annotations. [CONTRACTS.md](CONTRACTS.md) documents them.
- **Contracts are enforced on both sides.** The client rejects bad arguments before sending them. The server validates again, because not every client is well behaved. The server also validates its own output and refuses to return data that breaks its schema.
- **Errors are typed.** A malformed call is a JSON-RPC protocol error (`-32602`). A business-rule refusal, such as "order not found", is a tool result with `isError: true` that the model can read and recover from. The client raises a different exception for each.
- **Destructive tools are safe by default.** `refund_order` is a dry run unless asked otherwise. It is idempotent per key, rejects a reused key with different arguments, never refunds more than the balance, and leaves large refunds for a human to approve.

## Run it

Needs Python 3.10 or newer. There are no dependencies.

```bash
python run.py
```

This starts the server as a subprocess, does the MCP handshake, and runs every contract path: valid calls, rejected input, tool errors, idempotent retries and the approval threshold.

Run the tests (unit tests plus end-to-end tests against the real subprocess):

```bash
python -m unittest discover -s tests -v
```

### Use the server from a real MCP client

The server is a standard stdio MCP server, so any MCP host can launch it. For Claude Code, run this from this directory:

```bash
claude mcp add orders -- python -m mcp_demo.server
```

## Architecture

```mermaid
sequenceDiagram
    participant A as Agent / app
    participant C as MCPClient
    participant S as MCP server (subprocess)
    participant T as Tool handler

    C->>S: initialize, then notifications/initialized
    C->>S: tools/list
    S-->>C: tools with inputSchema, outputSchema, annotations
    A->>C: call_tool("refund_order", args)
    C->>C: validate args against inputSchema
    alt invalid
        C-->>A: ToolInputError (nothing sent)
    else valid
        C->>S: tools/call
        S->>S: validate args again (-32602 if invalid)
        S->>T: handler(store, args with defaults)
        alt business rule fails
            T-->>S: ToolError
            S-->>C: result with isError: true
            C-->>A: ToolExecutionError
        else ok
            T-->>S: result
            S->>S: validate result against outputSchema
            S-->>C: structuredContent
            C->>C: validate against outputSchema
            C-->>A: dict
        end
    end
```

| File | Role |
| --- | --- |
| [`mcp_demo/tools.py`](mcp_demo/tools.py) | Tool contracts as data, and their handlers |
| [`mcp_demo/server.py`](mcp_demo/server.py) | JSON-RPC dispatch, MCP lifecycle, input and output enforcement |
| [`mcp_demo/client.py`](mcp_demo/client.py) | Subprocess client with local validation, typed errors and timeouts |
| [`mcp_demo/schema.py`](mcp_demo/schema.py) | The small JSON Schema validator shared by both sides |
| [`CONTRACTS.md`](CONTRACTS.md) | Human-readable tool contracts and safety checks |

## Why it matters for reliability

Agents fail at the boundary between the model and the world. A model calls a tool with a made-up id, retries a payment after a timeout, or asks for an amount it should not. Each of these failures has a fix in the contract itself:

| Failure | Where it is caught |
| --- | --- |
| Malformed or extra arguments | Client-side schema check, then server-side schema check |
| Unknown tool name | Server: `-32602` protocol error |
| Valid shape, invalid business state | Handler: `isError: true`, so the model can recover |
| Retry after a timeout | Idempotency key replays the first result |
| Key reused for a different request | Handler refuses the call |
| Amount too large for an agent to decide | Returns `pending_approval`; no money moves |
| Server bug returns bad data | Output schema check on both server and client |
| Server hangs | Per-request client timeout |

This server implements only the tools part of MCP. Resources, prompts and the HTTP transport are left out to keep the demo focused. For a production server, use the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk); the contracts in `tools.py` carry over unchanged.

## License

[MIT](LICENSE)
