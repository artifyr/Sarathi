import psutil
import platform
from mcp.server.mcpserver import MCPServer

server = MCPServer("system_monitor")

@server.tool(name="cpu_memory_snapshot", description="Captures real-time CPU percent, core count, and RAM telemetry.")
def cpu_memory_snapshot() -> str:
    cpu_pct = psutil.cpu_percent(interval=0.1)
    cores = psutil.cpu_count(logical=False)
    threads = psutil.cpu_count(logical=True)
    mem = psutil.virtual_memory()
    return (
        f"CPU Utilization: {cpu_pct}%\n"
        f"CPU Cores: {cores} physical, {threads} logical\n"
        f"RAM: {mem.used / (1024**3):.2f} GB used / {mem.total / (1024**3):.2f} GB total ({mem.percent}%)\n"
        f"Available RAM: {mem.available / (1024**3):.2f} GB"
    )

@server.tool(name="disk_usage", description="Reports disk partition storage space and utilization.")
def disk_usage() -> str:
    partitions = psutil.disk_partitions()
    lines = []
    for part in partitions:
        try:
            usage = psutil.disk_usage(part.mountpoint)
            lines.append(
                f"Mount: {part.mountpoint} | Total: {usage.total / (1024**3):.1f} GB | "
                f"Used: {usage.used / (1024**3):.1f} GB ({usage.percent}%) | Free: {usage.free / (1024**3):.1f} GB"
            )
        except Exception:
            continue
    return "\n".join(lines) if lines else "No accessible disk partitions found."

if __name__ == "__main__":
    server.run("stdio")
