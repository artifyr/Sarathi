# MCP Server Setup & Troubleshooting

## Objective
Help users discover, configure, and troubleshoot Model Context Protocol (MCP) servers in Sarathi.

## Workflow
1. **Check Active Servers:** Use `/mcp list` in the CLI or inspect `mcp_servers` in `config.yaml`.
2. **Add a Server:** Use `/mcp add <name> <command> <args...>` or add an entry under `mcp_servers:` in `config.yaml`:
   ```yaml
   mcp_servers:
     my_server:
       command: npx
       args: ["-y", "<package-name>"]
   ```
3. **Default Included Servers:** `context7` (up-to-date library docs), `sequential-thinking` (structured reasoning), and `playwright` (browser automation).
4. **Troubleshoot:** Verify Node.js (`npx`) or Python is on `PATH`, and check `agentic.mcp_timeout` in `config.yaml` / WebUI Settings if a server times out on startup.
