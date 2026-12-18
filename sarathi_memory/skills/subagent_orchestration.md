# Subagent Orchestration

## Objective
Use `delegate_task` effectively to isolate noisy or multi-step work and route tasks to the optimal model.

## Rules
1. **When to Delegate:** Offload multi-file codebase exploration, log analysis, or isolated research to a subagent so the primary context window stays clean.
2. **Least-Privilege Tools:** Always pass `tools_subset` (e.g., `read_file,list_files,web_search` for research) instead of granting unrestricted shell/write access when not needed.
3. **Model Routing:** Use `model` / `provider` overrides (or `/subagent model`) to route lightweight tasks to fast/free models while keeping complex reasoning on the primary model.
4. **Self-Contained Prompts:** Include exact file paths, target symbols, and the expected output format in `task`.
