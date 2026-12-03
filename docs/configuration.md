# config.yaml

`config.yaml` has two sections: `ollama:` (which LLM to use) and `greenlight:` (which repos, and
what to do with them).

## `greenlight:`

| Key | Default | Meaning |
|---|---|---|
| `trigger_label` | `autofix` | Only PRs with this label are handled. `""` handles every open PR. |
| `push` | `false` | Commit and push verified fixes. Off: post the diff as a comment. |
| `comment` | `true` | Create/update the one summary comment. |
| `lint` | `true` | Run ruff/bandit/yamllint on changed files and let CodeReviewer triage them. |
| `include_risky` | `false` | Also attempt issues CodeReviewer marks not auto-fixable (secrets, injection, logic). The Verifier still applies. |
| `skip_forks` | `false` | Ignore fork PRs completely instead of commenting a diff. |
| `interval_seconds` | `300` | Daemon poll interval. |
| `ci_log_tail_lines` | `200` | Lines read from the end of each failed job log. |
| `work_dir` | `./_greenlight` | Scratch dir for clones (removed after each PR). |
| `state_file` | `./greenlight_state.json` | Last handled head SHA per PR. |
| `git_author_name` / `git_author_email` | `greenlight` / `greenlight@localhost` | Author of greenlight commits. |
| `forges` | — | List of forges, see below. |

### `forges:`

```yaml
forges:
  - type: github
    token_env: GITHUB_TOKEN                          # default
    api_url: https://api.github.com                  # GitHub Enterprise: https://ghe.example/api/v3
    repos: [owner/name, owner/other]
  - type: gitlab
    url: https://gitlab.example.com
    token_env: GITLAB_TOKEN                          # default
    projects: [group/project, group/sub/project]
```

A forge whose token variable is empty is skipped with a warning.

## `ollama:`

| Key | Default | Meaning |
|---|---|---|
| `backend` | `ollama` | `ollama`, `vllm`, `llamacpp` or `openai` (OpenAI-compatible gateway such as LiteLLM). |
| `endpoints` | — | List of `{host, name}`. Requests round-robin; a failing one is skipped for a while. |
| `model` | — | A coder model works best, e.g. `qwen2.5-coder:32b`, `qwen3-coder`. |
| `model_max_context` | `32768` | Upper bound for the dynamically sized context. |
| `request_timeout` | `600` | Seconds per request. |
| `max_retries` | `4` | Attempts per call. |
| `circuit_breaker_failure_threshold` | `2` | Failures in a row before an endpoint is skipped. |
| `circuit_breaker_cooldown_seconds` | `120` | How long it's skipped. |
| `num_gpu` / `num_thread` | unset | Ollama only: force the CPU/GPU split. |

API key for a gateway: the `GREENLIGHT_API_KEY` env var (or `api_key:`).
