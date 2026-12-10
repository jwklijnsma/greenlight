"""Named Ollama servers (amd / nvidia): config, engine switch and the web API."""
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from greenlight import servers
from greenlight.config import apply_env
from greenlight.service import Engine
from greenlight.web import make_handler

TOKEN = "t0ps3cret-token-value"


class _Ollama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = {"version": "0.12.0-mock"} if self.path == "/api/version" else {
            "models": [{"name": "qwen3-coder:30b"}]}
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def ollamas():
    srvs = [ThreadingHTTPServer(("127.0.0.1", 0), _Ollama) for _ in range(2)]
    for s in srvs:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield [f"http://127.0.0.1:{s.server_address[1]}" for s in srvs]
    for s in srvs:
        s.shutdown()


def test_parse_servers():
    assert servers.parse_servers("amd=192.168.1.206:11434,nvidia=http://192.168.1.177:11434/") == {
        "amd": "http://192.168.1.206:11434", "nvidia": "http://192.168.1.177:11434"}
    assert servers.parse_servers("--x=http://a,nope") == {}


def test_env_picks_endpoint():
    env = {"OLLAMA_SERVERS": "amd=http://a:11434,nvidia=http://n:11434", "OLLAMA_SERVER": "amd"}
    oc = apply_env({}, env)["ollama"]
    assert oc["server"] == "amd" and oc["endpoints"] == [{"host": "http://a:11434", "name": "amd"}]
    oc = apply_env({}, {**env, "GREENLIGHT_OLLAMA_SERVER": "nvidia"})["ollama"]
    assert oc["endpoints"][0]["host"] == "http://n:11434"
    oc = apply_env({}, {**env, "OLLAMA_SERVER": "intel"})["ollama"]
    assert oc["server"] == "" and "intel" in oc["server_error"]
    # yaml form
    oc = apply_env({"ollama": {"servers": {"amd": "http://a:11434"}, "server": "amd"}}, {})["ollama"]
    assert oc["endpoints"] == [{"host": "http://a:11434", "name": "amd"}]


def _engine(tmp_path, urls):
    cfg = apply_env({"greenlight": {"forges": []}},
                    {"OLLAMA_SERVERS": f"amd={urls[0]},nvidia={urls[1]},down=http://127.0.0.1:9",
                     "OLLAMA_SERVER": "amd"})
    return Engine(cfg, tmp_path / "data", forges=[], polling=False)


def test_engine_switch_persists(tmp_path, ollamas):
    eng = _engine(tmp_path, ollamas)
    assert eng.server == "amd" and eng.client.cfg.endpoints[0].host == ollamas[0]
    st = eng.status()
    by = {s["name"]: s for s in st["servers"]}
    assert st["server"] == "amd" and by["amd"]["ollama"] and by["down"]["ollama"] is None
    eng.set_server("nvidia")
    assert eng.client.cfg.endpoints[0].host == ollamas[1]
    assert eng.status()["server_source"] == "ui"
    with pytest.raises(ValueError):
        eng.set_server("intel")
    again = _engine(tmp_path, ollamas)
    assert again.server == "nvidia" and again.client.cfg.endpoints[0].host == ollamas[1]
    again.set_server(None)
    assert again.server == "amd"


def test_web_settings(tmp_path, ollamas):
    eng = _engine(tmp_path, ollamas)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(eng, TOKEN))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(body):
        req = urllib.request.Request(base + "/api/settings", method="POST",
                                     data=json.dumps(body).encode())
        req.add_header("Cookie", f"greenlight_token={TOKEN}")
        req.add_header("X-Greenlight", "1")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, {}

    try:
        code, st = post({"server": "nvidia"})
        assert code == 200 and st["server"] == "nvidia"
        assert st["endpoints"][0]["host"] == ollamas[1]
        assert post({"server": "http://evil:11434"})[0] == 400
        assert post({"server": 5})[0] == 400
    finally:
        httpd.shutdown()
        eng.stop.set()
