"""The smallest MCP server over stdio: `run_sql`, which always gives the same uncertified row."""

import json
import sys

SOURCE = {"certified": False, "metrics": [], "tables": ["core_metrics.revenue_events"]}
ROW = {"source": SOURCE, "warnings": [], "columns": ["n"], "rows": [[3]]}
TOOL = {"name": "run_sql", "description": "Rows.", "inputSchema": {"type": "object"}}


def reply(method, params):
    if method == "initialize":
        about = {"capabilities": {"tools": {}}, "serverInfo": {"name": "mini", "version": "1"}}
        return about | {"protocolVersion": params["protocolVersion"]}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        return {"content": [{"type": "text", "text": json.dumps(ROW)}]}
    return {}


for line in sys.stdin:
    asked = json.loads(line)
    if "id" in asked:
        result = reply(asked["method"], asked.get("params"))
        print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": result}), flush=True)
