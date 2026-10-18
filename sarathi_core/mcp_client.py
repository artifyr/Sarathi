import os
import json
import asyncio
from typing import Dict, Any, List, Optional, Set
from pydantic import BaseModel, create_model

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class MCPClientManager:
    """
    Manages connections to Model Context Protocol (MCP) servers (via stdio transport)
    and exposes their discovered tools to SarathiEngine with on-demand lazy loading.
    """
    def __init__(self, mcp_config: Optional[Dict[str, Any]] = None):
        self.mcp_config = mcp_config or {}
        # server_name -> { "command": str, "args": list, "env": dict, "tools": list, "status": str }
        self.servers: Dict[str, Dict[str, Any]] = {}
        self.registered_mcp_tools: Dict[str, Dict[str, Any]] = {}
        self.connected_servers: Set[str] = set()
        self._load_servers_from_config()

    def _load_servers_from_config(self):
        for server_name, srv_def in self.mcp_config.items():
            if isinstance(srv_def, dict):
                self.servers[server_name] = {
                    "command": srv_def.get("command", ""),
                    "args": srv_def.get("args", []),
                    "env": srv_def.get("env", {}),
                    "tools": [],
                    "status": "on-demand standby"
                }

    def list_servers(self) -> Dict[str, Any]:
        """Returns the status and tools of all configured MCP servers."""
        return self.servers

    def is_server_connected(self, server_name: str) -> bool:
        """Checks if an MCP server has already been connected and discovered."""
        return server_name in self.connected_servers

    def add_server(self, name: str, command: str, args: Optional[List[str]] = None, env: Optional[Dict[str, str]] = None):
        """Adds or updates an MCP server configuration."""
        self.servers[name] = {
            "command": command,
            "args": args or [],
            "env": env or {},
            "tools": [],
            "status": "on-demand standby"
        }

    def remove_server(self, name: str, engine=None) -> bool:
        """Removes an MCP server and unregisters its tools from the engine."""
        if name in self.servers:
            if engine:
                for tool_name in list(self.registered_mcp_tools.keys()):
                    if self.registered_mcp_tools[tool_name].get("server") == name:
                        if tool_name in engine.tools:
                            del engine.tools[tool_name]
                        del self.registered_mcp_tools[tool_name]
            self.connected_servers.discard(name)
            del self.servers[name]
            return True
        return False

    async def _discover_server_tools_async(self, server_name: str) -> List[Dict[str, Any]]:
        srv = self.servers.get(server_name)
        if not srv or not srv.get("command"):
            return []

        env = os.environ.copy()
        env.update(srv.get("env", {}))

        server_params = StdioServerParameters(
            command=srv["command"],
            args=srv.get("args", []),
            env=env
        )

        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools_result = await session.list_tools()
                discovered = []
                for t in tools_result.tools:
                    schema = getattr(t, "input_schema", getattr(t, "inputSchema", {"type": "object", "properties": {}}))
                    discovered.append({
                        "name": t.name,
                        "description": t.description or "MCP tool",
                        "input_schema": schema or {"type": "object", "properties": {}}
                    })
                return discovered

    def discover_tools(self, server_name: str, force: bool = False) -> List[Dict[str, Any]]:
        """Synchronously runs tool discovery for an MCP server (cached if already discovered)."""
        if not force and server_name in self.servers and self.servers[server_name].get("tools"):
            return self.servers[server_name]["tools"]

        try:
            tools = asyncio.run(self._discover_server_tools_async(server_name))
            self.servers[server_name]["tools"] = tools
            self.servers[server_name]["status"] = f"connected ({len(tools)} tools)"
            self.connected_servers.add(server_name)
            return tools
        except Exception as e:
            self.servers[server_name]["status"] = f"error: {str(e)}"
            self.connected_servers.discard(server_name)
            raise e

    async def _call_tool_async(self, server_name: str, tool_name: str, arguments: Dict[str, Any]) -> str:
        srv = self.servers.get(server_name)
        if not srv:
            raise ValueError(f"MCP server '{server_name}' not configured.")

        env = os.environ.copy()
        env.update(srv.get("env", {}))

        server_params = StdioServerParameters(
            command=srv["command"],
            args=srv.get("args", []),
            env=env
        )

        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                texts = []
                for content in result.content:
                    if hasattr(content, "text"):
                        texts.append(content.text)
                    else:
                        texts.append(str(content))
                return "\n".join(texts) if texts else "Tool executed with no output."

    def call_tool(self, server_name: str, tool_name: str, arguments: Dict[str, Any]) -> str:
        """Synchronously executes an MCP tool on the specified server."""
        return asyncio.run(self._call_tool_async(server_name, tool_name, arguments))

    def register_server_tools_in_engine(self, server_name: str, engine, force: bool = False) -> List[str]:
        """Discovers tools on the MCP server and registers dynamic wrappers in SarathiEngine on demand."""
        tools = self.discover_tools(server_name, force=force)
        registered_names = []

        for t in tools:
            raw_name = t["name"]
            mcp_tool_name = f"mcp_{server_name}_{raw_name}" if raw_name in engine.tools else raw_name
            desc = f"[MCP: {server_name}] {t['description']}"
            schema_dict = t.get("input_schema", {})

            props = schema_dict.get("properties", {}) if isinstance(schema_dict, dict) else {}
            required_fields = set(schema_dict.get("required", [])) if isinstance(schema_dict, dict) else set()
            
            field_definitions = {}
            for prop_name, prop_def in props.items():
                p_type = str
                pt = prop_def.get("type", "string") if isinstance(prop_def, dict) else "string"
                if pt == "integer":
                    p_type = int
                elif pt == "number":
                    p_type = float
                elif pt == "boolean":
                    p_type = bool
                elif pt == "array":
                    p_type = list
                elif pt == "object":
                    p_type = dict

                default_val = ... if prop_name in required_fields else None
                field_definitions[prop_name] = (p_type, default_val)

            # Always inherit from BaseModel subclass even when no properties exist
            if field_definitions:
                model_cls = create_model(f"MCPInput_{mcp_tool_name}", **field_definitions)
            else:
                class EmptyMCPInput(BaseModel):
                    pass
                model_cls = EmptyMCPInput

            def make_handler(s_name, t_name):
                return lambda **kw: self.call_tool(s_name, t_name, kw)

            engine.register_tool(
                name=mcp_tool_name,
                description=desc,
                param_schema=model_cls,
                func=make_handler(server_name, raw_name)
            )

            self.registered_mcp_tools[mcp_tool_name] = {
                "server": server_name,
                "original_name": raw_name,
                "description": desc,
                "schema": schema_dict
            }
            registered_names.append(mcp_tool_name)

        self.connected_servers.add(server_name)
        self.servers[server_name]["status"] = f"connected ({len(registered_names)} tools)"
        return registered_names
