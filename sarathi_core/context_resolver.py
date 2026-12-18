import os
import re
from pathlib import Path
from typing import Tuple, List, Dict

CONTEXT_FILES = [".sarathi.md", "AGENTS.md", "CLAUDE.md", "SOUL.md"]

def load_project_context(working_dir: Path, memory_dir: Path) -> str:
    """Discovers and auto-loads context files (.sarathi.md, AGENTS.md, CLAUDE.md, SOUL.md, MEMORY.md, USER.md) using TinyJuice compression."""
    from sarathi_core.tinyjuice import tiny_juice
    collected = []
    
    # Check working directory for context files
    for fname in CONTEXT_FILES:
        target = working_dir / fname
        if target.is_file():
            try:
                content = target.read_text(encoding="utf-8", errors="ignore").strip()
                if content:
                    comp = tiny_juice.compress_context_file(content, max_chars=4000)
                    collected.append(f"### [PROJECT CONTEXT: {fname}]\n{comp}")
            except Exception:
                pass

    # Check curated memory files in memory_dir
    curated_files = ["MEMORY.md", "USER.md"]
    for mname in curated_files:
        mtarget = memory_dir / mname
        if mtarget.is_file():
            try:
                mcontent = mtarget.read_text(encoding="utf-8", errors="ignore").strip()
                if mcontent:
                    comp = tiny_juice.compress_context_file(mcontent, max_chars=4000)
                    collected.append(f"### [CURATED MEMORY: {mname}]\n{comp}")
            except Exception:
                pass

    return "\n\n".join(collected)


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

def resolve_inline_context_references(user_query: str, working_dir: Path, guardrail) -> Tuple[str, List[str], List[Path]]:
    """
    Parses and expands inline context references:
    - @file:<path> or @<file_path> (if file exists)
    - @folder:<path>
    - @diff (git diff in working directory)
    - Attached File: <path> (from WebUI upload)
    Returns: (expanded_prompt_or_attachment_text, list_of_attached_sources, list_of_image_paths)
    """
    attached_sections = []
    attached_sources = []
    image_paths: List[Path] = []

    # 0. Handle @map / @repo (AST repository map) with strict word boundaries
    map_match = re.search(r"(?<![A-Za-z0-9_])@(map|repo)(?![A-Za-z0-9_./-])", user_query)
    if map_match:
        try:
            from sarathi_core.repomap import generate_repo_map
            repo_map = generate_repo_map(root_dir=str(working_dir), max_chars=6000)
            attached_sections.append(f"### [ATTACHED REPO MAP]\n```\n{repo_map}\n```")
            attached_sources.append(f"@{map_match.group(1)}")
        except Exception as e:
            attached_sections.append(f"### [ATTACHED REPO MAP]\n(Failed to generate repo map: {e})")

    # 1. Handle @diff
    if "@diff" in user_query:
        try:
            import subprocess
            diff_res = subprocess.run(
                ["git", "diff"],
                cwd=str(working_dir),
                capture_output=True,
                text=True,
                timeout=5
            )
            diff_out = diff_res.stdout.strip()
            if not diff_out:
                diff_out = "(No uncommitted changes detected in git repository)"
            attached_sections.append(f"### [ATTACHED GIT DIFF]\n```diff\n{diff_out}\n```")
            attached_sources.append("@diff")
        except Exception as e:
            attached_sections.append(f"### [ATTACHED GIT DIFF]\n(Failed to retrieve git diff: {e})")

    # 2. Handle explicit @folder:<path> or @dir:<path>
    folder_pattern = r"@(folder|dir):([^\s]+)"
    for match in re.finditer(folder_pattern, user_query):
        raw_path = match.group(2).strip("\"'")
        try:
            valid_path = guardrail.validate_path(raw_path)
            if valid_path.is_dir():
                entries = []
                for root, dirs, files in os.walk(valid_path):
                    # ignore git and venv
                    dirs[:] = [d for d in dirs if d not in [".git", ".venv", "__pycache__"]]
                    rel_root = os.path.relpath(root, valid_path)
                    prefix = "" if rel_root == "." else f"{rel_root}/"
                    for f in files:
                        entries.append(f"{prefix}{f}")
                entry_list = "\n".join(entries[:100])
                attached_sections.append(f"### [ATTACHED FOLDER LISTING: {valid_path.name}]\n```\n{entry_list}\n```")
                attached_sources.append(f"@folder:{raw_path}")
        except Exception:
            pass

    from sarathi_core.tinyjuice import tiny_juice

    # 3. Handle explicit [Attached File: <path>] from WebUI upload
    attached_file_pattern = r"\[Attached File:\s*([^\]]+)\]"
    for match in re.finditer(attached_file_pattern, user_query):
        raw_path = match.group(1).strip("\"' \t")
        try:
            valid_path = guardrail.validate_path(raw_path)
            if valid_path.is_file():
                if valid_path.suffix.lower() in IMAGE_EXTENSIONS:
                    if valid_path not in image_paths:
                        image_paths.append(valid_path)
                    attached_sources.append(f"[Image: {valid_path.name}]")
                else:
                    content = valid_path.read_text(encoding="utf-8", errors="ignore")
                    comp = tiny_juice.compress(content, collapse_whitespace=True, max_tool_lines=50)
                    snippet = comp["compressed_text"][:10000]
                    if len(comp["compressed_text"]) > 10000:
                        snippet += "\n...[truncated remainder of file]..."
                    attached_sections.append(f"### [ATTACHED FILE: {valid_path.name}]\n```\n{snippet}\n```")
                    attached_sources.append(f"[File: {valid_path.name}]")
        except Exception:
            pass

    # 4. Handle explicit @file:<path>
    file_prefix_pattern = r"@file:([^\s]+)"
    for match in re.finditer(file_prefix_pattern, user_query):
        raw_path = match.group(1).strip("\"'")
        try:
            valid_path = guardrail.validate_path(raw_path)
            if valid_path.is_file():
                if valid_path.suffix.lower() in IMAGE_EXTENSIONS:
                    if valid_path not in image_paths:
                        image_paths.append(valid_path)
                    attached_sources.append(f"@file:{raw_path}")
                else:
                    content = valid_path.read_text(encoding="utf-8", errors="ignore")
                    comp = tiny_juice.compress(content, collapse_whitespace=True, max_tool_lines=50)
                    snippet = comp["compressed_text"][:10000]
                    if len(comp["compressed_text"]) > 10000:
                        snippet += "\n...[truncated remainder of file]..."
                    attached_sections.append(f"### [ATTACHED FILE: {valid_path.name}]\n```\n{snippet}\n```")
                    attached_sources.append(f"@file:{raw_path}")
        except Exception:
            pass

    # 5. Handle general @path directives (e.g. @config.yaml, @screenshot.png)
    general_pattern = r"@([a-zA-Z0-9_\-\.\/\\]+)"
    for match in re.finditer(general_pattern, user_query):
        token = match.group(1)
        if token in ["diff", "folder", "dir", "file"]:
            continue
        try:
            candidate = guardrail.validate_path(token)
            if candidate.is_file() and f"@file:{token}" not in attached_sources and f"@{token}" not in attached_sources:
                if candidate.suffix.lower() in IMAGE_EXTENSIONS:
                    if candidate not in image_paths:
                        image_paths.append(candidate)
                    attached_sources.append(f"@{token}")
                else:
                    content = candidate.read_text(encoding="utf-8", errors="ignore")
                    comp = tiny_juice.compress(content, collapse_whitespace=True, max_tool_lines=50)
                    snippet = comp["compressed_text"][:10000]
                    if len(comp["compressed_text"]) > 10000:
                        snippet += "\n...[truncated remainder of file]..."
                    attached_sections.append(f"### [ATTACHED FILE: {candidate.name}]\n```\n{snippet}\n```")
                    attached_sources.append(f"@{token}")
            elif candidate.is_dir() and f"@folder:{token}" not in attached_sources:
                entries = [e.name for e in candidate.iterdir() if e.name not in [".git", ".venv", "__pycache__"]]
                attached_sections.append(f"### [ATTACHED FOLDER LISTING: {candidate.name}]\n```\n" + "\n".join(entries[:50]) + "\n```")
                attached_sources.append(f"@{token}")
        except Exception:
            pass

    expanded_query = user_query
    if attached_sections:
        expanded_query = user_query + "\n\n" + "\n\n".join(attached_sections)

    return expanded_query, attached_sources, image_paths
