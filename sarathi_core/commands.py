from sarathi_core.menu import run_interactive_model_menu
from sarathi_core.model_catalog import MODEL_CATALOG, ensure_provider_api_key
import os
import shlex
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
import sarathi_core.config_manager as config_manager
from sarathi_core.guardrail import SecurityGuardrailError

console = Console()

class CommandRegistry:
    def __init__(self):
        self.handlers = {}

    def register(self, command_name: str, description: str):
        def decorator(func):
            self.handlers[command_name.lower()] = {"func": func, "description": description}
            return func
        return decorator

    def execute(self, command_line: str, engine, render_header_fn) -> bool:
        clean_input = command_line.strip().strip('"').strip("'")

        # 1. Check for Drag-and-Drop file/folder paths
        if os.path.exists(clean_input):
            self.handle_drag_and_drop_ingest(engine, clean_input)
            return True

        # 1b. Quick TUI shortcuts ('h clear', 'h exit', 'h help')
        low_input = clean_input.lower()
        if low_input in ("h", "h help"):
            console.print("\n[bold cyan]Quick TUI Shortcuts:[/bold cyan]")
            console.print("  [bold yellow]h clear[/bold yellow] : Clear console while keeping the Sarathi header")
            console.print("  [bold yellow]h exit[/bold yellow]  : Exit Sarathi / UI mode\n")
            return True
        if low_input == "h clear":
            os.system("cls" if os.name == "nt" else "clear")
            render_header_fn(engine)
            console.print("\n[dim]Console cleared (session preserved). Type /help for commands.[/dim]\n")
            return True
        if low_input == "h exit":
            from sarathi_gateway.server import stop_gateway_server
            stop_gateway_server()
            engine.ui_running = False
            console.print("\n[bold green][OK] WebUI server stopped. Returned to Sarathi TUI.[/bold green]\n")
            return True

        # 2. Check for explicit slash commands
        if clean_input.startswith("/"):
            parts = clean_input.split(" ", 1)
            cmd = parts[0].lower()
            args_str = parts[1] if len(parts) > 1 else ""

            if cmd in self.handlers:
                self.handlers[cmd]["func"](engine, args_str, render_header_fn)
                return True
            else:
                console.print(f"[bold red]Unknown command '{cmd}'. Type /help for available commands.[/bold red]")
                return True

        return False

    def execute_capture(self, command_line: str, engine, render_header_fn=None) -> str:
        """Executes a slash command and captures all console output cleanly as plain text."""
        import io
        from rich.console import Console
        clean_input = command_line.strip().strip('"').strip("'")
        if not clean_input.startswith("/"):
            return ""

        parts = clean_input.split(" ", 1)
        cmd = parts[0].lower()
        args_str = parts[1] if len(parts) > 1 else ""

        if cmd not in self.handlers:
            return f"Unknown command '{cmd}'. Type /help for available commands."

        if render_header_fn is None:
            render_header_fn = lambda eng: None

        string_io = io.StringIO()
        capture_console = Console(file=string_io, force_terminal=False, width=100)

        import sys
        cmd_mod = sys.modules.get("sarathi_core.commands")
        original_console = getattr(cmd_mod, "console", None) if cmd_mod else None
        if cmd_mod:
            cmd_mod.console = capture_console
        try:
            self.handlers[cmd]["func"](engine, args_str, render_header_fn)
        except Exception as e:
            return f"Error executing {cmd}: {e}"
        finally:
            if cmd_mod and original_console:
                cmd_mod.console = original_console

        captured = string_io.getvalue().strip()
        return captured if captured else f"Executed {cmd} successfully."

    def handle_drag_and_drop_ingest(self, engine, path_str: str):
        """Processes files or folders dragged and dropped directly into the terminal."""
        console.print(f"\n[bold cyan][Ingest] File/Folder Drag-and-Drop Detected:[/] {path_str}")
        try:
            valid_path = engine.guardrail.validate_path(path_str)
            image_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
            if valid_path.is_file() and valid_path.suffix.lower() in image_exts:
                console.print(f"[bold green]Image detected:[/] {valid_path.name}")
                console.print(f"[dim cyan]To analyze this image with Sarathi's vision model, include '@{valid_path.name}' or '@file:{valid_path}' in your message.[/dim cyan]\n")
                return

            with console.status("[bold yellow]Ingesting document into vector store via LangChain...[/bold yellow]", spinner="dots"):
                res = engine.ingestion_engine.ingest_path(valid_path)
            console.print(f"[bold green]{res}[/bold green]\n")
        except SecurityGuardrailError as sge:
            console.print(f"[bold red]{sge}[/bold red]\n")
        except Exception as e:
            console.print(f"[bold red]Ingestion failed: {e}[/bold red]\n")

commands = CommandRegistry()

# Slash Commands

@commands.register("/mcp", "Manage MCP servers & tools: /mcp [list|add|remove|connect|tools]")
def cmd_mcp(engine, args: str, render_header_fn):
    """
    Subcommands:
      /mcp list                  - List configured MCP servers & status
      /mcp tools                 - List all tools registered via MCP
      /mcp connect <name>        - Connect/reconnect an MCP server and discover tools
      /mcp add <name> <cmd> [args...] - Add or update an MCP server configuration
      /mcp remove <name>         - Remove an MCP server and unregister its tools
    """
    parts = shlex.split(args.strip()) if args.strip() else []
    subcmd = parts[0].lower() if parts else "list"

    if subcmd in ["list", "ls"]:
        servers = engine.mcp_manager.list_servers()
        if not servers:
            console.print("\n[yellow]No MCP servers configured in config.yaml.[/yellow]")
            console.print("[dim]Use /mcp add <name> <command> [args...] to add one.[/dim]\n")
            return

        table = Table(title="Configured MCP Servers", border_style="cyan")
        table.add_column("Server", style="bold cyan")
        table.add_column("Status", style="green")
        table.add_column("Command", style="yellow")
        table.add_column("Discovered Tools", style="magenta")

        for s_name, s_info in servers.items():
            cmd_display = f"{s_info.get('command', '')} {' '.join(s_info.get('args', []))}"
            tool_names = [t["name"] for t in s_info.get("tools", [])]
            tools_str = ", ".join(tool_names) if tool_names else "none"
            table.add_row(s_name, s_info.get("status", "unknown"), cmd_display, tools_str)

        console.print()
        console.print(table)
        console.print()

    elif subcmd == "tools":
        mcp_tools = engine.mcp_manager.registered_mcp_tools
        if not mcp_tools:
            console.print("\n[yellow]No tools registered via MCP servers yet.[/yellow]\n")
            return

        table = Table(title="MCP Tools Registered in Sarathi", border_style="cyan")
        table.add_column("Tool Name", style="bold yellow")
        table.add_column("Server", style="cyan")
        table.add_column("Description", style="white")

        for t_name, t_info in mcp_tools.items():
            table.add_row(t_name, t_info.get("server", "-"), t_info.get("description", "-"))

        console.print()
        console.print(table)
        console.print()

    elif subcmd == "connect":
        if len(parts) < 2:
            console.print("\n[bold yellow]Usage:[/] /mcp connect <server_name>\n")
            return
        srv_name = parts[1]
        try:
            with console.status(f"[cyan]Connecting to MCP server '{srv_name}'...[/cyan]"):
                reg_tools = engine.mcp_manager.register_server_tools_in_engine(srv_name, engine)
            render_header_fn(engine)
            console.print(f"\n[bold green][OK] Connected to '{srv_name}'! Registered tools:[/] {', '.join(reg_tools)}\n")
        except Exception as e:
            console.print(f"\n[bold red]Error connecting to MCP server '{srv_name}': {e}[/bold red]\n")

    elif subcmd == "add":
        if len(parts) < 3:
            console.print("\n[bold yellow]Usage:[/] /mcp add <name> <command> [args...]\n")
            return
        name = parts[1]
        command = parts[2]
        cmd_args = parts[3:] if len(parts) > 3 else []

        engine.mcp_manager.add_server(name, command, cmd_args)
        if "mcp_servers" not in engine.config:
            engine.config["mcp_servers"] = {}
        engine.config["mcp_servers"][name] = {
            "command": command,
            "args": cmd_args
        }
        config_manager.save_config(engine.config)
        console.print(f"\n[bold green][OK] MCP server '{name}' added to config.yaml.[/bold green]")
        
        try:
            with console.status(f"[cyan]Testing connection to '{name}'...[/cyan]"):
                reg_tools = engine.mcp_manager.register_server_tools_in_engine(name, engine)
            render_header_fn(engine)
            console.print(f"[bold green][OK] Connected and discovered tools:[/] {', '.join(reg_tools)}\n")
        except Exception as e:
            console.print(f"[bold yellow]Notice: Server saved, but connection check gave: {e}[/bold yellow]\n")

    elif subcmd in ["remove", "rm"]:
        if len(parts) < 2:
            console.print("\n[bold yellow]Usage:[/] /mcp remove <server_name>\n")
            return
        name = parts[1]
        removed = engine.mcp_manager.remove_server(name, engine)
        if removed:
            if "mcp_servers" in engine.config and name in engine.config["mcp_servers"]:
                del engine.config["mcp_servers"][name]
                config_manager.save_config(engine.config)
            render_header_fn(engine)
            console.print(f"\n[bold green][OK] MCP server '{name}' and its tools removed.[/bold green]\n")
        else:
            console.print(f"\n[yellow]MCP server '{name}' was not found.[/yellow]\n")

    else:
        console.print(f"[bold red]Unknown MCP subcommand '{subcmd}'.[/bold red]")
        console.print("[dim]Available: /mcp list, /mcp tools, /mcp connect <name>, /mcp add <name> <cmd> [args...], /mcp remove <name>[/dim]\n")

@commands.register("/model", "Shows or switches model / provider: /model [provider] [model_name]")
def cmd_model(engine, args: str, render_header_fn):
    parts = [p.strip() for p in args.split() if p.strip()]
    providers = engine.config.get("providers", {})
    
    if not parts:
        options = []
        for model_entry in MODEL_CATALOG:
            entry = dict(model_entry)
            p_id = entry["provider"]
            if p_id in providers:
                custom_info = providers[p_id]
                if "base_url" in custom_info:
                    entry["base_url"] = custom_info["base_url"]
            options.append(entry)

        def sort_key(opt):
            # Place free models first, then alphabetical by model name
            is_free = 0 if opt.get("tag") in ("Free", "NVIDIA/Free") else 1
            return (is_free, opt.get("model_name", "").lower())

        options.sort(key=sort_key)

        selected_opt = run_interactive_model_menu(
            options,
            current_provider=engine.active_provider,
            current_model=engine.model_name
        )
        if selected_opt:
            target_prov = selected_opt["provider"]
            target_model = selected_opt["model_name"]
            target_url = selected_opt["base_url"]
            target_ctx = selected_opt["ctx_size"]

            api_key = ensure_provider_api_key(engine, selected_opt)
            if not api_key:
                return

            try:
                msg = engine.set_model(
                    model_name=target_model,
                    base_url=target_url,
                    api_key=api_key,
                    ctx_size=target_ctx,
                    provider_name=target_prov
                )
                render_header_fn(engine)
                console.print(f"\n[bold green][OK] Switched to {target_prov} - {target_model}:\n  {msg}[/bold green]\n")
            except Exception as e:
                console.print(f"\n[bold red]Error switching model: {e}[/bold red]\n")
            return

        console.print(f"\n[bold cyan]Active Model Information:[/bold cyan]")
        console.print(f"  - Model: [bold yellow]{engine.model_name}[/bold yellow]")
        console.print(f"  - Provider: [bold green]{engine.active_provider}[/bold green]")
        console.print(f"  - Endpoint: {engine.base_url}")
        console.print(f"  - Context Size: {engine.ctx_size}")
        
        table = Table(title="Available Catalog Models", border_style="cyan")
        table.add_column("Model Name", style="yellow")
        table.add_column("Provider", style="green")
        table.add_column("Context", style="dim")
        table.add_column("Tag", style="magenta")
        
        for opt in options:
            is_act = (engine.active_provider == opt["provider"] and engine.model_name == opt["model_name"])
            table.add_row(
                opt["model_name"],
                f"{opt['provider']} {('(active)' if is_act else '')}",
                str(opt["ctx_size"]),
                opt.get("tag", "")
            )
        console.print(table)
        console.print("[dim]Usage: /model <provider> [custom_model_name]  OR  /model <model_name>[/dim]\n")
        return
    first_arg = parts[0]
    second_arg = parts[1] if len(parts) > 1 else None

    if first_arg.lower() in providers or (first_arg.lower() == "nvidia" and "freellm" in providers):
        try:
            msg = engine.switch_provider(first_arg.lower(), custom_model=second_arg)
            render_header_fn(engine)
            console.print(f"\n[bold green][OK] {msg}[/bold green]\n")
        except Exception as e:
            console.print(f"\n[bold red]Error switching provider: {e}[/bold red]\n")
    else:
        try:
            msg = engine.set_model(model_name=first_arg)
            render_header_fn(engine)
            console.print(f"\n[bold green][OK] {msg}[/bold green]\n")
        except Exception as e:
            console.print(f"\n[bold red]Error updating model: {e}[/bold red]\n")

@commands.register("/ingest", "Ingests a file or folder path into RAG vector store: /ingest <path>")
def cmd_ingest(engine, args: str, render_header_fn):
    if not args.strip():
        console.print("\n[bold yellow]Usage:[/] /ingest <file_path_or_folder_path>\n")
        return

    path_str = args.strip().strip('"').strip("'")
    commands.handle_drag_and_drop_ingest(engine, path_str)

@commands.register("/cwd", "Sets current working directory and updates guardrail: /cwd <folder_path>")
def cmd_cwd(engine, args: str, render_header_fn):
    if not args.strip():
        console.print(f"\n[bold yellow]Active CWD:[/] {engine.guardrail.working_dir}\n")
        return

    path = args.strip().strip('"').strip("'")
    try:
        new_dir = engine.guardrail.set_working_dir(path)
        engine.working_dir = str(new_dir)
        render_header_fn(engine)
        console.print(f"\n[bold green][OK] Session Working Directory updated to:[/] {engine.guardrail.working_dir} [dim](scoped to this chat; config.yaml unchanged)[/dim]\n")
    except Exception as e:
        console.print(f"\n[bold red]Error updating CWD: {e}[/bold red]\n")

@commands.register("/compress", "Compresses conversation history using TinyJuice and summaries: /compress [force]")
def cmd_compress(engine, args: str, render_header_fn):
    force = "force" in args.lower()
    with console.status("[cyan]Compressing conversation context with TinyJuice...[/cyan]"):
        result = engine.compress_context(force=force)
    render_header_fn(engine)
    if result.get("success"):
        console.print(f"\n[bold green][OK] Context compressed successfully via TinyJuice![/bold green]")
        console.print(f"  - Messages: {result.get('orig_messages')} -> {result.get('new_messages')}")
        console.print(f"  - Est. Tokens: {result.get('orig_tokens')} -> {result.get('new_tokens')} ([cyan]-{result.get('saved_tokens')} tokens saved, {result.get('reduction_pct', 0):.1f}% reduction[/cyan])\n")
    else:
        console.print(f"\n[bold yellow]{result.get('message', 'No compression needed.')}[/bold yellow]\n")

@commands.register("/incognito", "Toggles incognito / temporary chat mode: no memory saved, no history recorded: /incognito [on|off]")
@commands.register("/temp", "Alias for /incognito.")
def cmd_incognito(engine, args: str, render_header_fn):
    arg = args.strip().lower()
    curr = getattr(engine, "incognito_mode", False)
    if arg in ["on", "enable", "start", "1", "true"]:
        new_val = True
    elif arg in ["off", "disable", "stop", "0", "false"]:
        new_val = False
    else:
        new_val = not curr

    engine.incognito_mode = new_val
    if new_val:
        # Clear current session history to keep it fresh and ephemeral
        engine.clear_session()
        os.system("cls" if os.name == "nt" else "clear")
        render_header_fn(engine)
        console.print(Panel(
            "[bold white]🕶️ Incognito / Temporary Chat Mode ACTIVE[/bold white]\n\n"
            "- No conversation history will be recorded or persisted.\n"
            "- Auto-memory learning is completely paused.\n"
            "- FTS5 database search indexing is suspended.\n"
            "- Once this session ends or /incognito is toggled off, chat history is discarded.",
            title="[bold yellow][Incognito Mode][/bold yellow]",
            border_style="yellow",
            expand=False
        ))
    else:
        engine.clear_session()
        os.system("cls" if os.name == "nt" else "clear")
        render_header_fn(engine)
        console.print("\n[bold cyan]🕶️ Incognito mode deactivated. Normal session persistence and memory indexing restored.[/bold cyan]\n")

@commands.register("/clear", "Clears chat history and resets context window.")
@commands.register("/new", "Alias for /clear.")
def cmd_clear(engine, args: str, render_header_fn):
    engine.clear_session()
    os.system("cls" if os.name == "nt" else "clear")
    render_header_fn(engine)
    console.print("\n[bold green][OK] Chat session and context window reset.[/bold green]\n")

@commands.register("/memory", "Displays long-term memory contents, searches Hybrid RAG, or clears memory: /memory [clear|<query>]")
def cmd_memory(engine, args: str, render_header_fn):
    query = args.strip()
    if query.lower() in ["clear", "reset", "wipe"]:
        from sarathi_core.tools import clear_memory
        res = clear_memory(engine, target="all")
        console.print(f"\n[bold green]{res}[/bold green]\n")
    elif query:
        from sarathi_core.tools import search_memory
        console.print(f"\n[bold cyan]Hybrid RAG (FTS5 + Vector RRF) Search Results for '{query}':[/bold cyan]")
        console.print(search_memory(engine, query))
        console.print()
    else:
        console.print("\n[bold cyan]Persistent Memory Contents:[/bold cyan]")
        console.print_json(data=engine.system_memory)
        console.print()

@commands.register("/tools", "Lists active tools.")
def cmd_tools(engine, args: str, render_header_fn):
    console.print("\n[bold cyan]Active Tools:[/bold cyan]")
    for t_name, t_info in engine.tools.items():
        console.print(f"  - [bold yellow]{t_name}[/bold yellow]: {t_info['description']}")
    console.print()

@commands.register("/verbose", "Toggles full tool output panels on or off: /verbose [on|off]")
def cmd_verbose(engine, args: str, render_header_fn):
    arg = args.strip().lower()
    curr = engine.config.get("server", {}).get("verbose_tool_output", False)
    if arg in ["on", "true", "1"]:
        new_val = True
    elif arg in ["off", "false", "0"]:
        new_val = False
    else:
        new_val = not curr

    if "server" not in engine.config:
        engine.config["server"] = {}
    engine.config["server"]["verbose_tool_output"] = new_val
    config_manager.save_config(engine.config)
    status_label = "[bold green]ENABLED (Showing full panels)[/bold green]" if new_val else "[bold yellow]SUPPRESSED (Showing compact badges)[/bold yellow]"
    console.print(f"\n[cyan]Verbose Tool Output:[/] {status_label}\n")

@commands.register("/security", "Configures security guardrail mode: /security [strict|moderate|yolo]")
def cmd_security(engine, args: str, render_header_fn):
    arg = args.strip().lower()
    valid_modes = ["strict", "moderate", "yolo"]
    curr_mode = engine.config.get("security", {}).get("mode", "moderate")

    if not arg:
        console.print(f"\n[bold cyan]Security Guardrail Mode:[/] [bold yellow]{curr_mode.upper()}[/bold yellow]")
        console.print("[dim]Options: /security strict (prompt on all shell/mods), /security moderate (prompt on dangerous/delete), /security yolo (auto-approve non-blacklisted)[/dim]\n")
        return

    if arg not in valid_modes:
        console.print(f"[bold red]Invalid security mode '{arg}'. Choose from: strict, moderate, yolo[/bold red]")
        return

    if "security" not in engine.config:
        engine.config["security"] = {}
    engine.config["security"]["mode"] = arg
    config_manager.save_config(engine.config)
    console.print(f"\n[bold green]Security Guardrail mode set to '{arg.upper()}'.[/bold green]\n")

@commands.register("/ui", "Launches the Sarathi Modern Glassmorphic Web Dashboard: /ui [port]")
def cmd_ui(engine, args: str, render_header_fn):
    import threading
    port = 7700
    if args.strip().isdigit():
        port = int(args.strip())

    def start_srv():
        from sarathi_gateway.server import run_gateway_server
        run_gateway_server(host="127.0.0.1", port=port)

    t = threading.Thread(target=start_srv, daemon=True)
    t.start()
    engine.ui_running = True

    console.print(Panel(
        f"[bold cyan]Sarathi Web Gateway & Glassmorphic Dashboard Online[/bold cyan]\n\n"
        f"- Local Dashboard: [bold white]http://127.0.0.1:{port}/[/bold white]\n"
        f"- Quick TUI shortcuts: [bold yellow]h clear[/bold yellow] (clear screen, keep header) · [bold yellow]h exit[/bold yellow] (exit)\n"
        f"- Real-time WebSocket: [dim]ws://127.0.0.1:{port}/ws/agent[/dim]\n"
        f"- REST API Docs: [dim]http://127.0.0.1:{port}/docs[/dim]\n\n"
        f"[dim green]Running headlessly in the background. Open http://127.0.0.1:{port}/ in your browser.[/dim green]",
        title="[bold cyan][Web Dashboard Online][/bold cyan]",
        border_style="cyan",
        expand=False
    ))


@commands.register("/skills", "Lists active markdown skills.")
def cmd_skills(engine, args: str, render_header_fn):
    from sarathi_core.tools import list_skills
    console.print(f"\n[bold cyan]{list_skills(engine)}[/bold cyan]\n")

@commands.register("/help", "Displays available commands.")
def cmd_help(engine, args: str, render_header_fn):
    console.print("\n[bold cyan]Available Sarathi Commands:[/bold cyan]")
    for cmd, info in commands.handlers.items():
        console.print(f"  [bold yellow]{cmd.ljust(12)}[/bold yellow] : {info['description']}")
    console.print()

@commands.register("/schedule", "Manage background cron jobs: /schedule [list|add <cron> <prompt>|remove <id>]")
def cmd_schedule(engine, args: str, render_header_fn):
    from sarathi_core.scheduler import scheduler
    scheduler.start(engine)
    parts = args.strip().split()
    subcmd = parts[0].lower() if parts else "list"

    if subcmd in ["list", "ls"]:
        jobs = scheduler.list_jobs()
        if not jobs:
            console.print("\n[yellow]No scheduled background jobs active.[/yellow]")
            console.print("[dim]Use /schedule add \"*/15 * * * *\" \"Check repo status\" to create one.[/dim]\n")
            return

        from rich import box
        table = Table(title="Sarathi Scheduled Background Jobs", border_style="cyan", box=box.ASCII)
        table.add_column("Job ID", style="bold cyan")
        table.add_column("Cron", style="bold yellow")
        table.add_column("Prompt / Objective", style="white")
        table.add_column("Runs", style="green")
        table.add_column("Last Run", style="dim")

        for j in jobs:
            table.add_row(j.get("id", ""), j.get("cron", ""), j.get("prompt", "")[:45], str(j.get("run_count", 0)), str(j.get("last_run", "never")))
        console.print()
        console.print(table)
        console.print()

    elif subcmd == "add":
        import shlex
        try:
            tokens = shlex.split(args.strip())
            # tokens: ['add', '<cron>', '<prompt>']
            if len(tokens) < 3:
                console.print("\n[bold yellow]Usage:[/] /schedule add \"<cron_expr>\" \"<prompt/objective>\"\nExample: /schedule add \"0 9 * * *\" \"Run git status and summarize\"\n")
                return
            cron_expr = tokens[1]
            prompt = tokens[2]
            j_id = scheduler.add_job(cron_expr, prompt)
            console.print(f"\n[bold green][OK] Job '{j_id}' registered successfully![/bold green] Cron: [cyan]{cron_expr}[/cyan]\n")
        except Exception as e:
            console.print(f"\n[bold red]Error adding job: {e}[/bold red]\n")

    elif subcmd in ["remove", "rm", "delete"]:
        if len(parts) < 2:
            console.print("\n[bold yellow]Usage:[/] /schedule remove <job_id>\n")
            return
        target_id = parts[1]
        removed = scheduler.remove_job(target_id)
        if removed:
            console.print(f"\n[bold green][OK] Job '{target_id}' removed.[/bold green]\n")
        else:
            console.print(f"\n[bold red]Job '{target_id}' not found.[/bold red]\n")
    else:
        console.print(f"[bold red]Unknown /schedule action '{subcmd}'. Use: list, add, remove[/bold red]")

@commands.register("/swarm", "Inspect or configure swarm/subagent execution model & provider: /swarm [model|provider|reset|run <prompt>]")
def cmd_subagent(engine, args: str, render_header_fn):
    parts = [p.strip() for p in args.split() if p.strip()]
    subcmd = parts[0].lower() if parts else "status"

    agentic_cfg = engine.config.setdefault("agentic", {})
    current_sub_model = getattr(engine, "subagent_default_model", None) or agentic_cfg.get("subagent_model") or f"{engine.model_name} (inherit parent)"
    current_sub_prov = getattr(engine, "subagent_default_provider", None) or agentic_cfg.get("subagent_provider") or f"{engine.active_provider} (inherit parent)"

    if subcmd in ["status", "info", "show"]:
        from rich.panel import Panel
        info_lines = [
            f"[bold cyan]Subagent Execution Configuration:[/bold cyan]",
            f"  - Configured Subagent Model: [bold yellow]{current_sub_model}[/bold yellow]",
            f"  - Configured Subagent Provider: [bold green]{current_sub_prov}[/bold green]",
            f"  - Parent Active Model: [dim]{engine.model_name} ({engine.active_provider})[/dim]",
            f"",
            f"[dim]Commands:[/dim]",
            f"  /swarm model <model_name>         Set dedicated swarm subagent model",
            f"  /swarm provider <provider>        Set swarm subagent provider (local, groq, openrouter, etc.)",
            f"  /swarm reset                      Reset swarm subagent to inherit parent model dynamically",
            f"  /swarm run <task>                 Execute a test swarm subagent turn immediately"
        ]
        console.print(Panel("\n".join(info_lines), title="Sarathi Subagent Orchestrator", border_style="cyan"))

    elif subcmd in ["model", "set-model"]:
        if len(parts) < 2:
            console.print("\n[bold yellow]Usage:[/] /swarm model <model_name>\nExample: /swarm model llama-3.3-70b-versatile\n")
            return
        target_model = parts[1]
        engine.subagent_default_model = target_model
        agentic_cfg["subagent_model"] = target_model
        config_manager.save_config(engine.config)
        console.print(f"\n[bold green][OK] Subagent model updated to: [yellow]{target_model}[/yellow][/bold green]\n")

    elif subcmd in ["provider", "set-provider"]:
        if len(parts) < 2:
            console.print("\n[bold yellow]Usage:[/] /swarm provider <provider_name>\nExample: /swarm provider groq\n")
            return
        target_prov = parts[1].lower()
        providers = engine.config.get("providers", {})
        if target_prov not in providers:
            avail = ", ".join(providers.keys())
            console.print(f"\n[bold red]Unknown provider '{target_prov}'. Available: {avail}[/bold red]\n")
            return
        engine.subagent_default_provider = target_prov
        agentic_cfg["subagent_provider"] = target_prov
        config_manager.save_config(engine.config)
        console.print(f"\n[bold green][OK] Subagent provider updated to: [green]{target_prov}[/green][/bold green]\n")

    elif subcmd in ["reset", "clear"]:
        engine.subagent_default_model = None
        engine.subagent_default_provider = None
        if "subagent_model" in agentic_cfg:
            del agentic_cfg["subagent_model"]
        if "subagent_provider" in agentic_cfg:
            del agentic_cfg["subagent_provider"]
        config_manager.save_config(engine.config)
        console.print("\n[bold green][OK] Subagent configuration reset to inherit parent model.[/bold green]\n")

    elif subcmd in ["run", "exec", "test"]:
        if len(parts) < 2:
            console.print("\n[bold yellow]Usage:[/] /swarm run <task description>\n")
            return
        task_prompt = " ".join(parts[1:])
        console.print(f"\n[bold cyan][*] Spawning Manager Swarm for task: {task_prompt}[/bold cyan]")
        from sarathi_core.tools import delegate_tasks
        res = delegate_tasks(engine, goal=task_prompt, manager=True)
        console.print(f"\n{res}\n")

    else:
        console.print(f"[bold red]Unknown /swarm action '{subcmd}'. Use: status, model, provider, reset, run[/bold red]")

@commands.register("/findskill", "Search & install agentskills.io skills: /findskill <query> | /findskill install <source>")
def cmd_findskill(engine, args: str, render_header_fn):
    raw = str(args or "").strip()
    parts = [p.strip() for p in raw.split() if p.strip()]
    from sarathi_core.tools import find_skills, install_skill_from_source

    if parts and parts[0].lower() in ("install", "add"):
        if len(parts) < 2:
            console.print("\n[bold yellow]Usage:[/] /findskill install <skill-name | owner/repo[@skill] | SKILL.md URL>\n")
            return
        src = parts[1]
        custom_name = parts[2] if len(parts) > 2 else None
        res = install_skill_from_source(engine, source=src, skill_name=custom_name)
        if res.startswith("Installed"):
            console.print(f"\n[bold green][OK][/bold green] {res}\n")
        else:
            console.print(f"\n[bold red]{res}[/bold red]\n")
        return

    results = find_skills(engine, query=raw)
    local_items = results.get("local", [])
    remote_items = results.get("remote", [])

    if not local_items and not remote_items:
        console.print(f"\n[yellow]No matching skills found for '{raw}'. Try `/findskill install <owner/repo>` or a raw SKILL.md URL.[/yellow]\n")
        return

    if local_items:
        console.print("\n[bold cyan]Installed Local Skills:[/bold cyan]")
        for item in local_items:
            console.print(f"  - [bold green]{item['name']}[/bold green]: {item['description']}")

    if remote_items:
        console.print("\n[bold cyan]agentskills.io Registry & GitHub Matches:[/bold cyan]")
        for item in remote_items:
            console.print(f"  - [bold yellow]{item['name']}[/bold yellow] ([dim]{item['source']}[/dim]): {item['description']}")
        console.print("\n[dim]Install any skill with:[/] /findskill install <name | owner/repo[@skill] | url>\n")
    else:
        console.print()


@commands.register("/effort", "Set or inspect model thinking effort: /effort [none|low|medium|high]")
def cmd_effort(engine, args: str, render_header_fn):
    level = str(args or "").strip().lower()
    gen_cfg = engine.config.setdefault("generation", {})
    if not level or level in ("status", "show"):
        current = str(gen_cfg.get("thinking_effort", "low") or "low").lower()
        console.print(f"\n[bold cyan]Current Thinking Effort:[/bold cyan] [bold yellow]{current}[/bold yellow] (options: none, low, medium, high)\n")
        return
    if level not in ("none", "low", "medium", "high"):
        console.print(f"\n[bold red]Invalid thinking effort '{level}'. Use: none, low, medium, high[/bold red]\n")
        return
    gen_cfg["thinking_effort"] = level
    console.print(f"\n[bold green][OK] Thinking effort set to: [yellow]{level}[/yellow][/bold green]\n")


@commands.register("/steer", "Redirect a running subagent or active turn mid-task: /steer [@role|@name] <direction>")
def cmd_steer(engine, args: str, render_header_fn):
    raw = str(args or "").strip()
    if not raw:
        console.print("\n[bold yellow]Usage:[/] /steer [@role|@name] <direction>\nExample: /steer @executor Please validate everything before execution.\n")
        return

    target = ""
    instruction = raw
    if raw.startswith("@"):
        parts = raw.split(None, 1)
        target = parts[0]
        instruction = parts[1].strip() if len(parts) > 1 else ""

    if not instruction:
        console.print("\n[bold yellow]Usage:[/] Provide a direction after the @target.\nExample: /steer @executor Validate all inputs first.\n")
        return

    from sarathi_core.tools import steer_subagent
    res = steer_subagent(engine, target=target, instruction=instruction)
    if res.get("ok"):
        console.print(f"\n[bold green][STEER][/bold green] {res.get('message')}\n")
    else:
        console.print(f"\n[bold yellow][STEER][/bold yellow] {res.get('message')}\n")


@commands.register("/plan", "Switches Sarathi to read-only Plan Mode (mutating tools disabled).")
def cmd_plan(engine, args: str, render_header_fn):
    engine.execution_mode = "plan"
    render_header_fn(engine)
    console.print("\n[bold cyan][PLAN MODE][/bold cyan] Switched to read-only mode. Mutating tools (`write_file`, `replace_file_content`, `run_command`) are disabled until you run `/build`.\n")

@commands.register("/build", "Switches Sarathi to Build Mode (file edits and commands enabled).")
def cmd_build(engine, args: str, render_header_fn):
    engine.execution_mode = "build"
    render_header_fn(engine)
    console.print("\n[bold green][BUILD MODE][/bold green] Full editing and command execution permissions restored.\n")

@commands.register("/rollback", "Reverts workspace to the most recent auto-saved git checkpoint.")
def cmd_rollback(engine, args: str, render_header_fn):
    ok, msg = engine.rollback_checkpoint()
    if ok:
        console.print(f"\n[bold green][OK] {msg}[/bold green]\n")
    else:
        console.print(f"\n[bold yellow]{msg}[/bold yellow]\n")

@commands.register("/exit", "Exits Sarathi CLI.")
def cmd_exit(engine, args: str, render_header_fn):
    console.print("\n[bold cyan]Goodbye![/bold cyan]")
    os._exit(0)
