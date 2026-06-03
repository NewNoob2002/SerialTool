import json
import unittest

from serialtool.mcp_server import SerialMCPServer


class MCPServerTests(unittest.TestCase):
    def test_initialize(self):
        server = SerialMCPServer()
        response = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(response["id"], 1)
        self.assertEqual(response["result"]["serverInfo"]["name"], "serialtool")

    def test_tools_list_contains_serial_read(self):
        server = SerialMCPServer()
        response = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertIn("serial_read", names)

    def test_unknown_tool_returns_tool_error(self):
        server = SerialMCPServer()
        response = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "missing", "arguments": {}},
            }
        )
        self.assertTrue(response["result"]["isError"])
        self.assertIn("unknown tool", json.dumps(response))


if __name__ == "__main__":
    unittest.main()
