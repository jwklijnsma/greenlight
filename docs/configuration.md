# Configuration

greenlight reads an optional `config.yaml` (start from `config.example.yaml`) and then
environment variables, which win. Where the file is looked for, first hit wins:
`--config`, `$GREENLIGHT_CONFIG`, `./config.yaml`, `~/.config/greenlight/config.yaml`,
`/etc/greenlight/config.yaml`. No file at all is fine.

## Environment variables

| Variable | Overrides |
|---|---|
| `OLLAMA_HOST` | `ollama.endpoints` — one or more, comma separated. Ending in `/v1` (e.g. `http://litellm:4000/v1`) means an OpenAI-compatible gateway: backend `openai`, like fixplan/ansreview/helmreview |
| `OLLAMA_SERVERS` / `GREENLIGHT_OLLAMA_SERVERS` | `ollama.servers` — named servers to choose from, `amd=http://192.168.1.206:11434,nvidia=http://192.168.1.177:11434` |
| `OLLAMA_SERVER` / `GREENLIGHT_OLLAMA_SERVER` | `ollama.server` — which of them runs by default |
| `GREENLIGHT_MODEL` / `GREENLIGHT_BACKEND` | `ollama.model` / `ollama.backend` |
| `GREENLIGHT_API_KEY` | `ollama.api_key` (OpenAI-compatible gateway) |
| `GREENLIGHT_PUSH` | `greenlight.push` (`true`/`false`) |
| `GREENLIGHT_TRIGGER_LABEL` | `greenlight.trigger_label` (empty = every PR) |
| `GREENLIGHT_INTERVAL` | `greenlight.interval_seconds` |
| `GREENLIGHT_GITHUB_REPOS` (+ `GREENLIGHT_GITHUB_API_URL`) | the `github` forge's repos |
| `GREENLIGHT_GITLAB_URL` + `GREENLIGHT_GITLAB_PROJECTS` | the `gitlab` forge |
| `GITHUB_TOKEN` / `GITLAB_TOKEN` | forge tokens (names can be changed with `token_env`) |
| `GREENLIGHT_WEB_TOKEN` | web UI access token |
| `GREENLIGHT_CONFIG` / `GREENLIGHT_DATA` | config file / data dir (`~/.cache/greenlight`) |

## config.yaml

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
| `work_dir` | `<data>/work` | Scratch dir for clones (removed after each PR). |
| `state_file` | `<data>/state.json` | Last handled head SHA per PR. |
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
| `servers` | — | Named Ollama servers, `{amd: http://192.168.1.206:11434, nvidia: http://192.168.1.177:11434}`. Pick one in the web UI top bar or with `--server`. |
| `server` | — | The default server; when set it replaces `endpoints`. The web UI choice is saved in `<data>/settings.json`. |
| `model` | — | A coder model works best, e.g. `qwen2.5-coder:32b`, `qwen3-coder`. |
| `model_max_context` | `32768` | Upper bound for the dynamically sized context. |
| `request_timeout` | `600` | Seconds per request. |
| `max_retries` | `4` | Attempts per call. |
| `circuit_breaker_failure_threshold` | `2` | Failures in a row before an endpoint is skipped. |
| `circuit_breaker_cooldown_seconds` | `120` | How long it's skipped. |
| `num_gpu` / `num_thread` | unset | Ollama only: force the CPU/GPU split. |



## Single sign-on (OIDC)

With an OpenID Connect provider such as authentik, the browser logs in there instead of with
the access token. Create an OAuth2/OIDC application (confidential client, redirect URI
`<public URL>/auth/callback`, scopes `openid profile email`) and set:

| Variable | Value |
|---|---|
| `GREENLIGHT_OIDC_ISSUER` | issuer URL, e.g. `https://auth.example.com/application/o/greenlight/` |
| `GREENLIGHT_OIDC_CLIENT_ID` | client ID |
| `GREENLIGHT_OIDC_CLIENT_SECRET` | client secret, or `GREENLIGHT_OIDC_CLIENT_SECRET_FILE` with a path |
| `GREENLIGHT_PUBLIC_URL` | the URL users open, e.g. `https://greenlight.example.com` |
| `GREENLIGHT_OIDC_ALLOWED_GROUPS` | optional: comma-separated groups (`groups` claim) that may log in |
| `GREENLIGHT_OIDC_SESSION_HOURS` | optional, default 12 |

A browser without a session goes to `/auth/login` and comes back logged in (HttpOnly,
SameSite=Lax session cookie); `/auth/logout` ends it. The access token keeps working for
scripts (`Authorization: Bearer`) and the `/?token=` link; `/?local=1` shows the token form.
Sessions live in memory, so after a restart the next visit logs in again. The login is the
authorization code flow with PKCE, `state` and `nonce`; issuer, audience, expiry and nonce of
the ID token are checked.
