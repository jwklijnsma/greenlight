# greenlight

**Turn red pull requests green with your own LLM** (Ollama, vLLM, llama.cpp). greenlight watches open
GitHub PRs and GitLab MRs, reads why they're red — failing CI jobs, open review comments,
linter findings — fixes what it safely can, verifies every fix, and pushes a `[greenlight]` commit
or posts the diff as a comment. Your code only goes to your own model servers.

📖 Docs: **https://jwklijnsma.github.io/greenlight/**

```mermaid
flowchart LR
  P[Open PR / MR<br/>label: autofix] --> C[clone head branch]
  C --> I1[open review comments]
  C --> I2[failing CI logs<br/>that name a file]
  C --> I3[ruff / bandit / yamllint<br/>+ CodeReviewer]
  I1 & I2 & I3 --> F[CodeFixer<br/>local LLM]
  F --> V[Verifier<br/>syntax + regression]
  V -->|push: true| G["commit [greenlight] + push"]
  V -->|push: false| D[diff in PR comment]
```

## Quick start

```bash
pip install -r requirements.txt
# edit config.yaml: ollama.endpoints + greenlight.forges
export GITHUB_TOKEN=github_pat_… GITLAB_TOKEN=glpat-…
python greenlight.py pr --forge github --repo owner/name --number 12            # comment only
python greenlight.py --push pr --forge github --repo owner/name --number 12     # commit + push
python greenlight.py daemon                                                     # poll labelled PRs
```

## Safety rails

- push **off** by default; opt-in per PR with the `autofix` label
- only `.py` / `.yml` / `.yaml` files the PR changes; every fix must parse and must not make the linters worse
- CI failures only count for a file when the job log names it
- fork PRs are never pushed to
- greenlight's own `[greenlight]` commits are skipped; PRs only re-run after a new push
- tokens only from env vars, scrubbed from all output

## Related

Shares its review/fix/verify engine with [local-autofix](https://github.com/jwklijnsma/local-autofix).
Siblings: [ansreview](https://github.com/jwklijnsma/ansreview), [helmreview](https://github.com/jwklijnsma/helmreview), [fixplan](https://github.com/jwklijnsma/fixplan).
