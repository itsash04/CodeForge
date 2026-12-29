# CodeForge benchmark

Four deterministic Python repair tasks are included: `clamp`, `slugify`, `safe_divide`, and
`parse_retry_after`. Each task has a prompt and visible tests under `workspace/`. Its oracle tests
are stored separately in `oracle_tests/` and are deliberately not copied into the model context.

Run the local benchmark from the repository root after installing CodeForge, starting Ollama, and
building the Docker sandbox image:

```bash
python -m evaluation.run_benchmark
```

The benchmark runner first executes visible tests. Only after they pass does it inject the separate
oracle tests into the disposable candidate and execute that suite. It records the model's attempt
history, validation output, patch hash, and per-task result as JSON under
`$CODEFORGE_HOME/evaluations/<timestamp>/` (default `~/.codeforge/evaluations/`).

The benchmark does not apply patches to the task workspaces. Reset those folders with Git or copy
fresh task fixtures before a second run if you want an identical starting point.
