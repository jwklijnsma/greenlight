"""The engine behind `greenlight daemon` and `greenlight serve`.

* One worker thread handles runs one at a time (one GPU), from a queue.
* An optional poller thread looks at every configured repo every `interval_seconds` and
  queues each open PR that has the trigger label and a head SHA not handled yet.
* Every run is kept as JSON in <data dir>/runs/<id>.json (the newest KEEP_RUNS), with
  its log, per-file outcome, diffs and the comment text, so the web UI can show it.
"""

from __future__ import annotations

import json
import logging
import queue
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import requests

from . import __version__
from .code_fixer import CodeFixer
from .code_reviewer import CodeReviewer
from .config import greenlight_settings
from .forge import Forge, GitHubForge, GitLabForge, PullRequest, scrub
from .llm import build_client
from .ollama_client import OllamaEndpoint
from .servers import status as servers_status
from .pr_fixer import PRFixOptions, PRResult, fix_pr, render_comment

logger = logging.getLogger("greenlight")

KEEP_RUNS = 200
MAX_LOG = 500
PR_CACHE_SECONDS = 60
FINAL = ("pushed", "suggested", "nothing-to-fix", "skipped", "error", "cancelled")
MODEL_NAME_MAX = 200


# --------------------------------------------------------------------------- #
# forges and state
# --------------------------------------------------------------------------- #

def build_forges(settings: dict, env=None) -> list[tuple[Forge, list[str]]]:
    """Returns (forge client, repos to watch) per configured forge with a token."""
    import os
    env = os.environ if env is None else env
    out = []
    for f in settings["forges"]:
        kind = f.get("type")
        token_env = f.get("token_env") or ("GITHUB_TOKEN" if kind == "github" else "GITLAB_TOKEN")
        token = env.get(token_env, "")
        if not token:
            logger.warning("%s: $%s not set -- skipping this forge", kind, token_env)
            continue
        if kind == "github":
            forge = GitHubForge(token, api_url=f.get("api_url", "https://api.github.com"))
            repos = f.get("repos", [])
        elif kind == "gitlab":
            forge = GitLabForge(token, url=f.get("url", "https://gitlab.com"))
            repos = f.get("projects", []) or f.get("repos", [])
        else:
            raise ValueError(f"greenlight.forges[].type must be 'github' or 'gitlab', got {kind!r}")
        out.append((forge, repos))
    return out


class State:
    """Remembers the last head SHA handled per PR, so a PR is only re-run on a new push."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        try:
            self.data = json.loads(path.read_text())
        except (OSError, ValueError):
            self.data = {}

    def seen(self, pr: PullRequest) -> bool:
        return self.data.get(pr.key) == pr.head_sha

    def mark(self, pr: PullRequest):
        with self.lock:
            self.data[pr.key] = pr.head_sha
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True))
            tmp.replace(self.path)


def wants(pr: PullRequest, settings: dict) -> str | None:
    """Returns a reason to skip, or None if the PR should be processed."""
    label = settings["trigger_label"]
    if label and label not in pr.labels:
        return f"no '{label}' label"
    if pr.is_fork and settings["skip_forks"]:
        return "fork PR (skip_forks)"
    return None


# --------------------------------------------------------------------------- #
# runs
# --------------------------------------------------------------------------- #

@dataclass
class Run:
    id: str
    key: str
    forge: str
    repo: str
    number: int
    title: str = ""
    web_url: str = ""
    head_sha: str = ""
    trigger: str = "manual"            # manual | poll | cli
    push: bool = False
    model: str = ""                    # the LLM model this run used
    server: str = ""                   # the named Ollama server it ran on ("" = endpoints)
    status: str = "queued"             # queued, running, + FINAL
    detail: str = ""
    created: float = field(default_factory=time.time)
    started: float | None = None
    ended: float | None = None
    files: list = field(default_factory=list)
    unfixable: list = field(default_factory=list)
    comment: str = ""
    log: list = field(default_factory=list)

    def summary(self) -> dict:
        d = asdict(self)
        for k in ("files", "log", "comment"):
            d.pop(k)
        d["fixed"] = sum(1 for f in self.files if f.get("fixed"))
        d["issues"] = sum(len(f.get("issues", [])) for f in self.files)
        d["seconds"] = round(((self.ended or time.time()) - self.started), 1) if self.started else 0
        return d


class _RunLog(logging.Handler):
    """Copies log records from the worker thread into the running Run."""

    def __init__(self, run: Run, thread_id: int):
        super().__init__(logging.INFO)
        self.run, self.thread_id = run, thread_id

    def emit(self, record):
        if record.thread != self.thread_id:
            return
        stamp = time.strftime("%H:%M:%S", time.localtime(record.created))
        self.run.log.append(f"{stamp} {record.levelname.lower():7} {scrub(record.getMessage())}")
        del self.run.log[:-MAX_LOG]


# --------------------------------------------------------------------------- #
# engine
# --------------------------------------------------------------------------- #

class Engine:
    def __init__(self, cfg: dict, data_dir: Path, forges: list[tuple[Forge, list[str]]] | None = None,
                 polling: bool = True, client=None):
        self.cfg = cfg
        self.settings = greenlight_settings(cfg)
        self.data_dir = Path(data_dir)
        self.runs_dir = self.data_dir / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.work_dir = Path(self.settings["work_dir"] or self.data_dir / "work")
        self.state = State(Path(self.settings["state_file"] or self.data_dir / "state.json"))
        self.forges = build_forges(self.settings) if forges is None else forges
        self.client = client or build_client(cfg)
        self.reviewer, self.fixer = CodeReviewer(self.client), CodeFixer(self.client)
        self.push_default = bool(self.settings["push"])
        self.push_override: bool | None = None
        self.polling = polling
        self.interval = int(self.settings["interval_seconds"])
        self.last_poll: float | None = None
        self.next_poll: float | None = time.time() if polling else None
        self.poll_error = ""
        self.runs: dict[str, Run] = {}
        self.lock = threading.Lock()
        self.queue: queue.Queue[str] = queue.Queue()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self._pr_cache: tuple[float, list] | None = None
        self._models: list[str] = []
        self.model_default = self.cfg["ollama"]["model"]
        self.server_default = self.cfg["ollama"].get("server", "")
        self.server = self.server_default
        self.settings_file = self.data_dir / "settings.json"
        self._load()
        self._load_settings()

    # -- lifecycle -------------------------------------------------------------
    def start(self) -> Engine:
        threading.Thread(target=self._worker, daemon=True, name="greenlight-worker").start()
        threading.Thread(target=self._poller, daemon=True, name="greenlight-poller").start()
        return self

    @property
    def push(self) -> bool:
        return self.push_default if self.push_override is None else self.push_override

    def options(self, push: bool | None = None) -> PRFixOptions:
        s = self.settings
        return PRFixOptions(
            push=self.push if push is None else push, comment=s["comment"], lint=s["lint"],
            include_risky=s["include_risky"], ci_log_tail_lines=s["ci_log_tail_lines"],
            git_author_name=s["git_author_name"], git_author_email=s["git_author_email"])

    def forge(self, kind: str) -> Forge:
        for f, _ in self.forges:
            if f.kind == kind:
                return f
        raise LookupError(f"no {kind} forge configured (or its token is missing)")

    # -- model ---------------------------------------------------------------
    @property
    def model(self) -> str:
        return self.cfg["ollama"]["model"]

    def available_models(self, refresh: bool = False) -> list[str]:
        """Every model the LLM endpoints offer (Ollama: /api/tags, gateway: /v1/models)."""
        self.llm_status(max_age=0 if refresh else 15.0)
        return list(self._models)

    def set_model(self, name: str | None):
        """Switch the model for the next runs. None goes back to the config's model.

        The choice is kept in <data dir>/settings.json, so it survives a restart.
        """
        if name is None or str(name).strip() == "":
            name = self.model_default
        name = str(name).strip()
        if len(name) > MODEL_NAME_MAX or any(c.isspace() for c in name):
            raise ValueError("not a model name")
        known = self.available_models(refresh=True)
        if known and name not in known and f"{name}:latest" not in known and name != self.model_default:
            raise ValueError(f"model {name!r} is not on any LLM endpoint")
        self.cfg["ollama"]["model"] = name
        self.client.cfg.model = name
        self._llm_cache = None
        self._save_settings()
        logger.info("model set to %s", name)

    # -- server (named Ollama server, e.g. amd / nvidia) -------------------------
    @property
    def servers(self) -> dict[str, str]:
        return self.cfg["ollama"].get("servers") or {}

    def set_server(self, name: str | None, save: bool = True):
        """Run the next PRs on another named Ollama server. None goes back to the config's."""
        name = (str(name).strip() if name is not None else "") or self.server_default
        if name not in self.servers:
            raise ValueError(f"unknown server {name!r}" if name else "no servers configured")
        endpoints = [{"host": self.servers[name], "name": name}]
        self.cfg["ollama"]["endpoints"] = endpoints
        if hasattr(self.client, "set_endpoints"):
            self.client.set_endpoints([OllamaEndpoint(host=e["host"], name=e["name"])
                                       for e in endpoints])
        self.server = name
        self._llm_cache = None
        self._models = []
        if save:
            self._save_settings()
        logger.info("server set to %s (%s)", name, self.servers[name])

    def _load_settings(self):
        try:
            data = json.loads(self.settings_file.read_text())
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        srv = data.get("server")
        if isinstance(srv, str) and srv in self.servers:
            self.set_server(srv, save=False)
        m = data.get("model")
        if isinstance(m, str) and m.strip() and len(m) <= MODEL_NAME_MAX:
            self.cfg["ollama"]["model"] = m.strip()
            self.client.cfg.model = m.strip()

    def _save_settings(self):
        data = {} if self.model == self.model_default else {"model": self.model}
        if self.server and self.server != self.server_default:
            data["server"] = self.server
        if not data:
            self.settings_file.unlink(missing_ok=True)
            return
        tmp = self.settings_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(self.settings_file)

    # -- persistence -----------------------------------------------------------
    def _load(self):
        for p in sorted(self.runs_dir.glob("*.json")):
            try:
                run = Run(**json.loads(p.read_text()))
            except (OSError, ValueError, TypeError):
                continue
            if run.status in ("queued", "running"):
                run.status, run.detail = "error", "greenlight restarted while this ran"
            self.runs[run.id] = run

    def _save(self, run: Run):
        p = self.runs_dir / f"{run.id}.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(run), ensure_ascii=False))
        tmp.replace(p)

    def _prune(self):
        done = sorted((r for r in self.runs.values() if r.status in FINAL), key=lambda r: r.created)
        for r in done[: max(0, len(done) - KEEP_RUNS)]:
            self.runs.pop(r.id, None)
            (self.runs_dir / f"{r.id}.json").unlink(missing_ok=True)

    def delete(self, rid: str):
        with self.lock:
            run = self.runs.get(rid)
            if not run:
                raise KeyError(rid)
            if run.status not in FINAL:
                raise ValueError("this run hasn't finished")
            del self.runs[rid]
        (self.runs_dir / f"{rid}.json").unlink(missing_ok=True)

    # -- queueing --------------------------------------------------------------
    def active_keys(self) -> set[str]:
        return {r.key for r in self.runs.values() if r.status in ("queued", "running")}

    def enqueue(self, pr: PullRequest, trigger: str = "manual", push: bool | None = None) -> Run:
        with self.lock:
            for r in self.runs.values():
                if r.key == pr.key and r.status in ("queued", "running"):
                    return r
            run = Run(id=secrets.token_hex(8), key=pr.key, forge=pr.forge, repo=pr.repo,
                      number=pr.number, title=pr.title, web_url=pr.web_url, head_sha=pr.head_sha,
                      trigger=trigger, push=self.push if push is None else bool(push))
            self.runs[run.id] = run
            self._prune()
        self._save(run)
        self.queue.put(run.id)
        return run

    def enqueue_ref(self, kind: str, repo: str, number: int, push: bool | None = None,
                    trigger: str = "manual") -> Run:
        forge = self.forge(kind)
        return self.enqueue(forge.get_pr(repo, number), trigger=trigger, push=push)

    def queued_position(self, rid: str) -> int | None:
        q = [r for r in sorted(self.runs.values(), key=lambda r: r.created) if r.status == "queued"]
        ids = [r.id for r in q]
        return ids.index(rid) + 1 if rid in ids else None

    # -- polling ---------------------------------------------------------------
    def poll_once(self) -> list[Run]:
        """Queues every wanted PR with a new head SHA. Returns the new runs."""
        queued, errors, active = [], [], self.active_keys()
        for forge, repos in self.forges:
            for repo in repos:
                try:
                    prs = forge.list_open_prs(repo)
                except Exception as e:  # noqa: BLE001 -- one bad repo must not stop the rest
                    errors.append(f"{forge.kind}:{repo}: {scrub(str(e))[:200]}")
                    continue
                for pr in prs:
                    if wants(pr, self.settings) or self.state.seen(pr) or pr.key in active:
                        continue
                    queued.append(self.enqueue(pr, trigger="poll"))
        self.last_poll = time.time()
        self.poll_error = "; ".join(errors)
        if errors:
            logger.error("poll: %s", self.poll_error)
        return queued

    def _poller(self):
        while not self.stop.is_set():
            if self.polling and self.next_poll is not None and time.time() >= self.next_poll:
                try:
                    self.poll_once()
                except Exception as e:  # noqa: BLE001
                    self.poll_error = scrub(str(e))[:300]
                self.next_poll = time.time() + self.interval
            self.wake.wait(timeout=1.0)
            self.wake.clear()

    def set_polling(self, on: bool):
        self.polling = on
        self.next_poll = time.time() if on else None
        self.wake.set()

    def scan_now(self):
        self.next_poll = time.time()
        if not self.polling:
            # one-off scan without turning polling on
            threading.Thread(target=self.poll_once, daemon=True).start()
        self.wake.set()

    # -- running ---------------------------------------------------------------
    def _worker(self):
        while not self.stop.is_set():
            try:
                rid = self.queue.get(timeout=0.5)
            except queue.Empty:
                continue
            run = self.runs.get(rid)
            if run and run.status == "queued":
                self.execute(run)

    def execute(self, run: Run) -> Run:
        handler = _RunLog(run, threading.get_ident())
        root = logging.getLogger()
        root.addHandler(handler)
        old_level = root.level
        if root.getEffectiveLevel() > logging.INFO:
            root.setLevel(logging.INFO)     # the run log wants INFO even if nothing set logging up
        run.status, run.started, run.model = "running", time.time(), self.model
        run.server = self.server
        self._save(run)
        logger.info("%s: '%s' @ %s (push=%s, model=%s)", run.key, run.title, run.head_sha[:8],
                    run.push, run.model)
        try:
            forge = self.forge(run.forge)
            pr = forge.get_pr(run.repo, run.number)
            run.title, run.web_url, run.head_sha = pr.title, pr.web_url, pr.head_sha
            result = fix_pr(forge, pr, self.reviewer, self.fixer, self.work_dir, self.options(run.push))
            self._apply(run, result)
            if result.status != "error":
                self.state.mark(pr)
        except Exception as e:  # noqa: BLE001 -- a run must never kill the worker
            run.status, run.detail = "error", scrub(f"{e.__class__.__name__}: {e}")[:500]
        run.ended = time.time()
        logger.info("%s: %s -- %s", run.key, run.status, run.detail)
        root.removeHandler(handler)
        root.setLevel(old_level)
        self._save(run)
        return run

    @staticmethod
    def _apply(run: Run, r: PRResult):
        run.status, run.detail = r.status, r.detail
        run.files = [asdict(f) for f in r.files]
        run.unfixable = list(r.unfixable)
        if r.files or r.unfixable:
            run.comment = render_comment(r)

    # -- views -----------------------------------------------------------------
    def list_runs(self) -> list[dict]:
        rs = sorted(self.runs.values(), key=lambda r: r.created, reverse=True)
        out = []
        for r in rs:
            s = r.summary()
            s["position"] = self.queued_position(r.id) if r.status == "queued" else None
            out.append(s)
        return out

    def open_prs(self, refresh: bool = False) -> list[dict]:
        if self._pr_cache and not refresh and time.time() - self._pr_cache[0] < PR_CACHE_SECONDS:
            items = self._pr_cache[1]
        else:
            items = []
            for forge, repos in self.forges:
                for repo in repos:
                    try:
                        prs = forge.list_open_prs(repo)
                        items.append({"forge": forge.kind, "repo": repo, "error": "",
                                      "prs": prs})
                    except Exception as e:  # noqa: BLE001
                        items.append({"forge": forge.kind, "repo": repo,
                                      "error": scrub(str(e))[:300], "prs": []})
            self._pr_cache = (time.time(), items)
        active = self.active_keys()
        last: dict[str, Run] = {}
        for r in sorted(self.runs.values(), key=lambda r: r.created):
            last[r.key] = r
        out = []
        for it in items:
            prs = []
            for pr in it["prs"]:
                lr = last.get(pr.key)
                prs.append({"number": pr.number, "title": pr.title, "web_url": pr.web_url,
                            "head_branch": pr.head_branch, "head_sha": pr.head_sha,
                            "labels": pr.labels, "is_fork": pr.is_fork, "key": pr.key,
                            "skip": wants(pr, self.settings), "handled": self.state.seen(pr),
                            "active": pr.key in active,
                            "last_run": lr.summary() if lr else None})
            out.append({"forge": it["forge"], "repo": it["repo"], "error": it["error"], "prs": prs})
        return out

    def llm_status(self, max_age: float = 15.0) -> list[dict]:
        cached = getattr(self, "_llm_cache", None)
        if cached and max_age > 0 and time.time() - cached[0] < max_age:
            return cached[1]
        out = self._llm_status()
        self._llm_cache = (time.time(), out)
        return out

    def _llm_status(self) -> list[dict]:
        oc = self.cfg["ollama"]
        backend = oc.get("backend", "ollama")
        out, models = [], []
        for e in oc["endpoints"]:
            host = e["host"].rstrip("/")
            url = f"{host}/api/tags" if backend == "ollama" else f"{host}/v1/models"
            item = {"name": e.get("name", ""), "host": host, "ok": False, "error": "",
                    "model_available": None}
            try:
                headers = {}
                if backend != "ollama" and self.client.cfg.api_key:
                    headers["Authorization"] = f"Bearer {self.client.cfg.api_key}"
                r = requests.get(url, timeout=3, headers=headers)
                r.raise_for_status()
                data = r.json()
                names = [m.get("name") or m.get("model") for m in data.get("models", [])] \
                    if backend == "ollama" else [m.get("id") for m in data.get("data", [])]
                models.extend(n for n in names if n and n not in models)
                want = oc["model"]
                item["ok"] = True
                item["model_available"] = want in names or f"{want}:latest" in names
            except Exception as e2:  # noqa: BLE001
                item["error"] = f"{e2.__class__.__name__}"
            out.append(item)
        self._models = sorted(models, key=str.lower)
        return out

    def status(self) -> dict:
        counts: dict[str, int] = {}
        for r in self.runs.values():
            counts[r.status] = counts.get(r.status, 0) + 1
        return {
            "version": __version__,
            "config": self.cfg.get("_path", ""),
            "model": self.model, "model_default": self.model_default,
            "model_source": "config" if self.model == self.model_default else "ui",
            "backend": self.cfg["ollama"].get("backend", "ollama"),
            "endpoints": self.llm_status(),
            "server": self.server, "server_default": self.server_default,
            "server_source": "ui" if self.server != self.server_default else "config",
            "servers": servers_status(self.servers, self.server,
                                      getattr(getattr(self.client, "cfg", None), "api_key", "")),
            "push": self.push, "push_default": self.push_default,
            "push_source": "config" if self.push_override is None else "ui",
            "polling": self.polling, "interval": self.interval,
            "last_poll": self.last_poll, "next_poll": self.next_poll, "poll_error": self.poll_error,
            "trigger_label": self.settings["trigger_label"],
            "forges": [{"kind": f.kind, "repos": repos} for f, repos in self.forges],
            "configured_forges": [f.get("type") for f in self.settings["forges"]],
            "counts": counts,
        }
