"""Engine + web API end to end: real HTTP server, real git remote, faked LLM and forge."""
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import pytest
from test_greenlight import (  # noqa: F401
    BROKEN,
    FIXED,
    FakeForge,
    fake_llm,
    make_pr,
    remote,
    remote_file,
)

from greenlight.service import Engine
from greenlight.web import make_handler

TOKEN = "t0ps3cret-token-value"


class ListingForge(FakeForge):
    def list_open_prs(self, repo):
        return [make_pr(), make_pr(number=8, labels=[], title="unlabelled")]

    def get_pr(self, repo, number):
        return next(p for p in self.list_open_prs(repo) if p.number == number)


@pytest.fixture
def server(remote, tmp_path):  # noqa: F811 -- pytest fixture
    cfg = {"ollama": {"endpoints": [{"host": "http://127.0.0.1:9", "name": "t"}], "model": "m",
                      "heartbeat_interval_seconds": 0},
           "greenlight": {"push": False, "forges": [{"type": "github", "repos": ["o/r"]}]}}
    forge = ListingForge(remote)
    p = patch("greenlight.ollama_client.requests.post", side_effect=fake_llm())
    p.start()
    eng = Engine(cfg, tmp_path / "data", forges=[(forge, ["o/r"])], polling=False).start()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(eng, TOKEN))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", eng, forge, remote
    httpd.shutdown()
    eng.stop.set()
    p.stop()


def call(base, path, method="GET", body=None, token=TOKEN, csrf=True):
    req = urllib.request.Request(base + path, method=method)
    if token:
        req.add_header("Cookie", f"greenlight_token={token}")
    if csrf and method != "GET":
        req.add_header("X-Greenlight", "1")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=data, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), dict(e.headers)


def wait_done(base, rid, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        _, d, _ = call(base, f"/api/runs/{rid}")
        if d["status"] not in ("queued", "running"):
            return d
        time.sleep(0.2)
    raise AssertionError("run did not finish")


def test_auth_and_csrf(server):
    base, *_ = server
    assert call(base, "/healthz", token=None)[0] == 200
    assert call(base, "/api/status", token=None)[0] == 401
    assert call(base, "/api/status", token="wrong")[0] == 401
    assert call(base, "/api/scan", "POST", token=TOKEN, csrf=False)[0] == 403
    code, _, headers = call(base, "/api/login", "POST", {"token": TOKEN}, token=None)
    assert code == 200 and "HttpOnly" in headers["Set-Cookie"]


def test_index_swaps_token_for_cookie(server):
    base, *_ = server

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    with pytest.raises(urllib.error.HTTPError) as e:
        opener.open(f"{base}/?token={TOKEN}")
    assert e.value.code == 302 and "greenlight_token=" in e.value.headers["Set-Cookie"]
    with urllib.request.urlopen(base + "/") as r:
        assert "Content-Security-Policy" in r.headers and b"app.js" in r.read()


def test_open_prs_status_and_manual_run(server):
    base, _eng, _forge, bare = server
    code, st, _ = call(base, "/api/status")
    assert code == 200 and st["push"] is False and st["endpoints"][0]["ok"] is False
    _, prs, _ = call(base, "/api/prs")
    [repo] = prs["repos"]
    by_num = {p["number"]: p for p in repo["prs"]}
    assert by_num[7]["skip"] is None and by_num[8]["skip"] == "no 'autofix' label"

    code, run, _ = call(base, "/api/runs", "POST", {"forge": "github", "repo": "o/r", "number": 7})
    assert code == 201
    d = wait_done(base, run["id"])
    assert d["status"] == "suggested", d
    assert any("+def add(a, b):" in (f["diff"] or "") for f in d["files"])
    assert "```diff" in d["comment"] and d["log"]
    assert remote_file(bare) == BROKEN                # comment-only: branch untouched

    # flip to push in the UI, run again -> pushed
    _, st, _ = call(base, "/api/settings", "POST", {"push": True})
    assert st["push"] is True and st["push_source"] == "ui"
    _, run2, _ = call(base, "/api/runs", "POST", {"forge": "github", "repo": "o/r", "number": 7})
    assert wait_done(base, run2["id"])["status"] == "pushed"
    assert remote_file(bare) == FIXED

    _, runs, _ = call(base, "/api/runs")
    assert [r["id"] for r in runs["runs"]] == [run2["id"], run["id"]]
    assert call(base, f"/api/runs/{run['id']}", "DELETE")[0] == 200
    assert call(base, f"/api/runs/{run['id']}")[0] == 404


def test_scan_queues_only_labelled_new_prs(server):
    base, eng, *_ = server
    runs = eng.poll_once()
    assert [r.number for r in runs] == [7]
    wait_done(base, runs[0].id)
    assert eng.poll_once() == []                      # same head SHA: not again


def test_bad_input_is_rejected(server):
    base, *_ = server
    assert call(base, "/api/runs", "POST", {"forge": "x", "repo": "o/r", "number": 1})[0] == 400
    assert call(base, "/api/runs", "POST", {"forge": "github", "repo": "../etc", "number": 1})[0] == 400
    assert call(base, "/api/runs", "POST", {"forge": "gitlab", "repo": "g/p", "number": 1})[0] == 400
    assert call(base, "/api/runs/zzz")[0] == 404


def test_runs_survive_restart(server, tmp_path):
    base, eng, forge, _ = server
    _, run, _ = call(base, "/api/runs", "POST", {"forge": "github", "repo": "o/r", "number": 7})
    wait_done(base, run["id"])
    eng2 = Engine(eng.cfg, eng.data_dir, forges=[(forge, ["o/r"])], polling=False)
    assert run["id"] in eng2.runs and eng2.runs[run["id"]].status == "suggested"


class _Tags:
    status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return {"models": [{"name": "m"}, {"name": "qwen3-coder:30b"}, {"name": "llama3.1:8b"}]}


def test_model_picker(server):
    base, eng, forge, _ = server
    with patch("greenlight.service.requests.get", return_value=_Tags()):
        code, d, _ = call(base, "/api/models?refresh=1")
        assert code == 200 and d["model"] == "m" and d["default"] == "m"
        assert d["models"] == ["llama3.1:8b", "m", "qwen3-coder:30b"]

        _, st, _ = call(base, "/api/settings", "POST", {"model": "qwen3-coder:30b"})
        assert st["model"] == "qwen3-coder:30b" and st["model_source"] == "ui"
        assert eng.client.cfg.model == "qwen3-coder:30b"

        # unknown model and junk are refused, the choice stays
        assert call(base, "/api/settings", "POST", {"model": "nope:1b"})[0] == 400
        assert call(base, "/api/settings", "POST", {"model": 5})[0] == 400
        assert call(base, "/api/settings", "POST", {"model": "a b"})[0] == 400
        assert eng.model == "qwen3-coder:30b"

        # a run records the model it used
        _, run, _ = call(base, "/api/runs", "POST", {"forge": "github", "repo": "o/r", "number": 7})
        assert wait_done(base, run["id"])["model"] == "qwen3-coder:30b"

        # survives a restart
        cfg2 = {"ollama": dict(eng.cfg["ollama"], model="m"), "greenlight": eng.cfg["greenlight"]}
        eng2 = Engine(cfg2, eng.data_dir, forges=[(forge, ["o/r"])], polling=False)
        assert eng2.model == "qwen3-coder:30b" and eng2.client.cfg.model == "qwen3-coder:30b"

        # null goes back to the config model and forgets the choice
        _, st, _ = call(base, "/api/settings", "POST", {"model": None})
        assert st["model"] == "m" and st["model_source"] == "config"
        assert not (eng.data_dir / "settings.json").exists()


# ---------- token IP allowlist and token login off with SSO ----------
class _SsoStub:
    """Just enough of the OIDC client for the handler: nobody is signed in through it."""
    cookie = "sso_session"
    issuer = "https://sso.example.test/"

    def user(self, sid):
        return None

    def session(self, sid):
        return None


def _get(base, path, headers=None):
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_token_ip_allowlist(server, monkeypatch):
    base = server[0]
    monkeypatch.delenv("GREENLIGHT_API_ALLOWED_IPS", raising=False)
    assert call(base, "/api/session")[0] == 200  # off by default
    monkeypatch.setenv("GREENLIGHT_API_ALLOWED_IPS", "203.0.113.0/24")  # the test client is 127.0.0.1
    assert call(base, "/api/session")[0] == 401
    monkeypatch.setenv("GREENLIGHT_API_ALLOWED_IPS", "10.0.0.0/8, 127.0.0.1")
    assert call(base, "/api/session")[0] == 200
    monkeypatch.setenv("GREENLIGHT_API_ALLOWED_IPS", "not-an-ip")  # only bad entries: nobody
    assert call(base, "/api/session")[0] == 401
    monkeypatch.setenv("GREENLIGHT_API_ALLOWED_IPS", "203.0.113.0/24")
    code, _, headers = call(base, "/api/login", "POST", {"token": TOKEN}, token=None)
    assert code == 403 and "Set-Cookie" not in headers


def test_token_allowlist_proxy_header(server, monkeypatch):
    base = server[0]
    monkeypatch.setenv("GREENLIGHT_API_ALLOWED_IPS", "198.51.100.7")
    monkeypatch.setenv("GREENLIGHT_TRUST_PROXY", "1")

    def get(xff):
        return _get(base, "/api/session", {"Authorization": f"Bearer {TOKEN}", "X-Forwarded-For": xff})[0]
    assert get("1.2.3.4, 198.51.100.7") == 200  # last entry = added by the proxy
    assert get("198.51.100.7, 1.2.3.4") == 401  # forged first entry
    monkeypatch.delenv("GREENLIGHT_TRUST_PROXY")
    assert get("1.2.3.4, 198.51.100.7") == 401  # header ignored without the option


def test_web_token_login_is_off_with_sso(server):
    _, eng, _, _ = server
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(eng, TOKEN, _SsoStub()))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert json.loads(_get(base, "/api/login-info")[1]) == {"sso": True, "sso_url": "/auth/login"}
        code, _, headers = call(base, "/api/login", "POST", {"token": TOKEN}, token=None)
        assert code == 403 and "Set-Cookie" not in headers
        assert _get(base, f"/?token={TOKEN}")[0] == 403
        # a cookie from before is not accepted any more, the Bearer header for scripts is
        assert call(base, "/api/session", token=TOKEN)[0] == 401
        assert _get(base, "/api/session", {"Authorization": f"Bearer {TOKEN}"})[0] == 200
    finally:
        httpd.shutdown()
        httpd.server_close()
