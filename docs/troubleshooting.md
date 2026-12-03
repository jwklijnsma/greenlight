# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Not sure what's wrong | `greenlight doctor` checks config, LLM endpoints (and that the model is pulled) and every repo. |
| Web UI asks for a token | Use the `?token=` link from the log, or set `GREENLIGHT_WEB_TOKEN` to keep one. |
| LLM endpoint red in the UI | Not reachable from where greenlight runs. In a container, Ollama on the same host must listen on 0.0.0.0. |
| `$GITHUB_TOKEN not set -- skipping this forge` | Export the variable (or set `token_env`). With systemd: check `EnvironmentFile`. |
| A PR is never picked up | It lacks the `autofix` label, or it was already handled at its current SHA (press **Fix** in the UI, or `greenlight once --force`). |
| "head commit is greenlight's own" | Expected — greenlight waits for a new human push after its own commit. |
| "PR changes no .py/.yml/.yaml files" | Nothing greenlight can verify. |
| "no fix survived verification" | The model's fix didn't parse or made the linters worse; the per-file reason is in the comment. |
| CI failure ignored | The job log doesn't name a changed file. Make test/lint output print `path:line`. |
| `git push … failed` | Token lacks write access, the branch is protected, or it moved meanwhile (next poll retries). |
| Comment posted but nothing pushed on a fork | By design — forks are never pushed to. |
| Slow | Use a smaller coder model or add endpoints; watch the `still waiting on …` heartbeat lines. |
