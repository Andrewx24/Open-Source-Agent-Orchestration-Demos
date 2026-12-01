import json
import unittest

from mcp_demo.client import MCPClient, ProtocolError, ToolExecutionError, ToolInputError
from mcp_demo.schema import validate
from mcp_demo.server import INVALID_PARAMS, METHOD_NOT_FOUND, PARSE_ERROR, Server
from mcp_demo.tools import TOOLS


def rpc(server, method, params=None, msg_id=1):
    return server.handle(json.dumps({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}}))


def call(server, name, arguments):
    return rpc(server, "tools/call", {"name": name, "arguments": arguments})


REFUND = {"order_id": "ORD-1001", "amount_cents": 1000, "reason": "damaged", "idempotency_key": "test-key-0001"}


class SchemaTests(unittest.TestCase):
    def test_every_tool_contract_is_well_formed(self):
        for tool in TOOLS.values():
            self.assertEqual(tool.input_schema["type"], "object")
            self.assertIs(tool.input_schema.get("additionalProperties"), False, tool.name)
            self.assertTrue(tool.description)

    def test_bool_is_not_an_integer(self):
        self.assertTrue(validate(True, {"type": "integer"}))

    def test_reports_all_violations(self):
        errors = validate({"order_id": "x", "extra": 1}, TOOLS["lookup_order"].input_schema)
        self.assertEqual(len(errors), 2)


class ServerProtocolTests(unittest.TestCase):
    def setUp(self):
        self.server = Server()

    def test_initialize(self):
        result = rpc(self.server, "initialize", {"protocolVersion": "2025-06-18"})["result"]
        self.assertIn("tools", result["capabilities"])

    def test_notifications_get_no_response(self):
        self.assertIsNone(self.server.handle('{"jsonrpc": "2.0", "method": "notifications/initialized"}'))

    def test_parse_error(self):
        self.assertEqual(self.server.handle("{not json")["error"]["code"], PARSE_ERROR)

    def test_unknown_method(self):
        self.assertEqual(rpc(self.server, "resources/list")["error"]["code"], METHOD_NOT_FOUND)

    def test_unknown_tool(self):
        self.assertEqual(call(self.server, "drop_tables", {})["error"]["code"], INVALID_PARAMS)

    def test_invalid_arguments_are_protocol_errors_with_details(self):
        error = call(self.server, "list_orders", {"limit": 500})["error"]
        self.assertEqual(error["code"], INVALID_PARAMS)
        self.assertIn("$.limit: greater than maximum 20", error["data"]["violations"])

    def test_business_rule_failure_is_a_tool_error(self):
        result = call(self.server, "lookup_order", {"order_id": "ORD-9999"})["result"]
        self.assertTrue(result["isError"])

    def test_structured_content_matches_text_content(self):
        result = call(self.server, "lookup_order", {"order_id": "ORD-1001"})["result"]
        self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])


class RefundSafetyTests(unittest.TestCase):
    def setUp(self):
        self.server = Server()

    def balance(self):
        return self.server.store.orders["ORD-1001"]["refunded_cents"]

    def test_dry_run_is_the_default(self):
        result = call(self.server, "refund_order", REFUND)["result"]["structuredContent"]
        self.assertEqual(result["outcome"], "would_refund")
        self.assertEqual(self.balance(), 0)

    def test_idempotent_retry_does_not_double_refund(self):
        first = call(self.server, "refund_order", {**REFUND, "dry_run": False})["result"]["structuredContent"]
        second = call(self.server, "refund_order", {**REFUND, "dry_run": False})["result"]["structuredContent"]
        self.assertEqual(first["outcome"], "refunded")
        self.assertTrue(second["replayed"])
        self.assertEqual(self.balance(), 1000)

    def test_key_reuse_with_different_request_is_refused(self):
        call(self.server, "refund_order", {**REFUND, "dry_run": False})
        result = call(self.server, "refund_order", {**REFUND, "amount_cents": 5, "dry_run": False})["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(self.balance(), 1000)

    def test_cannot_refund_more_than_balance(self):
        result = call(self.server, "refund_order", {**REFUND, "amount_cents": 5000, "dry_run": False})["result"]
        self.assertTrue(result["isError"])

    def test_large_refund_needs_human_approval(self):
        args = {**REFUND, "order_id": "ORD-1003", "amount_cents": 30_000, "dry_run": False}
        result = call(self.server, "refund_order", args)["result"]["structuredContent"]
        self.assertEqual(result["outcome"], "pending_approval")
        self.assertEqual(self.server.store.orders["ORD-1003"]["refunded_cents"], 0)

    def test_cancelled_order_cannot_be_refunded(self):
        result = call(self.server, "refund_order", {**REFUND, "order_id": "ORD-1004"})["result"]
        self.assertTrue(result["isError"])


class ClientEndToEndTests(unittest.TestCase):
    """Runs the real server as a subprocess over stdio."""

    @classmethod
    def setUpClass(cls):
        cls.client = MCPClient().__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.close()

    def test_handshake_and_tool_discovery(self):
        self.assertEqual(set(self.client.tools), {"lookup_order", "list_orders", "refund_order"})

    def test_valid_call(self):
        self.assertEqual(self.client.call_tool("lookup_order", {"order_id": "ORD-1002"})["status"], "shipped")

    def test_client_rejects_bad_input_locally(self):
        with self.assertRaises(ToolInputError) as ctx:
            self.client.call_tool("refund_order", {"order_id": "ORD-1001"})
        self.assertTrue(any("amount_cents" in v for v in ctx.exception.violations))

    def test_tool_error_surfaces_as_execution_error(self):
        with self.assertRaises(ToolExecutionError):
            self.client.call_tool("lookup_order", {"order_id": "ORD-0000"})

    def test_protocol_error_surfaces_as_protocol_error(self):
        with self.assertRaises(ProtocolError) as ctx:
            self.client.send_raw("tools/call", {"name": "nope", "arguments": {}})
        self.assertEqual(ctx.exception.code, INVALID_PARAMS)


if __name__ == "__main__":
    unittest.main()
