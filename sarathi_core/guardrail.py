import os
import re
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

class SecurityGuardrailError(Exception):
    """Raised when an operation violates the agent's security guardrails."""
    pass

class SarathiGuardrail:
    # Destructive, system-wrecking commands that must NEVER be executed under any mode
    BLOCKED_PATTERNS = [
        # Linux catastrophic root deletions / format / forkbomb
        (r'\brm\s+-(?:r[fv]|fr|rf)\s+/(?:\s|$|\*)', "System Root Deletion (rm -rf /)"),
        (r'\bmkfs(?:\.[a-z0-9]+)?\b', "Filesystem Format (mkfs)"),
        (r'\bdd\s+if=.*?\bof=/dev/(?:sd[a-z]|nvme|hd[a-z]|null|zero)', "Raw Disk Overwrite (dd of=/dev/...)"),
        (r':\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:', "Bash Fork Bomb"),
        (r'>\s*/dev/sd[a-z]', "Direct disk redirect"),
        
        # Windows catastrophic disk formatting / drive nuking / system deletions
        (r'\bformat\s+[a-zA-Z]:', "Drive Format Command"),
        (r'\bdiskpart\b', "Diskpart Partition Tool"),
        (r'\brmdir\s+/(?:s\s+/q|q\s+/s)\s+[a-zA-Z]:\\(?:\s|$)', "Root Drive Wiping (rmdir /s /q C:\\)"),
        (r'\bdel\s+/(?:f\s+/s\s+/q|s\s+/q|q\s+/s)\s+[a-zA-Z]:\\(?:\s|$|\*)', "Root Drive Recursive Del"),
        (r'\bRemove-Item\s+-(?:Recurse\s+-Force|Force\s+-Recurse)\s+[a-zA-Z]:\\(?:\s|$|\*)', "PowerShell Root Wipe"),
        
        # Windows system registry nuking
        (r'\breg\s+delete\s+["\']?(?:HKLM|HKEY_LOCAL_MACHINE)', "System Registry Deletion"),
        
        # Raw network listener / unauthorized reverse shells
        (r'\bnc\s+-[lvep]+\s+\d+', "Raw Netcat Listener"),
    ]

    # Dangerous shell patterns that require HITL confirmation in moderate mode
    DANGEROUS_COMMAND_PATTERNS = [
        (r'\b(?:rm|del|rmdir|unlink)\b', "File or directory deletion"),
        (r'\b(?:Remove-Item|ri|del|erase|rd|rdir)\b', "PowerShell deletion"),
        (r'\bgit\s+(?:reset|clean|rebase|push\s+--force|checkout\s+\.)', "Destructive git operation"),
        (r'\b(?:kill|killall|pkill|Stop-Process|taskkill)\b', "Process termination"),
        (r'\b(?:chmod|chown|icacls|takeown)\b', "Permissions modification"),
        (r'\b(?:pip|npm|yarn|pnpm|cargo|winget|choco|apt|brew)\s+(?:install|uninstall|remove|update)', "Package manager modification"),
        (r'\b(?:shutdown|reboot|Stop-Computer|Restart-Computer)\b', "System restart/shutdown"),
        (r'\b(?:Invoke-WebRequest|Invoke-RestMethod|curl|wget)\b.*-(?:OutFile|O|o)\b', "Remote binary download"),
    ]

    def __init__(self, working_dir: str, allowed_extra_dirs: list = None, audit_log_path: str = "./sarathi_memory/audit.log"):
        self.set_working_dir(working_dir)
        self.allowed_extra_dirs = [Path(d).resolve() for d in (allowed_extra_dirs or [])]
        self.audit_log_path = Path(audit_log_path).resolve()
        # Ensure audit log directory exists
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)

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

        # Protect core engine files and root configuration secrets from direct model overwrites/edits
        if write_mode:
            forbidden_files = {
                "engine.py", "sarathi.py", "guardrail.py",
                "config_manager.py", "ingestion.py", "commands.py", "completer.py", "tools.py",
                "config.yaml", "config.local.yaml", ".env", ".env.local"
            }
            if target.name.lower() in forbidden_files:
                raise SecurityGuardrailError(f"Guardrail Block: Modification of sensitive system file '{target.name}' is strictly prohibited.")

        return target

    def classify_command(self, command_str: str) -> Tuple[str, str]:
        """
        Classifies a shell command into one of three safety categories:
        - 'BLOCKED': Catastrophic or prohibited command (never allowed)
        - 'DANGEROUS': Modifying, destructive, or process-level command (requires HITL confirmation in moderate mode)
        - 'SAFE': Read-only inspection / information command (e.g. dir, ls, git status, echo, cat)
        
        Returns: (category, reason)
        """
        clean_cmd = command_str.strip()
        if not clean_cmd:
            return "SAFE", "Empty command"

        # 1. Check permanent blacklist
        for pattern, reason in self.BLOCKED_PATTERNS:
            if re.search(pattern, clean_cmd, re.IGNORECASE):
                return "BLOCKED", f"Catastrophic Command Blocked: {reason}"

        # 2. Check dangerous patterns
        for pattern, reason in self.DANGEROUS_COMMAND_PATTERNS:
            if re.search(pattern, clean_cmd, re.IGNORECASE):
                return "DANGEROUS", reason

        # 3. Default for non-read commands or other shell executions in shell_exec
        return "SAFE", "Standard read/inspection command"

    def log_audit_event(
        self,
        tool_name: str,
        tool_args: Dict[str, Any],
        decision: str,
        reason: str = "",
        user_response: Optional[str] = None
    ):
        """
        Appends an immutable JSON audit entry to sarathi_memory/audit.log.
        """
        try:
            timestamp = datetime.now().isoformat()
            # Redact any secrets in tool_args before writing to audit log
            from sarathi_core.tinyjuice import tiny_juice
            args_str = json.dumps(tool_args, default=str)
            clean_args_str = tiny_juice.redact_secrets(args_str)
            try:
                clean_args = json.loads(clean_args_str)
            except Exception:
                clean_args = {"raw": clean_args_str}

            entry = {
                "timestamp": timestamp,
                "tool": tool_name,
                "args": clean_args,
                "decision": decision,  # 'APPROVED_ONCE', 'SESSION_ALLOWED', 'AUTO_PERMITTED', 'DENIED', 'BLOCKED_BLACKLIST', 'GUARDRAIL_BLOCKED'
                "reason": reason,
                "user_response": user_response
            }

            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception:
            pass  # Logging failure must never crash the engine
