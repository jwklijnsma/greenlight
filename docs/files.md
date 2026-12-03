# Files

| File | Role |
|---|---|
| `greenlight.py` | CLI and daemon: `once`, `daemon`, `pr`; label filter and head-SHA state. |
| `pipeline/forge.py` | Minimal GitHub and GitLab REST clients: open PRs, changed files, failed CI logs, open review comments, one upserted comment, credentialed clone URL, token scrubbing. |
| `pipeline/pr_fixer.py` | Fixes one PR: clone head, collect review/CI/lint issues, fix, verify, push or comment. |
| `pipeline/llm.py` | Loads `config.yaml` and builds the LLM client. |
| `ollama_client.py` | LLM HTTP client: retries, context sizing, round-robin endpoints, circuit breaker, heartbeat; Ollama/vLLM/llama.cpp/OpenAI APIs. |
| `pipeline/static_analysis.py` | Runs ruff, bandit, yamllint as subprocesses into a common `Finding` format. |
| `pipeline/code_reviewer.py` | **CodeReviewer** (LLM): triages linter findings, marks each `auto_fixable`. |
| `pipeline/code_fixer.py` | **CodeFixer** (LLM): smallest change that resolves the listed issues. |
| `pipeline/verifier.py` | **Verifier** (no LLM): syntax check + linter regression check. |
| `config.yaml` | LLM endpoints and the `greenlight:` section. |
