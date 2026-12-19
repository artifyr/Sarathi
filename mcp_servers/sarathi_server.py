import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

# Ensure repository root is importable when launched directly over stdio
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

SERVER_INFO = {"name": "sarathi-mcp-server", "version": "0.4.0"}
TOOL_SCHEMA = [
    {
        "name": "sarathi_delegate",
        "description": "Invoke Sarathi as an autonomous subagent to solve a self-contained task.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Objective or task description for Sarathi."},
                "cwd": {"type": "string", "description": "Optional working directory."},
                "mode": {"type": "string", "enum": ["plan", "build"], "description": "Execution mode."},
                "model": {"type": "string", "description": "Optional model override."},
            },
            "required": ["task"],
        },
    }
]


def run_sarathi_delegate(arguments: Dict[str, Any]) -> str:
    """
    Executes a delegated Sarathi task with a recursion guard (`SARATHI_MCP_SUBAGENT=1`).
    """
    if os.environ.get("SARATHI_MCP_SUBAGENT") == "1":
        return "Error: Recursive sarathi_delegate blocked (SARATHI_MCP_SUBAGENT=1 is already active)."

    task = str(arguments.get("task", "")).strip()
    if not task:
        return "Error: 'task' argument is required and cannot be empty."

    cwd = arguments.get("cwd")
    mode = str(arguments.get("mode", "plan")).lower()
    model = arguments.get("model")

    prev_flag = os.environ.get("SARATHI_MCP_SUBAGENT")
    os.environ["SARATHI_MCP_SUBAGENT"] = "1"
    try:
        from sarathi_core.engine import SarathiEngine
        from sarathi_core.guardrail import SarathiGuardrail

        engine = SarathiEngine()
        engine.initialize()
        if cwd:
            resolved = str(Path(cwd).resolve())
            engine.working_dir = resolved
            engine.guardrail = SarathiGuardrail(working_dir=resolved)
        if mode in ("plan", "build"):
            engine.execution_mode = mode
        if model:
            engine.set_model(model_name=str(model))
        engine.conversation_history = []
        return engine.run_agent_turn(task)
    except Exception as e:
        return f"Error executing sarathi_delegate: {e}"
    finally:
        if prev_flag is None:
            os.environ.pop("SARATHI_MCP_SUBAGENT", None)
        else:
            os.environ["SARATHI_MCP_SUBAGENT"] = prev_flag


def handle_rpc_request(request: Dict[str, Any]) -> Dict[str, Any]:
    """Handles a single JSON-RPC 2.0 MCP request dict."""
    req_id = request.get("id")
    method = request.get("method", "")
    params = request.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SCHEMA}}
    if method == "tools/call":
        name = params.get("name", "")
        arguments = params.get("arguments") or {}
        if name != "sarathi_delegate":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {name}"},
            }
        output = run_sarathi_delegate(arguments)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": output}]},
        }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    """Stdio line-delimited JSON-RPC loop for MCP clients."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" not in req:
            continue  # Notification; no response required
        resp = handle_rpc_request(req)
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
