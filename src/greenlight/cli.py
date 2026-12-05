"""greenlight: turn red PRs green with your own LLM.

  greenlight serve                     web UI + poller (the usual way to run it)
  greenlight daemon                    poller only, no UI
  greenlight once [--force]            one pass over all configured repos
  greenlight pr --forge github --repo owner/name --number 12
  greenlight doctor                    check config, tokens and the LLM servers

Tokens come from the environment (GITHUB_TOKEN / GITLAB_TOKEN by default, see token_env in
config.yaml), never from the config file itself.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from . import __version__
from .config import data_dir, load_config
from .forge import scrub
from .service import Engine

logger = logging.getLogger("greenlight")


def _engine(args, cfg, polling=False) -> Engine:
    eng = Engine(cfg, data_dir(args.data), polling=polling)
    if args.push is not None:
        eng.push_override = args.push
    if args.no_comment:
        eng.settings["comment"] = False
    if args.include_risky:
        eng.settings["include_risky"] = True
    return eng


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="greenlight",
                                 description="Fix open GitHub PRs / GitLab MRs with your own LLM.")
    ap.add_argument("--version", action="version", version=f"greenlight {__version__}")
    ap.add_argument("--config", help="config file (default: $GREENLIGHT_CONFIG, ./config.yaml, "
                                     "~/.config/greenlight/config.yaml, /etc/greenlight/config.yaml)")
    ap.add_argument("--data", help="data dir for runs and state (default ~/.cache/greenlight)")
    ap.add_argument("--server", metavar="NAME",
                    help="named Ollama server from ollama.servers / OLLAMA_SERVERS, e.g. amd or nvidia")
    ap.add_argument("--push", action="store_true", default=None, help="commit and push verified fixes")
    ap.add_argument("--no-push", dest="push", action="store_false", help="only comment the diff")
    ap.add_argument("--no-comment", action="store_true", help="don't post/update the PR comment")
    ap.add_argument("--include-risky", action="store_true",
                    help="also attempt issues CodeReviewer marks not auto-fixable")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="web UI plus the poller")
    s.add_argument("--bind", default="127.0.0.1", help="address (default 127.0.0.1)")
    s.add_argument("--port", type=int, default=8767, help="port (default 8767)")
    s.add_argument("--token", default="",
                   help="access token (default $GREENLIGHT_WEB_TOKEN, else a new random one per start)")
    s.add_argument("--no-token", action="store_true",
                   help="no access token (only on localhost or behind a proxy that authenticates)")
    s.add_argument("--no-poll", action="store_true", help="start with polling paused")
    s.add_argument("--open", action="store_true", help="open the browser")

    d = sub.add_parser("daemon", help="poll forever, no UI")
    d.add_argument("--interval", type=int, help="seconds between passes")

    o = sub.add_parser("once", help="one pass over all configured repos")
    o.add_argument("--force", action="store_true", help="re-run PRs already handled at this SHA")

    one = sub.add_parser("pr", help="fix one PR/MR now (ignores label and state)")
    one.add_argument("--forge", choices=["github", "gitlab"], required=True)
    one.add_argument("--repo", required=True, help="owner/name or group/project")
    one.add_argument("--number", type=int, required=True, help="PR number / MR iid")

    sub.add_parser("doctor", help="check config, tokens and LLM servers")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    try:
        cfg = load_config(args.config)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    oc = cfg["ollama"]
    if oc.get("server_error"):
        logger.warning("%s; using ollama.endpoints", oc.pop("server_error"))
    if args.server:
        if args.server not in oc.get("servers", {}):
            print(f"error: unknown Ollama server '{args.server}' (known: "
                  f"{', '.join(sorted(oc.get('servers', {}))) or 'none configured'})", file=sys.stderr)
            return 2
        oc["server"] = args.server
        oc["endpoints"] = [{"host": oc["servers"][args.server], "name": args.server}]

    if args.cmd == "doctor":
        return doctor(args, cfg)

    eng = _engine(args, cfg, polling=args.cmd in ("serve", "daemon") and not getattr(args, "no_poll", False))
    if not eng.forges and args.cmd != "serve":
        logger.error("No usable forges -- configure greenlight.forges and export the token env vars.")
        return 2

    if args.cmd == "serve":
        from .web import serve
        return serve(eng, bind=args.bind, port=args.port, token=args.token,
                     no_auth=args.no_token, open_browser=args.open)

    if args.cmd == "pr":
        try:
            run = eng.enqueue_ref(args.forge, args.repo, args.number, trigger="cli")
        except Exception as e:  # noqa: BLE001
            logger.error("%s", scrub(str(e)))
            return 1
        eng.execute(run)
        _print_run(run)
        return 1 if run.status == "error" else 0

    if args.cmd == "once":
        if args.force:
            eng.state.data.clear()
        runs = eng.poll_once()
        for run in runs:
            eng.execute(run)
            _print_run(run)
        logger.info("pass done: %d PR(s) handled", len(runs))
        return 1 if any(r.status == "error" for r in runs) else 0

    # daemon
    if args.interval:
        eng.interval = args.interval
    eng.start()
    logger.info("greenlight %s daemon: polling every %ds (push=%s)", __version__, eng.interval, eng.push)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        eng.stop.set()
    return 0


def _print_run(run) -> None:
    print(f"{run.key}: {run.status} -- {run.detail}")
    for f in run.files:
        mark = "fixed" if f.get("fixed") else f.get("reason", "")
        print(f"  {f['file']}: {len(f.get('issues', []))} issue(s), {mark}")


def doctor(args, cfg) -> int:
    from .config import greenlight_settings
    from .service import build_forges

    ok = True
    print(f"greenlight {__version__}")
    print(f"  config: {cfg.get('_path') or '(none -- environment only)'}")
    s = greenlight_settings(cfg)
    print(f"  model:  {cfg['ollama']['model']} ({cfg['ollama'].get('backend', 'ollama')})")
    print(f"  push:   {s['push']}   label: '{s['trigger_label']}'   interval: {s['interval_seconds']}s")
    eng = Engine(cfg, data_dir(args.data), forges=[], polling=False)
    for e in eng.llm_status(max_age=0):
        state = "ok" if e["ok"] else f"UNREACHABLE ({e['error']})"
        model = "" if not e["ok"] else ("  model present" if e["model_available"] else "  MODEL MISSING")
        print(f"  llm {e['name'] or e['host']}: {e['host']} {state}{model}")
        ok &= bool(e["ok"])
    forges = build_forges(s)
    if not s["forges"]:
        print("  forges: none configured")
        ok = False
    for forge, repos in forges:
        for repo in repos:
            try:
                n = len(forge.list_open_prs(repo))
                print(f"  {forge.kind}:{repo}: ok, {n} open PR(s)")
            except Exception as e:  # noqa: BLE001
                print(f"  {forge.kind}:{repo}: FAILED {scrub(str(e))[:200]}")
                ok = False
    if len(forges) < len(s["forges"]):
        print("  some forges were skipped: their token env var is not set")
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
