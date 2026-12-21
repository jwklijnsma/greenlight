"""`greenlight serve`: the web UI. See open PRs, fix one, watch runs, read diffs and logs.

Standard library only; the UI in static/ is plain HTML/JS/CSS (no build step).

* Locked down by default, like fixplan, ansreview and helmreview: every API call needs the
  access token. It is printed as a link (`/?token=...`), which swaps it for an HttpOnly,
  SameSite=Strict cookie. Scripts can send `Authorization: Bearer <token>` instead.
* Every POST/DELETE from a browser needs the `X-Greenlight: 1` header, which another web
  page cannot send without a CORS preflight that this server never allows (CSRF).
* Runs go through the Engine's single worker (one GPU), the same as the daemon.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import re
import secrets
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from . import __version__
from .forge import scrub
from . import netacl
from .oidc import OIDC, OIDCError
from .service import Engine

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"/": ("index.html", "text/html; charset=utf-8"),
                "/index.html": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                "/app.css": ("app.css", "text/css; charset=utf-8"),
                "/favicon.svg": ("favicon.svg", "image/svg+xml")}
COOKIE = "greenlight_token"
CSRF_HEADER = "X-Greenlight"
RUN_ID = re.compile(r"^[a-f0-9]{16}$")
REPO = re.compile(r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)+$")
PLACEHOLDER_TOKENS = {"change-me", "changeme", "change_me", "secret", "token"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
       "form-action 'self'")


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def make_handler(eng: Engine, token: str | None, oidc: OIDC | None = None):
    def check(candidate: str | None) -> bool:
        if token is None:
            return True
        return bool(candidate) and hmac.compare_digest(candidate.encode(), token.encode())

    class Handler(BaseHTTPRequestHandler):
        server_version = f"greenlight/{__version__}"

        def log_message(self, fmt, *args):
            if os.environ.get("GREENLIGHT_ACCESS_LOG"):
                super().log_message(fmt, *args)

        # -- responses ---------------------------------------------------------
        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code: int, data, extra: dict | None = None):
            self._send(code, json.dumps(data, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8", extra)

        # -- auth --------------------------------------------------------------
        def _token(self) -> str | None:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                return auth[7:].strip()
            if self._sso_on():  # the cookie belongs to the token login of the web page, which is off with SSO
                return None
            jar = cookies.SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", ""))
            except cookies.CookieError:
                return None
            return jar[COOKIE].value if COOKIE in jar else None

        def _sso_on(self) -> bool:
            """Single sign-on (OIDC) is set up: the web page then offers only SSO; scripts keep `Authorization: Bearer`."""
            return oidc is not None

        def _token_ok(self, candidate: str | None) -> bool:
            """The token is right and (when GREENLIGHT_API_ALLOWED_IPS is set) the request comes from a listed address."""
            if not check(candidate):
                return False
            if token is None:
                return True
            return netacl.ip_allowed(netacl.client_ip(self.client_address[0], self.headers))

        def _web_token_login(self, candidate: str | None):
            """The token login of the web page (token in the URL or the login form). Off while single sign-on is on."""
            if self._sso_on():
                raise ApiError(403, "token login is off while single sign-on is on (scripts: Authorization: Bearer)")
            if not check(candidate):
                time.sleep(0.5)
                raise ApiError(401, "wrong access token")
            if not self._token_ok(candidate):
                raise ApiError(403, "the access token may not be used from your IP address")

        def _cookie(self, tok: str) -> str:
            return f"{COOKIE}={tok}; Path=/; HttpOnly; SameSite=Strict"

        # -- single sign-on (optional OIDC, see oidc.py) ------------------------
        def _sid(self) -> str | None:
            if oidc is None:
                return None
            jar = cookies.SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", ""))
            except cookies.CookieError:
                return None
            return jar[oidc.cookie].value if oidc.cookie in jar else None

        def _signed_in(self) -> bool:
            if oidc is not None and oidc.user(self._sid()):
                return True
            if oidc is not None and token is None:
                return False        # SSO only: no token to fall back on
            return self._token_ok(self._token())

        def _auth_route(self, path: str, qs: dict):
            if oidc is None:
                raise ApiError(404, "single sign-on is not configured")
            try:
                if path == "/auth/login":
                    nxt = (qs.get("next") or ["/"])[0]
                    return self._send(302, b"", "text/plain", {"Location": oidc.login_url(nxt)})
                if path == "/auth/callback":
                    sid, nxt = oidc.callback({k: v[0] for k, v in qs.items()})
                    return self._send(302, b"", "text/plain",
                                      {"Location": nxt, "Set-Cookie": oidc.cookie_header(sid)})
                where = oidc.logout(self._sid())
                return self._send(302, b"", "text/plain",
                                  {"Location": where, "Set-Cookie": oidc.cookie_header("", 0)})
            except OIDCError as exc:
                return self._send(403, f"login failed: {exc}\n".encode(), "text/plain; charset=utf-8")
            except (requests.RequestException, ValueError, KeyError):   # provider down or garbage
                return self._send(502, b"login failed: the identity provider did not answer\n",
                                  "text/plain; charset=utf-8")

        def _body(self) -> dict:
            if "application/json" not in self.headers.get("Content-Type", ""):
                raise ApiError(415, "send JSON")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if length < 0 or length > 65536:
                raise ApiError(413, "request too large")
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
            except ValueError as exc:
                raise ApiError(400, "bad JSON") from exc
            if not isinstance(data, dict):
                raise ApiError(400, "expected a JSON object")
            return data

        # -- routing -----------------------------------------------------------
        def do_HEAD(self):
            self._route("GET")

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_DELETE(self):
            self._route("DELETE")

        def _route(self, method: str):
            url = urlparse(self.path)
            path, qs = url.path, parse_qs(url.query)
            try:
                if method == "GET" and path in ("/auth/login", "/auth/callback", "/auth/logout"):
                    return self._auth_route(path, qs)
                if method == "GET" and path in STATIC_FILES:
                    return self._static(path, qs)
                if path == "/healthz":
                    return self._json(200, {"ok": True, "version": __version__})
                if not path.startswith("/api/"):
                    raise ApiError(404, "not found")
                if method != "GET" and not (self.headers.get(CSRF_HEADER) == "1"
                                            or self.headers.get("Authorization", "").startswith("Bearer ")):
                    raise ApiError(403, f"missing {CSRF_HEADER} header")
                if path == "/api/login" and method == "POST":
                    return self._login()
                if path == "/api/login-info" and method == "GET":
                    return self._json(200, {"sso": self._sso_on(),
                                            "sso_url": "/auth/login" if self._sso_on() else None})
                if not self._signed_in():
                    raise ApiError(401, "access token required")
                return self._api(method, path, qs)
            except ApiError as exc:
                self._json(exc.status, {"error": str(exc)})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # noqa: BLE001 -- never leak a traceback to the browser
                self._json(500, {"error": scrub(f"{exc.__class__.__name__}: {exc}")[:300]})

        def _static(self, path: str, qs: dict):
            name, ctype = STATIC_FILES[path]
            tok = (qs.get("token") or [None])[0]
            if (path in ("/", "/index.html") and oidc is not None and not tok
                    and "local" not in qs and not self._signed_in()):
                return self._send(302, b"", "text/plain", {"Location": "/auth/login"})
            if path in ("/", "/index.html") and tok:
                self._web_token_login(tok)
                return self._send(302, b"", "text/plain",
                                  {"Location": "/", "Set-Cookie": self._cookie(tok)})
            f = STATIC_DIR / name
            if not f.is_file():
                raise ApiError(404, "web UI files missing")
            extra = {"Content-Security-Policy": CSP} if name == "index.html" else {}
            self._send(200, f.read_bytes(), ctype, extra)

        def _login(self):
            tok = str(self._body().get("token") or "").strip()
            self._web_token_login(tok)
            extra = {"Set-Cookie": self._cookie(tok)} if token else {}
            self._json(200, {"ok": True}, extra)

        # -- api ---------------------------------------------------------------
        def _api(self, method: str, path: str, qs: dict):
            parts = path.strip("/").split("/")[1:]       # drop "api"
            if parts == ["session"] and method == "GET":
                return self._json(200, {"ok": True, "auth": token is not None})
            if parts == ["status"] and method == "GET":
                return self._json(200, eng.status())
            if parts == ["prs"] and method == "GET":
                refresh = (qs.get("refresh") or ["0"])[0] == "1"
                return self._json(200, {"repos": eng.open_prs(refresh=refresh)})
            if parts == ["runs"] and method == "GET":
                return self._json(200, {"runs": eng.list_runs()})
            if parts == ["runs"] and method == "POST":
                return self._new_run()
            if len(parts) == 2 and parts[0] == "runs":
                rid = parts[1]
                if not RUN_ID.match(rid) or rid not in eng.runs:
                    raise ApiError(404, "no such run")
                if method == "GET":
                    run = eng.runs[rid]
                    d = run.summary()
                    d.update(files=run.files, unfixable=run.unfixable, comment=run.comment,
                             log=run.log, position=eng.queued_position(rid))
                    return self._json(200, d)
                if method == "DELETE":
                    try:
                        eng.delete(rid)
                    except ValueError as e:
                        raise ApiError(409, str(e)) from e
                    return self._json(200, {"ok": True})
            if parts == ["models"] and method == "GET":
                refresh = (qs.get("refresh") or ["0"])[0] == "1"
                return self._json(200, {"model": eng.model, "default": eng.model_default,
                                        "models": eng.available_models(refresh=refresh)})
            if parts == ["scan"] and method == "POST":
                eng.scan_now()
                return self._json(202, {"ok": True})
            if parts == ["settings"] and method == "POST":
                body = self._body()
                if "polling" in body:
                    eng.set_polling(bool(body["polling"]))
                if "push" in body:
                    v = body["push"]
                    eng.push_override = None if v is None else bool(v)
                if "server" in body:
                    v = body["server"]
                    if v is not None and not isinstance(v, str):
                        raise ApiError(400, "server must be a string or null")
                    try:
                        eng.set_server(v)
                    except ValueError as e:
                        raise ApiError(400, str(e)) from e
                if "model" in body:
                    v = body["model"]
                    if v is not None and not isinstance(v, str):
                        raise ApiError(400, "model must be a string or null")
                    try:
                        eng.set_model(v)
                    except ValueError as e:
                        raise ApiError(400, str(e)) from e
                return self._json(200, eng.status())
            raise ApiError(404, "not found")

        def _new_run(self):
            b = self._body()
            kind = b.get("forge")
            repo = str(b.get("repo") or "").strip()
            try:
                number = int(b.get("number"))
            except (TypeError, ValueError) as e:
                raise ApiError(400, "number must be a PR/MR number") from e
            if kind not in ("github", "gitlab"):
                raise ApiError(400, "forge must be github or gitlab")
            if not REPO.match(repo) or any(seg in (".", "..") for seg in repo.split("/")):
                raise ApiError(400, "repo must look like owner/name or group/project")
            push = b.get("push")
            try:
                run = eng.enqueue_ref(kind, repo, number, push=None if push is None else bool(push))
            except LookupError as e:
                raise ApiError(400, str(e)) from e
            except Exception as e:
                raise ApiError(502, scrub(f"could not load {kind}:{repo}#{number}: {e}")[:300]) from e
            return self._json(201, run.summary())

    return Handler


def serve(eng: Engine, bind: str = "127.0.0.1", port: int = 8767, token: str = "",
          no_auth: bool = False, open_browser: bool = False) -> int:
    if no_auth:
        tok = None
        if not _is_loopback(bind):
            print(f"warning: --no-token on {bind}: anyone who can reach this port can use it. "
                  "Only do this behind a proxy that authenticates.")
    else:
        tok = token or os.environ.get("GREENLIGHT_WEB_TOKEN") or secrets.token_urlsafe(24)
        if tok.strip().lower() in PLACEHOLDER_TOKENS:
            print(f"error: the access token is still the example value '{tok}'; set your own "
                  "(openssl rand -hex 24).")
            return 2
    try:
        oidc = OIDC.from_env("GREENLIGHT", "greenlight_session")
    except (OIDCError, OSError) as exc:
        print(f"error: single sign-on: {exc}")
        return 2
    eng.start()
    httpd = ThreadingHTTPServer((bind, port), make_handler(eng, tok, oidc))
    httpd.daemon_threads = True
    host = "localhost" if _is_loopback(bind) or bind in ("0.0.0.0", "::") else bind
    url = f"http://{host}:{httpd.server_address[1]}/"
    print(f"greenlight {__version__} web UI (model {eng.cfg['ollama']['model']}, push={eng.push}, "
          f"polling={'on' if eng.polling else 'paused'})")
    if oidc:
        print(f"  single sign-on: {oidc.issuer} (login at {oidc.public_url}/auth/login)")
    if not eng.forges:
        print("  note: no forge with a token -- set greenlight.forges and GITHUB_TOKEN/GITLAB_TOKEN")
    if tok and not (token or os.environ.get("GREENLIGHT_WEB_TOKEN")):
        print("  access token (new on every start; set GREENLIGHT_WEB_TOKEN to keep one):")
    print(f"  open: {url}?token={tok}" if tok else f"  open: {url}", flush=True)
    if open_browser:
        import webbrowser
        webbrowser.open(f"{url}?token={tok}" if tok else url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        eng.stop.set()
        httpd.server_close()
    return 0
