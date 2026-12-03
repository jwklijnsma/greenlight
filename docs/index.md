# greenlight

**Turn red pull requests green with your own LLM.** greenlight runs next to your Ollama (or vLLM /
llama.cpp) servers, watches open GitHub pull requests and GitLab merge requests, reads *why*
a PR is red — failing CI jobs, open review comments, linter findings — and fixes what it
safely can. Every fix is parsed and re-linted before it's used. Your code only ever goes to
your own model servers.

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

<div class="grid cards" markdown>

-   :material-rocket-launch: **[Setup and first run](quickstart.md)**

    Install, export a token, label a PR `autofix`, run `greenlight.py pr`.

-   :material-sitemap: **[How it works](how-it-works.md)**

    Where the issues come from and how a fix gets accepted or dropped.

-   :material-key: **[Tokens and permissions](tokens.md)**

    Exact GitHub and GitLab scopes greenlight needs.

-   :material-server: **[As a service](service.md)**

    systemd unit for `greenlight.py daemon` on your homelab.

</div>

## Safety rails

- **Push is off by default** — greenlight only posts the verified diff as a comment until you turn it on.
- **Opt-in per PR** with the `autofix` label.
- **Fork PRs are never pushed to.**
- **No loops:** greenlight's own `[greenlight]` commits are skipped, and a PR is only re-run after a new push.
- **Tokens only from environment variables**, scrubbed from every log line and error.
