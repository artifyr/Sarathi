# Find Skills Workflow & Ecosystem Discovery

## Objective
This skill enables Sarathi to discover, search, inspect, and install agent skills from the open ecosystem (`skills.sh` / `npx skills`) for itself or for Antigravity, extending its procedural capabilities on demand.

---

## When to Use This Skill
Activate this workflow when:
1. The user asks "find a skill for X", "is there a skill for X", or "how do I do X" where a specialized tool/workflow package exists.
2. The user asks to install a skill from GitHub, Vercel Labs, or skills.sh (e.g. `npx skills add <package>`).
3. You need domain-specific guidance (e.g., React performance, Docker deployment, changelog automation, PR reviews) that can be imported as a procedural skill.

---

## Tool Execution Guidelines

### 1. Search for Skills
Use `run_command` with `npx -y skills find`:
```bash
npx -y skills find <query>
```
Or check top community skills on [skills.sh](https://skills.sh/).

### 2. Inspect Available Skills in a Repo
To list skills contained in a repository before installing:
```bash
npx -y skills add <owner/repo> --list
```

### 3. Install a Skill for Sarathi & Antigravity
To install a skill globally:
```bash
npx -y skills add <package> --skill <skill_name> -g -y
```

When installed via `npx skills`, the skill lands in `~/.agents/skills/<skill_name>/SKILL.md`.

To make it immediately available to Sarathi's internal skill registry (`/skills`, `read_skill`), copy the workflow markdown to Sarathi's skill directory:
```bash
Copy-Item -Path "$env:USERPROFILE\.agents\skills\<skill_name>\SKILL.md" -Destination "sarathi_memory\skills\<skill_name>.md"
```

### 4. Create Custom Skills Locally
If no existing skill satisfies the user's requirements:
- Use `create_skill` tool:
```json
{
  "tool": "create_skill",
  "args": {
    "skill_name": "<skill_name>",
    "instructions_markdown": "<markdown procedure>"
  }
}
```
- Or use `npx skills init <skill_name>`.
