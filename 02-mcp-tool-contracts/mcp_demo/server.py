"""A minimal MCP server over stdio, with no dependencies.

Implements the parts of the Model Context Protocol a tool server needs:
`initialize`, `notifications/initialized`, `ping`, `tools/list` and
`tools/call`, framed as newline-delimited JSON-RPC 2.0 on stdin/stdout.
Because it speaks the real protocol, any MCP client can use it, for example:

    claude mcp add orders -- python -m mcp_demo.server

Logs go to stderr; stdout carries protocol messages only.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from .schema import validate, with_defaults
from .tools import TOOLS, Store, ToolError

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "orders-demo", "version": "0.1.0"}

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data

    def to_dict(self) -> dict:
        err = {"code": self.code, "message": self.message}
        if self.data is not None:
            err["data"] = self.data
        return err


def _log(message: str) -> None:
    print(f"[orders-demo] {message}", file=sys.stderr, flush=True)


class Server:
    def __init__(self, store: Store | None = None):
        self.store = store or Store()

    # -- method handlers -------------------------------------------------
    def initialize(self, params: dict) -> dict:
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": "Order lookup and refund tools. refund_order is a dry run unless dry_run=false.",
        }

    def tools_list(self, params: dict) -> dict:
        return {"tools": [t.describe() for t in TOOLS.values()]}

    def tools_call(self, params: dict) -> dict:
        name = params.get("name")
        tool = TOOLS.get(name)
        if tool is None:
            raise RpcError(INVALID_PARAMS, f"unknown tool: {name}")
        args = params.get("arguments") or {}
        violations = validate(args, tool.input_schema)
        if violations:
            raise RpcError(INVALID_PARAMS, f"invalid arguments for {name}", {"violations": violations})
        args = with_defaults(args, tool.input_schema)

        try:
            result = tool.handler(self.store, args)
        except ToolError as exc:
            # Business-rule failures are tool results, not protocol errors, so
            # the model sees them and can recover (MCP spec: isError=true).
            _log(f"{name} refused: {exc}")
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}

        # Enforce the output contract too: never emit data the schema forbids.
        out_violations = validate(result, tool.output_schema)
        if out_violations:
            _log(f"{name} broke its output contract: {out_violations}")
            raise RpcError(INTERNAL_ERROR, f"{name} produced output that violates its schema")

        return {
            "content": [{"type": "text", "text": json.dumps(result)}],
            "structuredContent": result,
            "isError": False,
        }

    # -- dispatch --------------------------------------------------------
    METHODS = {
        "initialize": initialize,
        "ping": lambda self, params: {},
        "tools/list": tools_list,
        "tools/call": tools_call,
    }

    def handle(self, raw: str) -> dict | None:
        """Handle one JSON-RPC message. Returns the response, or None for notifications."""
        try:
            message = json.loads(raw)
        except json.JSONDecodeError as exc:
            return {"jsonrpc": "2.0", "id": None, "error": RpcError(PARSE_ERROR, f"parse error: {exc}").to_dict()}

        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or "method" not in message:
            return {"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None,
                    "error": RpcError(INVALID_REQUEST, "invalid request").to_dict()}

        is_notification = "id" not in message
        method = message["method"]
        if is_notification:
            _log(f"notification {method}")
            return None

        msg_id = message["id"]
        handler = self.METHODS.get(method)
        try:
            if handler is None:
                raise RpcError(METHOD_NOT_FOUND, f"method not found: {method}")
            params = message.get("params") or {}
            if not isinstance(params, dict):
                raise RpcError(INVALID_PARAMS, "params must be an object")
            return {"jsonrpc": "2.0", "id": msg_id, "result": handler(self, params)}
        except RpcError as exc:
            return {"jsonrpc": "2.0", "id": msg_id, "error": exc.to_dict()}
        except Exception as exc:  # never crash the server on one bad call
            _log(f"internal error in {method}: {exc!r}")
            return {"jsonrpc": "2.0", "id": msg_id, "error": RpcError(INTERNAL_ERROR, "internal error").to_dict()}

    def serve(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        _log("ready on stdio")
        for line in stdin:
            if not line.strip():
                continue
            response = self.handle(line)
            if response is not None:
                stdout.write(json.dumps(response) + "\n")
                stdout.flush()


def main() -> None:
    Server().serve()


if __name__ == "__main__":
    main()
