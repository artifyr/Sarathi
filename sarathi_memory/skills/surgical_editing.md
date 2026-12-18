# Surgical Editing

## Objective
Save output tokens and prevent accidental regressions by making minimal, in-place edits.

## Rules
1. **Prefer `replace_file_content`:** Always use `replace_file_content` for modifying existing files.
2. **Reserve `write_file`:** Only use `write_file` for creating brand-new files.
3. **Minimal Context:** Include just enough surrounding lines in `target_content` to uniquely match the edit site.
