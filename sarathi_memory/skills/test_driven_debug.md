# Test-Driven Debugging Workflow

## Objective
Fix bugs reliably by reproducing them with a test before modifying application code.

## Workflow
1. **Reproduce:** Write or run a minimal test that reproduces the reported failure.
2. **Locate:** Search for the relevant symbol/function rather than reading entire files.
3. **Fix Surgically:** Apply the minimal change using `replace_file_content`.
4. **Verify:** Re-run the failing test and the full test suite to confirm no regressions.
