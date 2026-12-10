"""Config file discovery and environment overrides."""
from greenlight.config import apply_env, greenlight_settings, load_config


def test_env_only_config_is_enough():
    cfg = apply_env({}, {
        "OLLAMA_HOST": "192.168.1.206:11434, http://192.168.1.177:11434",
        "GREENLIGHT_MODEL": "qwen3-coder",
        "GREENLIGHT_PUSH": "true",
        "GREENLIGHT_TRIGGER_LABEL": "",
        "GREENLIGHT_GITHUB_REPOS": "o/a, o/b",
        "GREENLIGHT_GITLAB_URL": "https://gl.example",
        "GREENLIGHT_GITLAB_PROJECTS": "g/p",
    })
    assert [e["host"] for e in cfg["ollama"]["endpoints"]] == [
        "http://192.168.1.206:11434", "http://192.168.1.177:11434"]
    assert cfg["ollama"]["model"] == "qwen3-coder"
    s = greenlight_settings(cfg)
    assert s["push"] is True and s["trigger_label"] == ""
    assert {"type": "github", "repos": ["o/a", "o/b"]} in s["forges"]
    assert {"type": "gitlab", "url": "https://gl.example", "projects": ["g/p"]} in s["forges"]


def test_env_overrides_file_values_but_keeps_the_rest():
    base = {"ollama": {"model": "a", "endpoints": [{"host": "http://x:1"}]},
            "greenlight": {"push": True, "forges": [{"type": "gitlab", "projects": ["g/p"]}]}}
    cfg = apply_env(base, {"GREENLIGHT_PUSH": "no", "GREENLIGHT_GITHUB_REPOS": "o/r"})
    s = greenlight_settings(cfg)
    assert s["push"] is False
    assert [f["type"] for f in s["forges"]] == ["gitlab", "github"]
    assert cfg["ollama"]["endpoints"] == [{"host": "http://x:1"}]
    assert base["greenlight"]["push"] is True        # input not mutated


def test_load_config_from_env_path(tmp_path, monkeypatch):
    p = tmp_path / "c.yaml"
    p.write_text("greenlight:\n  trigger_label: fixme\n")
    monkeypatch.setenv("GREENLIGHT_CONFIG", str(p))
    for k in ("OLLAMA_HOST", "GREENLIGHT_TRIGGER_LABEL", "GREENLIGHT_PUSH"):
        monkeypatch.delenv(k, raising=False)
    cfg = load_config()
    assert cfg["_path"] == str(p)
    assert greenlight_settings(cfg)["trigger_label"] == "fixme"
    assert cfg["ollama"]["endpoints"][0]["host"] == "http://127.0.0.1:11434"


def test_v1_url_means_openai_gateway():
    cfg = apply_env({}, {"OLLAMA_HOST": "http://litellm:4000/v1"})
    assert cfg["ollama"]["backend"] == "openai"
    assert cfg["ollama"]["endpoints"] == [{"host": "http://litellm:4000", "name": "env0"}]
    # an explicit backend still wins
    cfg = apply_env({}, {"OLLAMA_HOST": "http://x:4000/v1", "GREENLIGHT_BACKEND": "vllm"})
    assert cfg["ollama"]["backend"] == "vllm"
