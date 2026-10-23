import shlex
from typing import Dict, List, Any
from prompt_toolkit.completion import Completer, Completion

class SarathiCommandCompleter(Completer):
    """
    Intelligent tab completer for Sarathi CLI:
    - Root slash commands (/help, /model, /mcp, /skills, /tools, /memory, /ingest, /cwd, /clear, /exit)
    - Subcommands (e.g. /mcp list, /mcp tools, /mcp connect, /mcp add, /mcp remove)
    - Dynamic arguments (e.g. server names for /mcp connect/remove, providers for /model)
    """
    def __init__(self, command_registry, engine=None):
        self.command_registry = command_registry
        self.engine = engine

        # Static / baseline subcommand maps
        self.subcommand_map: Dict[str, Dict[str, str]] = {
            "/mcp": {
                "list": "List configured MCP servers and their statuses",
                "tools": "List all active tools registered via MCP",
                "connect": "Connect or refresh an MCP server (e.g. /mcp connect <name>)",
                "add": "Add an MCP server (e.g. /mcp add <name> <cmd> [args...])",
                "remove": "Remove an MCP server and unregister tools (e.g. /mcp remove <name>)"
            },
            "/model": {
                "strata": "Strata local server preset (qwen3.8-flash-next-coder-iq1_m)",
                "local": "Local llama-server preset (DeepSeek-Coder-V2-Lite-Instruct)",
                "openrouter": "OpenRouter preset (meta-llama/llama-3.3-70b-instruct)",
                "groq": "Groq cloud preset (llama-3.3-70b-versatile)",
                "gemini": "Google Gemini preset (gemini-2.0-flash)",
                "grok": "xAI Grok preset (grok-2-latest)",
                "ollama": "Ollama preset (qwen3.8-27b-uncensored-mtp)",
                "openai": "OpenAI preset (gpt-4o)"
            },
            "/compress": {
                "run": "Compress history and free up context"
            },
            "/memory": {
                "search": "Run FTS5 full-text query (e.g. /memory <query>)"
            },
            "/security": {
                "strict": "Always prompt for approval on shell commands and file changes",
                "moderate": "Prompt for dangerous/destructive commands and deletions (default)",
                "yolo": "Unrestricted auto-execution (except blacklisted commands)"
            }
        }

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        
        # Only suggest completions for commands starting with '/'
        if not text.startswith("/"):
            return

        # Split text into tokens, keeping trailing space in mind
        tokens = text.split(" ")
        num_tokens = len(tokens)

        # 1. Root command completion (e.g., user typing "/m" or "/mod")
        if num_tokens == 1:
            for cmd_name, info in self.command_registry.handlers.items():
                if cmd_name.startswith(tokens[0].lower()):
                    yield Completion(
                        text=cmd_name,
                        start_position=-len(tokens[0]),
                        display=cmd_name,
                        display_meta=info.get("description", "")
                    )
            return

        # 2. Subcommand completion
        root_cmd = tokens[0].lower()
        
        # Handle /model provider completions
        if root_cmd == "/model":
            current_arg = tokens[1] if num_tokens >= 2 else ""
            if num_tokens == 2:
                # Dynamic providers from engine if available
                providers = {}
                if self.engine and hasattr(self.engine, "config"):
                    for p_name, p_info in self.engine.config.get("providers", {}).items():
                        providers[p_name] = f"Switch to {p_name} ({p_info.get('model_name', '-')})"
                if not providers:
                    providers = self.subcommand_map.get("/model", {})

                for p_name, p_meta in providers.items():
                    if p_name.startswith(current_arg.lower()):
                        yield Completion(
                            text=p_name,
                            start_position=-len(current_arg),
                            display=p_name,
                            display_meta=p_meta
                        )
            return

        # Handle /mcp subcommands and server arguments
        if root_cmd == "/mcp":
            subcommands = self.subcommand_map.get("/mcp", {})
            if num_tokens == 2:
                current_sub = tokens[1]
                for sub, meta in subcommands.items():
                    if sub.startswith(current_sub.lower()):
                        yield Completion(
                            text=sub,
                            start_position=-len(current_sub),
                            display=sub,
                            display_meta=meta
                        )
            elif num_tokens == 3:
                # Suggest server names for connect or remove
                subcmd = tokens[1].lower()
                current_arg = tokens[2]
                if subcmd in ["connect", "remove", "rm"] and self.engine and hasattr(self.engine, "mcp_manager"):
                    for srv_name in self.engine.mcp_manager.servers.keys():
                        if srv_name.startswith(current_arg.lower()):
                            yield Completion(
                                text=srv_name,
                                start_position=-len(current_arg),
                                display=srv_name,
                                display_meta="Configured MCP Server"
                            )
            return
