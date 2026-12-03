# LLM backends

greenlight uses the same LLM client as local-autofix:

| `backend` | Talks to | Typical port |
|---|---|---|
| `ollama` | Ollama native `/api/chat` | 11434 |
| `vllm` | vLLM OpenAI-compatible `/v1/chat/completions` | 8000 |
| `llamacpp` | llama.cpp `llama-server` | 8080 |
| `openai` | any OpenAI-compatible gateway (LiteLLM…), key from `GREENLIGHT_API_KEY` | — |

All endpoints in one config must use the same backend. Several endpoints are used round-robin,
and one that keeps failing is skipped for `circuit_breaker_cooldown_seconds`.
