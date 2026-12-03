# Testing

```bash
pip install pytest pytest-cov ruff bandit yamllint
python -m pytest -q
```

Everything runs offline:

| Test file | Proves |
|---|---|
| `test_greenlight.py` | End to end against a **real local bare git repo** standing in for the forge (LLM and forge HTTP faked): verified fix pushed with `[greenlight]`; dry run comments the diff and leaves the branch alone; forks never pushed; own commit skipped; broken fix rejected; CI issues only for files named in the log; GitHub and GitLab parsing; comment upsert; label/state logic; token scrubbing. |
| `test_circuit_breaker.py` | A failing endpoint is routed around and retried after cooldown. |
| `test_vllm_backend.py` | vLLM/llama.cpp payload shape and endpoint. |
| `test_openai_backend.py` | OpenAI-compatible gateway with the API key from the environment. |

CI (`.github/workflows/tests.yml`) runs the same on every PR.
