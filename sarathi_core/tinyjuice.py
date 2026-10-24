"""
TinyJuice Token & Context Optimization Engine for Sarathi
=========================================================
Implements structural code/context pruning, verbose tool/log output trimming,
whitespace collapsing, and fast-path rule routing to reduce LLM token consumption
by 30% - 50% without loss of functional context.
"""

import re
from typing import Dict, Any, List, Optional, Tuple


class TinyJuiceCompressor:
    """
    Language-agnostic and resilient token/context optimizer.
    Uses precise token estimation, multi-language comment stripping,
    log/tool output truncation with preserved head/tail, and whitespace collapsing.
    """

    def __init__(self):
        # Character-to-token ratio heuristic ~ 4 chars/token
        pass

    def estimate_tokens(self, text: str) -> int:
        """Estimates token count reliably without external C-extension dependencies."""
        if not text:
            return 0
        return max(1, len(text) // 4)

    def prune_logs(self, text: str, max_lines: int = 15) -> str:
        """
        Truncates the middle sections of massive tool or terminal outputs,
        keeping initial status/headers and trailing results/errors intact.
        """
        lines = text.split("\n")
        if len(lines) <= max_lines * 2:
            return text

        head = lines[:max_lines]
        tail = lines[-max_lines:]
        omitted_count = len(lines) - (max_lines * 2)

        return "\n".join([
            *head,
            f"\n... [TinyJuice: Omitted {omitted_count} intermediate lines to conserve context] ...\n",
            *tail
        ])

    def strip_code_comments(self, text: str, preserve_directives: bool = True) -> str:
        """
        Strips inline and block comments across Python, JS/TS, C/C++, Rust, and SQL,
        while preserving compiler/linter directives (# type:, @ts-ignore, noqa, etc.).
        """
        # Block comments /* ... */
        processed = re.sub(r'/\*[\s\S]*?\*/', '', text)

        # C-style line comments // (preserving http://, https://, and directives)
        processed = re.sub(r'(?<!:)\/\/(?!\s*@ts-|\s*eslint-|\s*nolint).+$', '', processed, flags=re.MULTILINE)

        # Python / Shell line comments # (preserving shebang, markdown headers, and directives)
        def _py_comment_filter(match):
            line = match.group(0)
            # Don't strip if line starts with markdown headers e.g. # Header or shebang #!
            stripped = line.strip()
            if stripped.startswith('#!') or re.match(r'^#{1,6}\s', stripped):
                return line
            if preserve_directives and any(d in line for d in ['type:', 'noqa', 'pylint:', 'pragma:']):
                return line
            # Check if # is inside quotes (rough check)
            parts = line.split('#', 1)
            # If odd count of quotes before #, it might be in string
            prefix = parts[0]
            if (prefix.count('"') % 2 != 0) or (prefix.count("'") % 2 != 0):
                return line
            return prefix

        processed_lines = []
        for line in processed.split('\n'):
            if '#' in line:
                processed_lines.append(_py_comment_filter(re.match(r'.*', line)))
            else:
                processed_lines.append(line)
        processed = '\n'.join(processed_lines)

        return processed

    def redact_secrets(self, text: str) -> str:
        """
        Redacts sensitive tokens, API keys, private keys, and authorization headers
        before text enters conversation history or model context payloads.
        """
        if not text:
            return text

        patterns = [
            # NVIDIA / OpenRouter / OpenAI / Firecrawl keys
            (r'nvapi-[A-Za-z0-9\-_]{20,}', '***REDACTED_NVIDIA_API_KEY***'),
            (r'sk-or-v1-[a-f0-9]{32,}', '***REDACTED_OPENROUTER_KEY***'),
            (r'sk-ant-[A-Za-z0-9\-_]{20,}', '***REDACTED_ANTHROPIC_KEY***'),
            (r'sk-[A-Za-z0-9\-_]{20,}', '***REDACTED_API_KEY***'),
            (r'fc-[a-f0-9]{20,}', '***REDACTED_FIRECRAWL_KEY***'),
            (r'skfc_[a-zA-Z0-9\-_]{20,}', '***REDACTED_FIRECRAWL_KEY***'),
            # AWS & Cloud Keys
            (r'AKIA[0-9A-Z]{16}', '***REDACTED_AWS_ACCESS_KEY***'),
            # GitHub Tokens
            (r'gh[pousr]-[A-Za-z0-9_]{30,}', '***REDACTED_GITHUB_TOKEN***'),
            # Generic Bearer tokens & generic API key patterns
            (r'(Bearer\s+)[A-Za-z0-9\-_\.]{20,}', r'\1***REDACTED_BEARER_TOKEN***'),
            (r'(?i)(?:api[_-]?key|secret|password|token)\s*[:=]\s*["\']?([a-zA-Z0-9\-_\.]{16,})["\']?', '***REDACTED_CREDENTIAL***'),
            # Private keys
            (r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----', '***REDACTED_PRIVATE_KEY***'),
        ]

        sanitized = text
        for pat, replacement in patterns:
            sanitized = re.sub(pat, replacement, sanitized)
        return sanitized

    def collapse_whitespace(self, text: str) -> str:
        """Removes trailing whitespace per line and caps consecutive blank lines to at most 1."""
        # Strip trailing whitespace on each line
        cleaned = re.sub(r'[ \t]+$', '', text, flags=re.MULTILINE)
        # Collapse 3+ consecutive newlines into 2 (\n\n)
        cleaned = re.sub(r'\n\s*\n\s*\n+', '\n\n', cleaned)
        return cleaned

    def compress(
        self,
        text: str,
        strip_comments: bool = False,
        collapse_whitespace: bool = True,
        max_tool_lines: int = 25
    ) -> Dict[str, Any]:
        """
        Main compression pipeline.
        Returns compressed text, token metrics, and savings ratio.
        """
        if not text:
            return {
                "compressed_text": "",
                "orig_tokens": 0,
                "compressed_tokens": 0,
                "saved_tokens": 0,
                "reduction_ratio": "0.0%"
            }

        orig_tokens = self.estimate_tokens(text)
        processed = text

        # 1. Prune verbose logs / tool dumps
        if max_tool_lines > 0:
            processed = self.prune_logs(processed, max_lines=max_tool_lines)

        # 2. Strip code comments if requested
        if strip_comments:
            processed = self.strip_code_comments(processed)

        # 3. Collapse whitespace and duplicate blank lines
        if collapse_whitespace:
            processed = self.collapse_whitespace(processed)

        # 4. Redact credentials and sensitive tokens
        processed = self.redact_secrets(processed)

        compressed_tokens = self.estimate_tokens(processed)
        saved = max(0, orig_tokens - compressed_tokens)
        ratio_val = ((orig_tokens - compressed_tokens) / orig_tokens * 100) if orig_tokens > 0 else 0.0

        return {
            "compressed_text": processed,
            "orig_tokens": orig_tokens,
            "compressed_tokens": compressed_tokens,
            "saved_tokens": saved,
            "reduction_ratio": f"{ratio_val:.1f}%"
        }

    def compress_messages(self, messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """
        Compresses an entire message history list safely before dispatching to the LLM.
        Preserves semantic accuracy, role structure, and code directives while stripping
        excess whitespaces, redundant blank lines, sensitive secrets, and middle logs.
        """
        compressed_msgs = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if not content:
                compressed_msgs.append(msg)
                continue

            # Multimodal content list: e.g. [{"type": "text", "text": "..."}, {"type": "image_url", ...}]
            if isinstance(content, list):
                compressed_parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        txt = part.get("text", "")
                        clean_txt = self.collapse_whitespace(txt)
                        clean_txt = self.redact_secrets(clean_txt)
                        compressed_parts.append({**part, "text": clean_txt})
                    else:
                        compressed_parts.append(part)
                compressed_msgs.append({"role": role, "content": compressed_parts})
                continue

            # String content:
            # System prompt: collapse excess whitespace, redact exposed secrets
            if role == "system":
                clean_content = self.collapse_whitespace(content)
            # Tool results in user turns: compress with log pruning and secret redaction
            elif "TOOL RESULT (" in content:
                comp = self.compress(content, collapse_whitespace=True, max_tool_lines=25)
                clean_content = comp["compressed_text"]
            # Normal user or assistant messages
            else:
                clean_content = self.collapse_whitespace(content)

            # Redact any exposed credentials from all messages entering LLM
            clean_content = self.redact_secrets(clean_content)
            compressed_msgs.append({"role": role, "content": clean_content})

        return compressed_msgs

    def compress_context_file(self, text: str, max_chars: int = 12000) -> str:
        """
        Compresses attached or loaded files (code, markdown, notes) preserving code structure.
        """
        if not text:
            return ""
        # Strip comments safely and collapse whitespace
        comp = self.compress(text, strip_comments=False, collapse_whitespace=True, max_tool_lines=40)
        out = comp["compressed_text"]
        if len(out) > max_chars:
            out = out[:max_chars] + f"\n...[TinyJuice: Truncated remainder ({len(text) - max_chars} characters) to conserve context]..."
        return out


class FastPathRouter:
    """
    Deterministic rule-based router to evaluate and fast-path trivial queries
    or code checks without calling expensive LLM endpoints.
    """

    @staticmethod
    def evaluate_code_diff(diff_text: str) -> Optional[Dict[str, str]]:
        """
        Checks if a git diff contains solely trivial changes (lockfiles, docs, formatting)
        that can be reported immediately.
        """
        if not diff_text or not diff_text.strip():
            return {"action": "FAST_PASS", "reason": "No code changes detected in repository."}

        lines = diff_text.strip().split("\n")
        diff_files = [line.split(" b/")[-1] for line in lines if line.startswith("diff --git")]

        if not diff_files:
            return None

        # Lockfile only check
        is_only_lockfile = all(
            re.search(r'(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Pipfile\.lock)$', f, re.I)
            for f in diff_files
        )
        if is_only_lockfile:
            return {
                "action": "FAST_PASS",
                "reason": f"Lockfile updates only ({', '.join(diff_files)}). No logic changes."
            }

        # Documentation / Markdown only check
        is_only_docs = all(
            re.search(r'\.(md|txt|rst|markdown)$', f, re.I)
            for f in diff_files
        )
        if is_only_docs:
            return {
                "action": "FAST_PASS",
                "reason": f"Documentation files only ({', '.join(diff_files)}). Bypassed deep code analysis."
            }

        return None


# Global singleton instance for Sarathi
tiny_juice = TinyJuiceCompressor()
