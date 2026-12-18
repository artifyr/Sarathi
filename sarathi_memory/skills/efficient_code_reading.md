# Efficient Code Reading

## Objective
Minimize input token usage when exploring repositories.

## Rules
1. **Search Before Reading:** Use `run_command` (`rg -n` / `Select-String`) to locate exact line numbers before calling `read_file`.
2. **Targeted Line Ranges:** Read only the relevant function or block (typically 30–150 lines) rather than entire large files.
3. **No Redundant Reads:** Do not re-read lines already in context unless the file was modified.
