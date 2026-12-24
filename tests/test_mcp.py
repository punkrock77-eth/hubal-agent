import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import mcp_server


class TestMcpServer(unittest.TestCase):
    def test_initialize_and_tools_list(self):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(r["result"]["serverInfo"]["name"], "hubal-agent")
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in r["result"]["tools"]]
        self.assertIn("hubal_scan", names)
        self.assertIn("hubal_paper_scan", names)
        # Safety: no auto-trade tool may exist over MCP.
        self.assertFalse(any("trade" in n and "paper" not in n for n in names))

    def test_scan_tool_sample(self):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                               "params": {"name": "hubal_scan",
                                          "arguments": {"live": False, "top": 2}}})
        text = r["result"]["content"][0]["text"]
        self.assertIn("Signals only", text)
        self.assertFalse(r["result"]["isError"])

    def test_notification_gets_no_response(self):
        self.assertIsNone(mcp_server.handle(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))


if __name__ == "__main__":
    unittest.main()
