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

- **Intelligent TUI & Status Gauge**: Built with `Rich` & `prompt_toolkit`. Displays real-time uptime, token usage, dynamic context fill gauge, and active provider badge.
- **Dynamic Interactive Model Selector (`/model`)**:
  - Unified model list with smooth, in-place terminal rendering powered by `rich.live`.
  - Arrow key and PageUp/PageDown navigation with real-time keyword filtering.
  - One-tap selection with `Enter` or `Spacebar`.
  - Supports 460+ models across OpenRouter, FreeLLM / NVIDIA NIM endpoints, Google Gemini, Groq, xAI Grok, OpenAI, local servers, Ollama tunnels, and local Strata deployments.
  - Interactive API key setup: prompts and securely persists missing API keys to `config.yaml` on first use.
- **TinyJuice Token & Context Optimization Engine**:
  - Automatically compresses all tool outputs, error traces, and attached files before they enter the model context.
  - Truncates verbose intermediate log dumps while preserving key headers and tail execution status.
  - Collapses redundant whitespace and strips unnecessary code comments while keeping compiler and linter directives intact.
  - Integrates with the `/compress [force]` command to compact conversation history and reduce token overhead by 30% to 50%.
- **Dynamic Tool Calling & Auto-Alias Parsing**:
  - Formats tool calling schemas for both local and cloud models.
  - Robust Pydantic argument resolution with fuzzy alias mapping (e.g., `file_path`, `path`, `filepath`, `filename`).
  - Includes autonomous `set_cwd` capability allowing the model to dynamically update the active working directory and security guardrail boundary in response to natural language commands.
- **Full-Text Persistent Memory (`/memory`)**:
  - SQLite FTS5 database storing indexed conversation turns and system facts.
  - Curated markdown profiles in `sarathi_memory/`: `SOUL.md` (persona & core rules), `USER.md` (preferences), and `MEMORY.md` (persistent facts).
- **Model Context Protocol (MCP) Support (`/mcp`)**:
  - Connects to stdio MCP servers on-demand.
  - Bundled with `git_inspector` (repo status, commit logs, branches), `system_monitor` (CPU/RAM telemetry, disk usage), and configurable external MCP tools (such as `strata_mcp`).
- **RAG & Drag-and-Drop Ingestion (`/ingest`)**:
  - Drag and drop documents (PDF, DOCX, TXT, MD, code) directly into the terminal prompt to vectorize into ChromaDB using FastEmbed embeddings.
- **Custom Skills & Python Tools (`/skills`, `/tools`)**:
  - Write and execute automated workflows and dynamic python tools saved directly to `sarathi_memory/`.
- **Context Compaction & Session Reset (`/compress`, `/new`, `/clear`)**:
  - Compresses message history to reclaim context window tokens when approaching threshold limits.

---

## Directory Structure

```text
Sarathi/
├── sarathi.py                 # Main application CLI entrypoint
├── config.example.yaml        # Clean template configuration for git
├── config.yaml                # Active runtime configuration (ignored by git)
├── SOUL.md                    # Core persona, system instructions, and boundaries
├── requirements.txt           # Python package dependencies
├── .gitignore                 # Configured git exclusions (keys, db, cache)
├── sarathi_core/              # Core modular runtime engine
│   ├── engine.py              # Central agent loop & tool orchestrator
│   ├── menu.py                # Interactive terminal keyboard selector
│   ├── model_catalog.py       # Catalog loader & OpenRouter models cache
│   ├── commands.py            # Slash commands registry (/model, /mcp, etc.)
│   ├── completer.py           # Tab-completion provider for prompt_toolkit
│   ├── context_resolver.py    # System prompt builder & @-reference resolver
│   ├── guardrail.py           # Path validation & write-protection guardrail
│   ├── ingestion.py           # LangChain & ChromaDB vector ingestion
│   ├── mcp_client.py          # Model Context Protocol stdio client
│   ├── memory.py              # SQLite FTS5 full-text indexing engine
│   ├── tinyjuice.py           # Token & context optimization compression engine
│   ├── tool_parser.py         # Multi-format LLM tool call parser
│   ├── tool_selector.py       # Intent-driven on-demand dynamic tool loader
│   └── tools.py               # Built-in Pydantic system tools & file utils
├── mcp_servers/               # Bundled MCP server implementations
│   ├── git_inspector.py       # Git telemetry MCP server
│   └── system_monitor.py      # System CPU/RAM/Disk telemetry MCP server
└── sarathi_memory/            # Persistent storage (memory, skills, tools)
    ├── MEMORY.md              # Long-term agent memory facts
    ├── SOUL.md                # Working memory persona mirror
    ├── USER.md                # User background & engineering preferences
    ├── skills/                # User & agent defined procedural workflows
    └── tools/                 # Dynamic runtime python tools
```

---

## Quick Start

### 1. Prerequisites
- Python 3.10+ (tested on Python 3.10, 3.11, 3.12)
- A local LLM runner (e.g. `llama-server`, `ollama`) **OR** a free Puter auth token **OR** an API key for OpenRouter, Groq, Gemini, or OpenAI.

### 2. Setup Virtual Environment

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
