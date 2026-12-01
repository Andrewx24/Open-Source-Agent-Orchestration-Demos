"""Tool contracts and their implementations.

Each tool is declared as data: a name, a description, an input schema, an
output schema and MCP annotations. The server advertises exactly this data in
`tools/list`, validates every call against `inputSchema`, and validates every
result against `outputSchema` before it leaves the process. See CONTRACTS.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

ORDER_ID = {"type": "string", "pattern": r"^ORD-\d{4}$", "description": "Order id, e.g. ORD-1001."}

# Refunds above this many cents are never executed by the tool. They are
# recorded as pending and must be approved by a human outside the agent loop.
APPROVAL_THRESHOLD_CENTS = 20_000
MAX_REFUND_CENTS = 100_000


class ToolError(Exception):
    """A business-rule failure. Returned to the caller as `isError: true`."""


ORDER_SCHEMA = {
    "type": "object",
    "required": ["order_id", "status", "total_cents", "refunded_cents", "currency"],
    "additionalProperties": False,
    "properties": {
        "order_id": ORDER_ID,
        "status": {"type": "string", "enum": ["processing", "shipped", "delivered", "cancelled"]},
        "total_cents": {"type": "integer", "minimum": 0},
        "refunded_cents": {"type": "integer", "minimum": 0},
        "currency": {"type": "string", "enum": ["USD", "EUR"]},
    },
}


@dataclass
class Store:
    """In-memory order store. Each server process gets a fresh one."""

    orders: dict[str, dict] = field(
        default_factory=lambda: {
            "ORD-1001": {"order_id": "ORD-1001", "status": "delivered", "total_cents": 4_999, "refunded_cents": 0, "currency": "USD"},
            "ORD-1002": {"order_id": "ORD-1002", "status": "shipped", "total_cents": 12_500, "refunded_cents": 0, "currency": "USD"},
            "ORD-1003": {"order_id": "ORD-1003", "status": "delivered", "total_cents": 85_000, "refunded_cents": 0, "currency": "EUR"},
            "ORD-1004": {"order_id": "ORD-1004", "status": "cancelled", "total_cents": 2_000, "refunded_cents": 2_000, "currency": "USD"},
        }
    )
    # idempotency_key -> (request fingerprint, stored result)
    refunds: dict[str, tuple[tuple, dict]] = field(default_factory=dict)


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    input_schema: dict
    output_schema: dict
    annotations: dict
    handler: Callable[[Store, dict], dict]

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.input_schema,
            "outputSchema": self.output_schema,
            "annotations": self.annotations,
        }


def _get_order(store: Store, order_id: str) -> dict:
    order = store.orders.get(order_id)
    if order is None:
        raise ToolError(f"order {order_id} not found")
    return order


def lookup_order(store: Store, args: dict) -> dict:
    return dict(_get_order(store, args["order_id"]))


def list_orders(store: Store, args: dict) -> dict:
    orders = [
        dict(o)
        for o in store.orders.values()
        if args.get("status") is None or o["status"] == args["status"]
    ]
    return {"orders": orders[: args["limit"]], "total": len(orders)}


def refund_order(store: Store, args: dict) -> dict:
    key = args["idempotency_key"]
    fingerprint = (args["order_id"], args["amount_cents"], args["reason"], args["dry_run"])
    if not args["dry_run"] and key in store.refunds:
        previous_fingerprint, previous_result = store.refunds[key]
        if previous_fingerprint != fingerprint:
            raise ToolError(f"idempotency_key {key} was already used for a different request")
        return {**previous_result, "replayed": True}

    order = _get_order(store, args["order_id"])
    if order["status"] in ("processing", "cancelled"):
        raise ToolError(f"order {order['order_id']} is {order['status']} and cannot be refunded")
    remaining = order["total_cents"] - order["refunded_cents"]
    if args["amount_cents"] > remaining:
        raise ToolError(
            f"refund of {args['amount_cents']} exceeds refundable balance of {remaining}"
        )

    if args["amount_cents"] > APPROVAL_THRESHOLD_CENTS:
        outcome = "pending_approval"
    elif args["dry_run"]:
        outcome = "would_refund"
    else:
        outcome = "refunded"
        order["refunded_cents"] += args["amount_cents"]

    result = {
        "order_id": order["order_id"],
        "outcome": outcome,
        "amount_cents": args["amount_cents"],
        "refundable_remaining_cents": order["total_cents"] - order["refunded_cents"],
        "replayed": False,
    }
    if not args["dry_run"]:
        store.refunds[key] = (fingerprint, result)
    return result


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool(
            name="lookup_order",
            title="Look up an order",
            description="Return one order by id. Read-only.",
            input_schema={
                "type": "object",
                "required": ["order_id"],
                "additionalProperties": False,
                "properties": {"order_id": ORDER_ID},
            },
            output_schema=ORDER_SCHEMA,
            annotations={"readOnlyHint": True, "openWorldHint": False},
            handler=lookup_order,
        ),
        Tool(
            name="list_orders",
            title="List orders",
            description="List orders, optionally filtered by status. Read-only; at most 20 results.",
            input_schema={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "status": {"type": "string", "enum": ["processing", "shipped", "delivered", "cancelled"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
                },
            },
            output_schema={
                "type": "object",
                "required": ["orders", "total"],
                "additionalProperties": False,
                "properties": {
                    "orders": {"type": "array", "items": ORDER_SCHEMA},
                    "total": {"type": "integer", "minimum": 0},
                },
            },
            annotations={"readOnlyHint": True, "openWorldHint": False},
            handler=list_orders,
        ),
        Tool(
            name="refund_order",
            title="Refund an order",
            description=(
                "Refund part or all of an order. Defaults to a dry run: pass dry_run=false "
                "to move money. Refunds above "
                f"{APPROVAL_THRESHOLD_CENTS} cents are never executed; they return "
                "outcome=pending_approval for a human to approve. Repeating a call with the "
                "same idempotency_key returns the original result instead of refunding twice."
            ),
            input_schema={
                "type": "object",
                "required": ["order_id", "amount_cents", "reason", "idempotency_key"],
                "additionalProperties": False,
                "properties": {
                    "order_id": ORDER_ID,
                    "amount_cents": {"type": "integer", "minimum": 1, "maximum": MAX_REFUND_CENTS},
                    "reason": {"type": "string", "enum": ["damaged", "late", "not_received", "goodwill"]},
                    "idempotency_key": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{8,64}$"},
                    "dry_run": {"type": "boolean", "default": True},
                },
            },
            output_schema={
                "type": "object",
                "required": ["order_id", "outcome", "amount_cents", "refundable_remaining_cents", "replayed"],
                "additionalProperties": False,
                "properties": {
                    "order_id": ORDER_ID,
                    "outcome": {"type": "string", "enum": ["would_refund", "refunded", "pending_approval"]},
                    "amount_cents": {"type": "integer", "minimum": 1},
                    "refundable_remaining_cents": {"type": "integer", "minimum": 0},
                    "replayed": {"type": "boolean"},
                },
            },
            annotations={"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
            handler=refund_order,
        ),
    ]
}
