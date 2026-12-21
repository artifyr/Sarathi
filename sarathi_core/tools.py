import os
import re
import json
import time
import shutil
import psutil
import requests
import subprocess
from typing import Optional, List, Dict, Any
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
    skill_name: str = Field(description="Unique lowercase alphanumeric name for the skill (e.g. 'kubernetes_triage', matching ^[a-z0-9_-]+$).")
    instructions_markdown: str = Field(description="Complete step-by-step instructions written in markdown.")
    description: str = Field(default="", description="Concise 1-line description for progressive disclosure frontmatter.")

class UpdateSkillInput(BaseModel):
    skill_name: str = Field(description="Existing lowercase skill name to update (matching ^[a-z0-9_-]+$).")
    instructions_markdown: str = Field(description="Updated markdown instructions for the skill.")
    description: Optional[str] = Field(default=None, description="Optional updated 1-line description for YAML frontmatter.")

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

class GetRepoMapInput(BaseModel):
    max_tokens: int = Field(default=1500, description="Approximate token budget for the AST repo map.")
    path: Optional[str] = Field(default=None, description="Optional subdirectory inside the safe working directory to map.")

class DelegateTaskInput(BaseModel):
    task: str = Field(validation_alias=AliasChoices("task", "task_description", "prompt", "instructions"), description="The self-contained objective or research task for the subagent to solve.")
    tools_subset: Optional[str] = Field(default="", validation_alias=AliasChoices("tools_subset", "tools", "allowed_tools"), description="Optional comma-separated list of tool names to grant to the subagent (e.g. 'read_file,run_command,web_search'). If omitted, defaults to standard research & execution tools.")
    model: Optional[str] = Field(default=None, validation_alias=AliasChoices("model", "model_name", "subagent_model"), description="Optional model identifier or provider/model name (e.g. 'openrouter/deepseek/deepseek-r1:free', 'groq', 'llama-3.3-70b-versatile', 'local'). If omitted, defaults to configured subagent default or parent model.")
    provider: Optional[str] = Field(default=None, validation_alias=AliasChoices("provider", "provider_name"), description="Optional provider identifier (e.g. 'local', 'groq', 'openrouter', 'openai', 'gemini').")

class DelegateTasksInput(BaseModel):
    tasks: Optional[List[Dict[str, Any]]] = Field(default=None, description="List of subagent task specs: each dict supports 'task' (required), and optional 'tools_subset', 'model', 'provider', 'label', 'role'. If omitted or if no roles/labels are defined, the default Manager subagent automatically plans, names, dispatches, and reviews the swarm.")
    goal: Optional[str] = Field(default=None, validation_alias=AliasChoices("goal", "objective", "prompt", "task"), description="High-level task objective when delegating to the default Manager subagent without pre-defined worker roles.")
    max_workers: int = Field(default=4, ge=1, le=8, description="Maximum number of concurrent subagents (default 4).")
    worktree: bool = Field(default=False, description="When True inside a git repo, isolate each subagent in its own temporary git worktree.")
    manager: Optional[bool] = Field(default=None, description="When True (or omitted when no worker roles/labels are defined), the default Manager subagent divides work, assigns roles, waits for completion, and reviews before final output.")

class ExecuteCodeInput(BaseModel):
    code: str = Field(validation_alias=AliasChoices("code", "script", "python_code"), description="Python source code to execute inside an isolated temporary directory.")
    timeout_seconds: int = Field(default=15, ge=1, le=120, description="Execution timeout in seconds (default 15).")
    use_docker: bool = Field(default=False, description="When True, run inside an isolated Docker container (--network none --memory 256m).")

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

_SKILL_NAME_PATTERN = re.compile(r"^[a-z0-9_-]+$")


def _resolve_skill_path(engine, skill_name: str) -> Path:
    """
    Strictly validates `skill_name` (^[a-z0-9_-]+$) and resolves it strictly inside
    `skills_dir`, preventing path traversal payloads like '../../config' or '../SOUL'.
    """
    clean_name = str(skill_name or "").strip().lower()
    if clean_name.endswith(".md"):
        clean_name = clean_name[:-3]
    if not clean_name or not _SKILL_NAME_PATTERN.match(clean_name):
        raise ValueError(
            f"Invalid skill name '{skill_name}'. Use only lowercase letters, digits, underscores, and hyphens (^[a-z0-9_-]+$)."
        )

    skills_dir = Path(engine.config["paths"]["skills_dir"]).resolve()
    target = (skills_dir / f"{clean_name}.md").resolve()
    try:
        target.relative_to(skills_dir)
    except ValueError:
        raise ValueError(f"Path traversal blocked for skill '{skill_name}'.")
    return target


def parse_skill_frontmatter(raw_text: str, fallback_name: str = "") -> Dict[str, str]:
    """
    Parses agentskills.io YAML frontmatter (`name` and `description`) from a skill markdown file.
    Gracefully handles missing, empty, or malformed YAML frontmatter without raising.
    """
    import yaml

    text = raw_text or ""
    name = fallback_name
    description = ""
    body = text

    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            fm_raw, body_raw = parts[1], parts[2]
            body = body_raw.lstrip("\r\n")
            try:
                parsed = yaml.safe_load(fm_raw)
                if isinstance(parsed, dict):
                    if parsed.get("name"):
                        name = str(parsed["name"]).strip()
                    if parsed.get("description"):
                        description = " ".join(str(parsed["description"]).split())
            except Exception:
                # Malformed YAML frontmatter: fall back gracefully
                pass

    if not description:
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                candidate = stripped.lstrip("#").strip()
                if candidate:
                    description = candidate
                    break
            else:
                description = stripped[:120]
                break

    if not description:
        description = "Custom Sarathi workflow skill."

    return {
        "name": name or fallback_name,
        "description": description[:160],
        "body": body,
    }


def _format_skill_markdown(skill_name: str, instructions_markdown: str, description: str = "") -> str:
    """Ensures agentskills.io YAML frontmatter (`name` and `description`) is present."""
    raw = str(instructions_markdown or "")
    if raw.lstrip().startswith("---"):
        meta = parse_skill_frontmatter(raw, fallback_name=skill_name)
        if not description:
            return raw
        desc_clean = " ".join(str(description).split())
        return f"---\nname: {skill_name}\ndescription: {desc_clean}\n---\n\n{meta['body'].lstrip()}"

    meta = parse_skill_frontmatter(raw, fallback_name=skill_name)
    desc_clean = " ".join(str(description or meta["description"]).split())
    return f"---\nname: {skill_name}\ndescription: {desc_clean}\n---\n\n{raw.lstrip()}"


def get_skill_index_block(engine) -> str:
    """
    Returns a deterministically sorted, compact progressive-disclosure index of available skills
    (name + 1-line description only) to minimize token overhead in the system prompt.
    """
    skills_dir = Path(engine.config["paths"]["skills_dir"])
    if not skills_dir.exists() or not skills_dir.is_dir():
        return "- None"

    entries = []
    for fname in sorted(os.listdir(skills_dir)):
        if not fname.endswith(".md"):
            continue
        stem = fname[:-3]
        fpath = skills_dir / fname
        try:
            raw = fpath.read_text(encoding="utf-8", errors="replace")
            meta = parse_skill_frontmatter(raw, fallback_name=stem)
            entries.append((stem.lower(), f"- `{stem}`: {meta['description']}"))
        except Exception:
            entries.append((stem.lower(), f"- `{stem}`: Custom Sarathi workflow skill."))

    if not entries:
        return "- None"
    entries.sort(key=lambda pair: pair[0])
    return "\n".join(line for _, line in entries)


def create_skill(engine, skill_name: str, instructions_markdown: str, description: str = "") -> str:
    try:
        target_path = _resolve_skill_path(engine, skill_name)
        valid_path = engine.guardrail.validate_path(str(target_path), write_mode=True)
    except Exception as e:
        return f"Error: {e}"

    os.makedirs(valid_path.parent, exist_ok=True)
    _create_backup(engine, valid_path)
    clean_name = valid_path.stem
    formatted = _format_skill_markdown(clean_name, instructions_markdown, description=description)

    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(formatted)
    return f"Skill '{clean_name}' successfully created/updated at {valid_path}"


def update_skill(engine, skill_name: str, instructions_markdown: str, description: Optional[str] = None) -> str:
    try:
        target_path = _resolve_skill_path(engine, skill_name)
        valid_path = engine.guardrail.validate_path(str(target_path), write_mode=True)
    except Exception as e:
        return f"Error: {e}"

    if not valid_path.is_file():
        return f"Error: Skill '{skill_name}' does not exist. Use create_skill to create it."

    _create_backup(engine, valid_path)
    clean_name = valid_path.stem
    effective_desc = description
    if effective_desc is None:
        try:
            existing_raw = valid_path.read_text(encoding="utf-8", errors="replace")
            existing_meta = parse_skill_frontmatter(existing_raw, fallback_name=clean_name)
            effective_desc = existing_meta.get("description", "")
        except Exception:
            effective_desc = ""

    formatted = _format_skill_markdown(clean_name, instructions_markdown, description=effective_desc or "")
    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(formatted)
    return f"Skill '{clean_name}' successfully updated at {valid_path}"


def list_skills(engine) -> str:
    skills_dir = Path(engine.config["paths"]["skills_dir"])
    if not skills_dir.exists():
        return "No skills directory found."
    index_block = get_skill_index_block(engine)
    if index_block == "- None":
        return "No custom skills created yet."
    return "Available Sarathi Skills:\n" + index_block


def read_skill(engine, skill_name: str) -> str:
    try:
        target_path = _resolve_skill_path(engine, skill_name)
        valid_path = engine.guardrail.validate_path(str(target_path))
    except Exception as e:
        return f"Error: {e}"

    if not valid_path.is_file():
        return f"Error: Skill '{skill_name}' does not exist."
    with open(valid_path, "r", encoding="utf-8", errors="replace") as f:
        return f"--- SKILL PROCEDURE: {valid_path.stem} ---\n" + f.read()


_AGENTSKILLS_CURATED_CATALOG: List[Dict[str, str]] = [
    {"name": "skill-creator", "source": "anthropics/skills@skill-creator", "raw_url": "https://raw.githubusercontent.com/anthropics/skills/main/skills/skill-creator/SKILL.md", "description": "Guide for creating effective agentskills.io skills"},
    {"name": "mcp-builder", "source": "anthropics/skills@mcp-builder", "raw_url": "https://raw.githubusercontent.com/anthropics/skills/main/skills/mcp-builder/SKILL.md", "description": "Build high-quality MCP servers for LLM tool integration"},
    {"name": "webapp-testing", "source": "anthropics/skills@webapp-testing", "raw_url": "https://raw.githubusercontent.com/anthropics/skills/main/skills/webapp-testing/SKILL.md", "description": "Playwright-based testing and verification for local web apps"},
    {"name": "frontend-design", "source": "anthropics/skills@frontend-design", "raw_url": "https://raw.githubusercontent.com/anthropics/skills/main/skills/frontend-design/SKILL.md", "description": "Create distinctive, production-grade frontend interfaces"},
    {"name": "react-best-practices", "source": "vercel-labs/agent-skills@react-best-practices", "raw_url": "https://raw.githubusercontent.com/vercel-labs/agent-skills/main/skills/react-best-practices/SKILL.md", "description": "React and Next.js performance optimization guidelines"},
    {"name": "web-design-guidelines", "source": "vercel-labs/agent-skills@web-design-guidelines", "raw_url": "https://raw.githubusercontent.com/vercel-labs/agent-skills/main/skills/web-design-guidelines/SKILL.md", "description": "UI, accessibility, and UX review against web design standards"},
]


def find_skills(engine, query: str = "") -> Dict[str, Any]:
    """
    Searches local skills and agentskills.io-compatible registries (curated + GitHub) for matching skills.
    """
    import json
    import urllib.parse
    import urllib.request

    q_clean = str(query or "").strip().lower()
    local_matches: List[Dict[str, str]] = []
    remote_matches: List[Dict[str, str]] = []

    # 1. Search local sarathi_memory/skills/*.md
    skills_dir = Path(engine.config.get("paths", {}).get("skills_dir", "./sarathi_memory/skills"))
    if skills_dir.exists():
        for p in sorted(skills_dir.glob("*.md")):
            try:
                raw = p.read_text(encoding="utf-8", errors="replace")
                meta = parse_skill_frontmatter(raw, fallback_name=p.stem)
                name = meta.get("name", p.stem)
                desc = meta.get("description", "")
                if not q_clean or q_clean in name.lower() or q_clean in desc.lower():
                    local_matches.append({"name": name, "description": desc, "source": f"local:{p.name}"})
            except Exception:
                pass

    # 2. Search curated agentskills.io index
    seen_sources = set()
    for item in _AGENTSKILLS_CURATED_CATALOG:
        if not q_clean or q_clean in item["name"].lower() or q_clean in item["description"].lower():
            remote_matches.append(dict(item))
            seen_sources.add(item["raw_url"])

    # 3. Live GitHub agentskills.io repository search (graceful fallback if offline/rate-limited)
    if q_clean:
        try:
            api_q = urllib.parse.quote(f"SKILL.md {q_clean} in:name,description,readme")
            url = f"https://api.github.com/search/repositories?q={api_q}&per_page=5"
            req = urllib.request.Request(url, headers={"User-Agent": "Sarathi-AgentSkills/1.0", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            for repo in (payload.get("items") or [])[:5]:
                full_name = repo.get("full_name", "")
                branch = repo.get("default_branch") or "main"
                raw_url = f"https://raw.githubusercontent.com/{full_name}/{branch}/SKILL.md"
                if full_name and raw_url not in seen_sources:
                    seen_sources.add(raw_url)
                    remote_matches.append({
                        "name": repo.get("name", full_name.split("/")[-1]),
                        "source": full_name,
                        "raw_url": raw_url,
                        "description": str(repo.get("description") or "GitHub agentskills.io skill").strip()[:120],
                    })
        except Exception:
            pass

    return {"local": local_matches, "remote": remote_matches}


def install_skill_from_source(engine, source: str, skill_name: Optional[str] = None) -> str:
    """
    Fetches an agentskills.io SKILL.md from a curated ID, owner/repo[@skill], or URL
    and installs it into sarathi_memory/skills/<name>.md with path-traversal protection.
    """
    import re
    import urllib.request

    src = str(source or "").strip()
    if not src:
        return "Error: Provide a skill name, owner/repo[@skill], or SKILL.md URL."

    # Resolve curated catalog alias first
    curated = next(
        (c for c in _AGENTSKILLS_CURATED_CATALOG if src.lower() in (c["name"].lower(), c["source"].lower())),
        None,
    )
    candidate_urls: List[str] = []
    inferred_name = skill_name

    if curated:
        candidate_urls.append(curated["raw_url"])
        inferred_name = inferred_name or curated["name"]
    elif src.startswith("http://") or src.startswith("https://"):
        url = src
        if "github.com/" in url and "/blob/" in url:
            url = url.replace("https://github.com/", "https://raw.githubusercontent.com/").replace("/blob/", "/")
        candidate_urls.append(url)
    elif "/" in src:
        repo_part, _, sub_skill = src.partition("@")
        repo_part = repo_part.strip("/")
        if sub_skill:
            sub_clean = sub_skill.strip().strip("/")
            inferred_name = inferred_name or sub_clean
            for br in ("main", "master"):
                candidate_urls.append(f"https://raw.githubusercontent.com/{repo_part}/{br}/skills/{sub_clean}/SKILL.md")
                candidate_urls.append(f"https://raw.githubusercontent.com/{repo_part}/{br}/{sub_clean}/SKILL.md")
        else:
            inferred_name = inferred_name or repo_part.split("/")[-1]
            for br in ("main", "master"):
                candidate_urls.append(f"https://raw.githubusercontent.com/{repo_part}/{br}/SKILL.md")
    else:
        return f"Error: Skill '{src}' not found in curated agentskills.io index. Pass owner/repo[@skill] or a raw SKILL.md URL."

    raw_content = None
    fetched_url = ""
    for u in candidate_urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Sarathi-AgentSkills/1.0"})
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                raw_content = resp.read().decode("utf-8", errors="replace")
                fetched_url = u
                break
        except Exception:
            continue

    if not raw_content or not raw_content.strip():
        return f"Error: Could not download SKILL.md from '{src}'."

    parsed = parse_skill_frontmatter(raw_content, fallback_name=inferred_name or "imported-skill")
    final_raw_name = (skill_name or parsed.get("name") or inferred_name or "imported-skill").strip().lower()
    final_name = re.sub(r"[^a-z0-9_-]+", "-", final_raw_name).strip("-") or "imported-skill"
    body = parsed.get("body") or raw_content
    desc = parsed.get("description") or f"Imported from {src}"

    try:
        target_path = _resolve_skill_path(engine, final_name)
        valid_path = engine.guardrail.validate_path(str(target_path), write_mode=True)
    except Exception as e:
        return f"Error: {e}"

    os.makedirs(valid_path.parent, exist_ok=True)
    _create_backup(engine, valid_path)
    formatted = _format_skill_markdown(valid_path.stem, body, description=desc)
    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(formatted)
    return f"Installed skill '{valid_path.stem}' from {fetched_url or src} -> {valid_path}"

def create_dynamic_tool(engine, tool_name: str, description: str, python_code: str) -> str:
    tool_file = os.path.join(engine.config["paths"]["custom_tools_dir"], f"{tool_name}.py")
    valid_path = engine.guardrail.validate_path(tool_file, write_mode=True)
    _create_backup(engine, valid_path)
    
    with open(valid_path, "w", encoding="utf-8") as f:
        f.write(python_code)
        
    return f"Dynamic tool written to {valid_path}. Sarathi can now execute this module."

def set_cwd(engine, directory_path: str) -> str:
    """Updates the active working directory and security guardrail for the current chat session only (does not overwrite config.yaml)."""
    target_path = directory_path.strip().strip('"').strip("'")
    try:
        new_dir = engine.guardrail.set_working_dir(target_path)
        engine.working_dir = str(new_dir)
        return f"Session working directory updated to '{new_dir}'. Security guardrail is now active in this chat scope (global config unchanged)."
    except Exception as e:
        return f"Error setting working directory: {e}"

def list_files(engine, directory_path: str = ".") -> str:
    target = directory_path if directory_path != "." else str(engine.guardrail.working_dir)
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

def _format_lsp_suffix(engine, valid_path: Path) -> str:
    """Queries optional stdio LSP diagnostics after file edits with a short timeout."""
    cfg = getattr(engine, "config", {}) or {}
    lsp_cfg = cfg.get("lsp", {}) if isinstance(cfg, dict) else {}
    if lsp_cfg.get("enabled", True) is False:
        return ""
    try:
        from sarathi_core.lsp import get_diagnostics_for_file
        timeout = float(lsp_cfg.get("timeout_seconds", 2.0))
        diags = get_diagnostics_for_file(
            str(valid_path),
            workspace_root=str(engine.guardrail.working_dir),
            timeout_seconds=timeout,
        )
        if diags:
            return "\n\nLSP Diagnostics:\n" + "\n".join(diags)
    except Exception:
        pass
    return ""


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
    return f"Successfully written '{valid_path.name}'. ({backup_msg})" + _format_lsp_suffix(engine, valid_path)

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

    return f"Successfully replaced target content in '{valid_path.name}'. ({backup_msg})" + _format_lsp_suffix(engine, valid_path)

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
    cpu_usage = psutil.cpu_percent(interval=0.2)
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


def _configure_subagent_model(
    child_engine,
    parent_engine,
    req_model: Optional[str] = None,
    req_provider: Optional[str] = None,
) -> None:
    """Safely inherits the parent engine's working endpoint/client and applies validated overrides."""
    # Always sync client + endpoint to parent's active working configuration first
    child_engine.set_model(
        model_name=getattr(parent_engine, "model_name", child_engine.model_name),
        base_url=getattr(parent_engine, "base_url", child_engine.base_url),
        api_key=getattr(parent_engine, "api_key", child_engine.api_key),
        ctx_size=getattr(parent_engine, "ctx_size", child_engine.ctx_size),
        provider_name=getattr(parent_engine, "active_provider", child_engine.active_provider),
    )

    placeholder_models = {"", "local", "default", "inherit", "auto", "same"}
    clean_model = str(req_model).strip() if req_model else ""
    if clean_model.lower() in placeholder_models:
        clean_model = ""
    clean_provider = str(req_provider).strip().lower() if req_provider else ""
    parent_provider = str(getattr(parent_engine, "active_provider", "")).strip().lower()

    if not clean_provider and not clean_model:
        return

    providers = child_engine.config.get("providers", {})

    def _provider_reachable(prov_cfg: dict, prov_key: str) -> bool:
        b_url = str(prov_cfg.get("base_url", "")).strip()
        a_key = str(prov_cfg.get("api_key", "")).strip()
        is_local = any(h in b_url.lower() for h in ("127.0.0.1", "localhost", "0.0.0.0")) or prov_key in ("local", "ollama", "lmstudio")
        if not is_local and (not a_key or a_key in ("not-needed", "none") or a_key.startswith("YOUR_")):
            return False
        if is_local and b_url:
            try:
                from openai import OpenAI
                probe = OpenAI(base_url=b_url, api_key=a_key or "not-needed", timeout=1.5)
                probe.models.list()
                return True
            except Exception:
                return False
        return True

    if clean_provider and clean_provider in providers:
        if clean_provider == parent_provider:
            if clean_model:
                child_engine.set_model(model_name=clean_model)
            return
        if _provider_reachable(providers[clean_provider], clean_provider):
            child_engine.switch_provider(clean_provider, custom_model=clean_model or None)
        return

    if clean_model and clean_model.lower() in providers:
        prov_key = clean_model.lower()
        if prov_key == parent_provider or _provider_reachable(providers[prov_key], prov_key):
            child_engine.switch_provider(prov_key)
        return

    if clean_model:
        child_engine.set_model(model_name=clean_model)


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
            if t_name in allowed_tools_list and t_name not in ("delegate_task", "delegate_tasks"): # Prevent recursive delegation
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
# 3b. CONCURRENT SUBAGENT POOL & SANDBOXED PYTHON EXECUTION (PHASE 3)
# ==============================================================================

_SANDBOX_SAFE_ENV_KEYS = (
    "PATH",
    "SYSTEMROOT",
    "COMSPEC",
    "PATHEXT",
    "WINDIR",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
    "HOME",
    "USERPROFILE",
)


def _build_scrubbed_env() -> Dict[str, str]:
    """Strict allowlist of safe OS variables so custom secrets in os.environ can never leak."""
    return {k: os.environ[k] for k in _SANDBOX_SAFE_ENV_KEYS if k in os.environ}


def _force_rmtree(path: Path) -> None:
    """Removes a directory tree on Windows/POSIX, clearing read-only attributes on locked/readonly files."""
    import stat

    def _on_rm_error(func, fpath, _exc_info):
        try:
            os.chmod(fpath, stat.S_IWRITE | stat.S_IREAD)
            func(fpath)
        except Exception:
            pass

    if path.exists():
        shutil.rmtree(path, onerror=_on_rm_error)


def _cleanup_git_worktree(repo_root: str, wt_dir: Path, branch_name: str) -> None:
    """Force-removes a temporary git worktree, prunes stale metadata, and deletes its temp branch."""
    import subprocess

    try:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(wt_dir)],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except Exception:
        pass

    _force_rmtree(wt_dir)

    try:
        subprocess.run(
            ["git", "worktree", "prune"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        pass

    try:
        subprocess.run(
            ["git", "branch", "-D", branch_name],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        pass


def _update_subagent_status(
    engine,
    task_id: str,
    label: str,
    status: str,
    detail: str = "",
    **extra: Any,
) -> None:
    """Thread-safe update of enriched subagent swarm telemetry for TUI and WebUI."""
    lock = getattr(engine, "_subagent_status_lock", None)
    if lock is None:
        import threading
        lock = threading.Lock()
        engine._subagent_status_lock = lock
    if not hasattr(engine, "subagent_statuses"):
        engine.subagent_statuses = {}

    now_iso = datetime.now().isoformat()
    snapshot = None
    with lock:
        prev = engine.subagent_statuses.get(task_id, {})
        entry = {
            "id": task_id,
            "swarm_id": extra.get("swarm_id", prev.get("swarm_id", "")),
            "index": extra.get("index", prev.get("index", 1)),
            "label": label,
            "role": extra.get("role", prev.get("role", "")),
            "model": extra.get("model", prev.get("model", getattr(engine, "model_name", ""))),
            "provider": extra.get("provider", prev.get("provider", getattr(engine, "active_provider", ""))),
            "status": status,
            "current_tool": extra.get("current_tool", prev.get("current_tool", "")),
            "objective": extra.get("objective", prev.get("objective", "")),
            "detail": detail,
            "log_tail": extra.get("log_tail", prev.get("log_tail", [])),
            "worktree_branch": extra.get("worktree_branch", prev.get("worktree_branch", "")),
            "diff_preview": extra.get("diff_preview", prev.get("diff_preview", "")),
            "started_at": prev.get("started_at") or now_iso,
            "updated_at": now_iso,
        }
        engine.subagent_statuses[task_id] = entry
        snapshot = sorted(engine.subagent_statuses.values(), key=lambda w: (w.get("swarm_id", ""), w.get("index", 0)))

    cb = getattr(engine, "subagent_status_callback", None)
    if callable(cb):
        try:
            cb(snapshot)
        except Exception:
            pass


def _has_explicit_worker_role(spec: Any) -> bool:
    if not isinstance(spec, dict):
        return False
    return any(str(spec.get(k) or "").strip() for k in ("label", "name", "role", "agent", "title", "worker"))


def _extract_task_text(spec: Any) -> str:
    if not isinstance(spec, dict):
        return str(spec).strip()
    _meta_keys = {"label", "name", "role", "agent", "title", "worker", "id", "model", "provider", "tools_subset", "tools", "allowed_tools"}
    task_text = str(
        spec.get("task")
        or spec.get("task_description")
        or spec.get("objective")
        or spec.get("description")
        or spec.get("prompt")
        or spec.get("instruction")
        or spec.get("instructions")
        or spec.get("query")
        or spec.get("goal")
        or spec.get("content")
        or spec.get("message")
        or spec.get("action")
        or spec.get("command")
        or spec.get("summary")
        or spec.get("text")
        or ""
    ).strip()
    if not task_text and spec:
        extra_vals = [
            f"{k}: {v}" if k not in _meta_keys else ""
            for k, v in spec.items()
            if v not in (None, "", [], {})
        ]
        task_text = "; ".join(x for x in extra_vals if x).strip()
    return task_text


def _execute_worker_pool(
    engine,
    tasks: List[Dict[str, Any]],
    max_workers: int = 4,
    worktree: bool = False,
    swarm_id: Optional[str] = None,
    index_offset: int = 0,
    clear_statuses: bool = True,
) -> tuple[str, List[Dict[str, Any]], str]:
    """Internal concurrent worker pool returning (formatted_summary, worker_records, swarm_id)."""
    import subprocess
    import tempfile
    import uuid
    from concurrent.futures import ThreadPoolExecutor, as_completed

    repo_root = str(engine.guardrail.working_dir)
    swarm_id = swarm_id or f"swarm_{uuid.uuid4().hex[:8]}"
    capped_workers = max(1, min(int(max_workers or 4), len(tasks), 8))
    results_by_idx: Dict[int, str] = {}
    records_by_idx: Dict[int, Dict[str, Any]] = {}

    if clear_statuses:
        lock = getattr(engine, "_subagent_status_lock", None)
        if lock is not None and hasattr(engine, "subagent_statuses"):
            with lock:
                engine.subagent_statuses.clear()
    engine._active_swarm_id = swarm_id

    task_entries = []
    for idx, spec in enumerate(tasks):
        if not isinstance(spec, dict):
            spec = {"task": str(spec)}
        task_text = _extract_task_text(spec)
        task_id = f"sub-{uuid.uuid4().hex[:8]}"
        display_idx = index_offset + idx + 1
        label = str(
            spec.get("label")
            or spec.get("name")
            or spec.get("role")
            or spec.get("agent")
            or spec.get("title")
            or spec.get("worker")
            or f"Subagent #{display_idx}"
        )
        role = str(spec.get("role") or "")
        req_model = spec.get("model") or getattr(engine, "subagent_default_model", None) or engine.config.get("agentic", {}).get("subagent_model") or getattr(engine, "model_name", "")
        req_provider = spec.get("provider") or getattr(engine, "subagent_default_provider", None) or engine.config.get("agentic", {}).get("subagent_provider") or getattr(engine, "active_provider", "")
        task_entries.append((idx, display_idx, task_id, label, role, spec, task_text))
        _update_subagent_status(
            engine,
            task_id,
            label,
            "queued",
            task_text[:80],
            swarm_id=swarm_id,
            index=display_idx,
            role=role,
            model=str(req_model),
            provider=str(req_provider),
            objective=task_text,
            log_tail=[],
        )

    def _run_one(entry):
        idx, display_idx, task_id, label, role, spec, task_text = entry
        if not task_text:
            _update_subagent_status(engine, task_id, label, "failed", "Empty task", swarm_id=swarm_id, index=display_idx, role=role)
            return idx, {"label": label, "role": role, "status": "failed", "output": "Error: Empty task.", "task": ""}, f"[{label}] Error: Empty task."

        log_tail: List[str] = []
        _update_subagent_status(
            engine, task_id, label, "running", task_text[:80],
            swarm_id=swarm_id, index=display_idx, role=role, current_tool="initializing",
        )
        wt_base_dir: Optional[Path] = None
        wt_dir: Optional[Path] = None
        branch_name: Optional[str] = None
        diff_report = ""
        diff_preview = ""

        try:
            from sarathi_core.engine import SarathiEngine
            from sarathi_core.guardrail import SarathiGuardrail

            target_workdir = repo_root
            if worktree:
                branch_name = f"sarathi-wt-{uuid.uuid4().hex[:8]}"
                wt_base_dir = Path(tempfile.mkdtemp(prefix="sarathi_wt_"))
                wt_dir = wt_base_dir / branch_name
                add_res = subprocess.run(
                    ["git", "worktree", "add", "-b", branch_name, str(wt_dir), "HEAD"],
                    cwd=repo_root,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if add_res.returncode != 0:
                    raise RuntimeError(f"Failed to create git worktree: {add_res.stderr.strip()}")
                target_workdir = str(wt_dir)

            child_engine = SarathiEngine()
            child_engine.set_model(
                model_name=getattr(engine, "model_name", child_engine.model_name),
                base_url=getattr(engine, "base_url", child_engine.base_url),
                api_key=getattr(engine, "api_key", child_engine.api_key),
                ctx_size=getattr(engine, "ctx_size", child_engine.ctx_size),
                provider_name=getattr(engine, "active_provider", child_engine.active_provider),
            )
            child_engine.initialize(quiet=True)
            child_engine.working_dir = target_workdir
            child_engine.guardrail = SarathiGuardrail(working_dir=target_workdir)
            child_engine.execution_mode = getattr(engine, "execution_mode", "build")
            child_engine.conversation_history = []

            req_model = spec.get("model") or getattr(engine, "subagent_default_model", None) or engine.config.get("agentic", {}).get("subagent_model")
            req_provider = spec.get("provider") or getattr(engine, "subagent_default_provider", None) or engine.config.get("agentic", {}).get("subagent_provider")
            _configure_subagent_model(child_engine, engine, req_model=req_model, req_provider=req_provider)

            _update_subagent_status(
                engine, task_id, label, "running", "Executing task...",
                swarm_id=swarm_id,
                index=display_idx,
                role=role,
                model=child_engine.model_name,
                provider=child_engine.active_provider,
                current_tool="thinking",
                worktree_branch=branch_name or "",
            )

            last_emit = [0.0]

            def _child_tool_cb(tool_name, tool_args=None, tool_result=None):
                now_t = time.monotonic()
                entry_line = f"{tool_name}: {str(tool_result)[:140]}" if tool_result is not None else f"Calling {tool_name}..."
                log_tail.append(entry_line)
                if len(log_tail) > 12:
                    del log_tail[:-12]
                if now_t - last_emit[0] >= 0.12 or tool_result is not None:
                    last_emit[0] = now_t
                    _update_subagent_status(
                        engine, task_id, label, "running", entry_line[:100],
                        swarm_id=swarm_id,
                        index=display_idx,
                        role=role,
                        model=child_engine.model_name,
                        provider=child_engine.active_provider,
                        current_tool=str(tool_name),
                        log_tail=list(log_tail),
                    )

            child_engine.tool_callback = _child_tool_cb

            # Register live subagent engine for mid-run /steer commands
            act_lock = getattr(engine, "_subagent_status_lock", None)
            if act_lock is not None and hasattr(engine, "_active_subagent_engines"):
                with act_lock:
                    engine._active_subagent_engines[task_id] = {
                        "engine": child_engine,
                        "label": label,
                        "role": role,
                    }

            tools_subset = str(spec.get("tools_subset") or "")
            allowed = [t.strip() for t in tools_subset.split(",") if t.strip()] if tools_subset else [
                "read_file", "list_files", "replace_file_content", "write_file",
                "run_command", "web_search", "browse_page", "get_runtime_info", "get_repo_map",
            ]
            child_engine.tools = {
                t_name: t_meta
                for t_name, t_meta in child_engine.tools.items()
                if t_name in allowed and t_name not in ("delegate_task", "delegate_tasks")
            }

            role_tag = f" (Role: {role})" if role else ""
            directive = (
                f"You are a specialized Sarathi Subagent named '{label}'{role_tag} running in parallel.\n"
                f"Active Model: {child_engine.model_name} (Provider: {child_engine.active_provider})\n"
                f"Task Objective:\n{task_text}\n\n"
                f"Return a concise final summary of findings, actions taken, and status."
            )
            outcome = child_engine.run_agent_turn(directive)

            if worktree and wt_dir and wt_dir.exists():
                diff_res = subprocess.run(
                    ["git", "diff"],
                    cwd=str(wt_dir),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                status_res = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=str(wt_dir),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                parts = []
                if status_res.stdout.strip():
                    parts.append(f"Changed files:\n{status_res.stdout.strip()}")
                if diff_res.stdout.strip():
                    diff_preview = diff_res.stdout.strip()[:4000]
                    parts.append(f"Diff:\n```diff\n{diff_preview}\n```")
                if parts:
                    diff_report = "\n" + "\n".join(parts)

            log_tail.append(f"Completed: {str(outcome)[:180]}")
            _update_subagent_status(
                engine, task_id, label, "completed", str(outcome)[:140],
                swarm_id=swarm_id,
                index=display_idx,
                role=role,
                model=child_engine.model_name,
                provider=child_engine.active_provider,
                current_tool="done",
                log_tail=list(log_tail),
                worktree_branch=branch_name or "",
                diff_preview=diff_preview,
            )
            rec = {"label": label, "role": role, "status": "completed", "output": str(outcome) + diff_report, "task": task_text}
            return idx, rec, (
                f"### {label} ({child_engine.model_name})\n"
                f"Status: completed\n"
                f"Objective: {task_text}\n\n"
                f"{outcome}{diff_report}"
            )

        except Exception as e:
            log_tail.append(f"Error: {str(e)[:180]}")
            _update_subagent_status(
                engine, task_id, label, "failed", str(e)[:140],
                swarm_id=swarm_id,
                index=display_idx,
                role=role,
                current_tool="error",
                log_tail=list(log_tail),
                worktree_branch=branch_name or "",
            )
            rec = {"label": label, "role": role, "status": "failed", "output": f"Error: {e}", "task": task_text}
            return idx, rec, f"### {label}\nStatus: failed\nError: {e}"
        finally:
            act_lock = getattr(engine, "_subagent_status_lock", None)
            if act_lock is not None and hasattr(engine, "_active_subagent_engines"):
                with act_lock:
                    engine._active_subagent_engines.pop(task_id, None)
            if worktree and wt_dir and branch_name:
                _cleanup_git_worktree(repo_root, wt_dir, branch_name)
            if wt_base_dir and wt_base_dir.exists():
                _force_rmtree(wt_base_dir)

    with ThreadPoolExecutor(max_workers=capped_workers) as pool:
        futures = [pool.submit(_run_one, entry) for entry in task_entries]
        for fut in as_completed(futures):
            idx, rec, text_block = fut.result()
            results_by_idx[idx] = text_block
            records_by_idx[idx] = rec

    ordered_blocks = [results_by_idx[i] for i in sorted(results_by_idx.keys())]
    ordered_records = [records_by_idx[i] for i in sorted(records_by_idx.keys())]
    return "[Sarathi Parallel Subagents Summary]\n\n" + "\n\n---\n\n".join(ordered_blocks), ordered_records, swarm_id


def _run_manager_swarm(
    engine,
    overall_goal: str,
    seed_tasks: Optional[List[Dict[str, Any]]] = None,
    max_workers: int = 4,
    worktree: bool = False,
) -> str:
    """
    Default Manager subagent orchestrator when no roles are defined:
    1. Manager analyzes the goal, picks the number of agents needed, divides work, and assigns concise roles.
    2. Dispatches all named worker subagents concurrently and waits until ALL finish.
    3. Manager reviews all completed worker outputs against checks (remediating once if needed) and emits the final verified work.
    """
    import json
    import re
    import uuid
    from sarathi_core.engine import SarathiEngine
    from sarathi_core.guardrail import SarathiGuardrail

    swarm_id = f"swarm_{uuid.uuid4().hex[:8]}"
    manager_id = f"sub-mgr-{uuid.uuid4().hex[:8]}"
    lock = getattr(engine, "_subagent_status_lock", None)
    if lock is not None and hasattr(engine, "subagent_statuses"):
        with lock:
            engine.subagent_statuses.clear()
    engine._active_swarm_id = swarm_id

    mgr_logs: List[str] = ["Manager initialized: analyzing task & spinning up named subagents..."]
    _update_subagent_status(
        engine,
        manager_id,
        "Manager",
        "running",
        "Planning work & assigning subagent roles...",
        swarm_id=swarm_id,
        index=1,
        role="Manager",
        model=getattr(engine, "model_name", ""),
        provider=getattr(engine, "active_provider", ""),
        current_tool="planning",
        objective=overall_goal,
        log_tail=list(mgr_logs),
    )

    try:
        manager_engine = SarathiEngine()
        manager_engine.set_model(
            model_name=getattr(engine, "model_name", manager_engine.model_name),
            base_url=getattr(engine, "base_url", manager_engine.base_url),
            api_key=getattr(engine, "api_key", manager_engine.api_key),
            ctx_size=getattr(engine, "ctx_size", manager_engine.ctx_size),
            provider_name=getattr(engine, "active_provider", manager_engine.active_provider),
        )
        manager_engine.initialize(quiet=True)
        manager_engine.working_dir = str(engine.guardrail.working_dir)
        manager_engine.guardrail = SarathiGuardrail(working_dir=str(engine.guardrail.working_dir))
        manager_engine.execution_mode = getattr(engine, "execution_mode", "build")
        manager_engine.conversation_history = []
        _configure_subagent_model(
            manager_engine,
            engine,
            req_model=getattr(engine, "subagent_default_model", None) or engine.config.get("agentic", {}).get("subagent_model"),
            req_provider=getattr(engine, "subagent_default_provider", None) or engine.config.get("agentic", {}).get("subagent_provider"),
        )
        manager_engine.tools = {
            t_name: t_meta
            for t_name, t_meta in manager_engine.tools.items()
            if t_name in ("read_file", "list_files", "get_runtime_info", "get_repo_map")
        }
        if lock is not None and hasattr(engine, "_active_subagent_engines"):
            with lock:
                engine._active_subagent_engines[manager_id] = {
                    "engine": manager_engine,
                    "label": "Manager",
                    "role": "Manager",
                }

        seed_context = ""
        if seed_tasks:
            seed_lines = [f"- {_extract_task_text(s)}" for s in seed_tasks if _extract_task_text(s)]
            if seed_lines:
                seed_context = "\nProvided Sub-Items (no roles defined yet):\n" + "\n".join(seed_lines) + "\n"

        plan_prompt = (
            f"You are the default **Manager** subagent orchestrator for Sarathi Swarm Mode.\n"
            f"Overall Objective:\n{overall_goal}\n"
            f"{seed_context}\n"
            f"Decide the optimal number of subagents needed (between 1 and {max(1, min(int(max_workers or 4), 6))}), "
            f"divide the work clearly among them, and assign a concise role to each.\n"
            f"Respond ONLY with valid JSON matching this schema:\n"
            f'{{"subagents": [{{"role": "<concise role>", "task": "<self-contained instruction>"}}]}}'
        )
        plan_raw = manager_engine.run_agent_turn(plan_prompt)
        mgr_logs.append(f"Plan response received ({len(str(plan_raw))} chars)")

        planned_specs: List[Dict[str, Any]] = []
        try:
            json_match = re.search(r"\{[\s\S]*\}", str(plan_raw))
            if json_match:
                parsed = json.loads(json_match.group(0))
                raw_list = parsed.get("subagents") or parsed.get("tasks") or parsed.get("agents") or []
                if isinstance(raw_list, list):
                    for item in raw_list:
                        if isinstance(item, dict) and _extract_task_text(item):
                            planned_specs.append(item)
        except Exception:
            planned_specs = []

        if not planned_specs:
            if seed_tasks:
                planned_specs = [
                    {"task": _extract_task_text(s), "role": f"Specialist #{i + 1}"}
                    for i, s in enumerate(seed_tasks)
                    if _extract_task_text(s)
                ]
            else:
                planned_specs = [
                    {"role": "Researcher", "task": f"Analyze and gather all relevant codebase/system context for: {overall_goal}"},
                    {"role": "Executor", "task": f"Formulate and verify the complete technical solution for: {overall_goal}"},
                ]

        used_labels: Dict[str, int] = {}
        normalized_tasks: List[Dict[str, Any]] = []
        for idx, spec in enumerate(planned_specs[: max(1, min(int(max_workers or 4), 8))]):
            role = str(spec.get("role") or spec.get("label") or spec.get("name") or f"Specialist #{idx + 1}").strip()
            base_label = str(spec.get("label") or spec.get("name") or role).strip()
            key = base_label.lower()
            used_labels[key] = used_labels.get(key, 0) + 1
            label = base_label if used_labels[key] == 1 else f"{base_label} #{used_labels[key]}"
            task_body = _extract_task_text(spec)
            normalized_tasks.append({
                "label": label,
                "name": label,
                "role": role,
                "task": task_body,
                "tools_subset": spec.get("tools_subset", ""),
                "model": spec.get("model"),
                "provider": spec.get("provider"),
            })

        roster_str = ", ".join(t["label"] for t in normalized_tasks)
        mgr_logs.append(f"Dispatched {len(normalized_tasks)} workers: {roster_str}")
        _update_subagent_status(
            engine,
            manager_id,
            "Manager",
            "running",
            f"Waiting for {len(normalized_tasks)} workers: {roster_str[:70]}",
            swarm_id=swarm_id,
            index=1,
            role="Manager",
            model=manager_engine.model_name,
            provider=manager_engine.active_provider,
            current_tool="coordinating",
            log_tail=list(mgr_logs),
        )

        # Wait until ALL worker subagents finish before Manager review
        _, worker_records, _ = _execute_worker_pool(
            engine,
            tasks=normalized_tasks,
            max_workers=max_workers,
            worktree=worktree,
            swarm_id=swarm_id,
            index_offset=1,
            clear_statuses=False,
        )

        mgr_logs.append("All subagents finished. Running Manager quality review...")
        _update_subagent_status(
            engine,
            manager_id,
            "Manager",
            "running",
            "Reviewing all worker outputs & running checks...",
            swarm_id=swarm_id,
            index=1,
            role="Manager",
            model=manager_engine.model_name,
            provider=manager_engine.active_provider,
            current_tool="reviewing",
            log_tail=list(mgr_logs),
        )

        def _format_worker_bundle(recs: List[Dict[str, Any]]) -> str:
            parts = []
            for r in recs:
                parts.append(
                    f"### Worker: {r['label']} | Role: {r.get('role') or 'Specialist'} | Status: {r['status']}\n"
                    f"Assigned Task: {r['task']}\n"
                    f"Output:\n{r['output']}"
                )
            return "\n\n---\n\n".join(parts)

        review_prompt = (
            f"You are the **Manager** subagent. All worker subagents have now completed their work.\n"
            f"Original Overall Objective:\n{overall_goal}\n\n"
            f"Worker Outputs:\n{_format_worker_bundle(worker_records)}\n\n"
            f"Instructions:\n"
            f"1. Carefully review every worker's findings/work against the original objective for accuracy, completeness, and failures.\n"
            f"2. Begin your response with `CHECK_STATUS: PASSED` if all requirements are met, OR `CHECK_STATUS: NEEDS_FIX` if critical gaps or failed workers require remediation.\n"
            f"3. After the check status line, provide the complete, verified final output synthesizing the team's work."
        )
        manager_engine.conversation_history = []
        review_output = str(manager_engine.run_agent_turn(review_prompt))

        needs_fix = "CHECK_STATUS: NEEDS_FIX" in review_output.upper() or any(r["status"] == "failed" for r in worker_records)
        if needs_fix:
            mgr_logs.append("Checks flagged issues — dispatching Manager remediation pass...")
            _update_subagent_status(
                engine,
                manager_id,
                "Manager",
                "running",
                "Dispatching remediation check...",
                swarm_id=swarm_id,
                index=1,
                role="Manager",
                current_tool="remediating",
                log_tail=list(mgr_logs),
            )
            fix_task = [{
                "label": "QA Remediator",
                "name": "QA Remediator",
                "role": "QA Remediator",
                "task": (
                    f"Address the remaining gaps/failures for the objective:\n{overall_goal}\n\n"
                    f"Previous Review Notes:\n{review_output[:2000]}"
                ),
            }]
            _, fix_records, _ = _execute_worker_pool(
                engine,
                tasks=fix_task,
                max_workers=1,
                worktree=worktree,
                swarm_id=swarm_id,
                index_offset=1 + len(worker_records),
                clear_statuses=False,
            )
            worker_records.extend(fix_records)
            manager_engine.conversation_history = []
            final_review_prompt = (
                f"You are the **Manager** subagent performing the final verification after remediation.\n"
                f"Original Objective:\n{overall_goal}\n\n"
                f"All Worker Outputs:\n{_format_worker_bundle(worker_records)}\n\n"
                f"Confirm checks pass (`CHECK_STATUS: PASSED`) and output the final, clean, ready-to-deliver result."
            )
            review_output = str(manager_engine.run_agent_turn(final_review_prompt))

        mgr_logs.append("Manager review complete: checks passed.")
        _update_subagent_status(
            engine,
            manager_id,
            "Manager",
            "completed",
            "Checks passed · Final output ready",
            swarm_id=swarm_id,
            index=1,
            role="Manager",
            model=manager_engine.model_name,
            provider=manager_engine.active_provider,
            current_tool="passed",
            log_tail=list(mgr_logs),
        )

        roster_summary = "\n".join(
            f"- **{r['label']}** ({r.get('role') or 'Specialist'}): `{r['status']}`"
            for r in worker_records
        )
        return (
            f"[Sarathi Swarm Manager Summary]\n\n"
            f"### Team Roster (Supervised by Manager)\n{roster_summary}\n\n"
            f"### Manager Final Reviewed Output\n{review_output}"
        )

    except Exception as e:
        mgr_logs.append(f"Manager error: {str(e)[:180]}")
        _update_subagent_status(
            engine,
            manager_id,
            "Manager",
            "failed",
            str(e)[:140],
            swarm_id=swarm_id,
            index=1,
            role="Manager",
            current_tool="error",
            log_tail=list(mgr_logs),
        )
        return f"[Sarathi Swarm Manager Error]\nStatus: failed\nError: {e}"
    finally:
        if lock is not None and hasattr(engine, "_active_subagent_engines"):
            with lock:
                engine._active_subagent_engines.pop(manager_id, None)


def steer_subagent(engine, target: str, instruction: str) -> Dict[str, Any]:
    """
    Queues a live mid-turn steering direction for running subagent(s) matched by @role, @name, or task_id,
    or for the active main engine when target is empty or @main.
    """
    clean_inst = str(instruction or "").strip()
    if not clean_inst:
        return {"ok": False, "matched": [], "message": "Steering instruction cannot be empty."}

    def _norm(val: str) -> str:
        return " ".join(str(val or "").strip().lstrip("@").lower().replace("_", " ").replace("-", " ").split())

    norm_target = _norm(target)
    matched_names: List[str] = []
    lock = getattr(engine, "_subagent_status_lock", None)
    active_map = getattr(engine, "_active_subagent_engines", {})

    if not norm_target or norm_target == "main":
        if hasattr(engine, "queue_steer"):
            engine.queue_steer(clean_inst)
        matched_names.append("Main Agent")
        return {"ok": True, "matched": matched_names, "message": f"Steered Main Agent: {clean_inst}"}

    targets_to_steer = []
    if lock is not None:
        with lock:
            for tid, info in active_map.items():
                lbl = str(info.get("label") or "")
                rol = str(info.get("role") or "")
                if norm_target == "all" or norm_target in (_norm(tid), _norm(lbl), _norm(rol)):
                    targets_to_steer.append((tid, info))
    else:
        for tid, info in active_map.items():
            lbl = str(info.get("label") or "")
            rol = str(info.get("role") or "")
            if norm_target == "all" or norm_target in (_norm(tid), _norm(lbl), _norm(rol)):
                targets_to_steer.append((tid, info))

    if norm_target == "all" and hasattr(engine, "queue_steer"):
        engine.queue_steer(clean_inst)
        matched_names.append("Main Agent")

    snapshot = None
    for tid, info in targets_to_steer:
        sub_eng = info.get("engine")
        if sub_eng and hasattr(sub_eng, "queue_steer"):
            sub_eng.queue_steer(clean_inst)
        display_name = f"{info.get('label', tid)}" + (f" ({info.get('role')})" if info.get("role") and info.get("role") != info.get("label") else "")
        matched_names.append(display_name)
        if lock is not None and hasattr(engine, "subagent_statuses"):
            with lock:
                if tid in engine.subagent_statuses:
                    logs = list(engine.subagent_statuses[tid].get("log_tail") or [])
                    logs.append(f"[STEERED]: {clean_inst[:160]}")
                    if len(logs) > 12:
                        logs = logs[-12:]
                    engine.subagent_statuses[tid]["log_tail"] = logs
                    engine.subagent_statuses[tid]["detail"] = f"Steered: {clean_inst[:90]}"
                    snapshot = sorted(engine.subagent_statuses.values(), key=lambda w: (w.get("swarm_id", ""), w.get("index", 0)))

    if snapshot is not None:
        cb = getattr(engine, "subagent_status_callback", None)
        if callable(cb):
            try:
                cb(snapshot)
            except Exception:
                pass

    if not matched_names:
        return {
            "ok": False,
            "matched": [],
            "message": f"No active running subagent matched '@{target.lstrip('@')}'.",
        }
    return {
        "ok": True,
        "matched": matched_names,
        "message": f"Steered {', '.join(matched_names)}: {clean_inst}",
    }


def delegate_tasks(
    engine,
    tasks: Optional[List[Dict[str, Any]]] = None,
    max_workers: int = 4,
    worktree: bool = False,
    goal: Optional[str] = None,
    manager: Optional[bool] = None,
) -> str:
    """
    Executes multiple subagent tasks concurrently via ThreadPoolExecutor.
    If no explicit worker roles/labels are defined (or `manager=True` / `goal` is provided without `tasks`),
    routes through the default Manager subagent which divides work, assigns roles, waits for all
    workers to finish, and reviews the combined output before delivering the final result.
    """
    import subprocess

    repo_root = str(engine.guardrail.working_dir)
    if worktree:
        try:
            chk = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if chk.returncode != 0 or chk.stdout.strip().lower() != "true":
                return "Error: worktree=True requires the working directory to be inside a valid git repository."
        except Exception as e:
            return f"Error: Unable to verify git repository for worktree isolation: {e}"

    has_tasks = bool(tasks and isinstance(tasks, list))
    clean_goal = str(goal or "").strip()

    if not has_tasks and not clean_goal:
        return "Error: Provide either 'tasks' or a high-level 'goal' for the Manager subagent."

    # Default to Manager role whenever no roles/labels are defined (unless manager=False explicitly)
    use_manager = False
    if manager is True:
        use_manager = True
    elif manager is None:
        if not has_tasks:
            use_manager = True
        elif not any(_has_explicit_worker_role(s) for s in tasks):
            use_manager = True

    if use_manager:
        derived_goal = clean_goal
        if not derived_goal and has_tasks:
            parts = [_extract_task_text(s) for s in tasks if _extract_task_text(s)]
            derived_goal = parts[0] if len(parts) == 1 else "Complete the following tasks:\n" + "\n".join(f"- {p}" for p in parts)
        return _run_manager_swarm(
            engine,
            overall_goal=derived_goal,
            seed_tasks=tasks if has_tasks else None,
            max_workers=max_workers,
            worktree=worktree,
        )

    summary, _, _ = _execute_worker_pool(
        engine,
        tasks=tasks,
        max_workers=max_workers,
        worktree=worktree,
    )
    return summary


def _kill_process_tree(proc) -> None:
    """Terminates a subprocess and its entire child process tree cleanly on Windows/POSIX."""
    import signal
    import subprocess

    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def execute_code(
    engine,
    code: str,
    timeout_seconds: int = 15,
    use_docker: bool = False,
) -> str:
    """
    Executes Python code inside an isolated temporary directory with:
    - Strict env-var allowlisting (prevents secret leakage from os.environ).
    - Isolated Python flag (`-I`) and strict timeout with process-tree cleanup.
    - Optional Docker backend (`--network none --memory 256m`).
    - Output truncation and secret redaction via TinyJuice.
    """
    import subprocess
    import sys
    import tempfile
    from sarathi_core.tinyjuice import TinyJuiceCompressor

    clean_code = str(code or "")
    if not clean_code.strip():
        return "Error: Cannot execute empty code."

    timeout = max(1, min(int(timeout_seconds or 15), 120))
    compressor = TinyJuiceCompressor()
    sandbox_cfg = engine.config.get("sandbox", {}) if hasattr(engine, "config") and isinstance(engine.config, dict) else {}
    run_docker = bool(use_docker or sandbox_cfg.get("use_docker", False))

    with tempfile.TemporaryDirectory(prefix="sarathi_sandbox_") as tmp_dir:
        script_path = Path(tmp_dir) / "script.py"
        script_path.write_text(clean_code, encoding="utf-8")

        if run_docker:
            if not shutil.which("docker"):
                return "Error: use_docker=True was requested, but Docker is not installed or not available on PATH."
            cmd = [
                "docker", "run", "--rm",
                "--network", "none",
                "--memory", "256m",
                "-v", f"{tmp_dir}:/sandbox:ro",
                "-w", "/sandbox",
                "python:3.11-slim",
                "python", "-I", "/sandbox/script.py",
            ]
        else:
            cmd = [sys.executable, "-I", str(script_path)]

        scrubbed_env = _build_scrubbed_env()
        popen_kwargs: Dict[str, Any] = {
            "cwd": tmp_dir,
            "env": scrubbed_env,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_kwargs["start_new_session"] = True

        proc = None
        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)
            stdout, stderr = proc.communicate(timeout=timeout)
            rc = proc.returncode
            raw = f"Exit code: {rc}\n"
            if stdout:
                raw += f"STDOUT:\n{stdout}\n"
            if stderr:
                raw += f"STDERR:\n{stderr}\n"
            pruned = compressor.prune_logs(raw.strip())
            return compressor.redact_secrets(pruned)
        except subprocess.TimeoutExpired:
            partial_out = ""
            partial_err = ""
            if proc is not None:
                _kill_process_tree(proc)
                try:
                    partial_out, partial_err = proc.communicate(timeout=3)
                except Exception:
                    pass
            raw = f"Error: Code execution timed out after {timeout} seconds (process tree terminated).\n"
            if partial_out:
                raw += f"PARTIAL STDOUT:\n{partial_out}\n"
            if partial_err:
                raw += f"PARTIAL STDERR:\n{partial_err}\n"
            pruned = compressor.prune_logs(raw.strip())
            return compressor.redact_secrets(pruned)
        except Exception as e:
            return compressor.redact_secrets(f"Error executing code: {e}")


# ==============================================================================
# 4. DASD STORAGE CALCULATORS
# ==============================================================================

def get_repo_map(engine, max_tokens: int = 1500, path: Optional[str] = None) -> str:
    """Returns a compact AST-based structural map of the active working directory (validated by guardrail)."""
    from sarathi_core.repomap import generate_repo_map
    from sarathi_core.guardrail import SecurityGuardrailError
    try:
        target_dir = engine.guardrail.validate_path(path or ".", write_mode=False)
    except SecurityGuardrailError as e:
        return f"Security Guardrail Block: {e}"
    max_chars = max(500, int(max_tokens) * 4)
    return generate_repo_map(root_dir=str(target_dir), max_chars=max_chars)

def cyl_to_gb(engine, cylinders: float) -> str:
    kb = round(cylinders * 849.96, 2)
    gb = round(kb / 1048576.0, 2)
    return f"{cylinders} Cylinders = {kb:,} KB | {gb:,} GB"

def gb_to_cyl(engine, gb: float) -> str:
    total_cyls = (gb * 1048576.0) / 849.0
    return f"{gb} GB = {total_cyls:,.2f} Cylinders"
