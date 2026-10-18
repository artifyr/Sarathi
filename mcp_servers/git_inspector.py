import os
import subprocess
from mcp.server.mcpserver import MCPServer

server = MCPServer("git_inspector")

def _run_git(args: list[str]) -> str:
    try:
        res = subprocess.run(
            ["git"] + args,
            capture_output=True,
            text=True,
            timeout=10
        )
        if res.returncode == 0:
            return res.stdout.strip() or "(empty output)"
        return f"Git error (exit {res.returncode}): {res.stderr.strip()}"
    except Exception as e:
        return f"Execution error: {e}"

@server.tool(name="git_status", description="Returns working directory git status.")
def git_status() -> str:
    return _run_git(["status", "--short"])

@server.tool(name="git_log", description="Returns the latest git commit logs.")
def git_log(count: int = 5) -> str:
    return _run_git(["log", f"-n{count}", "--oneline", "--decorate"])

@server.tool(name="git_branch", description="Returns current and available git branches.")
def git_branch() -> str:
    return _run_git(["branch", "-a"])

if __name__ == "__main__":
    server.run("stdio")
