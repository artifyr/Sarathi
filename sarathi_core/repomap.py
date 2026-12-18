import ast
import os
from pathlib import Path
from typing import List, Optional, Set

DEFAULT_IGNORED_DIRS: Set[str] = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "node_modules",
    "chroma_db",
    ".backups",
    ".pytest_cache",
    "dist",
    "build",
    "uploads",
    "sessions",
    "antiexport",
}


def _format_base_name(node: ast.expr) -> str:
    """Safely extracts a readable class inheritance base name."""
    try:
        return ast.unparse(node)
    except Exception:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return "..."


def _extract_python_symbols(file_path: Path) -> List[str]:
    """Extracts top-level classes (with inheritance bases), methods (incl. async), and functions using ast."""
    symbols: List[str] = []
    try:
        source = file_path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=str(file_path))
    except (SyntaxError, ValueError, OSError):
        return ["  (syntax error or unreadable)"]

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [_format_base_name(b) for b in node.bases]
            base_str = f"({', '.join(bases)})" if bases else ""
            methods = [
                f"async {n.name}" if isinstance(n, ast.AsyncFunctionDef) else n.name
                for n in node.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            if methods:
                symbols.append(
                    f"  class {node.name}{base_str}: {', '.join(methods[:12])}"
                    + (" ..." if len(methods) > 12 else "")
                )
            else:
                symbols.append(f"  class {node.name}{base_str}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            args = [a.arg for a in node.args.args[:6]]
            arg_str = ", ".join(args) + (", ..." if len(node.args.args) > 6 else "")
            symbols.append(f"  {prefix} {node.name}({arg_str})")
    return symbols


def generate_repo_map(
    root_dir: str = ".",
    max_chars: int = 6000,
    ignored_dirs: Optional[Set[str]] = None,
) -> str:
    """
    Generates a compact AST-based structural map of the repository under `max_chars`
    (~1,500 tokens default). Walks deterministically in sorted order, stops early once
    `max_chars` is reached (safe for large monorepos), skips ignored directories, and
    handles encoding/syntax errors gracefully.
    """
    root = Path(root_dir).resolve()
    if not root.exists():
        return f"Error: Directory '{root_dir}' does not exist."

    skip = ignored_dirs if ignored_dirs is not None else DEFAULT_IGNORED_DIRS
    lines: List[str] = [f"Repo Map ({root.name}):"]
    total_chars = len(lines[0]) + 1
    found_any = False
    truncated = False

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skip and not d.startswith("."))
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            found_any = True
            fpath = Path(dirpath) / fname
            rel = fpath.relative_to(root).as_posix()
            entry_lines = [rel] + _extract_python_symbols(fpath)
            entry_block = "\n".join(entry_lines)
            if total_chars + len(entry_block) + 1 > max_chars:
                truncated = True
                break
            lines.append(entry_block)
            total_chars += len(entry_block) + 1
        if truncated:
            dirnames[:] = []  # Stop os.walk from descending further
            break

    if not found_any:
        return f"Repo Map ({root.name}): No Python files found."

    if truncated:
        lines.append("... (repo map truncated to fit token budget)")

    return "\n".join(lines)
