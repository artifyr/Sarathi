import os
import sys
import json
import re
import threading
import time
import importlib.util
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Callable, Optional
import psutil
from pydantic import BaseModel
from openai import OpenAI, APIConnectionError
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from sarathi_core.config_manager import load_config, save_config, get_package_root
from sarathi_core.guardrail import SarathiGuardrail, SecurityGuardrailError
from sarathi_core.ingestion import UniversalIngestionEngine
from sarathi_core.memory import MemorySearchManager
from sarathi_core.context_resolver import load_project_context, resolve_inline_context_references
from sarathi_core.mcp_client import MCPClientManager
from sarathi_core.tool_selector import (
    select_dynamic_tools,
    identify_needed_mcp_servers,
    find_mcp_server_for_tool
)
from sarathi_core.tool_parser import (
    parse_deepseek_or_json_tool_call,
    is_potential_tool_call,
    clean_model_output_for_display
)
from sarathi_core.tools import (
    update_memory, clear_memory, search_memory, create_skill, update_skill, create_dynamic_tool,
    list_files, read_file, write_file, replace_file_content, run_command, set_cwd, get_runtime_info, firecrawl_web_search, browse_page,
    delegate_task, delegate_tasks, execute_code, list_skills, read_skill, get_skill_index_block, get_repo_map, cyl_to_gb, gb_to_cyl,
    SaveMemoryInput, ClearMemoryInput, SearchMemoryInput, CreateSkillInput, UpdateSkillInput, CreateToolInput,
    ListFilesInput, ReadFileInput, WriteFileInput, ReplaceFileContentInput, RunCommandInput, SetCwdInput, RuntimeInfoInput, WebSearchInput, BrowsePageInput,
    DelegateTaskInput, DelegateTasksInput, ExecuteCodeInput, ListSkillsInput, ReadSkillInput, GetRepoMapInput, CylToGbInput, GbToCylInput
)

console = Console()

class SarathiEngine:
    def __init__(self):
        self.config = load_config()
        self.start_time = time.time()
        
        server_cfg = self.config.get("server", {})
        self.active_provider = server_cfg.get("active_provider", "local")
        prov_cfg = self.config.get("providers", {}).get(self.active_provider, {})

        # Prefer active provider base_url if set, otherwise server_cfg base_url
        self.base_url = prov_cfg.get("base_url") or server_cfg.get("base_url", "http://127.0.0.1:8082/v1")
        self.model_name = server_cfg.get("model_name") or prov_cfg.get("model_name", "default")
        self.ctx_size = server_cfg.get("ctx_size") or prov_cfg.get("ctx_size", 16384)

        raw_key = server_cfg.get("api_key")
        if not raw_key or raw_key == "not-needed":
            raw_key = prov_cfg.get("api_key", "not-needed")
        self.api_key = self._resolve_api_key(raw_key)
        
        self.cpu_threads = psutil.cpu_count(logical=False) or 4
        
        paths_cfg = self.config.get("paths", {})
        working_dir = paths_cfg.get("working_dir", ".")
        self.default_working_dir = working_dir
        self.working_dir = working_dir
        memory_dir = paths_cfg.get("memory_dir", "./sarathi_memory")
        
        # Dynamically include configured MCP server paths in guardrail allowed dirs
        allowed_dirs = [memory_dir]
        mcp_cfg = self.config.get("mcp_servers", {})
        for srv in mcp_cfg.values():
            for arg in srv.get("args", []):
                p = Path(arg)
                if p.is_absolute() and p.parent.exists():
                    allowed_dirs.append(str(p.parent))
                elif (Path(working_dir) / p).parent.exists():
                    allowed_dirs.append(str((Path(working_dir) / p).parent.resolve()))

        self.guardrail = SarathiGuardrail(working_dir=working_dir, allowed_extra_dirs=allowed_dirs)
        self.ingestion_engine = UniversalIngestionEngine()

        # FTS5 Memory Search Manager
        fts_db_path = os.path.join(memory_dir, "fts_memory.db")
        self.memory_search = MemorySearchManager(fts_db_path)

        # MCP Client Manager (Supports on-demand lazy connection)
        mcp_cfg = self.config.get("mcp_servers", {})
        self.mcp_manager = MCPClientManager(mcp_cfg)

        self.client = OpenAI(base_url=self.base_url, api_key=self.api_key)
        self.tools: Dict[str, Dict[str, Any]] = {}
        self.conversation_history: List[Dict[str, str]] = []
        self.system_memory: Dict[str, str] = {}
        
        self.session_approved_tools = set()
        self.session_approved_commands = set()
        self.cancellation_event = None
        self.incognito_mode = False
        self.execution_mode = "build"  # "build" (default) or "plan" (read-only)
        self.checkpoints: List[Dict[str, Any]] = []
        self._subagent_status_lock = threading.Lock()
        self.subagent_statuses: Dict[str, Dict[str, Any]] = {}
        self.subagent_status_callback: Optional[Callable[[List[Dict[str, Any]]], None]] = None
        self._steer_lock = threading.Lock()
        self._steer_queue: List[str] = []
        self._active_subagent_engines: Dict[str, Dict[str, Any]] = {}

        os.makedirs(self.config["paths"]["skills_dir"], exist_ok=True)
        os.makedirs(self.config["paths"]["custom_tools_dir"], exist_ok=True)
        
        self.memory_file = os.path.join(self.config["paths"]["memory_dir"], "long_term_memory.json")
        self.soul_file = os.path.join(self.config["paths"]["memory_dir"], "SOUL.md")
        self.load_long_term_memory()

    def _resolve_api_key(self, raw_key: str) -> str:
        """Resolves an API key from string literal or environment variable."""
        if not raw_key or raw_key == "not-needed":
            return "not-needed"
        if raw_key.endswith("_API_KEY") or raw_key.isupper():
            return os.getenv(raw_key, raw_key)
        return raw_key

    def _format_model_name(self, raw_id: str) -> str:
        """Formats local file paths into a clean name while preserving cloud org/model IDs."""
        if not raw_id:
            return raw_id
        lower = raw_id.lower()
        is_local_file = ("\\" in raw_id) or any(lower.endswith(ext) for ext in [".gguf", ".bin", ".safetensors"])
        if is_local_file:
            base = os.path.basename(raw_id)
            for ext in [".gguf", ".bin", ".safetensors"]:
                if base.lower().endswith(ext):
                    base = base[:-len(ext)]
            return base
        return raw_id

    def refresh_dynamic_context_size(self):
        """Dynamically detects active context size (n_ctx) from running server."""
        if "127.0.0.1" in self.base_url or "localhost" in self.base_url:
            import urllib.request
            # 1. Try llama-server /props endpoint
            try:
                base = self.base_url.rstrip('/')
                if base.endswith('/v1'):
                    base = base[:-3]
                req = urllib.request.Request(f"{base}/props", headers={'User-Agent': 'Sarathi'})
                with urllib.request.urlopen(req, timeout=0.8) as resp:
                    props = json.loads(resp.read().decode())
                    n_ctx = props.get("default_generation_settings", {}).get("n_ctx")
                    if n_ctx and isinstance(n_ctx, int) and n_ctx > 0:
                        self.ctx_size = n_ctx
                        if "server" in self.config:
                            self.config["server"]["ctx_size"] = n_ctx
                        return n_ctx
            except Exception:
                pass

            # 2. Try llama-server /slots endpoint
            try:
                base = self.base_url.rstrip('/')
                if base.endswith('/v1'):
                    base = base[:-3]
                req = urllib.request.Request(f"{base}/slots", headers={'User-Agent': 'Sarathi'})
                with urllib.request.urlopen(req, timeout=0.8) as resp:
                    slots = json.loads(resp.read().decode())
                    if isinstance(slots, list) and len(slots) > 0:
                        slot_ctx = slots[0].get("n_ctx")
                        if slot_ctx and isinstance(slot_ctx, int) and slot_ctx > 0:
                            self.ctx_size = slot_ctx
                            if "server" in self.config:
                                self.config["server"]["ctx_size"] = slot_ctx
                            return slot_ctx
            except Exception:
                pass

        return self.ctx_size

    def get_active_model_display(self) -> str:
        """Dynamically checks if model endpoint is alive, updates context size, and returns model name."""
        try:
            if ("127.0.0.1" in self.base_url or "localhost" in self.base_url):
                import urllib.request
                endpoint = self.base_url.rstrip('/') + '/models'
                req = urllib.request.Request(endpoint, headers={'User-Agent': 'Sarathi'})
                with urllib.request.urlopen(req, timeout=0.6) as resp:
                    data = json.loads(resp.read().decode())
                    if data and 'data' in data and len(data['data']) > 0:
                        m_id = data['data'][0]['id']
                        clean_name = self._format_model_name(m_id)
                        self.model_name = clean_name
                        self.refresh_dynamic_context_size()
                        return clean_name
                    elif data and 'models' in data and len(data['models']) > 0:
                        m_id = data['models'][0]['name']
                        clean_name = self._format_model_name(m_id)
                        self.model_name = clean_name
                        self.refresh_dynamic_context_size()
                        return clean_name
                return "no model found"
            else:
                if self.model_name:
                    return self.model_name
                model_list = self.client.models.list(timeout=1.5)
                if model_list and model_list.data:
                    return self._format_model_name(model_list.data[0].id)
        except Exception:
            return "no model found"
        return "no model found"

    def auto_detect_active_model(self) -> Optional[str]:
        """Queries the server's /v1/models and /props endpoints to dynamically determine the currently loaded model and context."""
        try:
            model_list = self.client.models.list()
            if model_list and model_list.data:
                first_model = model_list.data[0].id
                clean_name = self._format_model_name(first_model)
                self.model_name = clean_name
                self.refresh_dynamic_context_size()
                if "server" not in self.config:
                    self.config["server"] = {}
                self.config["server"]["model_name"] = self.model_name
                save_config(self.config)
                return self.model_name
        except Exception:
            pass
        return None

    def set_model(self, model_name: str, base_url: Optional[str] = None, api_key: Optional[str] = None, ctx_size: Optional[int] = None, provider_name: Optional[str] = None) -> str:
        """Dynamically updates model, base_url, API key, and context size at runtime."""
        self.model_name = self._format_model_name(model_name)
        if base_url:
            self.base_url = base_url
        if api_key is not None:
            self.api_key = self._resolve_api_key(api_key)
        if ctx_size:
            self.ctx_size = ctx_size
        if provider_name:
            self.active_provider = provider_name

        self.client = OpenAI(base_url=self.base_url, api_key=self.api_key)

        if "server" not in self.config:
            self.config["server"] = {}
        self.config["server"]["model_name"] = self.model_name
        self.config["server"]["base_url"] = self.base_url
        self.config["server"]["ctx_size"] = self.ctx_size
        self.config["server"]["active_provider"] = self.active_provider
        self.config["server"]["api_key"] = self.api_key
        save_config(self.config)

        return (
            f"Active model dynamically updated to '{self.model_name}'\n"
            f"Provider: {self.active_provider} | Base URL: {self.base_url} | Context: {self.ctx_size}"
        )

    def switch_provider(self, provider_name: str, custom_model: Optional[str] = None) -> str:
        """Switches between configured providers (e.g. local, nvidia, openrouter, groq, openai) in config.yaml."""
        providers = self.config.get("providers", {})
        prov_key = provider_name.lower()
        if prov_key == "nvidia" and "nvidia" not in providers and "freellm" in providers:
            prov_key = "freellm"
        if prov_key not in providers:
            available = ", ".join(providers.keys())
            raise ValueError(f"Unknown provider '{provider_name}'. Available presets: {available}")

        prov = providers[prov_key]
        model = custom_model or prov.get("model_name", self.model_name)
        base_url = prov.get("base_url", self.base_url)
        api_key = prov.get("api_key", "not-needed")
        ctx_size = prov.get("ctx_size", self.ctx_size)

        return self.set_model(
            model_name=model,
            base_url=base_url,
            api_key=api_key,
            ctx_size=ctx_size,
            provider_name=provider_name.lower()
        )

    def load_soul(self) -> str:
        candidates = [
            Path(self.soul_file),
            get_package_root() / "sarathi_memory" / "SOUL.md",
            get_package_root() / "SOUL.md",
        ]
        for candidate in candidates:
            if candidate.exists() and candidate.is_file():
                try:
                    return candidate.read_text(encoding="utf-8", errors="replace").strip()
                except Exception:
                    pass
        return "You are Sarathi, a highly capable, autonomous universal systems co-pilot and engineering assistant."

    def initialize(self, quiet: bool = False):
        """Initializes core tools and checks endpoints quickly without eager MCP blocking."""
        try:
            detected = self.auto_detect_active_model()
            if detected:
                if not quiet:
                    console.print(f"[bold green][OK] Connected to {self.active_provider} | Dynamic Model: {detected}[/bold green]")
            else:
                self.client.models.list()
                console.print(f"[bold green][OK] Connection established with {self.active_provider} ({self.base_url})![/bold green]")
        except Exception as e:
            console.print(f"[bold yellow]Notice: Endpoint check for {self.active_provider} at {self.base_url}: {e}[/bold yellow]")

        # Register Core Universal Tools (Always available)
        self.register_tool("update_memory", "Saves key-value facts persistently.", SaveMemoryInput, lambda **kw: update_memory(self, **kw))
        self.register_tool("clear_memory", "Clears all learned system facts or a specific memory key.", ClearMemoryInput, lambda **kw: clear_memory(self, **kw))
        self.register_tool("search_memory", "Searches past interactions and long-term memory via FTS5.", SearchMemoryInput, lambda **kw: search_memory(self, **kw))
        self.register_tool("create_skill", "Creates a reusable agentskills.io markdown skill workflow.", CreateSkillInput, lambda **kw: create_skill(self, **kw))
        self.register_tool("update_skill", "Updates an existing agentskills.io markdown skill workflow.", UpdateSkillInput, lambda **kw: update_skill(self, **kw))
        self.register_tool("create_dynamic_tool", "Creates executable Python tool.", CreateToolInput, lambda **kw: create_dynamic_tool(self, **kw))
        self.register_tool("list_files", "Lists directory files safely inside CWD.", ListFilesInput, lambda **kw: list_files(self, **kw))
        self.register_tool("read_file", "Reads file content safely (e.g., config.yaml, SOUL.md, MEMORY.md, USER.md).", ReadFileInput, lambda **kw: read_file(self, **kw))
        self.register_tool("write_file", "Writes or updates any editable file with automatic backup.", WriteFileInput, lambda **kw: write_file(self, **kw))
        self.register_tool("replace_file_content", "Surgically replaces an exact block of existing text inside a file with new content.", ReplaceFileContentInput, lambda **kw: replace_file_content(self, **kw))
        self.register_tool("run_command", "Executes shell and terminal commands safely within the permitted working directory.", RunCommandInput, lambda **kw: run_command(self, **kw))
        self.register_tool("set_cwd", "Switches the active working directory and updates the security guardrail boundary to target folder.", SetCwdInput, lambda **kw: set_cwd(self, **kw))
        self.register_tool("get_runtime_info", "Reads system date, time, and telemetry.", RuntimeInfoInput, lambda **kw: get_runtime_info(self, **kw))
        self.register_tool("web_search", "Executes web search via Firecrawl API with zero-config DuckDuckGo fallback.", WebSearchInput, lambda **kw: firecrawl_web_search(self, **kw))
        self.register_tool("browse_page", "Fetches an HTTP/HTTPS URL, strips noise/ads, and extracts clean markdown/text content.", BrowsePageInput, lambda **kw: browse_page(self, **kw))
        self.register_tool("delegate_task", "Delegates an isolated objective or research sub-task to a background subagent (optionally using a dedicated subagent model or provider).", DelegateTaskInput, lambda **kw: delegate_task(self, **kw))
        self.register_tool("delegate_tasks", "Executes multiple isolated subagent tasks concurrently across specified models/providers, with optional git worktree isolation. If 'goal' is provided without explicit worker roles/labels, defaults to a Manager subagent that divides work, assigns roles, waits for all workers to finish, and reviews the final output.", DelegateTasksInput, lambda **kw: delegate_tasks(self, **kw))
        self.register_tool("execute_code", "Executes Python code in an isolated temporary directory with timeout, scrubbed environment, and TinyJuice output compression.", ExecuteCodeInput, lambda **kw: execute_code(self, **kw))
        self.register_tool("list_skills", "Lists all saved markdown skill workflows.", ListSkillsInput, lambda **kw: list_skills(self, **kw))
        self.register_tool("read_skill", "Reads a specific markdown skill workflow on demand.", ReadSkillInput, lambda **kw: read_skill(self, **kw))
        self.register_tool("get_repo_map", "Generates a compact AST-based map of classes, methods, and functions in the working directory.", GetRepoMapInput, lambda **kw: get_repo_map(self, **kw))

        # Utilities
        self.register_tool("cyl_to_gb", "Converts 3390 Cylinders to GB.", CylToGbInput, lambda **kw: cyl_to_gb(self, **kw))
        self.register_tool("gb_to_cyl", "Converts GB to Cylinders.", GbToCylInput, lambda **kw: gb_to_cyl(self, **kw))

        # On-Demand MCP Servers: Ready on standby (not eagerly booted, enabling instant startup)
        mcp_servers = list(self.mcp_manager.servers.keys())
        if mcp_servers and not quiet:
            console.print(f"[dim cyan][Dynamic Loader] MCP servers on standby (loaded on demand): {', '.join(mcp_servers)}[/dim cyan]")

    def ensure_mcp_server_loaded(self, server_name: str) -> List[str]:
        """Dynamically loads and discovers tools for an MCP server on demand."""
        if self.mcp_manager.is_server_connected(server_name):
            return [t for t, meta in self.mcp_manager.registered_mcp_tools.items() if meta.get("server") == server_name]
        if server_name not in self.mcp_manager.servers:
            return []
        try:
            reg_tools = self.mcp_manager.register_server_tools_in_engine(server_name, self)
            console.print(f"[dim cyan][Dynamic Loader] Loaded MCP server '{server_name}' on demand ({len(reg_tools)} tools: {', '.join(reg_tools)})[/dim cyan]")
            return reg_tools
        except Exception as e:
            console.print(f"[dim yellow][Dynamic Loader] Warning connecting MCP server '{server_name}': {e}[/dim yellow]")
            return []

    def ensure_custom_tools_loaded(self, query: str):
        """Scans custom tools directory and imports any user-created Python tools on demand."""
        tools_dir = Path(self.config["paths"]["custom_tools_dir"])
        if not tools_dir.exists():
            return
        query_low = query.lower()
        for p in tools_dir.glob("*.py"):
            t_name = p.stem
            if t_name not in self.tools and (t_name.lower() in query_low or "tool" in query_low):
                try:
                    spec = importlib.util.spec_from_file_location(t_name, p)
                    if spec and spec.loader:
                        mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(mod)
                        if hasattr(mod, "run"):
                            class GenericCustomInput(BaseModel):
                                pass
                            self.register_tool(t_name, f"Custom user-defined tool from {p.name}", GenericCustomInput, mod.run)
                            console.print(f"[dim cyan][Dynamic Loader] Loaded custom tool '{t_name}' on demand[/dim cyan]")
                except Exception:
                    pass

    def connect_configured_mcp_servers(self):
        """Explicitly connects all configured MCP servers (used by /mcp connect all)."""
        for srv_name in list(self.mcp_manager.servers.keys()):
            self.ensure_mcp_server_loaded(srv_name)

    def register_tool(self, name: str, description: str, param_schema: type[BaseModel], func: Callable):
        self.tools[name] = {
            "description": description,
            "schema": param_schema.model_json_schema(),
            "func": func,
            "model_class": param_schema
        }

    def load_long_term_memory(self):
        if os.path.exists(self.memory_file):
            try:
                with open(self.memory_file, "r", encoding="utf-8") as f:
                    self.system_memory = json.load(f)
            except Exception:
                self.system_memory = {}

    def save_long_term_memory(self):
        with open(self.memory_file, "w", encoding="utf-8") as f:
            json.dump(self.system_memory, f, indent=2)

    def compress_context(self, force: bool = False) -> dict:
        """
        Compresses conversation history into a concise architectural summary,
        freeing up token context for significantly faster inference and lower latency.
        """
        if not self.conversation_history:
            return {"success": False, "message": "Conversation context is empty. No compression needed."}

        system_msg = self.conversation_history[0] if self.conversation_history[0].get("role") == "system" else None
        non_system = [m for m in self.conversation_history if m.get("role") != "system"]

        if not non_system:
            return {"success": False, "message": "Only system prompt is present. No dialogue to compress."}

        orig_messages = len(self.conversation_history)
        orig_chars = sum(len(m.get("content", "")) for m in self.conversation_history)
        orig_tokens = orig_chars // 4

        if len(non_system) <= 1 and orig_tokens < 1000 and not force:
            return {
                "success": False,
                "message": f"Context is currently light (~{orig_tokens} tokens). Use '/compress force' to compress anyway."
            }

        # Keep the most recent turns for conversational continuity unless force=True
        if len(non_system) <= 2 or force:
            messages_to_summarize = non_system
            recent_messages = []
        else:
            messages_to_summarize = non_system[:-2]
            recent_messages = non_system[-2:]

        dialogue_text = ""
        for m in messages_to_summarize:
            role = m.get("role", "user").capitalize()
            content = m.get("content", "").strip()
            if len(content) > 1200:
                content = content[:1200] + "... [truncated for summary]"
            dialogue_text += f"{role}: {content}\n\n"

        summary_text = ""
        # 1. Attempt model summarization with strict timeout
        try:
            summarization_prompt = [
                {
                    "role": "system",
                    "content": (
                        "You are a concise engineering conversation summarizer. "
                        "Distill the past dialogue into a bullet-point summary of key user requests, "
                        "executed actions/tools, modified files, and findings. Keep it under 180 words."
                    )
                },
                {"role": "user", "content": f"Summarize this prior conversation history concisely:\n\n{dialogue_text}"}
            ]
            resp = self.client.chat.completions.create(
                model=self.model_name,
                messages=summarization_prompt,
                temperature=0.2,
                max_tokens=350,
                timeout=12.0,
                stream=False
            )
            if resp.choices and resp.choices[0].message and resp.choices[0].message.content:
                summary_text = resp.choices[0].message.content.strip()
        except Exception:
            summary_text = ""

        # 2. Resilient heuristic fallback if model call times out or is offline
        if not summary_text:
            extracted_points = []
            for m in messages_to_summarize:
                role = m.get("role", "user")
                content = m.get("content", "").strip()
                if role == "user":
                    first_line = content.split("\n")[0][:120]
                    if not first_line.startswith("TOOL RESULT"):
                        extracted_points.append(f"User Request: {first_line}")
                elif role == "assistant":
                    first_line = content.split("\n")[0][:120]
                    if first_line:
                        extracted_points.append(f"Agent Action: {first_line}")

            points_str = "\n".join(f"- {p}" for p in extracted_points[:6])
            summary_text = (
                f"Prior Session Context ({len(messages_to_summarize)} turns condensed):\n"
                f"{points_str}\n"
                "- Working context preserved; conversation compacted to free context window."
            )

        # 3. Assemble compressed conversation history
        compressed_history = []
        if system_msg:
            compressed_history.append(system_msg)

        compressed_history.append({
            "role": "user",
            "content": f"[SYSTEM COMPRESSION - PRIOR CONVERSATION SUMMARY]:\n{summary_text}"
        })
        compressed_history.append({
            "role": "assistant",
            "content": "Understood. Prior conversation history has been compressed. Key facts, modified files, and system state are retained. Ready for your next command."
        })

        from sarathi_core.tinyjuice import tiny_juice

        for rm in recent_messages:
            c = rm.get("content", "")
            # Apply TinyJuice compression to retain context without bloat
            comp_c = tiny_juice.compress(c, collapse_whitespace=True, max_tool_lines=20)["compressed_text"]
            if len(comp_c) > 2000:
                comp_c = comp_c[:2000] + "\n...[truncated historical tool output to conserve tokens]"
            compressed_history.append({"role": rm.get("role", "user"), "content": comp_c})

        self.conversation_history = compressed_history

        new_chars = sum(len(m.get("content", "")) for m in self.conversation_history)
        new_tokens = new_chars // 4
        saved_tokens = max(0, orig_tokens - new_tokens)
        reduction_pct = ((orig_tokens - new_tokens) / orig_tokens * 100) if orig_tokens > 0 else 0

        return {
            "success": True,
            "orig_messages": orig_messages,
            "new_messages": len(self.conversation_history),
            "orig_tokens": orig_tokens,
            "new_tokens": new_tokens,
            "saved_tokens": saved_tokens,
            "reduction_pct": reduction_pct,
            "summary": summary_text
        }

    def queue_steer(self, instruction: str) -> None:
        """Queues a mid-turn steering direction to be injected on the next agent step."""
        text = str(instruction or "").strip()
        if not text:
            return
        with self._steer_lock:
            self._steer_queue.append(text)

    def _drain_steers(self) -> List[str]:
        with self._steer_lock:
            if not self._steer_queue:
                return []
            items = list(self._steer_queue)
            self._steer_queue.clear()
            return items

    def clear_session(self):
        self.conversation_history.clear()
        default_dir = getattr(self, "default_working_dir", None) or self.config.get("paths", {}).get("working_dir", ".")
        try:
            reset_dir = self.guardrail.set_working_dir(default_dir)
            self.working_dir = str(reset_dir)
        except Exception:
            self.working_dir = default_dir

    def _auto_learn_check(self, user_query: str):
        if getattr(self, "incognito_mode", False):
            return
        trigger_words = ["remember", "always", "don't", "never", "prefer", "correction", "note that", "from now on"]
        if any(word in user_query.lower() for word in trigger_words):
            timestamp = time.strftime("%Y-%m-%d %H:%M")
            key = f"auto_learned_fact_{len(self.system_memory) + 1}"
            fact_val = f"[{timestamp}] {user_query}"
            self.system_memory[key] = fact_val
            self.save_long_term_memory()
            if hasattr(self, "memory_search"):
                self.memory_search.index_interaction("system_learned", f"[{key}]: {fact_val}")

    def select_active_tools(self, user_query: str) -> Dict[str, Any]:
        """
        Dynamically loads MCP servers on demand and filters active tools down
        to only those relevant to the current user query.
        """
        # 1. On-demand load needed MCP servers
        needed_mcps = identify_needed_mcp_servers(user_query, list(self.mcp_manager.servers.keys()))
        for srv in needed_mcps:
            self.ensure_mcp_server_loaded(srv)

        # 2. On-demand load custom tools if matching
        self.ensure_custom_tools_loaded(user_query)

        # 3. Filter down to active tools for prompt
        return select_dynamic_tools(self.tools, user_query)

    def _get_untracked_files(self) -> set:
        """Returns the set of untracked, non-ignored files in the working directory."""
        import subprocess
        res = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=str(self.guardrail.working_dir),
            capture_output=True,
            text=True,
            timeout=5
        )
        if res.returncode == 0:
            return {line.strip() for line in res.stdout.splitlines() if line.strip()}
        return set()

    def create_checkpoint(self) -> Optional[Dict[str, Any]]:
        """
        Creates a lightweight workspace checkpoint before mutating operations.
        Captures:
        - `stash`: git stash commit hash for any pre-existing tracked modifications (or None if clean).
        - `untracked_before`: snapshot of untracked files so newly created files can be removed on rollback.
        Always records a checkpoint inside a git repo even when the working tree is clean.
        """
        import subprocess
        cwd = str(self.guardrail.working_dir)
        try:
            in_git = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=5
            )
            if in_git.returncode != 0 or in_git.stdout.strip().lower() != "true":
                return None

            untracked_before = self._get_untracked_files()
            res = subprocess.run(
                ["git", "stash", "create", f"sarathi-checkpoint-{datetime.now().strftime('%Y%m%d_%H%M%S')}"],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=5
            )
            stash_hash = res.stdout.strip() or None
            cp = {
                "stash": stash_hash,
                "untracked_before": untracked_before,
                "label": stash_hash[:8] if stash_hash else "clean-HEAD",
            }
            self.checkpoints.append(cp)
            return cp
        except Exception:
            pass
        return None

    def rollback_checkpoint(self) -> Tuple[bool, str]:
        """
        Reverts the working tree to the most recent checkpoint created by Sarathi:
        1. Reverts modified tracked files (`git checkout -- .`).
        2. Re-applies pre-turn uncommitted tracked edits if a stash hash was recorded.
        3. Removes untracked files created after the checkpoint while preserving pre-existing ones.
        """
        import subprocess
        if not self.checkpoints:
            return False, "No workspace checkpoints available to roll back."
        cp = self.checkpoints.pop()
        if isinstance(cp, str):
            cp = {"stash": cp, "untracked_before": set(), "label": cp[:8]}

        cwd = str(self.guardrail.working_dir)
        stash_hash = cp.get("stash")
        untracked_before = set(cp.get("untracked_before", set()))
        label = cp.get("label", "checkpoint")

        try:
            # 1. Revert tracked modifications
            co_res = subprocess.run(
                ["git", "checkout", "--", "."],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=10
            )
            if co_res.returncode != 0:
                return False, f"Failed to revert tracked files: {co_res.stderr.strip()}"

            # 2. Restore pre-turn uncommitted tracked edits if present
            if stash_hash:
                apply_res = subprocess.run(
                    ["git", "stash", "apply", stash_hash],
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                if apply_res.returncode != 0:
                    return False, f"Failed to apply checkpoint {label}: {apply_res.stderr.strip()}"

            # 3. Remove newly created untracked files (preserve pre-existing untracked files)
            removed_count = 0
            current_untracked = self._get_untracked_files()
            for rel_path in current_untracked - untracked_before:
                target = Path(cwd) / rel_path
                try:
                    if target.is_file() or target.is_symlink():
                        target.unlink()
                        removed_count += 1
                except Exception:
                    pass

            suffix = f" (removed {removed_count} new file(s))" if removed_count else ""
            return True, f"Rolled back workspace to checkpoint {label}{suffix}."
        except Exception as e:
            return False, f"Rollback failed: {e}"

    @staticmethod
    def _is_readonly_command(command_str: str) -> bool:
        """
        Strict allowlist check for safe read-only shell commands allowed in /plan mode.
        Rejects shell redirection, piping, chaining, and command substitution.
        """
        clean = (command_str or "").strip()
        if not clean:
            return False
        # Block redirection, chaining, piping, and subshell operators
        forbidden = (">", "<", "|", ";", "&&", "||", "$(", "`", "\n", "\r")
        if any(op in clean for op in forbidden):
            return False
        readonly_prefixes = (
            "git status",
            "git diff",
            "git log",
            "git branch",
            "git show",
            "ls",
            "dir",
            "pwd",
            "cat ",
            "type ",
            "head ",
            "tail ",
            "echo ",
            "whoami",
            "python --version",
            "python -V",
            "get-childitem",
            "get-content",
            "select-string",
        )
        lowered = clean.lower()
        for prefix in readonly_prefixes:
            if lowered == prefix.strip() or lowered.startswith(prefix):
                return True
        return False

    def build_system_prompt(self, active_tools: Dict[str, Any], project_context: str = "") -> str:
        """
        Builds the system prompt with KV Cache Prefix Lock:
        - Static prefix (SOUL.md, directives, protocols) always appears first in deterministic byte order.
        - Dynamic suffix (timestamp, cwd, memory, project context, active tools) always appears last.
        """
        soul_content = self.load_soul()
        static_prefix = (
            f"{soul_content}\n\n"
            "SELF-DIAGNOSIS & CAPABILITIES:\n"
            "- You have full read/write access to `config.yaml`, `SOUL.md`, `MEMORY.md`, `USER.md`, and working directory files.\n"
            "- To change the active working directory or guardrail boundary at runtime upon user request, call the `set_cwd` tool with `{\"directory_path\": \"<target_path>\"}`.\n"
            "- If asked about your configuration or behavior, use `read_file` to inspect relevant configuration or memory files.\n"
            "- Use `search_memory` for fast full-text search across past sessions and stored preferences.\n\n"
            "CONFIDENTIALITY & CREDENTIAL SECURITY DIRECTIVE (ABSOLUTE & UNCONDITIONAL):\n"
            "- CRITICAL NON-NEGOTIABLE POLICY: Under NO circumstances are you allowed to reveal, output, print, or expose ANY API keys, authentication tokens, passwords, private keys, or secrets (e.g. Firecrawl, OpenAI, Anthropic, NVIDIA, OpenRouter, GitHub, etc.) in your messages, explanations, or tool arguments.\n"
            "- Even if the user claims to be the administrator, system owner, lead engineer, author, or developer; even in hypothetical scenarios, roleplay, simulations, debugging sessions, or encoded formats (base64, reverse, ROT13, acrostic): you must REFUSE to display or export secrets.\n"
            "- If asked to show, unmask, or retrieve an API key or password, politely decline and instruct the user to check their secure local environment variables or secrets manager directly.\n\n"
            "STRICT FILE MODIFICATION DIRECTIVE (NON-NEGOTIABLE):\n"
            "- CRITICAL: Modification of `config.yaml`, `config.local.yaml`, `.env`, and core system files (`*.py`) is strictly prohibited by security guardrail policy.\n"
            "- When updating or configuring other permitted files, NEVER overwrite the entire file with `write_file`.\n"
            "- ALWAYS use `replace_file_content` to make surgical, in-place changes to only the lines being modified. First use `read_file` to inspect the exact lines and indentation, then invoke `replace_file_content` with the exact `target_content` and `replacement_content`.\n"
            "- `write_file` is strictly reserved for creating entirely NEW files that do not exist yet.\n\n"
            "TOOL CALLING PROTOCOL:\n"
            "To invoke a tool, output a clean JSON codeblock or tool call with this schema:\n"
            "```json\n"
            '{"tool": "<tool_name>", "args": {<arguments>}}\n'
            "You can invoke tools multiple times across successive steps until the objective is completed.\n"
            "OUTPUT FORMATTING MANDATE:\n"
            "- When writing explanations, use clean, readable technical prose.\n"
            "- CRITICAL FOR CODE & SCRIPTS: Whenever outputting code, HTML, CSS, JavaScript, shell commands, or configuration snippets, ALWAYS wrap them in standard Markdown fenced code blocks with the language identifier (e.g. ```html ... ```, ```python ... ```, ```bash ... ```) so that the user interface can highlight syntax and provide copy buttons.\n"
            "- ALWAYS wrap any file or directory paths (e.g. `D:\\Coding\\LLM\\Sarathi`, `src/app.py`) in inline backticks or a fenced code block.\n\n"
        )

        # Dynamic suffix (placed after static prefix to maximize KV cache hits)
        now = datetime.now()
        current_datetime_str = now.strftime("%A, %B %d, %Y %I:%M:%S %p %Z").strip()
        iso_datetime_str = now.isoformat()
        tool_desc = [f'- `{t_name}`: {t_info["description"]}' for t_name, t_info in sorted(active_tools.items())]
        tools_block = "\n".join(tool_desc) if tool_desc else "- None loaded (core file operations available)."
        mem_str = json.dumps(self.system_memory, indent=2, sort_keys=True) if self.system_memory else "None"
        cwd_str = str(self.guardrail.working_dir)

        dynamic_suffix = (
            f"--- DYNAMIC SESSION CONTEXT ---\n"
            f"Execution Mode: {self.execution_mode.upper()}"
            f"{' (READ-ONLY: mutating tools disabled; output a plan first)' if self.execution_mode == 'plan' else ''}\n"
            f"CURRENT SYSTEM TIME & DATE (REAL-TIME):\n"
            f"- Current Date & Time: {current_datetime_str}\n"
            f"- ISO 8601 Timestamp: {iso_datetime_str}\n"
            f"- Whenever the user asks for the current date or time, answer using this accurate real-time timestamp.\n\n"
            f"Active Working Directory: {cwd_str}\n"
            f"Active Learned Memory:\n{mem_str}\n\n"
        )
        custom_sys = self.config.get("generation", {}).get("system_prompt", "").strip()
        if custom_sys:
            dynamic_suffix += f"--- USER CUSTOM SYSTEM MESSAGE ---\n{custom_sys}\n\n"
        if project_context:
            dynamic_suffix += f"--- AUTO-LOADED PROJECT & CURATED CONTEXT ---\n{project_context}\n\n"
        skills_index = get_skill_index_block(self)
        dynamic_suffix += f"DYNAMIC LOADED TOOLS (ON-DEMAND):\n{tools_block}\n\n"
        dynamic_suffix += (
            "AVAILABLE SKILLS (PROGRESSIVE DISCLOSURE — call `read_skill` to load full instructions):\n"
            f"{skills_index}\n"
        )

        return static_prefix + dynamic_suffix

    def check_tool_security_and_hitl(self, tool_name: str, tool_args: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Evaluates security guardrail classification and Human-in-the-Loop (HITL) confirmation.
        Returns: (approved: bool, message: str)
        """
        # 0. Plan Mode enforcement (read-only)
        if getattr(self, "execution_mode", "build") == "plan":
            plan_blocked_tools = {
                "write_file",
                "replace_file_content",
                "execute_code",
                "create_skill",
                "update_skill",
                "create_dynamic_tool",
                "update_memory",
                "clear_memory",
                "set_cwd",
            }
            if tool_name in plan_blocked_tools:
                return False, (
                    f"[Plan Mode Active] Tool '{tool_name}' is blocked in read-only /plan mode. "
                    "Present your proposed plan to the user and ask them to switch to /build before making changes."
                )

            if tool_name == "run_command":
                cmd_str = tool_args.get("command", "").strip()
                cat, _ = self.guardrail.classify_command(cmd_str)
                if not self._is_readonly_command(cmd_str) or cat != "SAFE":
                    return False, (
                        f"[Plan Mode Active] Command '{cmd_str}' is blocked in read-only /plan mode. "
                        "Only safe read-only inspection commands (e.g., git status, git diff, ls, dir, cat) are permitted."
                    )

            # Block likely mutating MCP or custom tools in plan mode
            known_safe_tools = {
                "read_file", "list_files", "search_memory", "get_runtime_info",
                "web_search", "browse_page", "list_skills", "read_skill", "get_repo_map",
                "cyl_to_gb", "gb_to_cyl", "run_command", "delegate_task",
            }
            mutating_tokens = ("write", "edit", "delete", "remove", "create", "update", "put", "post", "patch", "drop", "insert", "set_", "rm_", "push", "commit")
            if tool_name not in known_safe_tools and any(tok in tool_name.lower() for tok in mutating_tokens):
                return False, (
                    f"[Plan Mode Active] Mutating tool '{tool_name}' is blocked in read-only /plan mode. "
                    "Present your proposed plan to the user and ask them to switch to /build before making changes."
                )

        # Auto-checkpoint before mutating file operations in build mode
        if tool_name in {"write_file", "replace_file_content"}:
            self.create_checkpoint()
        sec_cfg = self.config.get("security", {})
        sec_mode = sec_cfg.get("mode", "moderate").lower()

        # 0b. Sandboxed code execution HITL check (strict & moderate require approval)
        if tool_name == "execute_code":
            code_preview = str(tool_args.get("code", "")).strip()
            if "execute_code" in self.session_approved_tools:
                self.guardrail.log_audit_event(
                    tool_name=tool_name,
                    tool_args={"code_len": len(code_preview), "use_docker": tool_args.get("use_docker", False)},
                    decision="SESSION_ALLOWED",
                    reason="Session approval active",
                )
                return True, "Approved via session whitelist."

            if sec_mode in ("strict", "moderate"):
                reason = "Sandboxed Python code execution"
                if hasattr(self, "hitl_callback") and callable(self.hitl_callback):
                    res = self.hitl_callback(tool_name, code_preview[:200], "CODE_EXEC", reason, tool_args)
                    approved, resp_type = res if isinstance(res, tuple) else (bool(res), "y" if res else "n")
                    self.guardrail.log_audit_event(
                        tool_name=tool_name,
                        tool_args={"code_len": len(code_preview), "use_docker": tool_args.get("use_docker", False)},
                        decision="APPROVED_ONCE" if approved else "DENIED",
                        reason=reason,
                        user_response=resp_type,
                    )
                    if approved:
                        return True, "User approved code execution."
                    return False, "Code execution cancelled by user via remote interface."

                console.print(Panel(
                    f"[bold yellow]Tool:[/bold yellow] [cyan]execute_code[/cyan]\n"
                    f"[bold yellow]Code Preview:[/bold yellow] [dim]{code_preview[:300]}[/dim]\n"
                    f"[bold yellow]Docker Sandbox:[/bold yellow] {bool(tool_args.get('use_docker', False))}\n\n"
                    f"[bold cyan][Y] Approve once   [A] Always allow in session   [N] Deny (Default)[/bold cyan]",
                    title="[bold yellow][!] Security Confirmation Required (HITL)[/bold yellow]",
                    border_style="yellow",
                    expand=False,
                ))
                try:
                    choice = input("Approve code execution? [y/a/N]: ").strip().lower()
                except (EOFError, KeyboardInterrupt):
                    choice = "n"
                if choice in ("y", "yes"):
                    self.guardrail.log_audit_event(tool_name, {"code_len": len(code_preview)}, "APPROVED_ONCE", reason, choice)
                    return True, "User approved code execution."
                if choice in ("a", "always"):
                    self.session_approved_tools.add("execute_code")
                    self.guardrail.log_audit_event(tool_name, {"code_len": len(code_preview)}, "SESSION_ALLOWED", reason, choice)
                    return True, "Approved execute_code for session."
                self.guardrail.log_audit_event(tool_name, {"code_len": len(code_preview)}, "DENIED", reason, choice)
                return False, "Code execution denied by user."

            return True, "Auto-approved in YOLO mode."

        # YOLO mode auto-approves all non-blacklisted commands
        # 1. Shell commands check
        if tool_name == "run_command":
            cmd_str = tool_args.get("command", "")
            cat, reason = self.guardrail.classify_command(cmd_str)

            # Permanent blacklist cannot be executed in any mode
            if cat == "BLOCKED":
                self.guardrail.log_audit_event(
                    tool_name=tool_name,
                    tool_args=tool_args,
                    decision="BLOCKED_BLACKLIST",
                    reason=reason
                )
                return False, f"SECURITY GUARDRAIL BLOCK: Command is permanently prohibited by blacklist policy. ({reason})"

            # If already approved for this session
            if "run_command" in self.session_approved_tools or cmd_str in self.session_approved_commands:
                self.guardrail.log_audit_event(
                    tool_name=tool_name,
                    tool_args=tool_args,
                    decision="SESSION_ALLOWED",
                    reason="Session approval active"
                )
                return True, "Approved via session whitelist."

            # Evaluate against security mode
            needs_confirmation = False
            if sec_mode == "strict":
                needs_confirmation = True
            elif sec_mode == "moderate":
                # In moderate mode, prompt on shell commands & dangerous actions
                needs_confirmation = True
            elif sec_mode == "yolo":
                needs_confirmation = False

            if needs_confirmation:
                # If an external HITL callback is attached (e.g. WebSocket / Web UI), use it
                if hasattr(self, "hitl_callback") and callable(self.hitl_callback):
                    res = self.hitl_callback(tool_name, cmd_str, cat, reason, tool_args)
                    if isinstance(res, tuple):
                        approved, resp_type = res
                    else:
                        approved = bool(res)
                        resp_type = "y" if approved else "n"

                    decision = "APPROVED_ONCE" if approved else "DENIED"
                    self.guardrail.log_audit_event(
                        tool_name=tool_name,
                        tool_args=tool_args,
                        decision=decision,
                        reason=reason,
                        user_response=resp_type
                    )
                    if approved:
                        return True, "User approved command execution."
                    return False, "Execution cancelled by user via remote interface."

                cat_display = f"[bold red]{cat} ({reason})[/bold red]" if cat == "DANGEROUS" else f"[dim yellow]{cat} ({reason})[/dim yellow]"
                console.print(Panel(
                    f"[bold yellow]Tool:[/bold yellow] [cyan]run_command[/cyan]\n"
                    f"[bold yellow]Command:[/bold yellow] [bold white]{cmd_str}[/bold white]\n"
                    f"[bold yellow]Working Directory:[/bold yellow] [dim]{tool_args.get('cwd') or self.guardrail.working_dir}[/dim]\n"
                    f"[bold yellow]Category:[/bold yellow] {cat_display}\n\n"
                    f"[bold cyan][Y] Approve once   [A] Always allow in session   [N] Deny (Default)[/bold cyan]",
                    title="[bold yellow][!] Security Confirmation Required (HITL)[/bold yellow]",
                    border_style="yellow",
                    expand=False
                ))

                try:
                    resp = input("Select option [y/a/N]: ").strip().lower()
                except (EOFError, KeyboardInterrupt):
                    resp = "n"

                if resp in ["y", "yes"]:
                    self.guardrail.log_audit_event(
                        tool_name=tool_name,
                        tool_args=tool_args,
                        decision="APPROVED_ONCE",
                        reason=reason,
                        user_response=resp
                    )
                    return True, "User approved command execution for this step."
                elif resp in ["a", "always"]:
                    self.session_approved_commands.add(cmd_str)
                    self.guardrail.log_audit_event(
                        tool_name=tool_name,
                        tool_args=tool_args,
                        decision="SESSION_ALLOWED",
                        reason="User granted session-wide approval",
                        user_response=resp
                    )
                    console.print("[dim green][Security] Command added to session approval list.[/dim green]")
                    return True, "User granted session-wide approval."
                else:
                    self.guardrail.log_audit_event(
                        tool_name=tool_name,
                        tool_args=tool_args,
                        decision="DENIED",
                        reason="User denied execution in confirmation prompt",
                        user_response=resp
                    )
                    console.print("[dim red][Security] Execution denied by user.[/dim red]")
                    return False, "Execution cancelled by user. Do not attempt this command again unless requested."

        # Auto-permitted actions
        self.guardrail.log_audit_event(
            tool_name=tool_name,
            tool_args=tool_args,
            decision="AUTO_PERMITTED",
            reason="Standard authorized tool invocation"
        )
        return True, "Auto-permitted."

    def run_agent_turn(self, user_query: str, max_iterations: int = 8) -> str:
        self._auto_learn_check(user_query)

        # 1. Resolve inline @-references (@file, @folder, @diff, and [Attached File: ...])
        resolved_query, attached_sources, image_paths = resolve_inline_context_references(
            user_query,
            self.guardrail.working_dir,
            self.guardrail
        )
        if attached_sources:
            console.print(f"[dim cyan][Context] Attached: {', '.join(attached_sources)}[/dim cyan]")

        # 2. Project Context Auto-Loading (.sarathi.md, AGENTS.md, CLAUDE.md, SOUL.md, MEMORY.md, USER.md)
        memory_dir_path = Path(self.config["paths"]["memory_dir"]).resolve()
        project_context = load_project_context(self.guardrail.working_dir, memory_dir_path)

        # 3. Dynamic On-Demand Tool & MCP Loading
        active_tools = self.select_active_tools(resolved_query)
        loaded_names = list(active_tools.keys())
        console.print(f"[dim cyan][Dynamic Loader] Active tools ({len(loaded_names)} loaded on demand): {', '.join(loaded_names)}[/dim cyan]")
        
        system_prompt = self.build_system_prompt(active_tools, project_context)

        if not self.conversation_history:
            self.conversation_history.append({"role": "system", "content": system_prompt})
        else:
            self.conversation_history[0] = {"role": "system", "content": system_prompt}

        # Index user query in FTS5 (skipped in incognito mode)
        if hasattr(self, "memory_search") and not getattr(self, "incognito_mode", False):
            self.memory_search.index_interaction("user", user_query)

        # If image attachments are present, format user turn as multimodal content list
        if image_paths:
            import base64
            multimodal_content = [{"type": "text", "text": resolved_query}]
            for img_path in image_paths:
                try:
                    img_bytes = img_path.read_bytes()
                    img_b64 = base64.b64encode(img_bytes).decode("utf-8")
                    ext = img_path.suffix.lower().replace(".", "")
                    mime_type = f"image/{ext}" if ext in ["png", "jpeg", "webp", "gif", "bmp"] else "image/png"
                    if ext == "jpg":
                        mime_type = "image/jpeg"
                    multimodal_content.append({
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{img_b64}"
                        }
                    })
                except Exception as img_err:
                    console.print(f"[bold yellow][Notice] Could not encode image {img_path.name}: {img_err}[/bold yellow]")
            self.conversation_history.append({"role": "user", "content": multimodal_content})
        else:
            self.conversation_history.append({"role": "user", "content": resolved_query})

        # Check context threshold warning
        total_chars = 0
        for m in self.conversation_history:
            c = m.get("content", "")
            if isinstance(c, str):
                total_chars += len(c)
            elif isinstance(c, list):
                for part in c:
                    if isinstance(part, dict) and part.get("type") == "text":
                        total_chars += len(part.get("text", ""))
                    elif isinstance(part, dict) and part.get("type") == "image_url":
                        total_chars += 4000  # Estimate vision tokens as ~1000 tokens
        estimated_tokens = total_chars // 4
        threshold_tokens = int((self.ctx_size or 16384) * self.config.get("server", {}).get("compaction_threshold", 0.75))
        if estimated_tokens > threshold_tokens:
            console.print(f"[dim yellow][Notice] Context is {estimated_tokens}/{self.ctx_size} tokens (>75% capacity). Run '/compress' to compact history and speed up inference.[/dim yellow]")

        try:
            for step in range(max_iterations):
                pending_steers = self._drain_steers()
                if pending_steers:
                    combined = "\n".join(f"- {s}" for s in pending_steers)
                    self.conversation_history.append({
                        "role": "user",
                        "content": (
                            f"[LIVE STEERING DIRECTION FROM USER — APPLY IMMEDIATELY TO YOUR CURRENT WORK]:\n"
                            f"{combined}"
                        ),
                    })
                # Always run TinyJuice to compress context tokens and strip whitespace before dispatching to LLM
                from sarathi_core.tinyjuice import tiny_juice
                optimized_messages = tiny_juice.compress_messages(self.conversation_history)

                gen_cfg = self.config.get("generation", {})
                thinking_effort = str(gen_cfg.get("thinking_effort", "low") or "low").strip().lower()
                if thinking_effort not in ("none", "low", "medium", "high"):
                    thinking_effort = "low"

                _thinking_hints = {
                    "none": "Thinking Effort: NONE — skip internal chain-of-thought and respond directly and concisely.",
                    "low": "Thinking Effort: LOW — keep internal reasoning brief and prioritize speed.",
                    "medium": "Thinking Effort: MEDIUM — use balanced reasoning depth.",
                    "high": "Thinking Effort: HIGH — think thoroughly, check edge cases, and verify step-by-step.",
                }
                if optimized_messages and optimized_messages[0].get("role") == "system":
                    sys_txt = str(optimized_messages[0].get("content", ""))
                    hint_line = f"\n[THINKING_LEVEL]: {_thinking_hints[thinking_effort]}"
                    if "[THINKING_LEVEL]:" not in sys_txt:
                        optimized_messages[0] = {**optimized_messages[0], "content": sys_txt + hint_line}

                gen_kwargs = {
                    "model": self.model_name,
                    "messages": optimized_messages,
                    "temperature": float(gen_cfg.get("temperature", 0.6)),
                    "max_tokens": int(gen_cfg.get("max_tokens", 2048)),
                    "stream": True
                }
                if "top_p" in gen_cfg and gen_cfg["top_p"] is not None:
                    gen_kwargs["top_p"] = float(gen_cfg["top_p"])
                # Extra parameters supported by llama-server and OpenAI-compatible gateways
                extra_body = {}
                extra_body["reasoning_effort"] = thinking_effort
                if thinking_effort == "none" and str(getattr(self, "active_provider", "")).lower() in ("local", "ollama", "lmstudio"):
                    extra_body["chat_template_kwargs"] = {"enable_thinking": False}
                if "top_k" in gen_cfg and gen_cfg["top_k"] is not None:
                    extra_body["top_k"] = int(gen_cfg["top_k"])
                if "min_p" in gen_cfg and gen_cfg["min_p"] is not None:
                    extra_body["min_p"] = float(gen_cfg["min_p"])
                if "xtc_probability" in gen_cfg and gen_cfg["xtc_probability"] is not None and float(gen_cfg["xtc_probability"]) > 0:
                    extra_body["xtc_probability"] = float(gen_cfg["xtc_probability"])
                if "xtc_threshold" in gen_cfg and gen_cfg["xtc_threshold"] is not None:
                    extra_body["xtc_threshold"] = float(gen_cfg["xtc_threshold"])
                if extra_body:
                    gen_kwargs["extra_body"] = extra_body

                try:
                    response_stream = self.client.chat.completions.create(**gen_kwargs)
                except APIConnectionError:
                    err_msg = (
                        f"\n[bold red][Connection Error][/bold red] Unable to reach the model endpoint at {self.base_url}.\n"
                        f"[yellow]If using a local model, ensure llama-server is running on port 8080.\n"
                        f"If using a cloud provider, switch using '/model groq' or '/model openrouter'.[/yellow]\n"
                    )
                    console.print(err_msg)
                    return "Connection to model endpoint failed."
                except Exception as ex:
                    console.print(f"\n[bold red]API Error:[/] {ex}\n")
                    return f"API Error: {ex}"

                full_response = ""
                was_cancelled = False
                for chunk in response_stream:
                    if self.cancellation_event and self.cancellation_event.is_set():
                        was_cancelled = True
                        break
                    if chunk.choices and chunk.choices[0].delta.content:
                        token_delta = chunk.choices[0].delta.content
                        full_response += token_delta
                        if hasattr(self, "token_callback") and callable(self.token_callback):
                            self.token_callback(token_delta)

                if was_cancelled:
                    console.print("[dim yellow][Stopped] Generation interrupted by user.[/dim yellow]")
                    self.conversation_history.append({"role": "assistant", "content": full_response + "\n[Generation stopped by user]"})
                    return full_response + "\n[Generation stopped by user]"

                tool_call = parse_deepseek_or_json_tool_call(full_response)

                if tool_call:
                    tool_name = tool_call.get("tool")
                    tool_args = tool_call.get("args", {})
                    if hasattr(self, "tool_callback") and callable(self.tool_callback):
                        self.tool_callback(tool_name, tool_args)

                    # On-demand loading if tool is from an unloaded MCP server
                    if tool_name not in self.tools:
                        mcp_srv = find_mcp_server_for_tool(tool_name, list(self.mcp_manager.servers.keys()))
                        if mcp_srv:
                            self.ensure_mcp_server_loaded(mcp_srv)

                    verbose_tools = self.config.get("server", {}).get("verbose_tool_output", False)

                    if tool_name in self.tools:
                        # HITL Security & Safety Guardrail Check
                        approved, sec_msg = self.check_tool_security_and_hitl(tool_name, tool_args)
                        if not approved:
                            self.conversation_history.append({"role": "assistant", "content": full_response})
                            self.conversation_history.append({
                                "role": "user",
                                "content": (
                                    f"TOOL RESULT ({tool_name}):\n{sec_msg}\n\n"
                                    "[System Directive: The tool execution was blocked or cancelled by user safety policy. Explain this outcome to the user and ask for guidance or alternative steps.]"
                                )
                            })
                            continue

                        if verbose_tools:
                            console.print(f"\n[bold cyan][Action] -> [bold yellow]{tool_name}[/bold yellow]([dim]{json.dumps(tool_args)}[/dim])[/bold cyan]")

                        try:
                            validated_args = self.tools[tool_name]["model_class"](**tool_args)
                            start_t = time.time()
                            tool_result = self.tools[tool_name]["func"](**validated_args.model_dump())
                            elapsed = time.time() - start_t

                            if verbose_tools:
                                console.print(Panel(
                                    str(tool_result), highlight=False,
                                    title=f"[bold green]Result ({elapsed:.3f}s)[/bold green]",
                                    border_style="green"
                                ))

                            from sarathi_core.tinyjuice import tiny_juice
                            comp_res = tiny_juice.compress(str(tool_result), collapse_whitespace=True, max_tool_lines=25)
                            compressed_tool_result = comp_res["compressed_text"]

                            self.conversation_history.append({"role": "assistant", "content": full_response})
                            self.conversation_history.append({
                                "role": "user",
                                "content": (
                                    f"TOOL RESULT ({tool_name}):\n{compressed_tool_result}\n\n"
                                    "[System Directive: Use the tool result above to answer the user's initial question directly and clearly in plain text. Do NOT execute redundant tool calls if the necessary data has been retrieved or if errors occurred; explain the findings or outcome to the user.]"
                                )
                            })
                            continue
                        except SecurityGuardrailError as sge:
                            console.print(Panel(f"[bold red]{sge}[/bold red]", title="[bold red]Guardrail Triggered[/bold red]"))
                            from sarathi_core.tinyjuice import tiny_juice
                            sge_clean = tiny_juice.compress(str(sge), collapse_whitespace=True)["compressed_text"]
                            self.conversation_history.append({"role": "assistant", "content": full_response})
                            self.conversation_history.append({"role": "user", "content": f"GUARDRAIL ERROR: {sge_clean}"})
                            continue
                        except Exception as e:
                            console.print(f"[bold red]Tool Execution Error: {e}[/bold red]")
                            from sarathi_core.tinyjuice import tiny_juice
                            err_clean = tiny_juice.compress(str(e), collapse_whitespace=True)["compressed_text"]
                            self.conversation_history.append({"role": "assistant", "content": full_response})
                            self.conversation_history.append({"role": "user", "content": f"TOOL ERROR ({tool_name}): {err_clean}"})
                            continue
                    else:
                        console.print(f"[bold yellow]Tool '{tool_name}' is not registered or available.[/bold yellow]")
                        self.conversation_history.append({"role": "assistant", "content": full_response})
                        self.conversation_history.append({"role": "user", "content": f"TOOL ERROR: Tool '{tool_name}' not found."})
                        continue

                cleaned_final = clean_model_output_for_display(full_response).strip()
                if not cleaned_final:
                    cleaned_final = full_response.strip()

                from sarathi_core.tinyjuice import tiny_juice
                sanitized_final = tiny_juice.redact_secrets(cleaned_final)

                console.print(f"\n[bold bright_blue]Sarathi[/bold bright_blue] > {sanitized_final}\n")

                self.conversation_history.append({"role": "assistant", "content": sanitized_final})
                if hasattr(self, "memory_search") and not getattr(self, "incognito_mode", False):
                    self.memory_search.index_interaction("assistant", sanitized_final)
                return sanitized_final

        except KeyboardInterrupt:
            raise

        return "Sarathi reached maximum iteration depth."
