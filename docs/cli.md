# CLI reference

```text
greenlight [global flags] {serve,daemon,once,pr,doctor} …
```

| Command | What it does |
|---|---|
| `serve [--bind ADDR] [--port 8767] [--token T] [--no-token] [--no-poll] [--open]` | Web UI plus the poller. Prints the `?token=` link. See [Web UI](web-ui.md). |
| `daemon [--interval N]` | Poller only, no UI. |
| `once [--force]` | One pass over all configured repos, then exit. `--force` re-runs PRs already handled at their current SHA. Exit 1 if any run errored. |
| `pr --forge {github,gitlab} --repo R --number N` | Fix one PR/MR now, ignoring the label and the state. |
| `doctor` | Show the effective config, check every LLM endpoint (and that the model is pulled) and every repo. Exit 1 on any problem. |

| Global flag | What it does |
|---|---|
| `--config PATH` | Config file. Default: `$GREENLIGHT_CONFIG`, `./config.yaml`, `~/.config/greenlight/config.yaml`, `/etc/greenlight/config.yaml`; none is fine. |
| `--data DIR` | Runs and state. Default `$GREENLIGHT_DATA` or `~/.cache/greenlight`. |
| `--push` / `--no-push` | Override `push`. |
| `--no-comment` | Don't create/update the PR comment. |
| `--include-risky` | Also attempt issues marked not auto-fixable (the Verifier still applies). |
| `-v` | Debug logging. |
| `--version` | Print the version. |

Global flags go **before** the command: `greenlight --push once`. `python -m greenlight` works too.
