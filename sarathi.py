import os
import sys
import time

# Ensure standard UTF-8 console output on Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from rich.console import Console
from rich.panel import Panel

# Use prompt_toolkit for interactive TAB autocompletion and clean signal handling
from prompt_toolkit import PromptSession
from prompt_toolkit.styles import Style

from sarathi_core.engine import SarathiEngine
from sarathi_core.commands import commands
from sarathi_core.completer import SarathiCommandCompleter

console = Console()

# Custom Teal Blue ASCII Banner for SARATHI
BANNER = r"""[cyan]
░░░░░░░  ░░░░░  ░░░░░░   ░░░░░  ░░░░░░░░ ░░   ░░ ░░ 
▒▒      ▒▒   ▒▒ ▒▒   ▒▒ ▒▒   ▒▒    ▒▒    ▒▒   ▒▒ ▒▒ 
▒▒▒▒▒▒▒ ▒▒▒▒▒▒▒ ▒▒▒▒▒▒  ▒▒▒▒▒▒▒    ▒▒    ▒▒▒▒▒▒▒ ▒▒ 
     ▓▓ ▓▓   ▓▓ ▓▓   ▓▓ ▓▓   ▓▓    ▓▓    ▓▓   ▓▓ ▓▓ 
███████ ██   ██ ██   ██ ██   ██    ██    ██   ██ ██

[/cyan]
[bold cyan]          S A R A T H I   C O - P I L O T           [/bold cyan]
"""

# Prompt toolkit custom styling matching Teal theme
prompt_style = Style.from_dict({
    'prompt': 'bold cyan',
    'completion-menu.completion': 'bg:darkcyan fg:white',
    'completion-menu.completion.current': 'bg:cyan fg:black bold',
})

def show_help():
    commands_text = "\n".join(
        f"[cyan]{cmd.ljust(10)}[/cyan] - {info['description']}"
        for cmd, info in commands.handlers.items()
    )
    help_panel = Panel(
        commands_text + "\n[cyan]@file / @folder / @diff[/cyan] - Dynamically attach files or git diff into prompt",
        title="[bold cyan]Sarathi Command Reference[/bold cyan]",
        border_style="cyan",
        expand=False
    )
    console.print(help_panel)

def get_dynamic_context_bar(engine) -> str:
    """Calculates context token usage dynamically and renders an attractive colored progress bar."""
    total_chars = sum(len(m.get("content", "")) for m in engine.conversation_history)
    estimated_tokens = total_chars // 4
    max_ctx = engine.ctx_size or 16384
    
    pct = min(100.0, (estimated_tokens / max_ctx) * 100)
    filled_blocks = int((pct / 100.0) * 20)
    empty_blocks = 20 - filled_blocks
    
    filled_bar = "[bold cyan]" + ("━" * filled_blocks) + "[/bold cyan]"
    empty_bar = "[dim]" + ("─" * empty_blocks) + "[/dim]"
    
    pct_color = "green" if pct < 60 else ("yellow" if pct < 85 else "red")
    return f"ctx {estimated_tokens}/{max_ctx} │ [{filled_bar}{empty_bar}] [{pct_color}]{pct:.1f}%[/{pct_color}]"

def render_dashboard(engine):
    skills_dir = engine.config["paths"]["skills_dir"]
    skills_count = len([f for f in os.listdir(skills_dir) if f.endswith(".md")]) if os.path.exists(skills_dir) else 0
    tools_count = len(engine.tools)
    model_display = engine.get_active_model_display()
    
    dashboard_text = (
        f"[bold cyan]Sarathi Co-Pilot v1.0.0[/bold cyan] │ [dim]upstream stable[/dim]\n\n"
        f"[bold cyan]Available Tools:[/bold cyan] {', '.join(list(engine.tools.keys())[:7])}, ... ([cyan]{tools_count} total tools[/cyan])\n"
        f"[bold cyan]Available Skills:[/bold cyan] sarathi_system_inspection, ... ([cyan]{skills_count} total skills[/cyan])\n\n"
        f"[dim]Active Model: {model_display} ({engine.active_provider})[/dim]\n"
        f"[dim]Endpoint: {engine.base_url}[/dim]\n"
        f"[dim]Working Directory: {engine.working_dir}[/dim]\n"
        f"[cyan][OK] Long-term memory, auto-backup, FTS5 search, and project context active.[/cyan]"
    )
    console.print(Panel(dashboard_text, border_style="cyan", expand=True))

def main():
    if "--daemon" in sys.argv or "--server" in sys.argv or "-d" in sys.argv:
        port = 7700
        for idx, arg in enumerate(sys.argv):
            if arg in ["--port", "-p"] and idx + 1 < len(sys.argv):
                try:
                    port = int(sys.argv[idx + 1])
                except ValueError:
                    pass
        from sarathi_gateway.server import run_gateway_server
        run_gateway_server(host="127.0.0.1", port=port)
        return

    os.system('cls' if os.name == 'nt' else 'clear')
    console.print(BANNER)
    console.print("[dim cyan]Initializing Sarathi Core Engine & Loading System Context...[/dim cyan]\n")

    engine = SarathiEngine()
    engine.initialize()

    render_dashboard(engine)
    console.print("\n[bold]Welcome to Sarathi! Type your message, use [cyan]@file[/cyan]/[cyan]@folder[/cyan]/[cyan]@diff[/cyan], or [cyan]/help[/cyan] for commands.[/bold]\n")

    # Initialize PromptSession with SarathiCommandCompleter
    command_completer = SarathiCommandCompleter(commands, engine=engine)
    session = PromptSession(completer=command_completer, style=prompt_style)

    while True:
        try:
            ctx_status = get_dynamic_context_bar(engine)
            uptime_sec = int(time.time() - engine.start_time) if hasattr(engine, 'start_time') else 0
            model_display = engine.get_active_model_display()
            incognito_badge = " │ [bold yellow]🕶️ INCOGNITO[/bold yellow]" if getattr(engine, "incognito_mode", False) else ""
            
            console.print(
                f"[cyan]>[/cyan] [bold cyan]{model_display}[/bold cyan] │ "
                f"[dim]{ctx_status} │ {uptime_sec}s uptime[/dim]{incognito_badge}"
            )
            
            user_input = session.prompt("> ").strip()

            if not user_input:
                continue

            cmd_lower = user_input.lower()

            # Direct exit shortcut
            if cmd_lower in ["/exit", "/quit"]:
                if getattr(engine, "incognito_mode", False):
                    engine.clear_session()
                    console.print("\n[yellow]🕶️ Incognito session discarded. No trace recorded.[/yellow]")
                console.print("\n[cyan]Shutting down Sarathi session. Goodbye, Administrator.[/cyan]\n")
                break

            # Help shortcut
            if cmd_lower == "/help":
                show_help()
                continue

            # Command Routing via registry (including 'h' command-enter mode while /ui is running)
            if cmd_lower == "h" and getattr(engine, "ui_running", False):
                console.print("[bold cyan][UI Command Mode][/bold cyan] Type [bold yellow]clear[/bold yellow] or [bold yellow]exit[/bold yellow] (Ctrl+C to cancel):")
                try:
                    sub_cmd = session.prompt("h> ").strip().lower()
                except (KeyboardInterrupt, EOFError):
                    console.print("[dim]Cancelled.[/dim]\n")
                    continue
                if sub_cmd == "clear":
                    os.system("cls" if os.name == "nt" else "clear")
                    render_dashboard(engine)
                    console.print("\n[dim]Console cleared (session preserved). WebUI still running.[/dim]\n")
                elif sub_cmd == "exit":
                    from sarathi_gateway.server import stop_gateway_server
                    stop_gateway_server()
                    engine.ui_running = False
                    console.print("\n[bold green][OK] WebUI server stopped. Returned to Sarathi TUI.[/bold green]\n")
                else:
                    console.print(f"[dim]Unknown command '{sub_cmd}'. Use: clear, exit (or Ctrl+C to cancel).[/dim]\n")
                continue

            if cmd_lower in ("h clear", "h exit", "h help") and getattr(engine, "ui_running", False):
                commands.execute(user_input, engine, render_dashboard)
                continue

            if user_input.startswith("/") or os.path.exists(user_input.strip('"\'')):
                handled = commands.execute(user_input, engine, render_dashboard)
                if handled:
                    continue

            # Run turn safely with inner KeyboardInterrupt handler
            try:
                engine.run_agent_turn(user_input)
                console.print()
            except KeyboardInterrupt:
                console.print("\n[bold yellow][Cancelled] Turn generation aborted by user.[/bold yellow]\n")
                continue

        except KeyboardInterrupt:
            console.print("\n[bold yellow]Press Ctrl+C again or type /exit to exit.[/bold yellow]")
            try:
                user_input = session.prompt("Exit Sarathi? [y/N]: ").strip().lower()
                if user_input == 'y':
                    console.print("\n[cyan]Shutting down Sarathi session. Goodbye.[/cyan]\n")
                    break
            except KeyboardInterrupt:
                break
        except EOFError:
            break
        except Exception as e:
            console.print(f"\n[bold red]Error: {e}[/bold red]\n")

if __name__ == "__main__":
    main()
