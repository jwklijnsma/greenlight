"""Config loading: config.yaml plus environment overrides.

Where the file is looked for, first hit wins:
  --config PATH, $GREENLIGHT_CONFIG, ./config.yaml, ~/.config/greenlight/config.yaml,
  /etc/greenlight/config.yaml

No file at all is fine when the environment says enough (handy for containers):

  OLLAMA_HOST                 one or more LLM endpoints, comma separated; ending in /v1
                              = an OpenAI-compatible gateway such as LiteLLM
  OLLAMA_SERVERS              named Ollama servers to choose from in the web UI / --server,
                              amd=http://192.168.1.206:11434,nvidia=http://192.168.1.177:11434
  OLLAMA_SERVER               which of them to use by default (GREENLIGHT_OLLAMA_SERVER[S]
                              win over these two)
  GREENLIGHT_MODEL            model name
  GREENLIGHT_BACKEND          ollama | vllm | llamacpp | openai
  GREENLIGHT_PUSH             true / false
  GREENLIGHT_TRIGGER_LABEL    label that opts a PR in ("" = every PR)
  GREENLIGHT_INTERVAL         poll interval in seconds
  GREENLIGHT_GITHUB_REPOS     owner/name,owner/other
  GREENLIGHT_GITHUB_API_URL   GitHub Enterprise API URL
  GREENLIGHT_GITLAB_URL       https://gitlab.example.com
  GREENLIGHT_GITLAB_PROJECTS  group/project,group/other
"""

from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

from . import servers as _servers

SEARCH = (
    Path("config.yaml"),
    Path.home() / ".config" / "greenlight" / "config.yaml",
    Path("/etc/greenlight/config.yaml"),
)

DEFAULT_OLLAMA = {
    "backend": "ollama",
    "endpoints": [{"host": "http://127.0.0.1:11434", "name": "local"}],
    "model": "qwen2.5-coder:14b",
}

DEFAULTS = {
    "trigger_label": "autofix",
    "push": False,
    "comment": True,
    "lint": True,
    "include_risky": False,
    "skip_forks": False,
    "work_dir": "",            # "" = <data dir>/work
    "state_file": "",          # "" = <data dir>/state.json
    "interval_seconds": 300,
    "ci_log_tail_lines": 200,
    "git_author_name": "greenlight",
    "git_author_email": "greenlight@localhost",
    "forges": [],
}

TRUE = {"1", "true", "yes", "on"}


def find_config(explicit: str | None = None) -> Path | None:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("GREENLIGHT_CONFIG")
    if env:
        return Path(env).expanduser()
    return next((p for p in SEARCH if p.is_file()), None)


def load_config(path: Path | str | None = None) -> dict:
    """Reads the file (if any) and applies the environment overrides."""
    p = find_config(str(path) if path else None)
    cfg: dict = {}
    if p is not None:
        if not p.is_file():
            raise FileNotFoundError(f"config file not found: {p}")
        cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    cfg = apply_env(cfg, os.environ)
    cfg["_path"] = str(p) if p else ""
    return cfg


def _csv(v: str) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()]


def apply_env(cfg: dict, env) -> dict:
    cfg = copy.deepcopy(cfg)
    oc = cfg.setdefault("ollama", copy.deepcopy(DEFAULT_OLLAMA))
    for k, v in DEFAULT_OLLAMA.items():
        oc.setdefault(k, copy.deepcopy(v))
    if env.get("OLLAMA_HOST"):
        hosts = [h if "://" in h else f"http://{h}" for h in _csv(env["OLLAMA_HOST"])]
        # Same convention as fixplan/ansreview/helmreview: a URL ending in /v1 is an
        # OpenAI-compatible gateway (LiteLLM). The client adds /v1/... itself.
        if hosts and all(h.rstrip("/").endswith("/v1") for h in hosts):
            hosts = [h.rstrip("/")[:-3] for h in hosts]
            oc["backend"] = "openai"
        oc["endpoints"] = [{"host": h, "name": f"env{i}"} for i, h in enumerate(hosts)]
    for var in ("OLLAMA_SERVERS", "GREENLIGHT_OLLAMA_SERVERS"):
        if env.get(var):
            oc["servers"] = env[var]
    for var in ("OLLAMA_SERVER", "GREENLIGHT_OLLAMA_SERVER"):
        if env.get(var):
            oc["server"] = env[var].strip()
    oc["servers"] = _servers.parse_servers(oc.get("servers"))
    oc["server"] = str(oc.get("server") or "").strip()
    if oc["server"] and oc["server"] not in oc["servers"]:
        oc["server_error"] = f"unknown Ollama server '{oc['server']}'"
        oc["server"] = ""
    if oc["server"]:
        oc["endpoints"] = [{"host": oc["servers"][oc["server"]], "name": oc["server"]}]
    if env.get("GREENLIGHT_MODEL"):
        oc["model"] = env["GREENLIGHT_MODEL"]
    if env.get("GREENLIGHT_BACKEND"):
        oc["backend"] = env["GREENLIGHT_BACKEND"]

    g = cfg.setdefault("greenlight", {}) or {}
    cfg["greenlight"] = g
    if "GREENLIGHT_PUSH" in env:
        g["push"] = env["GREENLIGHT_PUSH"].strip().lower() in TRUE
    if "GREENLIGHT_TRIGGER_LABEL" in env:
        g["trigger_label"] = env["GREENLIGHT_TRIGGER_LABEL"].strip()
    if env.get("GREENLIGHT_INTERVAL"):
        g["interval_seconds"] = int(env["GREENLIGHT_INTERVAL"])
    forges = list(g.get("forges") or [])
    if env.get("GREENLIGHT_GITHUB_REPOS"):
        f = {"type": "github", "repos": _csv(env["GREENLIGHT_GITHUB_REPOS"])}
        if env.get("GREENLIGHT_GITHUB_API_URL"):
            f["api_url"] = env["GREENLIGHT_GITHUB_API_URL"]
        forges = [x for x in forges if x.get("type") != "github"] + [f]
    if env.get("GREENLIGHT_GITLAB_PROJECTS"):
        f = {"type": "gitlab", "url": env.get("GREENLIGHT_GITLAB_URL", "https://gitlab.com"),
             "projects": _csv(env["GREENLIGHT_GITLAB_PROJECTS"])}
        forges = [x for x in forges if x.get("type") != "gitlab"] + [f]
    g["forges"] = forges
    return cfg


def greenlight_settings(cfg: dict) -> dict:
    return {**DEFAULTS, **(cfg.get("greenlight") or {})}


def data_dir(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    if os.environ.get("GREENLIGHT_DATA"):
        return Path(os.environ["GREENLIGHT_DATA"]).expanduser()
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "greenlight"
