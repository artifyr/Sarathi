import os
import json
import time
import shutil
import psutil
import requests
import subprocess
from typing import Optional
from datetime import datetime
from pathlib import Path
from pydantic import BaseModel, Field, AliasChoices

# ==============================================================================
# 1. PYDANTIC SCHEMAS FOR SARATHI SYSTEM TOOLS
# ==============================================================================

class SaveMemoryInput(BaseModel):
    key: Optional[str] = Field(default="", validation_alias=AliasChoices("key", "k", "fact_key", "name", "topic"), description="Unique lookup key or category for the fact.")
    value: Optional[str] = Field(default="", validation_alias=AliasChoices("value", "v", "fact", "val", "text", "content"), description="Knowledge or fact to save.")

class ClearMemoryInput(BaseModel):
    target: Optional[str] = Field(default="all", validation_alias=AliasChoices("target", "key", "scope"), description="'all' to clear all learned facts, or a specific fact key to remove.")

class SearchMemoryInput(BaseModel):
    query: str = Field(default="", validation_alias=AliasChoices("query", "q", "search", "search_query", "prompt"), description="Keyword or topic query to search past conversations and memories.")
    limit: int = Field(default=5, validation_alias=AliasChoices("limit", "n", "max_results"), description="Maximum number of historical records to return.")

class CreateSkillInput(BaseModel):
    skill_name: str = Field(description="Unique alphanumeric name for the skill (e.g. 'kubernetes_triage').")
    instructions_markdown: str = Field(description="Complete step-by-step instructions written in markdown.")

class CreateToolInput(BaseModel):
    tool_name: str = Field(description="Name of the Python tool file (e.g. 'fetch_metrics').")
    description: str = Field(description="Brief explanation of what the tool executes.")
    python_code: str = Field(description="Executable Python code defining tool logic.")

class ListFilesInput(BaseModel):
    directory_path: str = Field(default=".", validation_alias=AliasChoices("directory_path", "path", "dir", "dir_path", "folder", "directory"), description="Target folder path to list files from within CWD.")

class ReadFileInput(BaseModel):
    file_path: str = Field(validation_alias=AliasChoices("file_path", "path", "filepath", "filename", "file"), description="Path of file to read.")

class WriteFileInput(BaseModel):
    file_path: str = Field(validation_alias=AliasChoices("file_path", "path", "filepath", "filename", "file"), description="Path of file to create or write.")
    content: str = Field(validation_alias=AliasChoices("content", "text", "data", "body"), description="Full text content for the new file.")
    overwrite: bool = Field(default=False, validation_alias=AliasChoices("overwrite", "force"), description="Must be explicitly set to True if intending to overwrite an existing file completely. Defaults to False.")

class ReplaceFileContentInput(BaseModel):
    file_path: str = Field(validation_alias=AliasChoices("file_path", "path", "filepath", "filename", "file", "target_file"), description="Path of existing file to edit.")
    target_content: str = Field(validation_alias=AliasChoices("target_content", "target", "old_content", "search_text", "match"), description="The exact existing block of text to replace.")
    replacement_content: str = Field(validation_alias=AliasChoices("replacement_content", "replacement", "new_content", "replace_with"), description="The replacement block of text.")

class RunCommandInput(BaseModel):
    command: str = Field(validation_alias=AliasChoices("command", "cmd", "command_line", "exec", "script"), description="The terminal command line string to execute.")
    cwd: str = Field(default="", validation_alias=AliasChoices("cwd", "directory", "dir", "working_dir"), description="Optional directory to run the command in. Defaults to current working directory.")
    timeout_seconds: int = Field(default=45, validation_alias=AliasChoices("timeout_seconds", "timeout", "time_limit"), description="Execution timeout limit in seconds (default 45).")

class SetCwdInput(BaseModel):
    directory_path: str = Field(validation_alias=AliasChoices("directory_path", "path", "dir", "cwd", "folder"), description="Target directory path to switch the working directory and guardrail to.")

class RuntimeInfoInput(BaseModel):
    pass

class WebSearchInput(BaseModel):
    query: str = Field(validation_alias=AliasChoices("query", "q", "search", "search_query", "prompt"), description="Search query string.")

class BrowsePageInput(BaseModel):
    url: str = Field(validation_alias=AliasChoices("url", "link", "target_url", "uri", "address"), description="HTTP or HTTPS URL to browse, extract clean text from, or scrape.")
    max_chars: Optional[int] = Field(default=4000, validation_alias=AliasChoices("max_chars", "limit", "length"), description="Maximum characters of cleaned markdown/text content to extract.")

class ListSkillsInput(BaseModel):
    pass

class ReadSkillInput(BaseModel):
    skill_name: str = Field(description="Name of the skill file.")

class DelegateTaskInput(BaseModel):
    task: str = Field(validation_alias=AliasChoices("task", "task_description", "prompt", "instructions"), description="The self-contained objective or research task for the subagent to solve.")
    tools_subset: Optional[str] = Field(default="", validation_alias=AliasChoices("tools_subset", "tools", "allowed_tools"), description="Optional comma-separated list of tool names to grant to the subagent (e.g. 'read_file,run_command,web_search'). If omitted, defaults to standard research & execution tools.")
    model: Optional[str] = Field(default=None, validation_alias=AliasChoices("model", "model_name", "subagent_model"), description="Optional model identifier or provider/model name (e.g. 'openrouter/deepseek/deepseek-r1:free', 'groq', 'llama-3.3-70b-versatile', 'local'). If omitted, defaults to configured subagent default or parent model.")
    provider: Optional[str] = Field(default=None, validation_alias=AliasChoices("provider", "provider_name"), description="Optional provider identifier (e.g. 'local', 'groq', 'openrouter', 'openai', 'gemini').")

# Mainframe DASD Calculation Schemas (Retained for backward compatibility)
class CylToGbInput(BaseModel):
    cylinders: float = Field(description="Number of 3390 DASD cylinders.")

class GbToCylInput(BaseModel):
    gb: float = Field(description="Size in Gigabytes (GB).")


# ==============================================================================
# 2. UNIVERSAL FILE & MEMORY UTILITIES (WITH AUTO-BACKUP & FTS5)
# ==============================================================================

def _create_backup(engine, target_path) -> str:
    """Automatically backs up a file prior to modification into a .backups folder."""
    if target_path.exists():
        memory_dir_name = os.path.basename(engine.config.get("paths", {}).get("memory_dir", "./sarathi_memory"))
        backup_dir = Path(engine.working_dir) / memory_dir_name / ".backups"
        os.makedirs(backup_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{target_path.name}.{timestamp}.bak"
        backup_path = backup_dir / backup_name
        shutil.copy2(target_path, backup_path)
        return f"Backup created at {backup_path}"
    return "No existing file to back up."

def update_memory(engine, key: str = "", value: str = "") -> str:
    if getattr(engine, "incognito_mode", False):
        return "[Incognito Mode] Memory saving is disabled. No facts are recorded during this session."
    clean_key = str(key).strip()
    clean_val = str(value).strip()
    if not clean_key and not clean_val:
        return "Error: Cannot save memory without a key or value. Use 'clear_memory' to remove facts."
    if not clean_key:
        clean_key = f"fact_{len(engine.system_memory) + 1}"
    engine.system_memory[clean_key] = clean_val
    engine.save_long_term_memory()
    # Also index into FTS5 memory database
    if hasattr(engine, "memory_search"):
        engine.memory_search.index_interaction("system_memory", f"[{clean_key}]: {clean_val}")
    return f"Saved to memory: {clean_key} = '{clean_val}'"

def clear_memory(engine, target: str = "all") -> str:
    """Clears long-term system memory facts or a specific key."""
    clean_target = str(target).strip().lower()
    if clean_target in ["all", "*", "everything", ""]:
        count = len(engine.system_memory)
        engine.system_memory.clear()
        engine.save_long_term_memory()
        return f"Successfully cleared all system memory ({count} facts removed). Context reset."
    elif target in engine.system_memory:
        val = engine.system_memory.pop(target)
        engine.save_long_term_memory()
        return f"Removed fact '{target}' from memory (prior value: '{val}')."
    else:
        # Search for close matches
        matches = [k for k in engine.system_memory if clean_target in k.lower()]
        if matches:
            for m in matches:
                engine.system_memory.pop(m)
            engine.save_long_term_memory()
            return f"Removed {len(matches)} matching memory keys: {', '.join(matches)}"
        return f"Memory key '{target}' not found in stored facts."


def search_memory(engine, query: str, limit: int = 5) -> str:
    """Searches past conversation logs, system memory, and ingested documents using Hybrid RAG (FTS5 + Vector RRF)."""
    if not hasattr(engine, "memory_search"):
        return "Memory search index is not initialized."
    if not str(query).strip():
        active_facts = json.dumps(engine.system_memory, indent=2) if engine.system_memory else chr(78)+chr(111)+chr(110)+chr(101)
        return "Current System Memory Facts:\n" + str(active_facts)

    vstore = getattr(engine.ingestion_engine, "vectorstore", None) if hasattr(engine, "ingestion_engine") else None
    results = engine.memory_search.hybrid_search(query, vectorstore=vstore, limit=limit)
    if not results:
        return f"No historical memory or knowledge records found matching query: '{query}'"
    
    formatted = []
    for r in results:
        role_label = r.get("role", "memory").upper()
        source_label = r.get("source", "fts5")
        rrf = r.get("rrf_score", 0.0)
        formatted.append(f"--- [{role_label}] (Source: {source_label} | RRF Score: {rrf:.4f}):\n  Snippet: {r.get('snippet', '')}")
    return f"Hybrid RAG (FTS5 + Vector RRF) Results for '{query}':\n" + "\n\n".join(formatted)

def create_skill(engine, skill_name: str, instructions_markdown: str) -> str:
    path = os.path.join(engine.config["paths"]["skills_dir"], f"{skill_name}.md")
    valid_path = engine.guardrail.validate_path(path, write_mode=True)
    _create_backup(engine, valid_path)
    
    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(instructions_markdown)
    return f"Skill '{skill_name}' successfully created/updated at {valid_path}"

def list_skills(engine) -> str:
    skills_dir = engine.config["paths"]["skills_dir"]
    if not os.path.exists(skills_dir):
        return "No skills directory found."
    files = [f.replace(".md", "") for f in os.listdir(skills_dir) if f.endswith(".md")]
    return f"Available Sarathi Skills: {', '.join(files)}" if files else "No custom skills created yet."

def read_skill(engine, skill_name: str) -> str:
    path = os.path.join(engine.config["paths"]["skills_dir"], f"{skill_name}.md")
    valid_path = engine.guardrail.validate_path(path)
    if not valid_path.is_file():
        return f"Error: Skill '{skill_name}' does not exist."
    with open(valid_path, "r", encoding="utf-8") as f:
        return f"--- SKILL PROCEDURE: {skill_name} ---\n" + f.read()

def create_dynamic_tool(engine, tool_name: str, description: str, python_code: str) -> str:
    tool_file = os.path.join(engine.config["paths"]["custom_tools_dir"], f"{tool_name}.py")
    valid_path = engine.guardrail.validate_path(tool_file, write_mode=True)
    _create_backup(engine, valid_path)
    
    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(python_code)
        
    return f"Dynamic tool written to {valid_path}. Sarathi can now execute this module."

def set_cwd(engine, directory_path: str) -> str:
    """Updates the active working directory and security guardrail dynamically."""
    from sarathi_core.config_manager import save_config
    target_path = directory_path.strip().strip('"').strip("'")
    try:
        new_dir = engine.guardrail.set_working_dir(target_path)
        engine.working_dir = str(new_dir)
        engine.config["paths"]["working_dir"] = str(new_dir)
        save_config(engine.config)
        return f"Working directory successfully updated to '{new_dir}'. Security guardrail is now active in this scope."
    except Exception as e:
        return f"Error setting working directory: {e}"

def list_files(engine, directory_path: str = ".") -> str:
    target = directory_path if directory_path != "." else engine.config["paths"]["working_dir"]
    valid_path = engine.guardrail.validate_path(target)
    
    entries = os.listdir(valid_path)
    files = [f"[FILE] {e}" if os.path.isfile(valid_path / e) else f"[DIR]  {e}" for e in entries]
    return f"Contents of '{valid_path}':\n" + "\n".join(files)

def read_file(engine, file_path: str) -> str:
    valid_path = engine.guardrail.validate_path(file_path)
    if not valid_path.is_file():
        return f"Error: '{file_path}' is not a valid file."
    
    with open(valid_path, "r", encoding="utf-8", errors="ignore") as f:
        content = f.read(12000)

    from sarathi_core.tinyjuice import tiny_juice
    sanitized_content = tiny_juice.redact_secrets(content)
    compressed_content = tiny_juice.compress_context_file(sanitized_content, max_chars=8000)
    return f"--- Content of {valid_path.name} ---\n{compressed_content}"

def write_file(engine, file_path: str, content: str, overwrite: bool = False) -> str:
    """Creates a new file or overwrites an existing file if explicitly specified."""
    valid_path = engine.guardrail.validate_path(file_path, write_mode=True)
    
    # Safety Check: If the file already exists and overwrite is not explicitly True,
    # prevent destructive accidental overwrites and guide the model to use replace_file_content
    if valid_path.exists() and valid_path.is_file() and not overwrite:
        return (
            f"Safety Block: '{valid_path.name}' already exists. Overwriting the entire file may erase unrelated lines. "
            f"Use 'replace_file_content' to make precise, surgical edits to only the target lines, "
            f"or pass overwrite=True only if you explicitly intend to replace the entire file."
        )

    backup_msg = _create_backup(engine, valid_path)
    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(content)
    return f"Successfully written '{valid_path.name}'. ({backup_msg})"

def replace_file_content(engine, file_path: str, target_content: str, replacement_content: str) -> str:
    """Surgical in-place text replacement tool for precise code editing without rewriting whole files."""
    valid_path = engine.guardrail.validate_path(file_path, write_mode=True)
    if not valid_path.is_file():
        return f"Error: File '{file_path}' does not exist."

    with open(valid_path, "r", encoding="utf-8", errors="ignore") as f:
        full_text = f.read()

    # Normalize line endings for reliable matching across platforms
    norm_full = full_text.replace("\r\n", "\n")
    norm_target = target_content.replace("\r\n", "\n")
    norm_replacement = replacement_content.replace("\r\n", "\n")

    occurrences = norm_full.count(norm_target)
    matched_target = norm_target

    if occurrences == 0:
        # Fallback 1: Line-by-line whitespace-tolerant match
        full_lines = norm_full.split("\n")
        # Strip trailing empty string if target ended with newline
        target_lines = norm_target.rstrip("\n").split("\n")
        t_len = len(target_lines)

        candidates = []
        for idx in range(len(full_lines) - t_len + 1):
            slice_lines = full_lines[idx:idx + t_len]
            # Check if all lines match when rstripped
            if all(s.rstrip() == t.rstrip() for s, t in zip(slice_lines, target_lines)):
                # If target specified a trailing newline, make sure the candidate preserves it
                matched_str = "\n".join(slice_lines)
                if norm_target.endswith("\n") and (idx + t_len < len(full_lines) or norm_full.endswith("\n")):
                    matched_str += "\n"
                candidates.append(matched_str)

        if len(candidates) == 1:
            matched_target = candidates[0]
            occurrences = 1
        elif len(candidates) > 1:
            occurrences = len(candidates)

    if occurrences == 0:
        return (
            f"Error: Target content was not found in '{valid_path.name}'. "
            "Ensure you run 'read_file' first and copy the exact target snippet (including leading spaces/indentation)."
        )
    if occurrences > 1:
        return (
            f"Error: Target content matched {occurrences} occurrences in '{valid_path.name}'. "
            "Include 1-2 more surrounding lines so the target block is unique."
        )

    # Perform unique substitution preserving original file newline convention
    has_crlf = "\r\n" in full_text
    new_text = norm_full.replace(matched_target, norm_replacement, 1)
    if has_crlf:
        new_text = new_text.replace("\n", "\r\n")

    backup_msg = _create_backup(engine, valid_path)
    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(new_text)

    return f"Successfully replaced target content in '{valid_path.name}'. ({backup_msg})"

def run_command(engine, command: str, cwd: str = "", timeout_seconds: int = 45) -> str:
    """Executes a terminal/shell command within the permitted working directory and returns compressed output."""
    clean_cmd = command.strip()
    if not clean_cmd:
        return "Error: Empty command provided."

    target_cwd = engine.guardrail.working_dir
    if cwd:
        try:
            target_cwd = engine.guardrail.validate_path(cwd)
        except Exception as e:
            return f"Error resolving working directory '{cwd}': {e}"

    # Platform shell configuration
    is_win = os.name == "nt"
    shell_executable = "powershell.exe" if is_win else "/bin/bash"

    try:
        proc = subprocess.run(
            clean_cmd if not is_win else ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", clean_cmd],
            cwd=str(target_cwd),
            shell=not is_win,
            capture_output=True,
            text=True,
            timeout=max(5, min(timeout_seconds, 120)),
            encoding="utf-8",
            errors="replace"
        )
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        exit_code = proc.returncode

        from sarathi_core.tinyjuice import tiny_juice
        output_parts = []
        if stdout:
            c_out = tiny_juice.prune_logs(stdout, max_lines=15)
            output_parts.append(f"[STDOUT]\n{c_out}")
        if stderr:
            c_err = tiny_juice.prune_logs(stderr, max_lines=15)
            output_parts.append(f"[STDERR]\n{c_err}")

        combined = "\n\n".join(output_parts) if output_parts else "(No output recorded)"
        status_str = "SUCCESS (Exit 0)" if exit_code == 0 else f"FAILED (Exit Code {exit_code})"
        return f"[{status_str}] Command: '{clean_cmd}'\nWorking Dir: {target_cwd}\n\n{combined}"

    except subprocess.TimeoutExpired:
        return f"Command execution timed out after {timeout_seconds} seconds: '{clean_cmd}'"
    except Exception as e:
        return f"Error executing command '{clean_cmd}': {e}"

def get_runtime_info(engine) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    uptime_sec = time.time() - engine.start_time
    cpu_usage = psutil.cpu_percent()
    ram = psutil.virtual_memory()
    
    return (
        f"Current Time: {now}\n"
        f"Sarathi Runtime Uptime: {uptime_sec:.1f} seconds\n"
        f"Active Safe Working Directory: {engine.guardrail.working_dir}\n"
        f"CPU Core Usage: {cpu_usage}%\n"
        f"RAM Consumption: {ram.used / (1024**3):.2f} / {ram.total / (1024**3):.2f} GB ({ram.percent}%)"
    )

# ==============================================================================
# 3. FIRECRAWL SEARCH TOOL
# ==============================================================================

def _duckduckgo_fallback_search(query: str, max_results: int = 5) -> Optional[str]:
    """Zero-config resilient fallback web search using DuckDuckGo."""
    try:
        from bs4 import BeautifulSoup
        url = "https://html.duckduckgo.com/html/"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        resp = requests.post(url, data={"q": query}, headers=headers, timeout=8)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            formatted = []
            for item in soup.find_all("div", class_="result")[:max_results]:
                title_elem = item.find("a", class_="result__a")
                snippet_elem = item.find("a", class_="result__snippet")
                if title_elem and snippet_elem:
                    t = title_elem.get_text(strip=True)
                    s = snippet_elem.get_text(strip=True)
                    u = title_elem.get("href", "")
                    formatted.append(f"--- **{t}**\n  URL: {u}\n  Snippet: {s}")
            if formatted:
                return "[Web Search Engine]\n" + "\n\n".join(formatted)
    except Exception:
        pass
    return None

def _duckduckgo_lite_fallback_search(query: str, max_results: int = 5) -> Optional[str]:
    """Secondary zero-config fallback using DuckDuckGo Lite endpoint."""
    try:
        from bs4 import BeautifulSoup
        url = "https://lite.duckduckgo.com/lite/"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        resp = requests.post(url, data={"q": query}, headers=headers, timeout=8)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            formatted = []
            results = soup.find_all("table")
            for table in results:
                for link in table.find_all("a", class_="result-link")[:max_results]:
                    t = link.get_text(strip=True)
                    u = link.get("href", "")
                    if t and u:
                        formatted.append(f"--- **{t}**\n  URL: {u}")
            if formatted:
                return "[Web Search Engine (DuckDuckGo Lite)]\n" + "\n\n".join(formatted[:max_results])
    except Exception:
        pass
    return None

def firecrawl_web_search(engine, query: str) -> str:
    search_cfg = engine.config.get("search", {})
    api_key = search_cfg.get("firecrawl_api_key") or os.getenv("FIRECRAWL_API_KEY")
    max_results = search_cfg.get("max_results", 5)

    # 1. Try Firecrawl API if key configured
    if api_key and api_key != "fc-YOUR_API_KEY_HERE" and not api_key.startswith("fc-YOUR"):
        url = "https://api.firecrawl.dev/v1/search"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {"query": query, "limit": max_results}
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                search_results = data.get("data", [])
                if search_results:
                    formatted_output = [
                        f"--- **{item.get('title')}**\n  URL: {item.get('url')}\n  Snippet: {item.get('description', item.get('markdown', ''))[:300]}\n"
                        for item in search_results[:max_results]
                    ]
                    return "[Web Search Engine (Firecrawl)]\n" + "\n".join(formatted_output)
        except Exception:
            pass

    # 2. Resilient Fallback 1 to DuckDuckGo HTML
    ddg_res = _duckduckgo_fallback_search(query, max_results=max_results)
    if ddg_res:
        return ddg_res

    # 3. Resilient Fallback 2 to DuckDuckGo Lite
    ddg_lite_res = _duckduckgo_lite_fallback_search(query, max_results=max_results)
    if ddg_lite_res:
        return ddg_lite_res

    return f"No search results found for query: '{query}'"

def browse_page(engine, url: str, max_chars: int = 4000) -> str:
    """
    Fetches an HTTP/HTTPS URL, strips scripts/styles/ads, and extracts clean readable markdown text.
    First attempts Firecrawl Scrape API (if configured), then falls back to resilient BeautifulSoup DOM extraction.
    """
    clean_url = url.strip()
    if not clean_url.startswith("http://") and not clean_url.startswith("https://"):
        clean_url = "https://" + clean_url

    search_cfg = engine.config.get("search", {})
    api_key = search_cfg.get("firecrawl_api_key") or os.getenv("FIRECRAWL_API_KEY")

    # 1. Attempt Firecrawl Scrape API if valid key is available
    if api_key and api_key != "fc-YOUR_API_KEY_HERE" and not api_key.startswith("fc-YOUR"):
        scrape_url = "https://api.firecrawl.dev/v1/scrape"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {"url": clean_url, "formats": ["markdown"]}
        try:
            resp = requests.post(scrape_url, json=payload, headers=headers, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                md_content = data.get("data", {}).get("markdown", "")
                if md_content:
                    truncated = md_content[:max_chars]
                    return f"[Web Browser Driver (Firecrawl)] URL: {clean_url}\n\n{truncated}"
        except Exception:
            pass

    # 2. Resilient Fallback DOM Extraction (Requests + BeautifulSoup)
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        }
        resp = requests.get(clean_url, headers=headers, timeout=12, verify=True)
        if resp.status_code != 200:
            return f"Failed to retrieve web page '{clean_url}' (HTTP Status: {resp.status_code})."

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(resp.text, "html.parser")

        # Decompose scripts, styles, forms, headers, footers, navigation, iframes
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg", "form", "aside", "iframe"]):
            tag.decompose()

        page_title = soup.title.string.strip() if soup.title and soup.title.string else "Web Page"

        # Extract text elements with paragraph spacing
        extracted_lines = []
        for elem in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre", "code", "table"]):
            text = elem.get_text(strip=True)
            if text and len(text) > 2:
                if elem.name in ["h1", "h2", "h3"]:
                    extracted_lines.append(f"\n### {text}\n")
                elif elem.name == "li":
                    extracted_lines.append(f"- {text}")
                else:
                    extracted_lines.append(text)

        full_extracted = "\n".join(extracted_lines)
        if not full_extracted:
            # Fallback to general get_text
            full_extracted = " ".join(soup.get_text().split())

        # Cap characters to max_chars to preserve model context
        if len(full_extracted) > max_chars:
            full_extracted = full_extracted[:max_chars] + f"\n\n... [Content truncated to {max_chars} characters]"

        return f"[Web Browser Driver] Title: {page_title}\nURL: {clean_url}\n\n{full_extracted}"

    except requests.exceptions.Timeout:
        return f"Error: Connection to '{clean_url}' timed out after 12 seconds."
    except Exception as e:
        return f"Error browsing '{clean_url}': {e}"


def delegate_task(engine, task: str, tools_subset: str = "", model: Optional[str] = None, provider: Optional[str] = None) -> str:
    """
    Spawns an isolated subagent with dedicated scratch context to run a self-contained task.
    Supports targeting the same model or custom/alternate models and providers.
    Returns only the distilled summary or artifact path back to the parent conversation,
    preventing context window bloat during deep multi-step research or execution.
    """
    clean_task = str(task).strip()
    if not clean_task:
        return "Error: Cannot delegate an empty task."

    # Parse allowed tools
    allowed_tools_list = [t.strip() for t in tools_subset.split(",") if t.strip()] if tools_subset else [
        "read_file", "list_files", "replace_file_content", "write_file", 
        "run_command", "web_search", "browse_page", "get_runtime_info"
    ]

    try:
        from sarathi_core.engine import SarathiEngine

        # Instantiate isolated child engine with dedicated scratch memory
        child_engine = SarathiEngine(config_path=engine.config_path if hasattr(engine, "config_path") else "config.yaml")
        child_engine.initialize()

        # Isolate child state: inherit active model and provider, but fresh scratch history
        child_engine.active_provider = engine.active_provider
        child_engine.model_name = engine.model_name
        child_engine.base_url = engine.base_url
        child_engine.api_key = engine.api_key
        child_engine.ctx_size = engine.ctx_size
        child_engine.working_dir = engine.working_dir
        child_engine.guardrail.working_dir = engine.guardrail.working_dir
        child_engine.conversation_history = []  # Completely isolated scratch context

        # Check for model / provider overrides:
        # Priority: explicit tool argument > config.agentic.subagent_model > parent engine active model
        target_model = model or getattr(engine, "subagent_default_model", None) or engine.config.get("agentic", {}).get("subagent_model")
        target_provider = provider or getattr(engine, "subagent_default_provider", None) or engine.config.get("agentic", {}).get("subagent_provider")

        if target_provider or target_model:
            providers = child_engine.config.get("providers", {})
            if target_provider and target_provider.lower() in providers:
                child_engine.switch_provider(target_provider.lower(), custom_model=target_model)
            elif target_model and target_model.lower() in providers:
                child_engine.switch_provider(target_model.lower())
            elif target_model:
                # Check MODEL_CATALOG for matching model entry
                matched_opt = None
                try:
                    from sarathi_core.model_catalog import MODEL_CATALOG, ensure_provider_api_key
                    for m in MODEL_CATALOG:
                        if m.get("model_name", "").lower() == target_model.lower():
                            matched_opt = m
                            break
                        if target_model.lower() in m.get("model_name", "").lower():
                            matched_opt = m
                            # Don't break immediately, keep searching for exact match
                except Exception:
                    matched_opt = None

                if matched_opt:
                    p_id = matched_opt.get("provider", child_engine.active_provider)
                    p_info = providers.get(p_id, {})
                    url = p_info.get("base_url", matched_opt.get("base_url"))
                    key = p_info.get("api_key", matched_opt.get("api_key", "not-needed"))
                    ctx = p_info.get("ctx_size", matched_opt.get("ctx_size", child_engine.ctx_size))
                    child_engine.set_model(
                        model_name=matched_opt.get("model_name", target_model),
                        base_url=url,
                        api_key=key,
                        ctx_size=ctx,
                        provider_name=p_id
                    )
                else:
                    child_engine.set_model(model_name=target_model)

        # Filter registered tools in child to allowed subset
        filtered_tools = {}
        for t_name, t_meta in child_engine.tools.items():
            if t_name in allowed_tools_list and t_name != "delegate_task": # Prevent recursive delegation
                filtered_tools[t_name] = t_meta
        child_engine.tools = filtered_tools

        # System directive for subagent to distill and conclude succinctly
        subagent_directive = (
            f"You are a specialized Sarathi Subagent delegated to solve an isolated objective.\n"
            f"Active Model: {child_engine.model_name} (Provider: {child_engine.active_provider})\n"
            f"Task Objective:\n{clean_task}\n\n"
            f"Instructions:\n"
            f"- Use your permitted tools to inspect files, execute commands, or browse the web as needed.\n"
            f"- When complete, produce a comprehensive yet concise final report summarizing findings, actions taken, and status."
        )

        child_result = child_engine.run_agent_turn(subagent_directive)
        return (
            f"[Sarathi Subagent Completed Task]\n"
            f"Subagent Model: {child_engine.model_name} ({child_engine.active_provider})\n"
            f"Objective: {clean_task}\n\n"
            f"Outcome Summary:\n{child_result}"
        )

    except Exception as e:
        return f"Error executing subagent task: {e}"


# ==============================================================================
# 4. DASD STORAGE CALCULATORS
# ==============================================================================

def cyl_to_gb(engine, cylinders: float) -> str:
    kb = round(cylinders * 849.96, 2)
    gb = round(kb / 1048576.0, 2)
    return f"{cylinders} Cylinders = {kb:,} KB | {gb:,} GB"

def gb_to_cyl(engine, gb: float) -> str:
    total_cyls = (gb * 1048576.0) / 849.0
    return f"{gb} GB = {total_cyls:,.2f} Cylinders"
