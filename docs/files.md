# Files

| File | Role |
|---|---|
| `src/greenlight/cli.py` | `greenlight` command: `serve`, `daemon`, `once`, `pr`, `doctor`. |
| `src/greenlight/service.py` | Engine: one worker (one GPU), the poller, label filter, head-SHA state, run history in `<data>/runs/`. |
| `src/greenlight/web.py` | Web UI server and JSON API (stdlib), token login, CSRF header, CSP. |
| `src/greenlight/static/` | The UI: plain HTML/CSS/JS, no build step. |
| `src/greenlight/config.py` | Finds `config.yaml`, applies environment overrides, data dir. |
| `src/greenlight/forge.py` | Minimal GitHub and GitLab REST clients: open PRs, changed files, failed CI logs, open review comments, one upserted comment, credentialed clone URL, token scrubbing. |
| `src/greenlight/pr_fixer.py` | Fixes one PR: clone head, collect review/CI/lint issues, fix, verify, push or comment. |
| `src/greenlight/llm.py` | Builds the LLM client from `ollama:`. |
| `src/greenlight/ollama_client.py` | LLM HTTP client: retries, context sizing, round-robin endpoints, circuit breaker, heartbeat; Ollama/vLLM/llama.cpp/OpenAI APIs. |
| `src/greenlight/static_analysis.py` | Runs ruff, bandit, yamllint as subprocesses into a common `Finding` format. |
| `src/greenlight/code_reviewer.py` | **CodeReviewer** (LLM): triages linter findings, marks each `auto_fixable`. |
| `src/greenlight/code_fixer.py` | **CodeFixer** (LLM): smallest change that resolves the listed issues. |
| `src/greenlight/verifier.py` | **Verifier** (no LLM): syntax check + linter regression check. |
| `config.example.yaml` | Every setting, commented. |
| `deploy/systemd/` | Podman Quadlet, plain systemd unit, env file example. |
| `Dockerfile` | Image published as `ghcr.io/jwklijnsma/greenlight`. |
| `Makefile` | `make help` lists install, test, serve, docs, docker, release. |
