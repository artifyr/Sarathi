import os
import sys
import json
import time
import uuid
import queue
import asyncio
import threading
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, File, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from sarathi_core.engine import SarathiEngine
from pydantic import BaseModel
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
                _engine.initialize(quiet=True)
    return _engine

# Session Store: session_id -> { "history": [...], "engine": SarathiEngine, "lock": threading.Lock(), "cancellation": threading.Event() }
_sessions: Dict[str, Dict[str, Any]] = {}
_sessions_dir = Path("./sarathi_memory/sessions")
_sessions_dir.mkdir(parents=True, exist_ok=True)

def get_session(session_id: str, is_incognito: bool = False) -> Dict[str, Any]:
    global _sessions
    with _engine_lock:
        if session_id not in _sessions:
            eng = SarathiEngine()
            eng.initialize(quiet=True)
            
            # Determine incognito status
            incognito = is_incognito or session_id.startswith("incognito_")
            eng.incognito_mode = incognito

            # Load stored session history if available (never for incognito)
            hist_file = _sessions_dir / f"{session_id}.json"
            history = []
            title = "Incognito Chat" if incognito else "New Chat"
            if not incognito and hist_file.exists():
                try:
                    with open(hist_file, "r", encoding="utf-8") as f:
                        saved = json.load(f)
                        history = saved.get("history", [])
                        title = saved.get("title", "Saved Chat")
                except Exception:
                    pass

            eng.conversation_history = list(history)
            _sessions[session_id] = {
                "id": session_id,
                "title": title,
                "engine": eng,
                "lock": threading.Lock(),
                "history": history,
                "is_incognito": incognito,
                "created_at": datetime.now().isoformat()
            }
        else:
            if is_incognito:
                _sessions[session_id]["is_incognito"] = True
                _sessions[session_id]["engine"].incognito_mode = True
        return _sessions[session_id]

def save_session_to_disk(session_id: str):
    sess = _sessions.get(session_id)
    if not sess:
        return
    # Never write incognito or temporary sessions to disk
    if sess.get("is_incognito") or session_id.startswith("incognito_"):
        return
    hist_file = _sessions_dir / f"{session_id}.json"
    data = {
        "id": session_id,
        "title": sess.get("title", "New Chat"),
        "history": sess.get("history", []),
        "updated_at": datetime.now().isoformat()
    }
    try:
        with open(hist_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass

@app.get("/api/sessions")
def list_sessions():
    """Lists saved session summaries for the WebUI conversation drawer (excludes incognito sessions)."""
    sessions_list = []
    for f in _sessions_dir.glob("*.json"):
        if f.stem.startswith("incognito_"):
            continue
        try:
            with open(f, "r", encoding="utf-8") as fp:
                d = json.load(fp)
                hist = d.get("history", [])
                if not hist:
                    continue
                sessions_list.append({
                    "id": d.get("id", f.stem),
                    "title": d.get("title", "Chat Session"),
                    "updated_at": d.get("updated_at", ""),
                    "message_count": len(hist),
                })
        except Exception:
            pass
    # Also include in-memory sessions that actually have messages (excluding incognito and empty drafts)
    for s_id, s_data in _sessions.items():
        if s_data.get("is_incognito") or s_id.startswith("incognito_"):
            continue
        hist = s_data.get("history", [])
        if not hist:
            continue
        if not any(item["id"] == s_id for item in sessions_list):
            sessions_list.append({
                "id": s_id,
                "title": s_data.get("title", "New Chat"),
                "updated_at": s_data.get("created_at", ""),
                "message_count": len(hist),
            })
    # Sort latest first
    sessions_list.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return {"sessions": sessions_list}

@app.get("/api/sessions/{session_id}")
def get_session_detail(session_id: str):
    sess = get_session(session_id)
    return {
        "id": session_id,
        "title": sess.get("title", "Chat Session"),
        "history": sess.get("history", [])
    }

@app.api_route("/api/sessions/{session_id}", methods=["DELETE", "POST"])
def delete_session(session_id: str):
    with _engine_lock:
        sess = _sessions.pop(session_id, None)
        if sess and "engine" in sess:
            try:
                sess["engine"].clear_session()
            except Exception:
                pass
    hist_file = _sessions_dir / f"{session_id}.json"
    if hist_file.exists():
        try:
            hist_file.unlink()
        except Exception:
            pass
    return {"status": "ok", "deleted": session_id}

@app.get("/api/subagents")
def get_subagents_status(session_id: Optional[str] = None):
    """Returns the latest active/recent subagent swarm snapshot for the Live Swarm Visualizer."""
    workers = []
    swarm_id = ""
    if session_id:
        if session_id in _sessions:
            eng = _sessions[session_id].get("engine")
            if eng:
                lock = getattr(eng, "_subagent_status_lock", None)
                if lock:
                    with lock:
                        workers = list(getattr(eng, "subagent_statuses", {}).values())
                else:
                    workers = list(getattr(eng, "subagent_statuses", {}).values())
                swarm_id = getattr(eng, "_active_swarm_id", "")
    else:
        eng = get_engine()
        workers = list(getattr(eng, "subagent_statuses", {}).values())
        swarm_id = getattr(eng, "_active_swarm_id", "")
        if not workers:
            for s_data in _sessions.values():
                if s_data.get("is_incognito"):
                    continue
                s_eng = s_data.get("engine")
                if s_eng and getattr(s_eng, "subagent_statuses", None):
                    workers = list(s_eng.subagent_statuses.values())
                    swarm_id = getattr(s_eng, "_active_swarm_id", "")
                    break
    workers.sort(key=lambda w: w.get("index", 0))
    return {"status": "ok", "swarm_id": swarm_id, "workers": workers}


class SteerRequest(BaseModel):
    session_id: Optional[str] = None
    target: str = ""
    instruction: str = ""
    command: Optional[str] = None


@app.post("/api/steer")
def steer_active_agent(req: SteerRequest):
    """Non-blocking endpoint to steer a running subagent (@role/@name) or active turn mid-execution."""
    from sarathi_core.tools import steer_subagent

    eng = get_engine()
    if req.session_id and req.session_id in _sessions:
        eng = _sessions[req.session_id].get("engine") or eng

    target = str(req.target or "").strip()
    instruction = str(req.instruction or "").strip()
    if req.command:
        raw = req.command.strip()
        if raw.lower().startswith("/steer"):
            raw = raw[6:].strip()
        if raw.startswith("@"):
            parts = raw.split(None, 1)
            target = parts[0]
            instruction = parts[1].strip() if len(parts) > 1 else ""
        else:
            instruction = raw

    res = steer_subagent(eng, target=target, instruction=instruction)
    return {"status": "ok" if res.get("ok") else "error", **res}


class ThinkingEffortRequest(BaseModel):
    session_id: Optional[str] = None
    thinking_effort: str = "low"


@app.post("/api/thinking")
def set_thinking_effort(req: ThinkingEffortRequest):
    """Dynamically updates thinking_effort ('none', 'low', 'medium', 'high') for the active model."""
    effort = str(req.thinking_effort or "low").strip().lower()
    if effort not in ("none", "low", "medium", "high"):
        raise HTTPException(status_code=400, detail="Invalid thinking_effort. Use: none, low, medium, high.")

    targets = [get_engine()]
    if req.session_id and req.session_id in _sessions:
        s_eng = _sessions[req.session_id].get("engine")
        if s_eng and s_eng not in targets:
            targets.append(s_eng)

    for t in targets:
        t.config.setdefault("generation", {})["thinking_effort"] = effort

    return {"status": "ok", "thinking_effort": effort}


class SwitchModelRequest(BaseModel):
    session_id: Optional[str] = None
    provider: Optional[str] = None
    model_name: Optional[str] = None


def _get_provider_models(eng: SarathiEngine, prov: str) -> List[Dict[str, Any]]:
    from sarathi_core.model_catalog import MODEL_CATALOG
    p_low = str(prov or "local").lower()
    if p_low in ("local", "strata", "ollama"):
        return [{
            "provider": p_low,
            "model_name": eng.get_active_model_display(),
            "raw_model": eng.model_name,
            "tag": "Loaded",
            "ctx_size": eng.ctx_size or 16384,
        }]
    target_keys = {"freellm", "nvidia"} if p_low in ("nvidia", "freellm") else {p_low}
    items = []
    seen = set()
    for entry in MODEL_CATALOG:
        if str(entry.get("provider", "")).lower() in target_keys:
            m_name = entry.get("model_name", "")
            if m_name and m_name not in seen:
                seen.add(m_name)
                items.append({
                    "provider": p_low,
                    "model_name": m_name,
                    "raw_model": m_name,
                    "tag": entry.get("tag", p_low.title()),
                    "ctx_size": entry.get("ctx_size", 32768),
                })
    # Also include configured provider default model if not already in catalog
    prov_cfg = eng.config.get("providers", {}).get("freellm" if p_low == "nvidia" else p_low, {})
    cfg_model = prov_cfg.get("model_name")
    if cfg_model and cfg_model not in seen:
        items.insert(0, {
            "provider": p_low,
            "model_name": cfg_model,
            "raw_model": cfg_model,
            "tag": "Configured",
            "ctx_size": prov_cfg.get("ctx_size", 32768),
        })
    return items


@app.get("/api/models")
def list_models_and_providers(session_id: Optional[str] = None):
    eng = get_engine()
    if session_id and session_id in _sessions:
        eng = _sessions[session_id].get("engine") or eng
    prov = str(getattr(eng, "active_provider", "local") or "local").lower()
    is_local = prov in ("local", "strata", "ollama")
    gen_cfg = eng.config.get("generation", {})
    return {
        "status": "ok",
        "active_provider": prov,
        "active_model": eng.get_active_model_display(),
        "raw_model": eng.model_name,
        "is_local": is_local,
        "thinking_effort": str(gen_cfg.get("thinking_effort", "low") or "low").lower(),
        "models": _get_provider_models(eng, prov),
        "providers": [
            {"id": "nvidia", "label": "NVIDIA NIM", "desc": "Free NVIDIA NIM models (Llama 3.3, DeepSeek R1/V3, Nemotron)"},
            {"id": "local", "label": "Local", "desc": "Local llama-server / OpenAI-compatible endpoint"},
            {"id": "gemini", "label": "Google Gemini", "desc": "Gemini 2.0 Flash / 1.5 Pro via Google AI"},
            {"id": "groq", "label": "Groq", "desc": "Ultra-fast Llama 3.3 / 3.1 inference"},
            {"id": "openrouter", "label": "OpenRouter", "desc": "460+ free & paid OpenRouter models"},
            {"id": "grok", "label": "xAI Grok", "desc": "Grok models via x.ai"},
            {"id": "openai", "label": "OpenAI", "desc": "GPT-4o / GPT-4o-mini"},
            {"id": "ollama", "label": "Ollama", "desc": "Local or tunneled Ollama models"},
        ],
    }


@app.post("/api/models/switch")
def switch_model_endpoint(req: SwitchModelRequest):
    from sarathi_core.model_catalog import MODEL_CATALOG

    targets = [get_engine()]
    if req.session_id and req.session_id in _sessions:
        s_eng = _sessions[req.session_id].get("engine")
        if s_eng and s_eng not in targets:
            targets.append(s_eng)

    target_prov = str(req.provider or targets[0].active_provider or "local").strip().lower()
    target_model = str(req.model_name or "").strip() or None

    for t in targets:
        try:
            if req.provider:
                providers_cfg = t.config.get("providers", {})
                cfg_key = "freellm" if target_prov == "nvidia" and "nvidia" not in providers_cfg and "freellm" in providers_cfg else target_prov
                if cfg_key in providers_cfg:
                    t.switch_provider(target_prov, custom_model=target_model)
                else:
                    # Fallback to first matching catalog entry when provider is not in config.yaml
                    lookup_keys = {"freellm", "nvidia"} if target_prov in ("nvidia", "freellm") else {target_prov}
                    cat_entry = next((m for m in MODEL_CATALOG if str(m.get("provider", "")).lower() in lookup_keys), None)
                    if not cat_entry:
                        raise ValueError(f"Unknown provider '{target_prov}'.")
                    raw_key = cat_entry.get("api_key", "not-needed")
                    resolved_key = t._resolve_api_key(raw_key)
                    t.set_model(
                        model_name=target_model or cat_entry["model_name"],
                        base_url=cat_entry["base_url"],
                        api_key=resolved_key,
                        ctx_size=cat_entry.get("ctx_size", 32768),
                        provider_name=target_prov,
                    )
            elif target_model:
                t.set_model(model_name=target_model)
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    primary = targets[0]
    prov = str(getattr(primary, "active_provider", target_prov) or "local").lower()
    return {
        "status": "ok",
        "active_provider": prov,
        "active_model": primary.get_active_model_display(),
        "raw_model": primary.model_name,
        "is_local": prov in ("local", "strata", "ollama"),
        "models": _get_provider_models(primary, prov),
    }


@app.get("/api/status", response_model=SystemStatusResponse)
def get_system_status():
    eng = get_engine()
    sec_cfg = eng.config.get("security", {})
    gen_cfg = eng.config.get("generation", {})
    return SystemStatusResponse(
        status="online",
        active_model=eng.get_active_model_display(),
        active_provider=eng.active_provider,
        base_url=eng.base_url,
        ctx_size=eng.ctx_size or 16384,
        working_dir=str(eng.guardrail.working_dir),
        security_mode=sec_cfg.get("mode", "moderate"),
        thinking_effort=str(gen_cfg.get("thinking_effort", "low") or "low").lower(),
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

@app.get("/api/tools")
def get_system_tools():
    """Returns all registered core tools, dynamic tools, and MCP servers with schemas and descriptions."""
    eng = get_engine()
    categories = {
        "core": {
            "title": "Core File & System Engine",
            "description": "Essential file inspection, editing, command execution, and runtime telemetry tools.",
            "tools": []
        },
        "browser": {
            "title": "Web Search & Extraction",
            "description": "Live web search, Firecrawl scraping, and HTML content browsing.",
            "tools": []
        },
        "memory": {
            "title": "FTS5 Memory, Skills & Subagents",
            "description": "Persistent memory indexing, skill workflows, and autonomous subagent delegation.",
            "tools": []
        },
        "utilities": {
            "title": "Storage Calculators & Helpers",
            "description": "Mainframe DASD cylinder and disk unit conversion utilities.",
            "tools": []
        },
        "mcp": {
            "title": "MCP Tool Connectors",
            "description": "External Model Context Protocol servers and integration tools.",
            "tools": []
        }
    }

    # Group known tools
    core_names = {"list_files", "read_file", "write_file", "replace_file_content", "run_command", "set_cwd", "get_runtime_info"}
    browser_names = {"web_search", "browse_page"}
    memory_names = {"update_memory", "clear_memory", "search_memory", "create_skill", "list_skills", "read_skill", "create_dynamic_tool", "delegate_task"}
    util_names = {"cyl_to_gb", "gb_to_cyl"}

    for name, meta in eng.tools.items():
        tool_item = {
            "name": name,
            "description": meta.get("description", ""),
            "parameters": meta.get("schema", {}).get("properties", {}),
            "required": meta.get("schema", {}).get("required", [])
        }
        if name in core_names:
            categories["core"]["tools"].append(tool_item)
        elif name in browser_names:
            categories["browser"]["tools"].append(tool_item)
        elif name in memory_names:
            categories["memory"]["tools"].append(tool_item)
        elif name in util_names:
            categories["utilities"]["tools"].append(tool_item)
        else:
            categories["core"]["tools"].append(tool_item)

    # MCP servers
    for srv_name, srv_conf in eng.config.get("mcp_servers", {}).items():
        categories["mcp"]["tools"].append({
            "name": srv_name,
            "description": f"MCP Server: command='{srv_conf.get('command', '')}', args={srv_conf.get('args', [])}",
            "is_server": True,
            "parameters": {},
            "required": []
        })

    return {
        "status": "ok",
        "categories": categories,
        "total_tools": sum(len(c["tools"]) for c in categories.values())
    }

@app.get("/api/config")
def get_current_configuration():
    """Returns current active system configuration for the WebUI Settings modal."""
    eng = get_engine()
    from sarathi_core.config_manager import load_config
    cfg = load_config()
    # Mask API keys for security, keep safe representation
    providers = {}
    for p_name, p_data in cfg.get("providers", {}).items():
        prov_copy = dict(p_data)
        raw_key = prov_copy.get("api_key", "")
        if raw_key and raw_key not in ["not-needed", "none-reqd"] and not raw_key.endswith("_API_KEY"):
            prov_copy["api_key_masked"] = raw_key[:4] + "••••" + raw_key[-4:] if len(raw_key) > 8 else "••••••••"
        else:
            prov_copy["api_key_masked"] = raw_key
        providers[p_name] = prov_copy

    return {
        "status": "ok",
        "server": cfg.get("server", {}),
        "providers": providers,
        "active_provider": eng.active_provider,
        "active_model": eng.get_active_model_display(),
        "generation": cfg.get("generation", {}),
        "agentic": cfg.get("agentic", {}),
        "webui": cfg.get("webui", {}),
        "security": cfg.get("security", {}),
        "mcp_servers": cfg.get("mcp_servers", {})
    }

@app.post("/api/config")
async def update_configuration(update_data: Dict[str, Any]):
    """Saves updated settings and updates in-memory engine and disk config.yaml."""
    eng = get_engine()
    from sarathi_core.config_manager import load_config, save_config
    cfg = load_config()

    with _engine_lock:
        # 1. Update generation parameters
        if "generation" in update_data and isinstance(update_data["generation"], dict):
            if "generation" not in cfg:
                cfg["generation"] = {}
            cfg["generation"].update(update_data["generation"])
            eng.config["generation"] = cfg["generation"]

        # 2. Update webui preferences
        if "webui" in update_data and isinstance(update_data["webui"], dict):
            if "webui" not in cfg:
                cfg["webui"] = {}
            cfg["webui"].update(update_data["webui"])
            eng.config["webui"] = cfg["webui"]

        # 3. Update agentic settings
        if "agentic" in update_data and isinstance(update_data["agentic"], dict):
            if "agentic" not in cfg:
                cfg["agentic"] = {}
            cfg["agentic"].update(update_data["agentic"])
            eng.config["agentic"] = cfg["agentic"]

        # 4. Update server / active model or API key if provided
        if "server" in update_data and isinstance(update_data["server"], dict):
            srv_up = update_data["server"]
            if "server" not in cfg:
                cfg["server"] = {}
            for k, v in srv_up.items():
                if v is not None:
                    cfg["server"][k] = v
                    eng.config["server"][k] = v
            if "model_name" in srv_up and srv_up["model_name"]:
                eng.model_name = eng._format_model_name(srv_up["model_name"])
            if "api_key" in srv_up and srv_up["api_key"] and not srv_up["api_key"].startswith("••"):
                eng.api_key = eng._resolve_api_key(srv_up["api_key"])
                eng.client = OpenAI(base_url=eng.base_url, api_key=eng.api_key)

        save_config(cfg)

        # Propagate to active sessions
        for s in _sessions.values():
            s_eng = s.get("engine")
            if s_eng:
                s_eng.config = cfg
                if "generation" in cfg:
                    s_eng.config["generation"] = cfg["generation"]
                if "server" in cfg and "model_name" in cfg["server"]:
                    s_eng.model_name = eng.model_name

    return {"status": "ok", "message": "Settings successfully applied and saved."}

@app.post("/api/config/reset")
def reset_configuration_defaults():
    """Resets configuration to repository default parameters."""
    eng = get_engine()
    from sarathi_core.config_manager import DEFAULT_CONFIG, save_config
    import copy
    default_copy = copy.deepcopy(DEFAULT_CONFIG)
    with _engine_lock:
        eng.config = default_copy
        save_config(default_copy)
        for s in _sessions.values():
            s_eng = s.get("engine")
            if s_eng:
                s_eng.config = copy.deepcopy(default_copy)
    return {"status": "ok", "message": "Configuration reset to defaults.", "config": default_copy}

@app.post("/api/chat")
def http_chat_turn(req: ChatTurnRequest):
    eng = get_engine()
    with _engine_lock:
        ans = eng.run_agent_turn(req.query)
    return {"answer": ans}

@app.post("/api/upload")
async def upload_and_ingest_file(file: UploadFile = File(...)):
    """
    Receives file upload from the WebUI (+ attachment button or drag-and-drop),
    saves it into the working directory uploads folder, and automatically ingests
    it into the Chroma vector store for RAG if supported.
    """
    eng = get_engine()
    uploads_dir = Path("./sarathi_memory/uploads")
    uploads_dir.mkdir(parents=True, exist_ok=True)

    # Sanitize filename
    safe_filename = Path(file.filename or "uploaded_file").name
    dest_path = uploads_dir / safe_filename

    content = await file.read()
    with open(dest_path, "wb") as f:
        f.write(content)

    # Image files are preserved for direct LLM multimodal vision, not split by Chroma text loader
    image_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
    is_image = dest_path.suffix.lower() in image_exts
    ingest_result = ""

    if is_image:
        ingest_result = "Image ready for multimodal vision analysis"
    else:
        try:
            if hasattr(eng, "ingestion_engine") and eng.ingestion_engine:
                res = eng.ingestion_engine.ingest_path(dest_path)
                ingest_result = str(res)
        except Exception as e:
            ingest_result = f"Ingestion notice: {e}"

    return {
        "status": "ok",
        "filename": safe_filename,
        "path": str(dest_path).replace("\\", "/"),
        "size_bytes": len(content),
        "is_image": is_image,
        "ingest_result": ingest_result
    }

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
    Real-time bidirectional WebSocket streaming endpoint with Multi-Client / Multi-Tab Session Isolation.
    Query param: ?session_id=<id>
    """
    await websocket.accept()
    query_params = dict(websocket.query_params)
    session_id = query_params.get("session_id", "default_session")
    is_incognito = query_params.get("incognito", "false").lower() in ["1", "true", "yes"]

    session = get_session(session_id, is_incognito=is_incognito)
    eng: SarathiEngine = session["engine"]
    sess_lock: threading.Lock = session["lock"]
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
                        with sess_lock:
                            try:
                                cmd_res = commands.execute_capture(query_text, eng)
                                msg_queue.put({"type": "command_result", "payload": {
                                    "command": query_text,
                                    "result": cmd_res,
                                    "is_incognito": eng.incognito_mode
                                }})
                                if query_text.strip().lower() in ["/clear", "/new"]:
                                    session["history"] = []
                                    save_session_to_disk(session_id)
                                elif query_text.strip().lower().startswith("/incognito") or query_text.strip().lower().startswith("/temp"):
                                    session["is_incognito"] = eng.incognito_mode
                            except Exception as e:
                                msg_queue.put({"type": "error", "payload": {"error": f"Command error: {e}"}})

                    await loop.run_in_executor(None, run_command_in_thread)
                    continue

                cancel_evt = threading.Event()
                eng.cancellation_event = cancel_evt

                def swarm_cb(workers_snapshot):
                    msg_queue.put({
                        "type": "swarm_status",
                        "payload": {
                            "swarm_id": getattr(eng, "_active_swarm_id", ""),
                            "session_id": session_id,
                            "workers": workers_snapshot,
                        },
                    })

                def run_turn_in_thread():
                    with sess_lock:
                        eng.token_callback = token_cb
                        eng.tool_callback = tool_cb
                        eng.hitl_callback = hitl_cb
                        eng.subagent_status_callback = swarm_cb
                        try:
                            # Update session title from first user query if still default
                            if session.get("title") in ["New Chat", "Chat Session"] or not session.get("title"):
                                session["title"] = query_text[:32] + ("..." if len(query_text) > 32 else "")

                            final_res = eng.run_agent_turn(query_text)
                            
                            # Append to session history and persist with secret redaction
                            from sarathi_core.tinyjuice import tiny_juice
                            sanitized_answer = tiny_juice.redact_secrets(final_res)
                            session["history"].append({"role": "user", "content": query_text})
                            session["history"].append({"role": "assistant", "content": sanitized_answer})
                            save_session_to_disk(session_id)

                            msg_queue.put({"type": "final_answer", "payload": {
                                "answer": sanitized_answer,
                                "session_id": session_id,
                                "title": session["title"],
                                "is_incognito": session.get("is_incognito", False)
                            }})
                        except Exception as e:
                            msg_queue.put({"type": "error", "payload": {"error": str(e)}})
                        finally:
                            eng.token_callback = None
                            eng.tool_callback = None
                            eng.hitl_callback = None
                            eng.subagent_status_callback = None
                            eng.cancellation_event = None

                await loop.run_in_executor(None, run_turn_in_thread)

    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception as e:
        pass
    finally:
        sender_coro.cancel()
        # If this was an incognito session, purge all in-memory history when disconnected
        if session.get("is_incognito") or session_id.startswith("incognito_"):
            with _engine_lock:
                eng.clear_session()
                _sessions.pop(session_id, None)

# Embedded Web UI Route for instant zero-dependency glassmorphic dashboard
@app.get("/", response_class=HTMLResponse)
def get_dashboard_html():
    html_file = Path(__file__).parent / "static" / "index.html"
    if html_file.exists():
        with open(html_file, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Sarathi Autonomous Co-Pilot Gateway Online</h1>"

_uvicorn_server = None


def stop_gateway_server() -> bool:
    """Gracefully stops the background uvicorn WebUI gateway without exiting Sarathi TUI."""
    global _uvicorn_server
    if _uvicorn_server is not None:
        _uvicorn_server.should_exit = True
        _uvicorn_server = None
        return True
    return False


def run_gateway_server(host: str = "127.0.0.1", port: int = 7700):
    global _uvicorn_server
    import uvicorn
    print(f"\n[Sarathi Gateway] Starting server on http://{host}:{port}")
    print(f"[Sarathi Gateway] Modern Glassmorphism Dashboard: http://{host}:{port}/")
    print(f"[Sarathi Gateway] WebSocket Streaming Protocol: ws://{host}:{port}/ws/agent\n")
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    _uvicorn_server = uvicorn.Server(config)
    _uvicorn_server.run()

if __name__ == "__main__":
    run_gateway_server()
