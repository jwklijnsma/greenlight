# Testing

```bash
make install   # pip install -e ".[dev,lint]"
make test
```

Everything runs offline:

| Test file | Proves |
|---|---|
| `test_greenlight.py` | End to end against a **real local bare git repo** standing in for the forge (LLM and forge HTTP faked): verified fix pushed with `[greenlight]`; dry run comments the diff and leaves the branch alone; forks never pushed; own commit skipped; broken fix rejected; CI issues only for files named in the log; GitHub and GitLab parsing; comment upsert; label/state logic; token scrubbing. |
| `test_web.py` | The web API over real HTTP with a real git remote: token login and cookie swap, CSRF header, open PR list with skip reasons, manual run (comment only, then push after flipping the switch), poller only queues labelled PRs with a new SHA, bad input rejected, runs survive a restart. |
| `test_config.py` | Config file discovery and every environment override. |
| `test_circuit_breaker.py` | A failing endpoint is routed around and retried after cooldown. |
| `test_vllm_backend.py` | vLLM/llama.cpp payload shape and endpoint. |
| `test_openai_backend.py` | OpenAI-compatible gateway with the API key from the environment. |

CI runs the suite on every PR (`tests.yml`, and again in `docker.yml` before the image is built). The docker workflow then smoke-tests the real image: CLI, `doctor` without a config file, and the web UI (healthcheck, 401 without token, cookie swap, API).
