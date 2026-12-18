# Code Review Checklist

## Objective
Perform a thorough, senior-level code review before finalizing changes or opening a PR.

## Checklist
1. **Correctness & Edge Cases:** Check null/empty inputs, boundary conditions, and error handling.
2. **Security:** Ensure no hardcoded secrets, no unvalidated user input in shell/SQL/file paths, and respect `SarathiGuardrail`.
3. **Code Quality:** Avoid duplicated logic, keep functions small and single-purpose, and preserve existing comments/docstrings.
4. **Verification:** Run the relevant test suite (`pytest` / `npm test`) after the final edit and report exact results.
