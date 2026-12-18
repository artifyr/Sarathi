# Git Workflow & Commit Hygiene

## Objective
Guide Sarathi to maintain clean, atomic Git history, safe branching, and clear commit messages.

## Workflow
1. **Inspect Before Acting:** Run `git status -s` and `git diff --stat` before staging or committing.
2. **Never Commit Secrets:** Verify `.gitignore` covers `.env`, `config.yaml`, `*.local.yaml`, and runtime databases before staging.
3. **Conventional Commits:** Use clear prefixes (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`).
4. **Safe Force-Pushes:** Only rewrite history or force-push when explicitly requested by the user.
