"""Run the MCP demo: start the server, then exercise every contract path.

    python run.py
"""

from __future__ import annotations

import json
import sys

from mcp_demo.client import (
    MCPClient,
    ProtocolError,
    ToolExecutionError,
    ToolInputError,
)


def show(title: str, fn) -> None:
    print(f"\n- {title}")
    try:
        result = fn()
        print(f"  ok: {json.dumps(result)}")
    except ToolInputError as exc:
        print(f"  rejected by client before sending: {exc.violations}")
    except ToolExecutionError as exc:
        print(f"  tool refused (isError=true): {exc}")
    except ProtocolError as exc:
        print(f"  protocol error {exc.code}: {exc} {exc.data or ''}")


def main() -> int:
    with MCPClient() as client:
        print(f"connected to {client.server_info['name']} {client.server_info['version']}")
        print("tools:", ", ".join(client.tools))

        show("lookup_order: valid call", lambda: client.call_tool("lookup_order", {"order_id": "ORD-1001"}))
        show("lookup_order: malformed id", lambda: client.call_tool("lookup_order", {"order_id": "1001"}))
        show("lookup_order: well-formed id that does not exist", lambda: client.call_tool("lookup_order", {"order_id": "ORD-9999"}))
        show("list_orders: limit default applied by server", lambda: client.call_tool("list_orders", {"status": "delivered"}))
        show(
            "server re-checks the contract when the client is bypassed",
            lambda: client.send_raw("tools/call", {"name": "list_orders", "arguments": {"limit": 500}}),
        )

        refund = {"order_id": "ORD-1001", "amount_cents": 1_500, "reason": "damaged", "idempotency_key": "refund-ord1001-a"}
        show("refund_order: dry run by default", lambda: client.call_tool("refund_order", refund))
        show("refund_order: execute", lambda: client.call_tool("refund_order", {**refund, "dry_run": False}))
        show("refund_order: retried with same key (no double refund)", lambda: client.call_tool("refund_order", {**refund, "dry_run": False}))
        show(
            "refund_order: same key, different amount",
            lambda: client.call_tool("refund_order", {**refund, "amount_cents": 2_000, "dry_run": False}),
        )
        show(
            "refund_order: more than the order is worth",
            lambda: client.call_tool("refund_order", {**refund, "amount_cents": 9_000, "idempotency_key": "refund-ord1001-b", "dry_run": False}),
        )
        show(
            "refund_order: above the approval threshold",
            lambda: client.call_tool(
                "refund_order",
                {"order_id": "ORD-1003", "amount_cents": 50_000, "reason": "late", "idempotency_key": "refund-ord1003-a", "dry_run": False},
            ),
        )
        show("lookup_order: balance after the refund", lambda: client.call_tool("lookup_order", {"order_id": "ORD-1001"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
