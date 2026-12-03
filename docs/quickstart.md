# Setup and first run

## 1. Install

```bash
git clone https://github.com/jwklijnsma/greenlight && cd greenlight
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

`ruff`, `bandit` and `yamllint` are optional; a missing linter is skipped with a warning.
`git` must be on the PATH.

## 2. Point it at your LLM

In `config.yaml`, list your servers under `ollama.endpoints` and pick a coder model:

```yaml
ollama:
  backend: "ollama"
  endpoints:
    - host: "http://10.0.3.206:11434"
      name: "v620"
    - host: "http://10.0.3.177:11434"
      name: "nvidia"
  model: "qwen2.5-coder:32b"
```

## 3. Tell it which repos to watch

```yaml
greenlight:
  trigger_label: "autofix"
  push: false
  forges:
    - type: github
      repos: [jwklijnsma/fixplan, jwklijnsma/helmreview]
    - type: gitlab
      url: https://gitlab.example.com
      projects: [platform/pipelines]
```

## 4. Export tokens

```bash
export GITHUB_TOKEN=github_pat_…
export GITLAB_TOKEN=glpat-…
```

Scopes are on [Tokens and permissions](tokens.md).

## 5. Try one PR

```bash
python greenlight.py pr --forge github --repo jwklijnsma/fixplan --number 12            # comment only
python greenlight.py --push pr --forge github --repo jwklijnsma/fixplan --number 12     # commit + push
```

`pr` ignores the label and the state file, so you can point it at any PR. When you're happy,
label PRs `autofix` and run `python greenlight.py daemon` ([as a service](service.md)).
