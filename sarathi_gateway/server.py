import os
import sys
import json
import time
import uuid
import queue
import asyncio
import threading
from pathlib import Path
from typing import Dict, Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from sarathi_core.engine import SarathiEngine
from sarathi_gateway.protocol import ChatTurnRequest, HITLApprovalResponse, SystemStatusResponse

app = FastAPI(
    title="Sarathi Autonomous Co-Pilot Gateway",
    description="Headless WebSocket and REST daemon API for Sarathi",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared Core Engine Instance
_engine: Optional[SarathiEngine] = None
_engine_lock = threading.Lock()

# Pending HITL approvals map: approval_id -> threading.Event + user result
_pending_approvals: Dict[str, Dict[str, Any]] = {}

def get_engine() -> SarathiEngine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = SarathiEngine()
                _engine.initialize()
    return _engine

@app.get("/api/status", response_model=SystemStatusResponse)
def get_system_status():
    eng = get_engine()
    sec_cfg = eng.config.get("security", {})
    return SystemStatusResponse(
        status="online",
        active_model=eng.get_active_model_display(),
        active_provider=eng.active_provider,
        base_url=eng.base_url,
        ctx_size=eng.ctx_size or 16384,
        working_dir=str(eng.guardrail.working_dir),
        security_mode=sec_cfg.get("mode", "moderate")
    )

@app.get("/api/memory")
def get_system_memory():
    eng = get_engine()
    return {"system_memory": eng.system_memory}

@app.post("/api/memory/clear")
def api_clear_memory():
    eng = get_engine()
    from sarathi_core.tools import clear_memory
    res = clear_memory(eng, target="all")
    return {"message": res}

@app.post("/api/chat")
def http_chat_turn(req: ChatTurnRequest):
    eng = get_engine()
    with _engine_lock:
        ans = eng.run_agent_turn(req.query)
    return {"answer": ans}

@app.post("/api/hitl/respond")
def hitl_respond(resp: HITLApprovalResponse):
    app_data = _pending_approvals.get(resp.approval_id)
    if not app_data:
        raise HTTPException(status_code=404, detail="No pending approval matching approval_id")

    app_data["result"] = (resp.approved, resp.mode)
    app_data["event"].set()
    return {"status": "ok", "approval_id": resp.approval_id, "approved": resp.approved}

@app.websocket("/ws/agent")
async def websocket_agent_endpoint(websocket: WebSocket):
    """
    Real-time bidirectional WebSocket streaming endpoint.
    Sends:
      - token: live text streaming
      - tool_call: tool invocation badge
      - hitl_request: interactive confirmation modal
      - final_answer: completed response
    Receives:
      - query: run a new turn
      - hitl_response: approve or deny a pending tool
    """
    await websocket.accept()
    eng = get_engine()
    loop = asyncio.get_running_loop()

    # Threadsafe message queue from engine background thread to async websocket
    msg_queue: queue.Queue = queue.Queue()

    def token_cb(token: str):
        msg_queue.put({"type": "token", "payload": {"token": token}})

    def tool_cb(tool_name: str, tool_args: Dict[str, Any]):
        msg_queue.put({"type": "tool_call", "payload": {"tool": tool_name, "args": tool_args}})

    def hitl_cb(tool_name: str, cmd_str: str, cat: str, reason: str, tool_args: Dict[str, Any]):
        approval_id = str(uuid.uuid4())[:8]
        evt = threading.Event()
        approval_item = {"event": evt, "result": (False, "deny")}
        _pending_approvals[approval_id] = approval_item

        # Notify websocket client
        msg_queue.put({
            "type": "hitl_request",
            "payload": {
                "approval_id": approval_id,
                "tool": tool_name,
                "command": cmd_str,
                "category": cat,
                "reason": reason,
                "args": tool_args
            }
        })

        # Wait for client response up to 60s
        signaled = evt.wait(timeout=60.0)
        res = approval_item.get("result", (False, "deny"))
        _pending_approvals.pop(approval_id, None)

        if not signaled:
            return False, "timeout"
        return res

    async def sender_task():
        try:
            while True:
                # Poll queue in non-blocking manner
                try:
                    item = msg_queue.get_nowait()
                    await websocket.send_json(item)
                except queue.Empty:
                    await asyncio.sleep(0.02)
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass

    sender_coro = asyncio.create_task(sender_task())

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "query")

            if msg_type == "hitl_response":
                app_id = data.get("approval_id")
                app_val = data.get("approved", False)
                app_mode = data.get("mode", "once")
                if app_id in _pending_approvals:
                    _pending_approvals[app_id]["result"] = (app_val, app_mode)
                    _pending_approvals[app_id]["event"].set()

            elif msg_type in ["stop", "cancel", "abort"]:
                if eng.cancellation_event:
                    eng.cancellation_event.set()
                msg_queue.put({"type": "stopped", "payload": {"message": "Generation stopped."}})

            elif msg_type == "query":
                query_text = data.get("query", "").strip()
                if not query_text:
                    continue

                # Instant Slash Command Execution (matching TUI behavior)
                if query_text.startswith("/"):
                    from sarathi_core.commands import commands
                    def run_command_in_thread():
                        with _engine_lock:
                            try:
                                cmd_res = commands.execute_capture(query_text, eng)
                                msg_queue.put({"type": "command_result", "payload": {"command": query_text, "result": cmd_res}})
                            except Exception as e:
                                msg_queue.put({"type": "error", "payload": {"error": f"Command error: {e}"}})

                    await loop.run_in_executor(None, run_command_in_thread)
                    continue

                cancel_evt = threading.Event()
                eng.cancellation_event = cancel_evt

                def run_turn_in_thread():
                    with _engine_lock:
                        eng.token_callback = token_cb
                        eng.tool_callback = tool_cb
                        eng.hitl_callback = hitl_cb
                        try:
                            final_res = eng.run_agent_turn(query_text)
                            msg_queue.put({"type": "final_answer", "payload": {"answer": final_res}})
                        except Exception as e:
                            msg_queue.put({"type": "error", "payload": {"error": str(e)}})
                        finally:
                            eng.token_callback = None
                            eng.tool_callback = None
                            eng.hitl_callback = None
                            eng.cancellation_event = None

                await loop.run_in_executor(None, run_turn_in_thread)

    except WebSocketDisconnect:
        pass
    finally:
        sender_coro.cancel()

# Embedded Web UI Route for instant zero-dependency glassmorphic dashboard
@app.get("/", response_class=HTMLResponse)
def get_dashboard_html():
    html_file = Path(__file__).parent / "static" / "index.html"
    if html_file.exists():
        with open(html_file, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Sarathi Autonomous Co-Pilot Gateway Online</h1>"

def run_gateway_server(host: str = "127.0.0.1", port: int = 7700):
    import uvicorn
    print(f"\n[Sarathi Gateway] Starting server on http://{host}:{port}")
    print(f"[Sarathi Gateway] Modern Glassmorphism Dashboard: http://{host}:{port}/")
    print(f"[Sarathi Gateway] WebSocket Streaming Protocol: ws://{host}:{port}/ws/agent\n")
    uvicorn.run(app, host=host, port=port, log_level="warning")

if __name__ == "__main__":
    run_gateway_server()
