"""
llm.py -- config loading and LLM client construction

Builds an OllamaClient from the `ollama:` section of config.yaml. The same
client speaks Ollama's native API and the OpenAI-compatible API used by
vLLM, llama.cpp and LiteLLM-style gateways.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from ollama_client import OllamaClient, OllamaClientConfig, OllamaEndpoint


def load_config(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_client(cfg: dict) -> OllamaClient:
    oc = cfg["ollama"]
    endpoints = [OllamaEndpoint(host=e["host"], name=e.get("name", "")) for e in oc["endpoints"]]
    backend = oc.get("backend", "ollama")
    if backend not in ("ollama", "vllm", "llamacpp", "openai"):
        raise ValueError(f"ollama.backend must be 'ollama', 'vllm', 'llamacpp' or 'openai', "
                         f"got: {backend!r}")
    client_cfg = OllamaClientConfig(
        endpoints=endpoints,
        model=oc["model"],
        model_max_context=oc.get("model_max_context", 32768),
        response_reserve_tokens=oc.get("response_reserve_tokens", 2048),
        request_timeout=oc.get("request_timeout", 600),
        max_retries=oc.get("max_retries", 4),
        backoff_base_seconds=oc.get("backoff_base_seconds", 2.0),
        heartbeat_interval_seconds=oc.get("heartbeat_interval_seconds", 30),
        circuit_breaker_failure_threshold=oc.get("circuit_breaker_failure_threshold", 2),
        circuit_breaker_cooldown_seconds=oc.get("circuit_breaker_cooldown_seconds", 120),
        num_gpu=oc.get("num_gpu"),
        num_thread=oc.get("num_thread"),
        backend=backend,
        api_key=os.environ.get("GREENLIGHT_API_KEY") or os.environ.get("AUTOFIX_API_KEY") or oc.get("api_key", ""),
    )
    return OllamaClient(client_cfg)
