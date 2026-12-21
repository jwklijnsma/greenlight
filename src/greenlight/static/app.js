// greenlight web UI. Plain DOM, no build step. All server text goes in via textContent.

const $root = document.getElementById("root");
const state = { status: null, prs: null, runs: [], models: [], sel: null, run: null, tab: "files", busy: false };
let timer = null;

// ---------------------------------------------------------------- helpers
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat(Infinity)) {
    if (k === null || k === undefined || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
  if (init.method !== "GET") init.headers["X-Greenlight"] = "1";
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const r = await fetch(path, init);
  let data = {};
  try { data = await r.json(); } catch { /* empty */ }
  if (r.status === 401) { const e = new Error("login"); e.login = true; throw e; }
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

function ago(t) {
  if (!t) return "";
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return new Date(t * 1000).toLocaleString();
}
function until(t) {
  if (!t) return "";
  const s = Math.round(t - Date.now() / 1000);
  return s <= 0 ? "now" : s < 60 ? `in ${s}s` : `in ${Math.round(s / 60)}m`;
}
function toast(msg) {
  const t = h("div", { class: "toast" }, msg);
  document.body.append(t);
  setTimeout(() => t.remove(), 3500);
}
const chip = (status) => h("span", { class: `chip ${status}` }, status);

// ---------------------------------------------------------------- data
async function loadAll(refreshPrs = false) {
  try {
    const [st, runs] = await Promise.all([api("/api/status"), api("/api/runs")]);
    state.status = st;
    state.runs = runs.runs;
    if (!state.models.length) state.models = (await api("/api/models").catch(() => ({ models: [] }))).models;
    if (state.prs === null || refreshPrs) {
      state.prs = (await api(`/api/prs${refreshPrs ? "?refresh=1" : ""}`)).repos;
    }
    if (state.sel) state.run = await api(`/api/runs/${state.sel}`).catch(() => null);
    render();
  } catch (e) {
    if (e.login) return renderLogin();
    toast(e.message);
  }
}

function schedule() {
  clearTimeout(timer);
  const active = state.runs.some((r) => r.status === "queued" || r.status === "running");
  timer = setTimeout(async () => { await loadAll(false); schedule(); }, active ? 2000 : 8000);
}

async function act(fn, ok) {
  if (state.busy) return;
  state.busy = true;
  try { await fn(); if (ok) toast(ok); } catch (e) { if (e.login) return renderLogin(); toast(e.message); }
  state.busy = false;
  await loadAll(false);
}

const fix = (forge, repo, number, push) => act(async () => {
  const r = await api("/api/runs", { method: "POST", body: { forge, repo, number, push } });
  select(r.id);
}, `queued ${repo}#${number}${push ? " (push)" : ""}`);

function select(id) {
  state.sel = id;
  state.tab = "files";
  location.hash = id ? `#/run/${id}` : "";
}

// ---------------------------------------------------------------- views
async function renderLogin(msg) {
  clearTimeout(timer);
  // With single sign-on on, the token form is not shown: only the way in through the provider.
  let info = {};
  try { info = await (await fetch("/api/login-info", { credentials: "same-origin" })).json(); } catch (e) { info = {}; }
  const input = h("input", { type: "password", placeholder: "access token", autocomplete: "current-password" });
  const form = info.sso
    ? h("a", { class: "primary btn", href: info.sso_url || "/auth/login" }, "Sign in with single sign-on")
    : h("form", { onsubmit: async (ev) => {
      ev.preventDefault();
      try { await api("/api/login", { method: "POST", body: { token: input.value } }); boot(); }
      catch (e) { renderLogin(e.message === "login" ? "wrong access token" : e.message); }
    } }, input, h("button", { class: "primary", type: "submit" }, "Sign in"));
  $root.replaceChildren(h("div", { class: "card login" },
    h("h1", {}, h("img", { src: "/favicon.svg", width: 22, height: 22, alt: "" }), "greenlight"),
    info.sso ? null : h("div", { class: "muted" }, "Paste the access token from the server log (the ?token= link)."),
    msg ? h("div", { class: "err" }, msg) : null,
    form));
  input.focus();
}

function modelPicker(s) {
  const names = state.models.includes(s.model) ? state.models : [s.model, ...state.models];
  const sel = h("select", {
    class: "mono model", title: s.model_source === "ui" ? `chosen here (config: ${s.model_default})` : "from config",
    onchange: () => { sel.blur(); act(async () => {
      if (sel.value === "__refresh") {
        state.models = (await api("/api/models?refresh=1")).models;
        return;
      }
      await api("/api/settings", { method: "POST", body: { model: sel.value === s.model_default ? null : sel.value } });
    }, sel.value === "__refresh" ? "model list reloaded" : `model: ${sel.value}`); },
  },
  names.map((m) => h("option", { value: m, selected: m === s.model }, m === s.model_default ? `${m} (config)` : m)),
  h("option", { value: "__refresh" }, "↻ reload list"));
  return sel;
}

// The named Ollama server (e.g. AMD / NVIDIA) the next runs use; only shown when configured.
function serverPicker(s) {
  if (!s.servers || !s.servers.length) return null;
  return h("div", { class: "seg servers", title: "AI server for the next runs" + (s.server_source === "ui" ? ` (config: ${s.server_default || "endpoints"})` : "") },
    s.servers.map((sv) => h("button", {
      class: sv.name === s.server ? "on" : "",
      title: sv.ollama ? `${sv.url} — Ollama ${sv.ollama}` : `${sv.url}: ${sv.error || "unreachable"}`,
      onclick: () => {
        if (sv.name === s.server) return;
        act(async () => {
          await api("/api/settings", { method: "POST", body: { server: sv.name } });
          state.models = [];                      // the model list belongs to the server
        }, `server: ${sv.name}`);
      },
    }, h("span", { class: `dot ${sv.ollama ? "ok" : "bad"}` }), sv.name)));
}

function topbar() {
  const s = state.status;
  const eps = s.endpoints.map((e) => h("span", {
    class: "pill", title: e.ok ? `${e.host}${e.model_available === false ? " — model not pulled" : ""}` : `${e.host}: ${e.error}`,
  }, h("span", { class: `dot ${e.ok ? (e.model_available === false ? "warn" : "ok") : "bad"}` }), e.name || e.host));
  const pushSeg = h("div", { class: "seg", title: s.push_source === "ui" ? "set in this UI (until restart)" : "from config" },
    h("button", { class: s.push ? "" : "on", onclick: () => act(() => api("/api/settings", { method: "POST", body: { push: false } })) }, "Comment only"),
    h("button", { class: s.push ? "on" : "", onclick: () => {
      if (confirm("Push verified fixes straight to PR branches?")) act(() => api("/api/settings", { method: "POST", body: { push: true } }));
    } }, "Push"));
  const pollSeg = h("div", { class: "seg" },
    h("button", { class: s.polling ? "on" : "", onclick: () => act(() => api("/api/settings", { method: "POST", body: { polling: true } })) }, "Polling"),
    h("button", { class: s.polling ? "" : "on", onclick: () => act(() => api("/api/settings", { method: "POST", body: { polling: false } })) }, "Paused"));
  return h("header", { class: "top" },
    h("div", { class: "brand" }, h("img", { src: "/favicon.svg", alt: "" }), "greenlight", h("small", {}, `v${s.version}`)),
    serverPicker(s), modelPicker(s), ...(s.servers && s.servers.length ? [] : eps),
    h("span", { class: "spacer" }),
    s.polling ? h("span", { class: "muted", title: s.last_poll ? `last scan ${ago(s.last_poll)}` : "" },
      `next scan ${until(s.next_poll)}`) : null,
    s.poll_error ? h("span", { class: "err", title: s.poll_error }, "scan error") : null,
    pollSeg, pushSeg,
    h("button", { onclick: () => act(() => api("/api/scan", { method: "POST" }), "scanning…") }, "Scan now"));
}

function prPanel() {
  const s = state.status;
  const body = [];
  if (!s.forges.length) {
    body.push(h("div", { class: "empty" }, "No forge with a token. Set ", h("code", {}, "greenlight.forges"),
      " and export ", h("code", {}, "GITHUB_TOKEN"), " / ", h("code", {}, "GITLAB_TOKEN"), "."));
  }
  for (const repo of state.prs || []) {
    const rows = repo.prs.map((p) => {
      const lr = p.last_run;
      return h("div", { class: "pr" },
        h("a", { class: "t", href: p.web_url, target: "_blank", rel: "noopener noreferrer", title: p.title }, `#${p.number} ${p.title}`),
        h("div", { class: "acts" },
          h("button", { class: "small", disabled: p.active, title: "fix and comment the diff",
            onclick: () => fix(repo.forge, repo.repo, p.number, false) }, "Fix"),
          h("button", { class: "small", disabled: p.active || p.is_fork, title: p.is_fork ? "fork PRs can't be pushed to" : "fix and push",
            onclick: () => { if (confirm(`Push fixes to ${p.head_branch}?`)) fix(repo.forge, repo.repo, p.number, true); } }, "Fix + push")),
        h("div", { class: "meta" },
          h("span", { class: "mono" }, p.head_branch),
          p.is_fork ? h("span", { class: "label" }, "fork") : null,
          ...p.labels.map((l) => h("span", { class: `label${l === s.trigger_label ? " trigger" : ""}` }, l)),
          p.active ? chip("running") : lr ? h("a", { href: `#/run/${lr.id}`, onclick: (ev) => { ev.preventDefault(); select(lr.id); loadAll(); } }, chip(lr.status)) : null,
          p.handled ? h("span", {}, "✓ handled at this commit") : p.skip ? h("span", {}, p.skip) : h("span", {}, "will be picked up")));
    });
    body.push(h("div", { class: "repo" },
      h("h3", {}, repo.forge === "github" ? "GitHub" : "GitLab", " · ", repo.repo),
      repo.error ? h("div", { class: "pr err" }, repo.error) : null,
      rows.length ? rows : (!repo.error ? h("div", { class: "pr muted" }, "no open PRs") : null)));
  }
  const forge = h("select", {}, h("option", { value: "github" }, "GitHub"), h("option", { value: "gitlab" }, "GitLab"));
  const repoIn = h("input", { placeholder: "owner/name", required: true });
  const numIn = h("input", { type: "number", min: "1", placeholder: "#", required: true });
  const pushIn = h("input", { type: "checkbox" });
  const form = h("form", { class: "fix", onsubmit: (ev) => {
    ev.preventDefault();
    fix(forge.value, repoIn.value.trim(), Number(numIn.value), pushIn.checked);
  } }, forge, repoIn, numIn,
  h("div", { class: "row2" }, h("label", {}, pushIn, " push the fix"), h("button", { class: "primary", type: "submit" }, "Fix PR")));
  return h("section", { class: "card" },
    h("h2", {}, "Open pull requests", h("span", { class: "spacer" }),
      h("span", { class: "muted" }, s.trigger_label ? `label: ${s.trigger_label}` : "all PRs"),
      h("button", { class: "small ghost", onclick: () => loadAll(true), title: "reload from the forges" }, "↻")),
    ...body, form);
}

function runsPanel() {
  const rows = state.runs.map((r) => h("tr", {
    class: `click${r.id === state.sel ? " sel" : ""}`, onclick: () => { select(r.id); loadAll(); },
  },
  h("td", {}, chip(r.status), r.position ? h("span", { class: "muted" }, ` #${r.position}`) : null),
  h("td", {}, h("div", {}, `${r.repo}#${r.number}`), h("div", { class: "muted" }, r.title)),
  h("td", { class: "muted" }, r.trigger, r.push ? " · push" : "", r.model ? h("div", { class: "mono" }, r.model + (r.server ? ` @ ${r.server}` : "")) : null),
  h("td", {}, r.issues ? `${r.fixed} fixed / ${r.issues} issues` : ""),
  h("td", { class: "muted", title: new Date(r.created * 1000).toLocaleString() }, ago(r.created), r.seconds ? ` · ${r.seconds}s` : "")));
  return h("section", { class: "card" },
    h("h2", {}, "Runs", h("span", { class: "spacer" }), h("span", { class: "muted" }, `${state.runs.length}`)),
    rows.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Status"), h("th", {}, "PR"), h("th", {}, "Trigger"), h("th", {}, "Result"), h("th", {}, "When"))), h("tbody", {}, rows))
      : h("div", { class: "empty" }, "No runs yet. Label a PR ", h("code", {}, state.status.trigger_label || "…"), " or press Fix."),
    state.run ? detail(state.run) : null);
}

function diffView(text) {
  return h("pre", { class: "diff" }, text.split("\n").map((l) =>
    h("span", { class: l.startsWith("@@") ? "h" : l.startsWith("+") && !l.startsWith("+++") ? "a" : l.startsWith("-") && !l.startsWith("---") ? "d" : "" }, l || " ")));
}

function detail(r) {
  const tabs = [["files", `Files (${r.files.length})`], ["comment", "Comment"], ["log", `Log (${r.log.length})`]];
  let body;
  if (state.tab === "files") {
    body = r.files.length ? r.files.map((f) => h("div", { class: "file" },
      h("div", { class: "fh" }, h("code", {}, f.file), h("span", { class: "spacer" }),
        f.fixed ? h("span", { class: "chip pushed" }, "fixed") : h("span", { class: "muted" }, f.reason)),
      f.issues.length ? h("ul", {}, f.issues.map((i) => h("li", {},
        h("span", { class: `src ${i.source}` }, i.source), " ",
        i.line ? h("span", { class: "mono muted" }, `L${i.line} `) : null,
        i.auto_fixable ? null : h("span", { class: "label" }, "needs a human"), " ",
        String(i.problem || "").includes("\n")
          ? [String(i.problem).split("\n")[0], h("pre", {}, String(i.problem).split("\n").slice(1).join("\n"))]
          : i.problem))) : null,
      f.diff ? diffView(f.diff) : null))
      : h("div", { class: "empty" }, r.status === "queued" || r.status === "running" ? "working…" : r.detail || "no files");
    if (r.unfixable.length) body = [body, h("div", { class: "muted" }, "Review comments on files greenlight can't verify: ", r.unfixable.join(", "))];
  } else if (state.tab === "comment") {
    body = r.comment ? h("pre", { class: "md" }, r.comment) : h("div", { class: "empty" }, "no comment for this run");
  } else {
    body = h("pre", { class: "log" }, r.log.map((l) => h("span", { class: / (warning|error) /.test(l) ? l.match(/ (warning|error) /)[1] : "" }, l)));
  }
  return h("div", { class: "detail" },
    h("div", { class: "head" }, chip(r.status),
      h("h3", {}, h("a", { href: r.web_url, target: "_blank", rel: "noopener noreferrer" }, `${r.repo}#${r.number}`), " ", r.title),
      h("span", { class: "spacer" }),
      h("span", { class: "mono muted" }, r.head_sha.slice(0, 8)),
      h("button", { class: "small", onclick: () => fix(r.forge, r.repo, r.number, r.push) }, "Run again"),
      ["queued", "running"].includes(r.status) ? null : h("button", { class: "small ghost", onclick: () => act(async () => {
        await api(`/api/runs/${r.id}`, { method: "DELETE" }); select(null); state.run = null;
      }) }, "Delete"),
      h("button", { class: "small ghost", onclick: () => { select(null); state.run = null; render(true); } }, "✕")),
    r.detail ? h("div", { class: "body muted" }, r.detail) : null,
    h("div", { class: "tabs" }, tabs.map(([k, label]) => h("button", { class: state.tab === k ? "on" : "", onclick: () => { state.tab = k; render(true); } }, label))),
    h("div", { class: "body" }, body));
}

function render(force = false) {
  if (!state.status) return;
  // Don't wipe what someone is typing in the "Fix PR" form on a background refresh.
  const a = document.activeElement;
  if (!force && a && $root.contains(a) && (a.tagName === "INPUT" || a.tagName === "SELECT")) return;
  $root.replaceChildren(topbar(), h("main", {}, prPanel(), runsPanel()));
}

// ---------------------------------------------------------------- boot
function fromHash() {
  const m = location.hash.match(/^#\/run\/([a-f0-9]{16})$/);
  state.sel = m ? m[1] : null;
  if (!state.sel) state.run = null;
}
window.addEventListener("hashchange", () => { fromHash(); loadAll(); });

async function boot() {
  fromHash();
  await loadAll(false);
  if (state.status) schedule();
}
boot();
