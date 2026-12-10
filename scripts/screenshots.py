#!/usr/bin/env python3
"""Regenerate docs/assets/web-ui.png and docs/assets/web-ui-log.png.

Runs the real engine and web UI with the fake forge and fake LLM from the tests, on
made-up repositories (acme/api, acme/charts), and photographs it with Playwright.
Nothing touches GitHub, GitLab, your network or a real model.

    pip install playwright && playwright install chromium
    python3 scripts/screenshots.py [--chrome PATH]
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from test_greenlight import FakeForge, fake_llm, make_pr

from greenlight.service import Engine
from greenlight.web import make_handler

OUT = ROOT / "docs" / "assets"
TOKEN = "screenshot-token-0123456789"
# Made-up names only: never use real project, host or company names here.
API, CHARTS = "acme/api", "acme/charts"


def prs(repo: str):
    if repo == API:
        return [make_pr(repo=API, number=7, title="Add CSV export", head_branch="feature",
                        clone_url=f"https://github.com/{API}.git"),
                make_pr(repo=API, number=9, title="Bump ruff to 0.9", head_branch="renovate/ruff",
                        labels=["dependencies"]),
                make_pr(repo=API, number=11, title="Fix typo in CLI help", head_branch="patch-1",
                        is_fork=True)]
    return [make_pr(repo=CHARTS, number=3, title="Chart: add PodDisruptionBudget",
                    head_branch="feature", labels=[])]


class DemoForge(FakeForge):
    def list_open_prs(self, repo):
        return prs(repo)

    def get_pr(self, repo, number):
        return next(p for p in prs(repo) if p.number == number)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", help="Chromium/Chrome binary (default: Playwright's)")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright

    tmp = Path(tempfile.mkdtemp(prefix="gl-demo-"))
    bare = _remote(tmp)
    cfg = {"ollama": {"endpoints": [{"host": "http://127.0.0.1:9", "name": "gpu"}],
                      "model": "qwen2.5-coder:32b", "heartbeat_interval_seconds": 0,
                      "servers": {"v620": "http://127.0.0.1:9", "nvidia": "http://127.0.0.1:8"}},
           "greenlight": {"push": False, "forges": [{"type": "github", "repos": [API, CHARTS]}]}}
    llm = patch("greenlight.ollama_client.requests.post", side_effect=fake_llm())
    llm.start()
    eng = Engine(cfg, tmp / "data", forges=[(DemoForge(bare), [API, CHARTS])], polling=False).start()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(eng, TOKEN))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    run = eng.enqueue(prs(API)[0])
    for _ in range(100):
        if eng.runs[run.id].summary().get("status") not in ("queued", "running"):
            break
        time.sleep(0.1)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=a.chrome) if a.chrome else p.chromium.launch()
            pg = browser.new_page(viewport={"width": 1400, "height": 950}, device_scale_factor=1)
            pg.goto(f"{base}/?token={TOKEN}")
            pg.wait_for_selector("text=Add CSV export")
            pg.locator("tr", has_text="Add CSV export").first.click()
            pg.wait_for_selector("text=Run again")
            time.sleep(0.5)
            pg.screenshot(path=str(OUT / "web-ui.png"))
            pg.get_by_text("Log (", exact=False).first.click()
            time.sleep(0.5)
            pg.screenshot(path=str(OUT / "web-ui-log.png"))
            browser.close()
            print("  docs/assets/web-ui.png\n  docs/assets/web-ui-log.png")
    finally:
        httpd.shutdown()
        eng.stop.set()
        llm.stop()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def _remote(tmp: Path) -> Path:
    # pytest fixtures can't be called directly; same steps as tests/test_greenlight.py::remote
    import subprocess

    from test_greenlight import BROKEN
    bare, work = tmp / "remote.git", tmp / "seed"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(work)], check=True, capture_output=True)
    g = ["git", "-C", str(work), "-c", "user.name=Example", "-c", "user.email=dev@example.org"]
    (work / "app.py").write_text(BROKEN)
    (work / "README.md").write_text("hi\n")
    for cmd in (["checkout", "-b", "feature"], ["add", "."], ["commit", "-m", "add app"],
                ["push", "origin", "feature"]):
        subprocess.run(g + cmd, check=True, capture_output=True)
    return bare


if __name__ == "__main__":
    sys.exit(main())
