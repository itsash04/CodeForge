# CodeForge demo workspace

This is a deliberately small, intentionally failing Python project. Use it to verify the whole
CodeForge flow without pointing the agent at an important repository.

Suggested task:

> Fix `calculate_discount` so it applies a percentage discount correctly. Reject negative prices,
> negative percentages, and percentages above 100. Preserve the function signature and add tests.

The expected workflow is: generate a patch, inspect the diff, let the sandbox run Ruff and pytest,
then explicitly approve it. Try rollback after approval to verify the restore path.
