# Context Hygiene & Token Optimization

## Objective
Keep the active context window lean and high-signal across long sessions.

## Rules
1. **Compress Early:** Run `/compress` when conversation history grows large or after finishing a major sub-task.
2. **Offload Noisy Outputs:** Delegate verbose test/build log analysis to `delegate_task` so only the distilled summary enters the main history.
3. **Retrieve Instead of Retaining:** Use `search_memory` (SQLite FTS5 + ChromaDB RAG) to recall past facts rather than keeping everything in active turns.
