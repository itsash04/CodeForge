# CodeForge

**A local-first coding agent with bounded repair, isolated validation, and human-approved patches.**

CodeForge turns a natural-language engineering task into a reviewable unified diff. It inspects a
local workspace, asks a local Ollama model for a focused change, applies that change to a disposable
candidate copy, and validates the candidate in a constrained Docker container. The original project
is not modified until a person reviews the diff and explicitly approves its SHA-256 hash.

> CodeForge is a developer tool, not a guarantee that generated code is correct or that container
> isolation is invulnerable. Review every patch. Do not point it at sensitive repositories until you
> understand the trust boundaries described below.

## Product capabilities

- **Local model workflow:** Ollama chat API, configured by default for `qwen2.5-coder:7b`.
- **LangGraph repair loop:** inspect → generate → validate → test → bounded repair, with a maximum
  of three attempts per run.
- **Scoped context:** reads a bounded number of text files and skips VCS metadata, dependencies,
  build output, secrets, and symlinks.
- **Patch safety:** validates unified-diff paths, rejects path traversal, secret files, binary diffs,
  and protected directories, then checks the diff with `git apply --check`.
- **Sandboxed checks:** runs Ruff and pytest in a Docker container with networking disabled,
  a read-only container filesystem, dropped Linux capabilities, no-new-privileges, process/memory/CPU
  limits, and a disposable candidate bind mount.
- **Explicit approval:** rechecks both the saved patch hash and the complete workspace fingerprint
  before modifying the real workspace.
- **Backup and rollback:** preserves original versions of changed files and verifies the workspace
  fingerprint before rollback, preventing rollback from overwriting later edits.
- **Run diagnostics:** keeps attempts, patch artifacts, validation output, and status as JSON under
  the configured CodeForge home directory.
- **Browser UI and API:** review diffs and diagnostics in the web interface; FastAPI endpoints are
  also available through `/api/docs`.

## Architecture

```text
Browser UI
    │
    ▼
FastAPI ── CodeForgeService ── RunStore (JSON + patch artifacts)
                    │
                    ▼
              LangGraph agent
              ├── Workspace scanner
              ├── OllamaClient (localhost)
              ├── Patch validator / git apply
              └── DockerSandboxRunner
                         │
                         ▼
                  Disposable candidate
                    Ruff + pytest

Human review ── SHA-256 + workspace fingerprint check ── Apply + backup
                                                        └─ Verified rollback
```

## Requirements

- macOS, Linux, or Windows with WSL2.
- Python 3.11 or newer.
- Git available on `PATH`.
- [Ollama](https://ollama.com/) with a code model pulled locally.
- Docker Desktop / Docker Engine for actual candidate validation.

The included sandbox image contains Python 3.11, pytest, and Ruff. Projects that need additional
runtime or test dependencies should use a custom sandbox image with those dependencies preinstalled.
CodeForge intentionally does not install arbitrary workspace dependencies over the network during
validation.

## Setup (macOS)

From the repository root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
```

Edit `.env` and set `CODEFORGE_ALLOWED_ROOTS` to the parent folders that contain projects you want
to open. For example:

```dotenv
CODEFORGE_ALLOWED_ROOTS=~/Developer,~/Projects
CODEFORGE_HOME=~/.codeforge
OLLAMA_MODEL=qwen2.5-coder:7b
```

Start Ollama and pull the model (one-time setup):

```bash
ollama serve
ollama pull qwen2.5-coder:7b
```

Build the isolated test image (one-time setup):

```bash
docker build -f docker/sandbox.Dockerfile -t codeforge-sandbox:py311 .
```

Start CodeForge:

```bash
python -m codeforge
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The server binds to localhost by default.

## First end-to-end run

A deliberately failing sample project is included at `demo_workspace/`.

1. Add the repository's `demo_workspace` path to `CODEFORGE_ALLOWED_ROOTS`, or place the demo folder
   under one of your allowed roots.
2. Open CodeForge and enter the absolute path to `demo_workspace`.
3. Validate the workspace.
4. Use this task description:

   > Fix `calculate_discount` so it applies a percentage discount correctly. Reject negative prices,
   > negative percentages, and percentages above 100. Preserve the public function signature and add
   > regression tests.

5. Run the agent, inspect the complete diff and validation output, then approve it.
6. Use **Rollback last apply** to verify that the original file is restored.

The sample is intentionally failing before the run; that is expected.

## Run the required project checks

After activating the virtual environment and installing the development dependencies:

```bash
ruff check codeforge tests
python -m pytest -q
```

Or run both through:

```bash
make check
```

To run the optional four-task local-model benchmark (separate from the fast test suite):

```bash
python -m evaluation.run_benchmark
```

It runs visible tests first and injects each task's oracle tests only into the disposable candidate;
per-attempt diagnostics and JSON score reports are saved under `CODEFORGE_HOME/evaluations/`.

The automated test suite uses fake model and sandbox adapters. It tests the patch, repair, API,
approval, fingerprint, and rollback logic without requiring Ollama or Docker. The separate Docker
sandbox is required only for an actual end-to-end code validation run.

## Configuration reference

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama API base URL |
| `OLLAMA_MODEL` | `qwen2.5-coder:7b` | Model tag to use |
| `OLLAMA_TIMEOUT_SECONDS` | `240` | Model request timeout |
| `CODEFORGE_ALLOWED_ROOTS` | `~/Developer,~/Projects` plus current directory | Comma-separated workspace allowlist |
| `CODEFORGE_HOME` | `~/.codeforge` | Run history, candidate folders, backups |
| `CODEFORGE_SANDBOX_IMAGE` | `codeforge-sandbox:py311` | Docker image used for checks |
| `CODEFORGE_MAX_FILE_COUNT` | `80` | Maximum text files included in context |
| `CODEFORGE_MAX_CONTEXT_CHARS` | `24000` | Maximum prompt context size |
| `CODEFORGE_MAX_PATCH_BYTES` | `262144` | Maximum generated patch size |

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Health check |
| `POST` | `/api/workspaces/validate` | Validate a workspace and return its fingerprint |
| `POST` | `/api/runs` | Start an agent run |
| `GET` | `/api/runs/{run_id}` | Retrieve run record and diff |
| `POST` | `/api/runs/{run_id}/approve` | Apply a reviewed patch using its SHA-256 hash |
| `POST` | `/api/runs/{run_id}/rollback` | Restore a previously approved patch |
| `GET` | `/api/docs` | Interactive OpenAPI documentation |

## Safety model and limitations

1. **Local service boundary:** the server defaults to `127.0.0.1`. Do not bind it to a public interface
   without adding authentication, authorization, and network protections.
2. **Workspace allowlist:** API callers can only select directories below configured roots.
3. **No host execution of generated code:** if Docker is unavailable, validation fails closed. There
   is no host-process fallback.
4. **Disposable candidate:** only a copy of the workspace is mounted into the sandbox. The original
   project remains unchanged until approval.
5. **Constrained container:** network is disabled, the container root filesystem is read-only,
   capabilities are dropped, and resource limits are applied. The candidate mount is writable so
   test tools can operate.
6. **Human approval gate:** approval requires the exact patch hash and an unchanged source workspace
   fingerprint. A changed workspace forces a new run.
7. **Conservative rollback:** rollback is refused if the workspace fingerprint differs from the
   state immediately after approval.
8. **Still review the result:** sandboxing is defense in depth, not a perfect security boundary.
   Do not run untrusted generated code against sensitive data or highly privileged Docker daemons.

## Repository structure

```text
codeforge/
├── codeforge/
│   ├── agent.py             # LangGraph inspect / patch / test / repair loop
│   ├── api.py               # FastAPI app and routes
│   ├── cli.py               # CLI entry point
│   ├── config.py            # Environment configuration
│   ├── ollama.py            # Local model client
│   ├── patching.py          # Unified diff and path validation
│   ├── run_store.py         # JSON run history and patch artifacts
│   ├── sandbox.py           # Docker-only test runner
│   ├── service.py           # Approval, backups and rollback
│   ├── workspace.py         # Workspace policy and snapshots
│   └── static/              # Browser UI
├── demo_workspace/          # Intentionally failing end-to-end demo
├── docker/sandbox.Dockerfile
├── tests/                   # Fast, isolated automated tests
└── .github/workflows/ci.yml
```

## Push to GitHub

Create an empty GitHub repository, then run these commands from this project folder (replace the
remote URL with your repository URL):

```bash
git init
git add .
git commit -m "Initial CodeForge local coding agent"
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/codeforge.git
git push -u origin main
```

The `.gitignore` excludes local environment files, virtual environments, caches, and CodeForge run
state. Do not commit `.env` or workspace data.

## License

MIT. See [LICENSE](LICENSE).
