# CLI reference

```text
python greenlight.py [global flags] {once,daemon,pr} …
```

| Command | What it does |
|---|---|
| `once [--force]` | One pass over every configured repo. `--force` re-runs PRs already handled at their current SHA. Exit 1 if any PR errored. |
| `daemon [--interval N]` | Poll forever. An error in one repo or PR never stops the loop. |
| `pr --forge {github,gitlab} --repo R --number N` | Handle one PR/MR now, ignoring the label and the state file. |

| Global flag | What it does |
|---|---|
| `--config PATH` | Config file (default `config.yaml`). |
| `--push` / `--no-push` | Override `greenlight.push`. |
| `--no-comment` | Don't create/update the PR comment. |
| `--include-risky` | Also attempt issues marked not auto-fixable. |

Global flags go **before** the command: `python greenlight.py --push once`.
