import os
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List

_CURATION_LOCK = threading.Lock()


def _deduplicate_markdown(content: str) -> str:
    """
    Low-token deterministic deduplication and pruning for MEMORY.md / USER.md.
    Preserves headings and order while dropping empty bullets and duplicate entries.
    """
    seen_entries = set()
    output_lines: List[str] = []
    prev_blank = False

    for raw_line in (content or "").splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()

        if not stripped:
            if not prev_blank and output_lines:
                output_lines.append("")
            prev_blank = True
            continue
        prev_blank = False

        # Always keep markdown headings, reset section dedup? Keep global normalized dedup for facts
        if stripped.startswith("#"):
            output_lines.append(line)
            continue

        # Prune empty bullets
        if stripped in ("-", "*", "- [ ]"):
            continue

        # Normalize key for deduplication
        norm = " ".join(stripped.lstrip("-* ").lower().split())
        if norm in seen_entries:
            continue
        seen_entries.add(norm)
        output_lines.append(line)

    return "\n".join(output_lines).strip() + ("\n" if output_lines else "")


def curate_memory_files(engine, filenames: tuple = ("MEMORY.md", "USER.md")) -> Dict[str, str]:
    """
    Deduplicates and prunes MEMORY.md and USER.md safely:
    - Strictly skips when `engine.incognito_mode` is active.
    - Creates a `.backups/` snapshot before writing changes.
    - Guarded by `_CURATION_LOCK` so background curation never collides with active writes.
    """
    if getattr(engine, "incognito_mode", False):
        return {"status": "skipped", "reason": "incognito_mode_active"}

    memory_dir = Path(engine.config.get("paths", {}).get("memory_dir", "./sarathi_memory"))
    backup_dir = memory_dir / ".backups"
    results: Dict[str, str] = {"status": "ok"}

    with _CURATION_LOCK:
        for fname in filenames:
            fpath = memory_dir / fname
            if not fpath.is_file():
                results[fname] = "missing"
                continue
            try:
                original = fpath.read_text(encoding="utf-8", errors="replace")
                curated = _deduplicate_markdown(original)
                if curated != original:
                    os.makedirs(backup_dir, exist_ok=True)
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    shutil.copy2(fpath, backup_dir / f"{fname}.{ts}.bak")
                    fpath.write_text(curated, encoding="utf-8")
                    results[fname] = f"curated ({len(original)} -> {len(curated)} chars)"
                else:
                    results[fname] = "unchanged"
            except Exception as e:
                results[fname] = f"error: {e}"
    return results


def maybe_curate_memory(engine, turn_count: int, threshold: int = 10) -> Dict[str, str]:
    """Periodic low-overhead trigger for memory curation every `threshold` turns."""
    if getattr(engine, "incognito_mode", False):
        return {"status": "skipped", "reason": "incognito_mode_active"}
    if turn_count <= 0 or (threshold > 0 and turn_count % threshold != 0):
        return {"status": "skipped", "reason": "below_threshold"}
    return curate_memory_files(engine)
