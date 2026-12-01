"""An MCP client that treats tool contracts as something to check, not trust.

It launches the server as a subprocess, performs the MCP handshake, caches the
advertised tool schemas and then:

  * validates arguments locally before sending (bad calls never leave the process),
  * validates `structuredContent` against the advertised output schema,
  * distinguishes protocol errors from tool errors with separate exception types,
  * applies a per-request timeout so a hung server cannot hang the agent.
"""

from __future__ import annotations

import itertools
import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from .schema import validate

PROTOCOL_VERSION = "2025-06-18"


class MCPClientError(Exception):
    """Base class for everything this client raises."""


class ToolInputError(MCPClientError):
    """Arguments failed the tool's input schema. Nothing was sent."""

    def __init__(self, tool: str, violations: list[str]):
        super().__init__(f"{tool}: {'; '.join(violations)}")
        self.tool, self.violations = tool, violations


class ToolExecutionError(MCPClientError):
    """The tool ran and refused (isError=true). Safe to show to the model."""


class ProtocolError(MCPClientError):
    """JSON-RPC error from the server: unknown tool, bad params, internal error."""

    def __init__(self, error: dict):
        super().__init__(error.get("message", "unknown error"))
        self.code, self.data = error.get("code"), error.get("data")


class ContractViolation(MCPClientError):
    """The server returned output that does not match its own output schema."""


class MCPClient:
    def __init__(self, command: list[str] | None = None, timeout: float = 5.0):
        self.command = command or [sys.executable, "-m", "mcp_demo.server"]
        self.timeout = timeout
        self.tools: dict[str, dict] = {}
        self._ids = itertools.count(1)
        self._responses: "queue.Queue[dict]" = queue.Queue()
        self._proc: subprocess.Popen | None = None

    # -- lifecycle -------------------------------------------------------
    def __enter__(self) -> "MCPClient":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def start(self) -> None:
        self._proc = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            cwd=Path(__file__).resolve().parent.parent,
        )
        threading.Thread(target=self._read_loop, daemon=True).start()
        init = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "orders-demo-client", "version": "0.1.0"},
            },
        )
        if init.get("protocolVersion") != PROTOCOL_VERSION:
            raise ProtocolError({"code": None, "message": f"unsupported protocol {init.get('protocolVersion')}"})
        self.server_info = init.get("serverInfo", {})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.tools = {t["name"]: t for t in self.request("tools/list")["tools"]}

    def close(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.stdin.close()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    # -- transport -------------------------------------------------------
    def _read_loop(self) -> None:
        for line in self._proc.stdout:
            if line.strip():
                self._responses.put(json.loads(line))

    def _send(self, message: dict) -> None:
        self._proc.stdin.write(json.dumps(message) + "\n")
        self._proc.stdin.flush()

    def request(self, method: str, params: dict | None = None) -> dict:
        msg_id = next(self._ids)
        self._send({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}})
        while True:
            try:
                response = self._responses.get(timeout=self.timeout)
            except queue.Empty:
                raise MCPClientError(f"{method} timed out after {self.timeout}s") from None
            if response.get("id") == msg_id:
                break
        if "error" in response:
            raise ProtocolError(response["error"])
        return response["result"]

    def send_raw(self, method: str, params: dict) -> dict:
        """Bypass local validation. Used by the demo to show server-side checks."""
        return self.request(method, params)

    # -- tools -----------------------------------------------------------
    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict:
        tool = self.tools.get(name)
        if tool is None:
            raise ToolInputError(name, [f"server does not advertise a tool named {name!r}"])
        violations = validate(arguments, tool["inputSchema"])
        if violations:
            raise ToolInputError(name, violations)

        result = self.request("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            text = " ".join(c.get("text", "") for c in result.get("content", []))
            raise ToolExecutionError(f"{name}: {text}")

        structured = result.get("structuredContent")
        if "outputSchema" in tool:
            problems = validate(structured, tool["outputSchema"])
            if problems:
                raise ContractViolation(f"{name}: {problems}")
        return structured
