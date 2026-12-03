# Setup and first run

## 1. Install

=== "pip"

    ```bash
    python3 -m venv ~/.venvs/greenlight && . ~/.venvs/greenlight/bin/activate
    pip install "greenlight[lint] @ git+https://github.com/jwklijnsma/greenlight"
    greenlight --version
    ```

=== "container"

    ```bash
    podman run -d --name greenlight -p 127.0.0.1:8767:8767 \
      -e GREENLIGHT_WEB_TOKEN="$(openssl rand -hex 24)" \
      -e GITHUB_TOKEN=github_pat_… -e GREENLIGHT_GITHUB_REPOS=jwklijnsma/fixplan \
      -e OLLAMA_HOST=http://10.0.3.206:11434 \
      -v greenlight-data:/home/greenlight/.cache/greenlight ghcr.io/jwklijnsma/greenlight
    podman logs greenlight     # prints the ?token= link
    ```

`git` must be on the PATH (it is in the image). ruff, bandit and yamllint come with `[lint]`;
a missing linter is skipped with a warning.

## 2. Point it at your LLM and repos

Either a config file — copy [`config.example.yaml`](https://github.com/jwklijnsma/greenlight/blob/main/config.example.yaml)
to `~/.config/greenlight/config.yaml` — or environment variables:

```bash
export OLLAMA_HOST=http://10.0.3.206:11434,http://10.0.3.177:11434
export GREENLIGHT_MODEL=qwen2.5-coder:32b
export GREENLIGHT_GITHUB_REPOS=jwklijnsma/fixplan,jwklijnsma/helmreview
export GITHUB_TOKEN=github_pat_…          # scopes: see Tokens and permissions
```

Check everything with:

```bash
greenlight doctor
```

## 3. Open the web UI

```bash
greenlight serve
#   open: http://localhost:8767/?token=…
```

The UI lists every open PR of your repos. Press **Fix** on one: greenlight runs, and the run
shows the issues it found, the verified diff and the log. Nothing is pushed — the diff is
posted as a PR comment. See [Web UI](web-ui.md).

## 4. Let it run

Label PRs `autofix`; with **Polling** on, greenlight picks them up by itself every 5 minutes.
When you trust the diffs, switch to **Push** (UI, `GREENLIGHT_PUSH=true` or `push: true`).
Run it as a service: [Deploy](deploy.md).
