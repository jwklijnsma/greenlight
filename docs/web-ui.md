# Web UI

`greenlight serve` starts the web UI and the poller in one process (port 8767).

![greenlight web UI](assets/web-ui.png)

| Area | What it does |
|---|---|
| **Top bar** | AI server switch (only with `OLLAMA_SERVERS` / `ollama.servers`: e.g. **AMD / NVIDIA**, each with a status dot; the next runs use the one you pick and the choice survives a restart), model picker (every model your Ollama endpoints or LiteLLM gateway offer; the choice applies to the next runs and survives a restart, "(config)" marks the configured default, "↻ reload list" re-reads the endpoints) and every LLM endpoint (green: up and model pulled, amber: up but model missing, red: down). **Polling / Paused** switches automatic scans; **Comment only / Push** switches what a run does (until restart — config is the default); **Scan now** checks all repos right away. |
| **Open pull requests** | Every open PR/MR of the configured repos with its labels, branch and last run. Shows why a PR would be skipped (no label, fork). **Fix** runs it now and comments the diff; **Fix + push** runs it and pushes (never offered on forks). The form at the bottom fixes any PR by number. |
| **Runs** | History of every run (newest 200 are kept), with status, trigger (`poll`, `manual`, `cli`) and result. Click one for details. |
| **Run details** | **Files**: per file the issues by source (`review`, `ci`, `static`), whether it was fixed or why not, and the verified diff. **Comment**: the exact text posted on the PR. **Log**: what happened, including LLM calls and the Verifier verdict. **Run again** / **Delete**. |

![run log](assets/web-ui-log.png)

## Access

Locked down by default, like fixplan, ansreview and helmreview:

* The server prints a link with `?token=…`; opening it swaps the token for an HttpOnly,
  SameSite=Strict cookie and removes it from the address bar. Or paste the token on the
  sign-in page.
* Set `GREENLIGHT_WEB_TOKEN` (or `--token`) to keep the same token across restarts;
  otherwise a new one is made on every start.
* Scripts use `Authorization: Bearer <token>`.
* Every change (POST/DELETE) from a browser needs the `X-Greenlight: 1` header, which another
  site can't send — no CSRF.
* It binds to `127.0.0.1` by default. For another machine put a TLS proxy in front (or use an
  SSH tunnel). `--no-token` is only for localhost or behind a proxy that authenticates.

## API

| Method | Path | |
|---|---|---|
| GET | `/healthz` | liveness, no token |
| GET | `/api/status` | version, model, endpoints, push/polling, forges |
| GET | `/api/prs[?refresh=1]` | open PRs per repo (cached 60 s) |
| GET | `/api/runs` | run summaries, newest first |
| GET | `/api/runs/<id>` | one run: files, issues, diffs, comment, log |
| POST | `/api/runs` | `{"forge":"github","repo":"o/r","number":12,"push":false}` |
| DELETE | `/api/runs/<id>` | delete a finished run |
| POST | `/api/scan` | scan all repos now |
| GET | `/api/models[?refresh=1]` | current model, config default, every model on the endpoints |
| POST | `/api/settings` | `{"polling":true}` / `{"push":true}` / `{"model":"qwen3-coder:30b"}` (`null` = back to config) |

```bash
curl -H "Authorization: Bearer $GREENLIGHT_WEB_TOKEN" -H "Content-Type: application/json" \
  -d '{"forge":"github","repo":"jwklijnsma/fixplan","number":12}' http://localhost:8767/api/runs
```

### Token login off with single sign-on
While single sign-on (OIDC) is on, the login page shows only the SSO button: the token box, the `?token=` link and the
token cookie are off. Scripts and CI keep working with `Authorization: Bearer <token>`.

### Limit where the token works
| Variable | Default | Meaning |
|---|---|---|
| `GREENLIGHT_API_ALLOWED_IPS` | *(empty: any address)* | Comma-separated IPs/CIDRs, e.g. `192.168.1.10, 10.0.0.0/8`. When set, a request that authenticates with the token from any other address is refused. An entry that is not an address or network is ignored and logged; a list with only such entries lets nobody in. A single sign-on session is not checked. |
| `GREENLIGHT_TRUST_PROXY` | `0` | `1` behind a reverse proxy: the client address is then the **last** `X-Forwarded-For` entry (the one your proxy added). Only set it when every request passes through such a proxy. |
