# Tool contracts

The source of truth is [`mcp_demo/tools.py`](mcp_demo/tools.py). The server advertises exactly those schemas in `tools/list`. This page explains them for people.

Rules that apply to every tool:

- Input schemas set `additionalProperties: false`. An unknown argument is an error, not something to ignore silently.
- Every call is validated against `inputSchema` by the client, and again by the server.
- Every result is validated against `outputSchema` by the server before it is sent, and again by the client on receipt.
- Results are returned twice: as `structuredContent` (the typed object) and as a JSON `text` block, for clients that predate structured output.

## Error model

| Situation | What the caller receives | Client exception |
| --- | --- | --- |
| Arguments fail the input schema (client check) | Nothing is sent | `ToolInputError` with every violation |
| Arguments fail the input schema (server check) | JSON-RPC error `-32602`, `data.violations` lists every problem | `ProtocolError` |
| Unknown tool | JSON-RPC error `-32602` | `ProtocolError` |
| Unknown method | JSON-RPC error `-32601` | `ProtocolError` |
| Business rule refuses the call | Result with `isError: true` and a plain-language reason | `ToolExecutionError` |
| Handler output breaks its own schema | JSON-RPC error `-32603`; details are logged to stderr only | `ProtocolError` |
| Server does not answer in time | — | `MCPClientError` (timeout) |

Business-rule refusals are tool results, not protocol errors, on purpose. The model sees the reason and can correct itself, for example by looking up the order before trying the refund again.

## `lookup_order`

Return one order. Read-only (`readOnlyHint: true`).

| Input | Type | Constraints |
| --- | --- | --- |
| `order_id` | string | required; matches `^ORD-\d{4}$` |

Output: an **Order** object with `order_id`, `status` (`processing` · `shipped` · `delivered` · `cancelled`), `total_cents` (integer ≥ 0), `refunded_cents` (integer ≥ 0) and `currency` (`USD` · `EUR`).

Errors: `isError` if the order does not exist.

## `list_orders`

List orders, optionally filtered by status. Read-only.

| Input | Type | Constraints |
| --- | --- | --- |
| `status` | string | optional; one of the order statuses |
| `limit` | integer | optional; 1–20; default 10 |

Output: `{ "orders": Order[], "total": integer }`. `total` counts every match, so the caller can tell when results were cut off by `limit`.

## `refund_order`

Refund part or all of an order. Annotations: `destructiveHint: true`, `idempotentHint: true`.

| Input | Type | Constraints |
| --- | --- | --- |
| `order_id` | string | required; `^ORD-\d{4}$` |
| `amount_cents` | integer | required; 1–100000 |
| `reason` | string | required; `damaged` · `late` · `not_received` · `goodwill` |
| `idempotency_key` | string | required; `^[A-Za-z0-9_-]{8,64}$` |
| `dry_run` | boolean | optional; **default `true`** |

Output: `order_id`, `outcome` (`would_refund` · `refunded` · `pending_approval`), `amount_cents`, `refundable_remaining_cents`, `replayed` (boolean).

### Safety checks, in order

1. **Idempotency.** A non-dry-run call with a key that was already used returns the stored result with `replayed: true`. No second refund happens. If the same key arrives with different arguments, the call is refused.
2. **Order state.** Orders that are `processing` or `cancelled` cannot be refunded.
3. **Balance.** `amount_cents` may not exceed `total_cents - refunded_cents`.
4. **Approval threshold.** Amounts above 20000 cents return `pending_approval` and move no money, even when `dry_run` is `false`. Approval happens outside the agent loop.
5. **Dry run by default.** Unless `dry_run` is explicitly `false`, the outcome is `would_refund` and no money moves.

An agent can only move money by doing all of the following: naming an existing, refundable order; asking for no more than its balance and no more than the threshold; supplying a fresh idempotency key; and opting out of the dry run.
