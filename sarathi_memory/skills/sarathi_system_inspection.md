# Sarathi Core System Inspection & Diagnostics Procedure

## Objective
This skill provides a standardized, step-by-step diagnostic workflow for Sarathi to inspect its own operational status, verify long-term memory contents, audit registered dynamic tools/skills, and analyze system resource consumption.

---

## When to Use This Skill
Execute this procedure when:
1. The user asks for a health check, diagnostic report, or system audit of Sarathi.
2. Troubleshooting latency, memory persistence, or file permission issues within the CWD.
3. Reviewing active long-term facts stored in `long_term_memory.json`.
4. Inspecting available custom markdown skills or dynamic Python tools.

---

## Step-by-Step Diagnostic Workflow

### Step 1: Gather Environment & Runtime Telemetry
Execute the `get_runtime_info` tool to assess system resources and runtime health.
- **Inspect**:
  - System clock and uptime duration.
  - Active Safe Working Directory (CWD) path.
  - CPU usage and available RAM capacity.

*Expected Action:*
```json
{"tool": "get_runtime_info", "args": {}}
```
