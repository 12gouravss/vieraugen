"""MCP server: lets an AI agent ask VierAugen for approval. It offers no tool to approve anything.

Settings: VIERAUGEN_URL (default http://localhost:8000) and VIERAUGEN_KEY (the automation key)
"""
import os

import httpx
from mcp.server import MCPServer

server = MCPServer("vieraugen", instructions="Before a payment, refund or access change, call request_approval. "
                                             "Act only if approval_status returns may_execute = true.")


def call(method, path, **kw):
    r = httpx.request(method, os.environ.get("VIERAUGEN_URL", "http://localhost:8000").rstrip("/") + path,
                      headers={"x-api-key": os.environ["VIERAUGEN_KEY"]}, timeout=60, **kw)
    if r.is_error:
        raise ValueError(f"VierAugen answered {r.status_code}: {r.text[:300]}")
    return r.json()


@server.tool()
def list_workflows() -> dict:
    """List the kinds of action that can be approved and the fields each one needs."""
    return call("GET", "/workflows")


@server.tool()
def request_approval(workflow: str, item: dict) -> dict:
    """Ask people to approve an action. Returns an id. Do not act yet."""
    if not workflow.replace("_", "").isalnum():
        raise ValueError("Unknown workflow.")
    return call("POST", f"/actions/{workflow}", json={"item": item})


@server.tool()
def approval_status(action_id: str) -> dict:
    """Read the decision. Waits up to 30 seconds for one. Act only if may_execute is true."""
    if not action_id.isalnum():
        raise ValueError("Unknown action.")
    return call("GET", f"/actions/{action_id}", params={"wait": 30})


if __name__ == "__main__":
    server.run()
