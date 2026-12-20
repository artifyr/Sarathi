# Sarathi (सारथी) - Autonomous Systems Co-Pilot

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/License-MIT-green?style=for-the-badge" alt="License" />
  <img src="https://img.shields.io/badge/TUI-Rich%20%26%20prompt__toolkit-FF6B6B?style=for-the-badge" alt="TUI" />
  <img src="https://img.shields.io/badge/Protocol-MCP%20Supported-purple?style=for-the-badge" alt="MCP" />
  <img src="https://img.shields.io/badge/RAG-ChromaDB%20%2B%20FastEmbed-blue?style=for-the-badge" alt="RAG" />
  <img src="https://img.shields.io/badge/Models-460%2B%20OpenRouter%20%2F%20FreeLLM%20%2F%20Local-orange?style=for-the-badge" alt="Models" />
</p>

---

**Sarathi (सारथी)** is an autonomous terminal-based technical systems co-pilot, engineer, and command-line companion. Built for developers and systems operators, Sarathi seamlessly bridges local small language models (via `llama-server` or `ollama`) with free AI APIs curated from FreeLLM.net / NVIDIA NIM, and high-capability cloud providers (OpenRouter, Groq, Google Gemini, xAI Grok, OpenAI), dynamic Model Context Protocol (MCP) servers, persistent full-text memory (SQLite FTS5), and live RAG vector search.

<p align="center">
  <img src="assets/Sarathi.png" alt="Sarathi" width="700" />
</p>


## Key Capabilities

- **460+ Models & Parallel Agent Swarm (`/model`, `/subagent`)**: Switch seamlessly between local (`llama-server`, `ollama`, Strata) and cloud (OpenRouter, Groq, Gemini, Grok, OpenAI) models. Run parallel subagents (`delegate_tasks`) with optional **git worktree isolation**, safe parent-endpoint fallback, and live Swarm Visualizer telemetry.
- **Safety, Plan Mode & Checkpoints (`/plan`, `/build`, `/rollback`)**: Read-only `/plan` mode, auto-saved git checkpoints with `/rollback`, Tirith HITL approvals, secret redaction, and persistent `audit.log`.
- **Sandboxed Execution & LSP (`execute_code`, `lsp.py`)**: Isolated Python sandbox with strict env-var allowlisting, timeout process-tree cleanup, and optional Docker backend. Automatic post-edit LSP diagnostics (`pyright`, `typescript-language-server`).
- **Codebase Intelligence & KV Cache Lock (`@map`, `get_repo_map`)**: Compact AST repo-map indexing and deterministic static system prompt prefixes for maximum local KV cache hit rates.
- **TinyJuice Context Optimization (`/compress`)**: Compresses verbose logs, strips redundant comments, masks leaked credentials, and compacts history to cut token overhead.
- **Hybrid Memory & Background Curation (`/memory`, `/ingest`)**: SQLite FTS5 + FastEmbed ChromaDB RAG, drag-and-drop document ingestion, and `/incognito`-safe memory deduplication.
- **Self-Improving Skills (`agentskills.io`)**: `create_skill`, `update_skill`, and `read_skill` with YAML frontmatter and progressive disclosure prompt indexing.
- **Bidirectional MCP (`/mcp`, `sarathi_server.py`)**: On-demand stdio MCP client (bundled with `context7`, `sequential-thinking`, `playwright`, `git_inspector`, `system_monitor`) **and** MCP server mode exposing `sarathi_delegate`.
- **Scheduling & Remote Gateways (`/schedule`)**: In-process cron scheduler plus optional `Telegram`, `Discord`, and `Slack` adapters with strict user allowlists and single-use HITL approval nonces.

---

## Modern WebUI

Sarathi includes a fast, dark-mode WebUI dashboard (`sarathi.py --ui` or `/ui` from the CLI) inspired by `llama.cpp`. It features real-time token streaming over WebSockets, a **Live Parallel Swarm Visualizer** (`Swarm` sidebar + split-pane Overview, Inspector, and Worktree Diffs), collapsed tool-call logs (`Preparing Tool Calls (n)`), multi-session browser tabs with auto-generated titles, session-scoped working directories (`/cwd`), an interactive Settings modal, ephemeral incognito chats, and live HITL security approval prompts. While running `/ui`, press `h` in the TUI for command mode (`clear` or `exit` WebUI).

<p align="center">
  <img src="assets/webui.png" alt="Sarathi WebUI" width="800" />
</p>

---

## Quick Start

### 1. Prerequisites
- Python 3.10+ (tested on Python 3.10, 3.11, 3.12)
- A local LLM runner (e.g. `llama-server`, `ollama`) **OR** a free Puter auth token **OR** an API key for OpenRouter, Groq, Gemini, or OpenAI.

### 2. Install Sarathi

**Quick One-Line Install (Recommended):**
```bash
# Editable install (from repo root)
pip install -e .

# Or install globally as an isolated CLI tool with uv
uv tool install .

# Launch from anywhere
sarathi
```

**Or Manual Virtual Environment Setup:**

**Windows (PowerShell):**
```powershell
# Clone the repository
git clone https://github.com/artifyr/sarathi.git
cd sarathi

# Create and activate virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt
```

**Linux / macOS (Bash):**
```bash
# Clone the repository
git clone https://github.com/artifyr/sarathi.git
cd sarathi

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Configuration
Copy `config.example.yaml` to `config.yaml` to configure your endpoints and keys (or let Sarathi prompt you interactively on first launch):

```powershell
cp config.example.yaml config.yaml
```

```yaml
server:
  active_provider: local
  base_url: http://127.0.0.1:8080/v1
  model_name: DeepSeek-Coder-V2-Lite-Instruct
  ctx_size: 16384

providers:
  local:
    base_url: http://127.0.0.1:8080/v1
    model_name: DeepSeek-Coder-V2-Lite-Instruct
    api_key: not-needed
  freellm:
    base_url: https://integrate.api.nvidia.com/v1
    model_name: meta/llama-3.3-70b-instruct
    api_key: NVIDIA_API_KEY
  openrouter:
    base_url: https://openrouter.ai/api/v1
    model_name: meta-llama/llama-3.3-70b-instruct
    api_key: OPENROUTER_API_KEY
  groq:
    base_url: https://api.groq.com/openai/v1
    model_name: llama-3.3-70b-versatile
    api_key: GROQ_API_KEY
  gemini:
    base_url: https://generativelanguage.googleapis.com/v1beta/openai/
    model_name: gemini-2.0-flash
    api_key: GEMINI_API_KEY
  ollama:
    base_url: https://YOUR-TUNNEL.trycloudflare.com/v1
    model_name: qwen3.8-27b-uncensored-mtp
    api_key: none-reqd
```

> **Note**: Your active local configuration with real API keys can be saved to `config.local.yaml`, which is safely ignored by `.gitignore`.

### 4. Launch Sarathi

```bash
python sarathi.py
```

---

## CLI Slash Commands

| Command | Description |
|---|---|
| `/model` | Open interactive TUI selector to search and switch models/providers on the fly |
| `/mcp list` | Inspect active Model Context Protocol servers |
| `/mcp tools` | Show all tools currently loaded via MCP |
| `/mcp connect <name>` | Connect or reconnect an MCP server |
| `/memory [query]` | Query SQLite FTS5 historical memory and inspect system facts |
| `/ingest <path>` | Ingest a file or directory into the RAG vector store (or drag-and-drop) |
| `/cwd [path]` | View or update safe working directory for guardrails |
| `/skills` | List all saved procedural skills in `sarathi_memory/skills` |
| `/tools` | List all registered system, custom, and MCP tools |
| `/compress [force]` | Compress conversation history using TinyJuice and summaries to reclaim tokens |
| `/new` | Reset current conversation, clear context, and refresh screen |
| `/clear` | Clear terminal screen while preserving history |
| `/help` | Display command help reference |
| `/exit` | Exit Sarathi |

---

## Security & Guardrails

Sarathi operates with strict file and execution safety:
- **Automatic Backups**: Any file modification via `write_file` or `create_skill` automatically generates a timestamped snapshot in `sarathi_memory/.backups/`.
- **Path Guardrail**: `SarathiGuardrail` enforces directory boundary verification, preventing unauthorized file operations outside the designated working directory.
- **Secret Sanitization**: Sensitive environment files, databases, and API keys are strictly excluded via `.gitignore`.

---

## License

MIT License. Designed and engineered for pairing human expertise with autonomous systems assistance.
