import os
from pathlib import Path

class SecurityGuardrailError(Exception):
    """Raised when an operation violates the agent's security guardrails."""
    pass

class SarathiGuardrail:
    def __init__(self, working_dir: str, allowed_extra_dirs: list = None):
        self.set_working_dir(working_dir)
        self.allowed_extra_dirs = [Path(d).resolve() for d in (allowed_extra_dirs or [])]

    def set_working_dir(self, new_dir: str) -> Path:
        resolved = Path(new_dir).resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Target directory does not exist: '{new_dir}'")
        if not resolved.is_dir():
            raise NotADirectoryError(f"Target path is not a directory: '{new_dir}'")
        self.working_dir = resolved
        return self.working_dir

    def validate_path(self, file_path: str, write_mode: bool = False) -> Path:
        target = Path(file_path)
        if not target.is_absolute():
            target = (self.working_dir / target).resolve()
        else:
            target = target.resolve()

        # Check if target is inside working directory or allowed extra directories
        is_safe = (
            self.working_dir in target.parents or target == self.working_dir or
            any(d in target.parents or target == d for d in self.allowed_extra_dirs)
        )

        if not is_safe:
            raise SecurityGuardrailError(f"Access Denied: Path '{target}' is outside the permitted safe working directory.")

        # Protect core engine files from write modifications
        if write_mode:
            forbidden_files = {
                "engine.py", "sarathi.py", "guardrail.py",
                "config_manager.py", "ingestion.py", "commands.py", "completer.py", "tools.py"
            }
            if target.name in forbidden_files:
                raise SecurityGuardrailError(f"Guardrail Block: Modification of core system file '{target.name}' is strictly prohibited.")

        return target
