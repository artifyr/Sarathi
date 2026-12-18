# Cron Automation (/schedule)

## Objective
Design reliable, low-noise background jobs using Sarathi's `/schedule` runner.

## Best Practices
1. **Idempotent Prompts:** Write prompts that are safe to run repeatedly (e.g., read-only status checks, log summaries).
2. **Narrow Scope:** Keep scheduled objectives focused so they complete quickly without exhausting context.
3. **Manage Jobs:** Use `/schedule list`, `/schedule add "<cron>" "<prompt>"`, and `/schedule remove <job_id>` to maintain active jobs.
