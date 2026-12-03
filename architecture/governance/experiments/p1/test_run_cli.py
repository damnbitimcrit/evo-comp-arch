"""Negative controls for the audit in run_cli.py: a stream that used a tool, ran
another model, loaded an MCP server or gave no answer must be rejected."""
import json
import unittest

from run_cli import audit

M = "claude-opus-5-5"


def stream(tools=("StructuredOutput",), mcp=(), model=M, uses=("StructuredOutput",), result=True, structured=True):
    ev = [{"type": "system", "subtype": "init", "tools": list(tools), "mcp_servers": list(mcp), "model": model}]
    ev.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": u, "input": {}} for u in uses]}})
    if result:
        ev.append({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01,
                   "structured_output": {"verdict": "approve", "findings": []} if structured else None})
    return [json.dumps(e) for e in ev]


class TestAudit(unittest.TestCase):
    def test_clean_stream_passes(self):
        self.assertTrue(audit(stream(), M)[0])

    def test_tool_listed(self):
        self.assertFalse(audit(stream(tools=("StructuredOutput", "Read")), M)[0])

    def test_tool_used(self):
        self.assertFalse(audit(stream(uses=("Bash",)), M)[0])

    def test_mcp_server(self):
        self.assertFalse(audit(stream(mcp=({"name": "x"},)), M)[0])

    def test_wrong_model(self):
        self.assertFalse(audit(stream(model="claude-sonnet-5-5"), M)[0])

    def test_server_tool(self):
        s = stream()
        s.insert(1, json.dumps({"type": "assistant", "message": {"content": [{"type": "server_tool_use", "name": "web_search"}]}}))
        self.assertFalse(audit(s, M)[0])

    def test_no_answer(self):
        self.assertFalse(audit(stream(structured=False), M)[0])
        self.assertFalse(audit(stream(result=False), M)[0])


if __name__ == "__main__":
    unittest.main()
