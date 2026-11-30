/* NammaKural Studio: one file, no build step. Real data only; empty states name the endpoint they wait on. */
(() => {
  "use strict";
  const $app = document.getElementById("app");
  const TOKEN_KEY = "nks.token";
  let token = null;
  try { token = sessionStorage.getItem(TOKEN_KEY); } catch (_) { token = null; }
  let me = null;
  let pollTimer = null;
  // one poller per screen; route() clears it, so leaving a screen stops its refresh
  function poll(fn, everyMs) { clearTimeout(pollTimer); pollTimer = setTimeout(async () => { try { await fn(); } catch (_) { /* next route redraws */ } }, everyMs); }

  // ---------- tiny DOM helper (text only; never innerHTML with data) ----------
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "html") throw new Error("no html");
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  const ICON = {
    overview: "M3 13h8V3H3zM13 21h8V11h-8zM3 21h8v-6H3zM13 3v6h8V3z",
    agents: "M12 2a4 4 0 0 1 4 4v5a4 4 0 0 1-8 0V6a4 4 0 0 1 4-4zM5 11a7 7 0 0 0 14 0M12 18v4",
    calls: "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z",
    evals: "M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11",
    cases: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5",
    postcall: "M22 12h-6l-2 3h-4l-2-3H2M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z",
    coverage: "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z",
    mic: "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3",
  };
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", "i");
    svg.setAttribute("aria-hidden", "true");
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("d", ICON[name]);
    svg.append(p);
    return svg;
  }
  const fmtTime = (t) => (t ? new Date(t * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "–");
  const ms = (v) => (v === null || v === undefined ? "–" : `${Math.round(v)} ms`);
  const pct = (v) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);

  // ---------- API ----------
  class ApiError extends Error {
    constructor(status, code, message, path) { super(message); this.status = status; this.code = code; this.path = path; }
  }
  async function api(path, opts = {}) {
    const res = await fetch(path, {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    let data = null;
    try { data = await res.json(); } catch (_) { data = null; }
    if (!res.ok) {
      const e = (data && data.error) || {};
      throw new ApiError(res.status, e.code || `http_${res.status}`, e.message || res.statusText, path);
    }
    return data;
  }
  function errorBox(e) {
    if (e instanceof ApiError) {
      if (e.status === 401) { signOut(); return h("div"); }
      return h("div", { class: "alert bad", role: "alert" }, h("b", {}, `${e.code}: `), e.message, h("div", { class: "xs mono" }, `${e.path} → ${e.status}`));
    }
    return h("div", { class: "alert bad", role: "alert" }, String(e && e.message ? e.message : e));
  }
  function empty(title, endpoint, hint) {
    return h("div", { class: "empty" }, h("b", {}, title), h("div", {}, hint || "Nothing recorded yet."), endpoint ? h("div", { class: "xs" }, "Reads ", h("code", {}, endpoint)) : null);
  }

  // ---------- shell ----------
  const NAV = [
    ["Operate", [["overview", "Overview"], ["calls", "Calls"], ["cases", "Cases"], ["postcall", "Post-call"]]],
    ["Build", [["agents", "Agents"], ["evals", "Evals"]]],
    ["Plan", [["coverage", "Blueprint coverage"]]],
  ];
  function shell(active, title, actions, body) {
    const nav = h("nav", { class: "nav", "aria-label": "Studio" },
      h("div", { class: "org" }, h("div", { class: "mark" }, icon("mic")), h("div", {}, h("b", {}, "NammaKural"), h("small", {}, "Studio · v6 on LiveKit"))),
      NAV.map(([grp, items]) => [h("div", { class: "grp" }, grp), items.map(([id, label]) =>
        h("a", { href: `#/${id}`, "aria-current": active === id ? "page" : null }, icon(id), label))]),
      h("div", { class: "foot" }, me ? h("span", {}, `Signed in · ${me.role}`) : null,
        h("button", { class: "btn sm", onclick: signOut }, "Sign out")));
    const main = h("main", { class: "main", id: "main" },
      h("div", { class: "top" }, h("h1", {}, title), actions || null),
      h("div", { class: "content" }, body));
    $app.replaceChildren(h("div", { class: "shell" }, nav, main));
  }
  function loading() { return h("p", { class: "muted", "aria-live": "polite" }, "Loading…"); }

  function signOut() {
    token = null; me = null;
    try { sessionStorage.removeItem(TOKEN_KEY); } catch (_) { /* storage blocked */ }
    location.hash = "#/signin";
    route();
  }

  function signIn() {
    let msg = h("div");
    const user = h("input", { type: "text", id: "user", autocomplete: "username", spellcheck: "false", value: "admin" });
    const pass = h("input", { type: "password", id: "pass", autocomplete: "current-password" });
    const form = h("form", { class: "stack", onsubmit: async (ev) => {
      ev.preventDefault();
      try {
        const r = await fetch("/v1/login", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username: user.value.trim(), password: pass.value }) });
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw Object.assign(new Error((body.error && body.error.message) || `HTTP ${r.status}`), { status: r.status });
        token = body.token;
        me = await api("/v1/me");
        try { sessionStorage.setItem(TOKEN_KEY, token); } catch (_) { /* session only */ }
        location.hash = "#/overview";
      } catch (e) { token = null; msg.replaceChildren(h("p", { class: "small", role: "alert" }, e.message)); }
    } },
      h("label", { class: "f", for: "user" }, "Username"), user,
      h("label", { class: "f", for: "pass" }, "Password", h("span", { class: "h" }, "The local demo uses admin / nammakural unless STUDIO_ADMIN_PASSWORD is set.")), pass,
      h("button", { class: "btn primary", type: "submit" }, "Sign in"), msg);
    $app.replaceChildren(h("main", { class: "signin", id: "main" },
      h("div", { class: "org" }, h("div", { class: "mark" }, icon("mic")), h("div", {}, h("b", {}, "NammaKural Studio"), h("small", {}, "நம்ம குரல் · operator console"))),
      h("div", { class: "panel" }, form)));
  }

  // ---------- Overview ----------
  async function overview(params) {
    const range = params.get("range") || "7d";
    const sel = h("select", { "aria-label": "Range", onchange: (e) => { location.hash = `#/overview?range=${e.target.value}`; } },
      ["today", "7d", "30d"].map((r) => h("option", { value: r, selected: r === range }, r)));
    shell("overview", "Overview", h("div", { class: "row" }, sel), loading());
    try {
      const d = await api(`/v1/overview?range=${range}`);
      const t = d.tiles;
      const tile = (k, v, sub) => h("div", { class: "tile" }, h("div", { class: "k" }, k), h("div", { class: "v" }, v, sub ? h("small", {}, ` ${sub}`) : null));
      const maxP90 = Math.max(1, ...d.latency_by_stage.map((s) => s.p90 || 0));
      const body = h("div", { class: "stack" },
        h("p", { class: "why" }, "Every number comes from calls recorded by the LiveKit worker. Latency is the server clock from LiveKit's per-message metrics; the browser playback clock isn't measured yet."),
        t.calls === 0 ? empty("No calls in this range.", "/v1/overview", "Start a test call from an agent's Test panel; its turns land here when the worker reports them.") : null,
        h("div", { class: "tiles" },
          tile("Calls", t.calls, t.test_calls ? `${t.test_calls} test` : ""), tile("Live now", t.live_calls),
          tile("Sealed cases", t.sealed), tile("Helpline answers", t.info_given), tile("Consent refused", t.consent_refused),
          tile("Agent turns", t.turns), tile("Interrupted turns", t.interrupted_turns), tile("False interruptions", t.false_interruptions),
          tile("Provider errors", t.provider_errors), tile("Reply p50", t.latency_p50_ms ?? "–", t.latency_p50_ms != null ? "ms" : ""),
          tile("Reply p90", t.latency_p90_ms ?? "–", t.latency_p90_ms != null ? "ms" : "")),
        h("div", { class: "grid2" },
          h("section", { class: "panel" }, h("h2", {}, "Latency by stage ", h("span", { class: "muted" }, "p50 solid, p90 light")),
            h("div", { class: "bars" }, d.latency_by_stage.map((s) => h("div", { class: "bar-row" },
              h("span", {}, s.label, h("span", { class: "xs muted" }, ` · n=${s.n}`)),
              h("div", { class: "bar-track", style: "position:relative" },
                h("div", { class: "bar-fill p90", style: `width:${((s.p90 || 0) / maxP90) * 100}%;position:absolute;inset:0 auto 0 0` }),
                h("div", { class: "bar-fill", style: `width:${((s.p50 || 0) / maxP90) * 100}%;position:absolute;inset:0 auto 0 0` })),
              h("span", { class: "mono xs" }, s.n ? `${s.p50} / ${s.p90}` : "no data"))))),
          h("section", { class: "panel" }, h("h2", {}, "Outcomes and QA flags"),
            d.dispositions.length ? h("div", { class: "row" }, d.dispositions.map((x) => h("span", { class: "tag plain" }, `${x.disposition} · ${x.count}`))) : h("p", { class: "muted small" }, "No dispositions yet."),
            h("div", { style: "height:12px" }),
            d.failure_reasons.length ? h("div", { class: "row" }, d.failure_reasons.map((x) => h("span", { class: "tag warn" }, `${x.code} · ${x.count}`))) : h("p", { class: "muted small" }, "No automatic QA flags."))),
        h("div", { class: "grid2" },
          h("section", { class: "panel" }, h("h2", {}, "Call funnel ", h("span", { class: "muted" }, "civic agent")), funnel(d.funnel || [])),
          h("section", { class: "panel" }, h("h2", {}, "Alerts ", h("span", { class: "muted" }, "derived from recorded rows")),
            (d.alerts || []).length ? d.alerts.map((a) => h("div", { class: "alert-row" }, h("span", { class: `tag ${a.level}` }, a.level === "bad" ? "act" : "look"), h("div", {}, h("b", { class: "small" }, a.title), h("div", { class: "xs muted" }, a.detail))))
              : h("p", { class: "muted small" }, "Nothing needs attention in this range."),
            h("p", { class: "xs muted", style: "margin-top:8px" }, "No alert-rule engine or paging exists yet; these are computed from calls, events and the outbox."))),
        h("section", { class: "panel" }, h("h2", {}, "Providers ", h("span", { class: "muted" }, "as frozen by the latest call per agent")),
          (d.providers || []).length ? h("div", { class: "tbl-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Agent", "Role", "Provider class", "Model", "Seen"].map((x) => h("th", {}, x)))),
            h("tbody", {}, d.providers.flatMap((pv) => pv.items.map((it, i) => h("tr", {}, h("td", {}, i === 0 ? pv.agent_id : ""), h("td", {}, it.role), h("td", { class: "mono xs" }, it.class || "–"), h("td", { class: "mono xs" }, it.model || "–"), h("td", { class: "xs" }, i === 0 ? fmtTime(pv.at) : "")))))))
            : empty("No provider data in this range.", "/v1/overview → providers", "Providers are recorded when the worker reports call_started."),
          h("p", { class: "xs muted", style: "margin-top:8px" }, "Provider health and credit balance aren't polled; a failed Sarvam call shows up as a provider error above.")));
      shell("overview", "Overview", h("div", { class: "row" }, sel), body);
    } catch (e) { shell("overview", "Overview", null, errorBox(e)); }
  }

  function funnel(steps) {
    if (!steps.length || !steps[0].n) return empty("No civic calls in this range.", "/v1/overview → funnel");
    const top = steps[0].n;
    return h("div", { class: "bars" }, steps.map((s, i) => h("div", { class: "bar-row" },
      h("span", { class: "small" }, s.step),
      h("div", { class: "bar-track" }, h("div", { class: "bar-fill", style: `width:${(s.n / top) * 100}%` })),
      h("span", { class: "mono xs" }, i ? `${s.n} · ${Math.round((s.n / top) * 100)}%` : `${s.n}`))));
  }

  // ---------- Agents ----------
  async function agents() {
    shell("agents", "Agents", null, loading());
    try {
      const d = await api("/v1/agents");
      const body = h("div", { class: "stack" },
        h("p", { class: "why" }, "Two agents with different architectures share one runtime, one call log, one eval runner and one publish gate."),
        h("div", { class: "grid2" }, d.items.map((a) => h("section", { class: "panel stack" },
          h("h2", {}, a.name, h("span", { class: "tag plain mono" }, a.architecture)),
          h("p", { class: "small muted" }, a.description),
          h("dl", { class: "kv" },
            h("dt", {}, "Published"), h("dd", {}, a.published_revision ? `rev ${a.published_revision}` : "not published"),
            h("dt", {}, "Latest draft"), h("dd", {}, `rev ${a.latest_revision}`),
            h("dt", {}, "Calls"), h("dd", {}, a.calls),
            h("dt", {}, "Last eval"), h("dd", {}, a.last_eval ? `${a.last_eval.suite} rev ${a.last_eval.revision}: ${pct(a.last_eval.pass_rate)}` : "none")),
          h("div", { class: "row" }, h("a", { class: "btn primary sm", href: `#/agents/${a.id}` }, "Open"), h("a", { class: "btn sm", href: `#/agents/${a.id}?tab=test` }, "Test call"))))));
      shell("agents", "Agents", null, body);
    } catch (e) { shell("agents", "Agents", null, errorBox(e)); }
  }

  async function agentDetail(id, params) {
    const tab = params.get("tab") || "configure";
    shell("agents", id, null, loading());
    let a;
    try { a = await api(`/v1/agents/${id}`); } catch (e) { shell("agents", id, null, errorBox(e)); return; }
    const tabs = h("div", { class: "row", role: "tablist" }, [["configure", "Configure"], ["config", "JSON & versions"], ["test", "Test (text + voice)"]].map(([k, l]) =>
      h("a", { class: `btn sm ${tab === k ? "primary" : ""}`, href: `#/agents/${id}?tab=${k}`, role: "tab", "aria-selected": tab === k ? "true" : "false" }, l)));
    const body = h("div", { class: "stack" }, h("p", { class: "why" }, a.description), tabs, tab === "test" ? testPanel(a) : tab === "config" ? configPanel(a) : configureTab(a));
    shell("agents", a.name, h("span", { class: "tag plain mono" }, a.architecture), body);
  }

  function configPanel(a) {
    const draft = a.draft;
    const ta = h("textarea", { rows: 26, id: "cfg", spellcheck: "false", "aria-label": "Draft config JSON" }, JSON.stringify(draft.config, null, 2));
    const note = h("input", { type: "text", id: "note", placeholder: "What changed and why" });
    const out = h("div");
    const save = async () => {
      let cfg;
      try { cfg = JSON.parse(ta.value); } catch (e) { out.replaceChildren(h("div", { class: "alert bad" }, `Not valid JSON: ${e.message}`)); return; }
      try { const v = await api(`/v1/agents/${a.id}/versions`, { method: "POST", body: { config: cfg, note: note.value } }); out.replaceChildren(h("div", { class: "alert ok" }, `Saved as revision ${v.revision}. Run its evals, then publish.`)); setTimeout(route, 900); }
      catch (e) { out.replaceChildren(errorBox(e)); }
    };
    const gateBox = h("div", {}, loading());
    const loadGate = async (rev) => {
      try {
        const g = await api(`/v1/agents/${a.id}/gate/${rev}`);
        gateBox.replaceChildren(h("div", { class: "stack" },
          h("div", { class: `alert ${g.ok ? "ok" : "warn"}` }, g.ok ? `Revision ${rev} passes the publish gate.` : `Revision ${rev} can't be published yet.`),
          h("ul", { class: "small", style: "margin:0;padding-left:1.1em" }, g.checks.map((c) => h("li", {}, `${c.suite}: `, c.ok ? `pass rate ${pct(c.pass_rate)} ≥ ${pct(c.need)}` : c.reason || `pass rate ${pct(c.pass_rate)} < ${pct(c.need)}`,
            c.run_id ? [" · ", h("a", { href: `#/evals/${c.run_id}` }, "run")] : null)),
            g.config_problems.map((p) => h("li", {}, p))),
          h("div", { class: "row" },
            h("button", { class: "btn primary sm", disabled: !g.ok || (me && me.role !== "admin"), onclick: async () => {
              try { await api(`/v1/agents/${a.id}/publish`, { method: "POST", body: { revision: rev } }); route(); } catch (e) { gateBox.append(errorBox(e)); }
            } }, `Publish rev ${rev}`),
            me && me.role !== "admin" ? h("span", { class: "xs muted" }, "Publishing needs the admin role.") : null)));
      } catch (e) { gateBox.replaceChildren(errorBox(e)); }
    };
    loadGate(draft.revision);
    const diffBox = h("div");
    const versions = h("div", { class: "tbl-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, ["Rev", "Note", "Created", "Published", ""].map((x) => h("th", {}, x)))),
      h("tbody", {}, a.versions.map((v) => h("tr", {},
        h("td", { class: "mono" }, v.revision, a.published_revision === v.revision ? [" ", h("span", { class: "tag ok" }, "live")] : null),
        h("td", {}, v.note || "–"), h("td", { class: "xs" }, fmtTime(v.created_at)), h("td", { class: "xs" }, fmtTime(v.published_at)),
        h("td", {}, h("div", { class: "row" },
          h("button", { class: "btn sm quiet", onclick: () => loadGate(v.revision) }, "Gate"),
          v.revision > 1 ? h("button", { class: "btn sm quiet", onclick: async () => {
            try {
              const d = await api(`/v1/agents/${a.id}/diff?a=${v.revision - 1}&b=${v.revision}`);
              diffBox.replaceChildren(h("div", { class: "panel" }, h("h2", {}, `Diff rev ${d.a} → ${d.b}`),
                d.changes.length ? h("div", { class: "tbl-wrap" }, h("table", {}, h("tbody", {}, d.changes.map((c) => h("tr", {}, h("td", { class: "mono xs" }, c.key), h("td", { class: "mono xs" }, JSON.stringify(c.a)), h("td", { class: "mono xs" }, JSON.stringify(c.b))))))) : h("p", { class: "muted small" }, "No changes.")));
            } catch (e) { diffBox.replaceChildren(errorBox(e)); }
          } }, "Diff") : null,
          a.published_revision !== v.revision && v.published_at ? h("button", { class: "btn sm quiet", onclick: async () => {
            try { await api(`/v1/agents/${a.id}/rollback`, { method: "POST", body: { revision: v.revision } }); route(); } catch (e) { diffBox.replaceChildren(errorBox(e)); }
          } }, "Roll back here") : null)))))));
    return h("div", { class: "grid-side" },
      h("section", { class: "panel stack" }, h("h2", {}, `Draft · revision ${draft.revision}`, h("span", { class: "muted" }, "Saving creates a new revision; calls freeze the revision they started on.")),
        ta, h("label", { class: "f", for: "note" }, "Change note", note), h("div", { class: "row" }, h("button", { class: "btn primary", onclick: save }, "Save as new revision")), out),
      h("div", { class: "stack" }, h("section", { class: "panel" }, h("h2", {}, "Publish gate"), gateBox),
        h("section", { class: "panel" }, h("h2", {}, "Versions"), versions), diffBox));
  }

  function testPanel(a) {
    const rev = a.draft.revision;
    // text
    const log = h("div", { class: "captions", "aria-live": "polite" });
    let session = null;
    const inp = h("input", { type: "text", id: "say", placeholder: a.architecture === "civic_flow" ? "e.g. aama, then: Anna Nagar Tower Park streetlight eriyala" : "e.g. Chennai la kuppai edukkala", autocomplete: "off" });
    const textCard = h("div");
    const isCivic = a.architecture === "civic_flow";
    const textTurn = async (body, label) => {
      log.append(h("p", {}, h("b", {}, "You"), label));
      try {
        const r = await api(`/v1/agents/${a.id}/test-text`, { method: "POST", body: { ...body, session, revision: rev } });
        session = r.session;
        log.append(h("p", {}, h("b", {}, `Agent · ${r.ms} ms`), r.reply || "(no reply)"));
        if (r.decision) log.append(h("p", { class: "xs mono muted" }, JSON.stringify(r.decision).slice(0, 300)));
        if (r.card && window.NKCard) window.NKCard.render(textCard, r.card, textHandlers);
      } catch (e) { log.append(errorBox(e)); }
      log.scrollTop = log.scrollHeight;
    };
    const textHandlers = { onConsent: () => textTurn({ action: "consent" }, "[screen: consent]"), onConfirm: () => textTurn({ action: "confirm" }, "[screen: உறுதி]") };
    if (isCivic && window.NKCard) window.NKCard.render(textCard, { stage: "consent", facts: [], missing: [] }, textHandlers);
    const send = async (ev) => {
      ev.preventDefault();
      const text = inp.value.trim();
      if (!text) return;
      inp.value = "";
      await textTurn({ text }, text);
    };
    const textBox = h("section", { class: "panel stack" }, h("h2", {}, "Text test ", h("span", { class: "muted" }, `rev ${rev} · same agent code as calls, no audio`)),
      log, h("form", { class: "row", onsubmit: send }, h("label", { class: "sr", for: "say" }, "Message"), h("div", { style: "flex:1;min-width:0" }, inp), h("button", { class: "btn primary", type: "submit" }, "Send")), textCard);
    // voice
    const orb = h("div", { class: "orb", "data-state": "idle", "aria-hidden": "true" }, icon("mic"));
    const state = h("span", { class: "tag plain", "aria-live": "polite" }, "idle");
    const caps = h("div", { class: "captions", "aria-live": "polite" });
    const vlog = h("div", { class: "log" });
    const voiceCard = h("div");
    let room = null;
    let callId = null;
    const L = (s) => { vlog.append(`${new Date().toLocaleTimeString()} ${s}\n`); vlog.scrollTop = vlog.scrollHeight; };
    const startBtn = h("button", { class: "btn primary" }, "Start voice call");
    const endBtn = h("button", { class: "btn danger", disabled: true }, "End call");
    const reviewLink = h("span");
    startBtn.addEventListener("click", async () => {
      if (!window.LivekitClient) { L("livekit-client did not load"); return; }
      startBtn.disabled = true;
      try {
        const c = await api("/v1/calls", { method: "POST", body: { agent_id: a.id, revision: rev, test: true } });
        callId = c.call_id;
        L(`call ${c.call_id} · room ${c.room} · rev ${c.revision}`);
        const LK = window.LivekitClient;
        room = new LK.Room({ adaptiveStream: true, dynacast: true, audioCaptureDefaults: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
        room.on(LK.RoomEvent.TrackSubscribed, (track) => {
          if (track.kind === "audio") { const el = track.attach(); el.setAttribute("data-agent-audio", ""); document.body.append(el); L("agent audio subscribed"); }
        });
        room.on(LK.RoomEvent.ParticipantAttributesChanged, (changed, p) => {
          const s = changed["lk.agent.state"];
          if (s) { orb.dataset.state = s; state.textContent = s; }
        });
        room.on(LK.RoomEvent.Disconnected, (reason) => { L(`disconnected (${reason})`); orb.dataset.state = "idle"; state.textContent = "ended"; endBtn.disabled = true; startBtn.disabled = false; });
        const agentId = () => { for (const p of room.remoteParticipants.values()) if (p.kind === LK.ParticipantKind.AGENT || p.attributes["lk.agent.state"]) return p.identity; return null; };
        const control = async (payload) => {
          const id = agentId();
          if (!id) { L("agent not in the room yet"); return; }
          try { const res = await room.localParticipant.performRpc({ destinationIdentity: id, method: "nk.control", payload: JSON.stringify(payload) }); L(`${payload.action}: ${res}`); }
          catch (e) { L(`rpc failed: ${e.message || e}`); }
        };
        const vh = { onConsent: () => control({ action: "consent" }), onConfirm: () => control({ action: "confirm" }), onType: (t) => control({ action: "text", text: t }) };
        room.on(LK.RoomEvent.DataReceived, (payload, _p, _k, topic) => {
          if (topic !== "nk.card" || !window.NKCard) return;
          try { window.NKCard.render(voiceCard, JSON.parse(new TextDecoder().decode(payload)), vh); } catch (_) { L("bad card packet"); }
        });
        room.registerTextStreamHandler("lk.transcription", async (reader, info) => {
          const who = info.identity === room.localParticipant.identity ? "You" : "Agent";
          const p = h("p", {}, h("b", {}, who), "");
          caps.append(p);
          for await (const chunk of reader) { p.lastChild.textContent += chunk; caps.scrollTop = caps.scrollHeight; }
        });
        await room.connect(c.livekit_url, c.token);
        L("connected; enabling microphone");
        await room.localParticipant.setMicrophoneEnabled(true);
        endBtn.disabled = false;
        reviewLink.replaceChildren(h("a", { href: `#/calls/${c.call_id}` }, "Open call review"));
      } catch (e) { L(`error: ${e.message || e}`); startBtn.disabled = false; }
    });
    endBtn.addEventListener("click", async () => { if (room) await room.disconnect(); });
    const voiceBox = h("section", { class: "panel callbox" }, h("h2", {}, "Voice test ", h("span", { class: "muted" }, "browser → LiveKit → worker · barge-in by talking over the agent")),
      h("div", { class: "row" }, orb, h("div", { class: "stack" }, state, h("div", { class: "row" }, startBtn, endBtn), reviewLink)),
      h("p", { class: "xs muted" }, "Test calls are labelled is_test and use this draft revision. Caller audio is not recorded; transcripts are PII-scrubbed before they are stored."),
      voiceCard, caps, vlog);
    return h("div", { class: "grid2" }, voiceBox, textBox);
  }

  // ---------- Agent config panels ----------
  const getPath = (o, path) => path.split(".").reduce((x, k) => (x == null ? undefined : x[k]), o);
  function setPath(o, path, v) {
    const ks = path.split(".");
    let x = o;
    for (const k of ks.slice(0, -1)) { if (x[k] == null || typeof x[k] !== "object") x[k] = {}; x = x[k]; }
    x[ks[ks.length - 1]] = v;
  }
  const fid = (path) => `f-${path.replace(/[^a-z0-9]/gi, "-")}`;

  function field(cfg, path, label, opts = {}) {
    const v = getPath(cfg, path);
    const id = fid(path);
    const mark = () => { const bar = document.getElementById("cfg-dirty"); if (bar) bar.textContent = "Unsaved changes"; };
    let input;
    if (opts.kind === "bool" || typeof v === "boolean") {
      input = h("input", { type: "checkbox", id, checked: !!v, onchange: (e) => { setPath(cfg, path, e.target.checked); mark(); } });
      return h("label", { class: "f check", for: id }, h("span", {}, input, " ", label), opts.hint ? h("span", { class: "h" }, opts.hint) : null);
    }
    if (opts.kind === "select") {
      input = h("select", { id, onchange: (e) => { setPath(cfg, path, e.target.value); mark(); } }, opts.options.map((o) => h("option", { value: o, selected: o === v }, o)));
    } else if (opts.kind === "lines") {
      input = h("textarea", { id, rows: opts.rows || 4, onchange: (e) => { setPath(cfg, path, e.target.value.split("\n").map((x) => x.trim()).filter(Boolean)); mark(); } }, (v || []).join("\n"));
    } else if (opts.kind === "text-long") {
      input = h("textarea", { id, rows: opts.rows || 2, class: "prose", onchange: (e) => { setPath(cfg, path, e.target.value); mark(); } }, v ?? "");
    } else if (typeof v === "number" || opts.kind === "number") {
      input = h("input", { type: "number", id, step: opts.step || "any", min: opts.min, max: opts.max, value: v ?? "", onchange: (e) => { setPath(cfg, path, e.target.value === "" ? null : Number(e.target.value)); mark(); } });
    } else {
      input = h("input", { type: "text", id, value: v ?? "", onchange: (e) => { setPath(cfg, path, e.target.value); mark(); } });
    }
    return h("label", { class: "f", for: id }, label, opts.hint ? h("span", { class: "h" }, opts.hint) : null, input);
  }

  const cap = (k) => { const t = k.replace(/_/g, " "); return t.charAt(0).toUpperCase() + t.slice(1); };
  function objectFields(cfg, base, obj, hints) {
    const out = [];
    for (const [k, v] of Object.entries(obj || {})) {
      const path = `${base}.${k}`;
      if (v && typeof v === "object" && !Array.isArray(v)) out.push(h("fieldset", { class: "fs" }, h("legend", {}, cap(k)), h("div", { class: "fgrid" }, objectFields(cfg, path, v, hints))));
      else if (Array.isArray(v)) out.push(h("div", { class: "f" }, h("span", {}, cap(k)), h("span", { class: "mono xs" }, JSON.stringify(v)), h("span", { class: "h" }, "edit in JSON & versions")));
      else out.push(field(cfg, path, cap(k), { hint: (hints || {})[k] }));
    }
    return out;
  }

  function panel(id, title, sub, ...kids) {
    return h("section", { class: "panel stack cfg-panel", id: `p-${id}`, "aria-labelledby": `h-${id}` }, h("h2", { id: `h-${id}` }, title, sub ? h("span", { class: "muted" }, sub) : null), ...kids);
  }

  function configureTab(a) {
    const cfg = JSON.parse(JSON.stringify(a.draft.config));
    const isCivic = a.architecture === "civic_flow";
    const rt = h("div");
    const note = h("input", { type: "text", id: "cfg-note", placeholder: "What changed and why" });
    const out = h("div");
    const save = async () => {
      try { const v = await api(`/v1/agents/${a.id}/versions`, { method: "POST", body: { config: cfg, note: note.value || "edited in Configure" } }); out.replaceChildren(h("div", { class: "alert ok" }, `Saved as revision ${v.revision}. Run its evals, then publish from JSON & versions.`)); }
      catch (e) { out.replaceChildren(errorBox(e)); }
    };
    const sections = [
      ["voice", "Voice"], ["listen", "Listening & turn-taking"], ["persona", "Persona"], ["lang", "Language"], ["lexicon", "Pronunciation lexicon"],
      ["keyterms", "STT key terms"], ["hazard", "Hazard rules"], ["checks", "Checks before speech"], ["retention", "Retention"],
      ["pii", "Personal data"], ["tools", "System tools"], ["integrations", "Integrations & approvals"], ["tester", "Live tester"]];
    const index = h("nav", { class: "cfg-index", "aria-label": "Config sections" }, sections.map(([k, l]) => h("a", { class: "chip", href: `#p-${k}`, onclick: (e) => { e.preventDefault(); const el = document.getElementById(`p-${k}`); if (el) el.scrollIntoView({ behavior: "smooth", block: "start" }); } }, l)));
    const turnHints = { min_delay: "seconds after speech ends before replying", max_delay: "upper bound on the wait", min_duration: "seconds of caller speech that count as barge-in", min_words: "0 = any sound interrupts" };
    const prompts = isCivic
      ? Object.keys(cfg.prompts || {}).map((k) => field(cfg, `prompts.${k}`, cap(k), { kind: "text-long" }))
      : [field(cfg, "greeting", "Greeting", { kind: "text-long" }), cfg.instructions !== undefined ? field(cfg, "instructions", "System prompt", { kind: "text-long", rows: 8 }) : null, cfg.system_prompt !== undefined ? field(cfg, "system_prompt", "System prompt", { kind: "text-long", rows: 8 }) : null];
    const testerIn = h("input", { type: "text", id: "hz-text", placeholder: "e.g. current wire தண்ணில விழுந்திருக்கு" });
    const testerOut = h("div", { "aria-live": "polite" });
    const body = h("div", { class: "stack" },
      h("div", { class: "panel savebar" }, h("div", { class: "row" }, h("b", {}, `Editing a copy of rev ${a.draft.revision}`), h("span", { class: "xs muted", id: "cfg-dirty" }, "No changes"),
        h("div", { style: "flex:1;min-width:160px" }, h("label", { class: "sr", for: "cfg-note" }, "Change note"), note), h("button", { class: "btn primary sm", onclick: save }, "Save as new revision")), out),
      index,
      h("div", { class: "grid2 cfg-grid" },
        panel("voice", "Voice", "Sarvam Bulbul",
          h("div", { class: "fgrid" }, field(cfg, "tts.model", "Model"), field(cfg, "tts.speaker", "Speaker", { hint: "a Bulbul speaker id" }),
            field(cfg, "tts.pace", "Pace", { kind: "number", step: "0.05", min: "0.5", max: "2" }), field(cfg, "tts.language", "TTS language", { hint: "empty = agent language" }))),
        panel("listen", "Listening & turn-taking", "LiveKit turn handling",
          h("div", { class: "fgrid" }, objectFields(cfg, "turn", cfg.turn || {}, turnHints),
            field(cfg, "stt.high_vad_sensitivity", "High VAD sensitivity", { kind: "bool", hint: "Sarvam endpointing; catches a lone ஆமா" }))),
        panel("persona", "Persona", isCivic ? "spoken lines (code picks which one)" : "the LLM's prompt", h("div", { class: "stack" }, prompts)),
        panel("lang", "Language", null,
          h("div", { class: "fgrid" }, field(cfg, "language", "Agent language", { kind: "select", options: ["ta-IN", "en-IN"] }), field(cfg, "stt.model", "STT model"),
            field(cfg, "stt.mode", "STT mode", { kind: "select", options: ["transcribe", "translate", "codemix"] }), field(cfg, "stt.language", "STT language"))),
        panel("lexicon", "Pronunciation lexicon", null, getPath(cfg, "tts.lexicon")
          ? field(cfg, "tts.lexicon", "Lexicon entries", { kind: "lines" })
          : empty("No pronunciation lexicon.", "GET /v1/agents/{id}/lexicon (not built)", "The worker passes no lexicon to Bulbul, so there is nothing to edit yet. Tamil numbers and dates are normalised in code (tamil_numbers_dates.py).")),
        panel("keyterms", "STT key terms", `sent to ${getPath(cfg, "stt.model") || "STT"}`,
          field(cfg, "stt.keyterms", "One term per line", { kind: "lines", rows: 5, hint: "Sarvam uses key terms only on models that accept them (saaras:v4). Measuring whether they help needs the WER set (spec 010)." }),
          isCivic ? h("p", { class: "xs muted" }, "The civic flow also swaps state-scoped key terms per goal in code (orchestrator L37).") : null),
        panel("hazard", "Hazard rules", "deterministic, word-boundary matched", rt),
        panel("checks", "Checks before speech", null, h("div", { id: "rt-checks" }, loading())),
        panel("retention", "Retention", null,
          h("ul", { class: "small facts" }, h("li", {}, "Caller audio is not recorded (no egress configured)."), h("li", {}, "Transcripts pass the PII firewall before they are stored."), h("li", {}, "No retention job deletes old calls yet.")),
          empty("No retention policy endpoint.", "GET /v1/retention (not built)", "Spec 012 adds consent-gated recording with a retention job.")),
        panel("pii", "Personal data", "redacted before storage", h("div", { id: "rt-pii" }, loading())),
        panel("tools", "System tools", null, h("div", { id: "rt-tools" }, loading())),
        panel("integrations", "Integrations & approvals", null,
          h("dl", { class: "kv" }, h("dt", {}, "Delivery"), h("dd", {}, field(cfg, "delivery.mode", "Mode", { kind: "select", options: ["sandbox", "live"], hint: "live is refused until a channel adapter exists" }))),
          empty("No integrations or approval queue.", "GET /v1/integrations, GET /v1/approvals (not built)", "Live delivery partners don't exist yet (NammaKural W5); sandbox sends stop at SENT.")),
        panel("tester", "Live tester", "hazard table, no call",
          h("form", { class: "row", onsubmit: async (e) => {
            e.preventDefault();
            if (!testerIn.value.trim()) return;
            try {
              const r = await api(`/v1/agents/${a.id}/hazard-test`, { method: "POST", body: { text: testerIn.value } });
              testerOut.replaceChildren(r.triggered
                ? h("div", { class: "alert bad" }, h("b", {}, `${r.priority} · ${r.rule_code}`), ` matched "${r.matched_keyword}" → ${r.emergency_number}`, h("div", { class: "small" }, r.spoken_response))
                : h("div", { class: "alert ok" }, "No hazard rule fires. The call would continue normally."));
            } catch (err2) { testerOut.replaceChildren(errorBox(err2)); }
          } }, h("label", { class: "sr", for: "hz-text" }, "Sentence to test"), h("div", { style: "flex:1;min-width:0" }, testerIn), h("button", { class: "btn sm", type: "submit" }, "Test")),
          testerOut, h("p", { class: "xs muted" }, "For a whole conversation, use the Test tab: same agent code as calls.", " ", h("a", { href: `#/agents/${a.id}?tab=test` }, "Open Test")))));
    (async () => {
      try {
        const r = await api(`/v1/agents/${a.id}/runtime`);
        rt.replaceChildren(r.hazard_rules && r.hazard_rules.length
          ? h("div", { class: "stack" }, h("div", { class: "tbl-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Rule", "Priority", "Keywords", "Call"].map((x) => h("th", {}, x)))),
              h("tbody", {}, r.hazard_rules.map((x) => h("tr", {}, h("td", { class: "mono xs" }, x.code), h("td", {}, h("span", { class: `tag ${x.priority === "P0" ? "bad" : "warn"}` }, x.priority)), h("td", { class: "xs" }, x.keywords.join(", ")), h("td", { class: "xs" }, x.emergency_number)))))),
            h("p", { class: "xs muted" }, `Read from ${r.hazard_rules_file}. Rules ship with the image; versioning them per revision is open work.`))
          : empty("No hazard rules for this agent.", `/v1/agents/${a.id}/runtime → hazard_rules`, isCivic ? null : "The helpline agent has no hazard interrupt; it only points to public helplines."));
        document.getElementById("rt-checks").replaceChildren(h("ul", { class: "small facts" }, (r.checks_before_speech || []).map((c) => h("li", {}, h("b", {}, c.name), ` · ${c.detail}`))));
        document.getElementById("rt-pii").replaceChildren(h("div", { class: "stack" },
          h("ul", { class: "small facts" }, r.redaction_kinds.map((k) => h("li", {}, h("b", {}, k.kind), ` · ${k.example}`))),
          h("p", { class: "xs muted" }, `Kept on purpose: ${r.redaction_keeps}.`),
          r.slots ? h("p", { class: "small" }, "Slots marked personal: ", r.slots.filter((s) => s.pii).map((s) => h("span", { class: "tag warn" }, s.name)), r.slots.some((s) => s.pii) ? null : "none") : null));
        document.getElementById("rt-tools").replaceChildren(h("div", { class: "tbl-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Tool", "Effect", "Policy"].map((x) => h("th", {}, x)))),
          h("tbody", {}, (r.tools || []).map((t) => h("tr", {}, h("td", { class: "mono xs" }, t.name), h("td", { class: "xs" }, t.side_effect_class || t.detail || "–"),
            h("td", { class: "xs" }, [t.execution_policy, t.requires_confirmations ? `needs ${t.requires_confirmations} confirmations` : null, t.requires_all_required_slots ? "all slots filled" : null].filter(Boolean).join(" · ") || "–")))))));
      } catch (e) { rt.replaceChildren(errorBox(e)); }
    })();
    return body;
  }

  // ---------- Calls ----------
  async function calls(params) {
    const status = params.get("status") || "all";
    const here = location.hash;
    const toggle = h("div", { class: "row", role: "tablist" }, ["all", "live"].map((s) => h("a", { class: `btn sm ${status === s ? "primary" : ""}`, href: `#/calls?status=${s}`, role: "tab", "aria-selected": status === s ? "true" : "false" }, s === "all" ? "All" : "Live")));
    shell("calls", "Calls", toggle, loading());
    const draw = async () => {
      if (location.hash !== here) return;
      let d;
      try { d = await api(`/v1/calls?status=${status}`); } catch (e) { shell("calls", "Calls", toggle, errorBox(e)); return; }
      const live = d.items.filter((c) => c.status === "live").length;
      const note = h("p", { class: "xs muted", "aria-live": "polite" }, live || status === "live" ? `Refreshing every 3 s · ${live} live · updated ${new Date().toLocaleTimeString()}` : "No call is live, so the list isn't refreshing.");
      const body = d.items.length ? h("div", { class: "panel tbl-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, ["Started", "Agent", "Rev", "Status", "Disposition", "Turns", "Reply p50", "Duration", "Flags"].map((x) => h("th", {}, x)))),
        h("tbody", {}, d.items.map((c) => h("tr", { class: "click", tabindex: "0", onclick: () => { location.hash = `#/calls/${c.id}`; }, onkeydown: (e) => { if (e.key === "Enter") location.hash = `#/calls/${c.id}`; } },
          h("td", { class: "xs" }, fmtTime(c.started_at || c.created_at), c.is_test ? [" ", h("span", { class: "tag plain" }, "test")] : null),
          h("td", {}, c.agent_id), h("td", { class: "mono" }, c.revision),
          h("td", {}, h("span", { class: `tag ${c.status === "failed" ? "bad" : c.status === "live" ? "ok" : "plain"}` }, c.status)),
          h("td", {}, c.disposition || "–"), h("td", { class: "mono" }, c.turns), h("td", { class: "mono" }, ms(c.latency_p50_ms)),
          h("td", { class: "mono" }, `${c.duration_s}s`), h("td", {}, c.flags.map((f) => h("span", { class: "tag warn" }, f)))))))) :
        empty(status === "live" ? "No live calls." : "No calls yet.", `/v1/calls?status=${status}`, "Calls appear when the LiveKit worker reports call_started for a server-minted session.");
      shell("calls", "Calls", toggle, h("div", { class: "stack" }, note, body));
      if (live || status === "live") poll(draw, 3000);
    };
    await draw();
  }

  function waterfall(m) {
    const segs = [["STT final", m.transcription_delay], ["End of turn", m.end_of_turn_delay], ["Reply 1st token", m.llm_node_ttft], ["TTS 1st audio", m.tts_node_ttfb], ["Total", m.e2e_latency]];
    const max = Math.max(0.001, ...segs.map((s) => s[1] || 0));
    const have = segs.filter((s) => typeof s[1] === "number");
    if (!have.length) return h("p", { class: "xs muted" }, "No timings on this turn.");
    return h("div", { class: "wf" }, have.map(([k, v]) => h("div", { class: "seg" }, h("span", { class: "muted" }, k), h("i", { style: `width:${(v / max) * 100}%` }), h("span", { class: "mono" }, `${Math.round(v * 1000)}`))));
  }

  const TABS_CALL = [["conversation", "Conversation"], ["trace", "Turn trace"], ["state", "State"], ["events", "Event log"], ["review", "Review"]];

  async function callDetail(id, params) {
    const tab = params.get("tab") || "conversation";
    const here = location.hash;
    shell("calls", id, null, loading());
    let tags;
    try { tags = await api("/v1/qa/tags"); } catch (e) { shell("calls", "Call", null, errorBox(e)); return; }
    const draw = async () => {
      if (location.hash !== here) return;
      let c, t, ev;
      try { [c, t, ev] = await Promise.all([api(`/v1/calls/${id}`), api(`/v1/calls/${id}/turns`), tab === "events" ? api(`/v1/calls/${id}/events`) : Promise.resolve(null)]); }
      catch (e) { shell("calls", "Call", null, errorBox(e)); return; }
      const tabs = h("div", { class: "row", role: "tablist", "aria-label": "Call review" }, TABS_CALL.map(([k, l]) =>
        h("a", { class: `btn sm ${tab === k ? "primary" : ""}`, href: `#/calls/${id}?tab=${k}`, role: "tab", "aria-selected": tab === k ? "true" : "false" }, l)));
      const live = c.status === "live";
      const main = tab === "trace" ? traceView(t.items) : tab === "state" ? stateView(t.items) : tab === "events" ? eventView(ev.items) : tab === "review" ? reviewView(c, id, tags) : conversationView(t.items, id);
      const body = h("div", { class: "grid-side" },
        h("div", { class: "stack" }, tabs, live ? h("p", { class: "xs muted", "aria-live": "polite" }, `Live · refreshing every 2 s · ${new Date().toLocaleTimeString()}`) : null, main),
        callSide(c));
      shell("calls", `Call ${id.slice(5, 13)}`, h("a", { class: "btn sm", href: "#/calls" }, "All calls"), body);
      if (live && tab !== "review") poll(draw, 2000);
    };
    await draw();
  }

  function conversationView(items, id) {
    if (!items.length) return empty("No turns recorded.", `/v1/calls/${id}/turns`, "The worker posts turns as they happen. A call that never connected has none.");
    return h("div", { class: "stack" }, items.map((x) => h("article", { class: "turn" },
      h("div", { class: "n" }, `#${x.n}`),
      h("div", {}, x.user_text != null ? h("p", { class: "say user" }, x.user_text || "(empty)") : null,
        x.agent_text ? h("p", { class: "say agent" }, x.agent_text, x.interrupted ? [" ", h("span", { class: "tag warn" }, "interrupted")] : null) : null,
        x.decision ? h("p", { class: "xs muted" }, `decision · ${x.decision.kind || ""}`, x.decision.repair ? ` · repair: ${x.decision.repair.cause}, level ${x.decision.repair.level}` : "", x.decision.repeat_avoided ? " · repeat avoided" : "") : null),
      h("div", { class: "side" }, waterfall(x.metrics || {}), x.user_confidence != null ? h("p", { class: "xs muted" }, `STT confidence ${x.user_confidence}`) : x.user_text != null ? h("p", { class: "xs muted" }, "typed or screen action") : null))));
  }

  function traceView(items) {
    const keys = [["transcription_delay", "STT"], ["end_of_turn_delay", "EOT"], ["llm_node_ttft", "Reply"], ["tts_node_ttfb", "TTS"], ["e2e_latency", "Total"]];
    if (!items.length) return empty("No turns recorded.", "/v1/calls/{id}/turns");
    const s = (v) => (typeof v === "number" ? Math.round(v * 1000) : "–");
    return h("section", { class: "panel tbl-wrap" }, h("h2", {}, "Turn trace ", h("span", { class: "muted" }, "ms, server clock")), h("table", {},
      h("thead", {}, h("tr", {}, ["#", "Decision", ...keys.map((k) => k[1]), "Conf", "Interrupted"].map((x) => h("th", {}, x)))),
      h("tbody", {}, items.map((x) => { const m = x.metrics || {}; return h("tr", {},
        h("td", { class: "mono" }, x.n), h("td", { class: "xs" }, (x.decision && x.decision.kind) || (x.user_text == null ? "agent only" : "–")),
        keys.map(([k]) => h("td", { class: "mono xs" }, s(m[k]))),
        h("td", { class: "mono xs" }, x.user_confidence ?? "–"), h("td", {}, x.interrupted ? h("span", { class: "tag warn" }, "yes") : "")); }))));
  }

  function stateView(items) {
    const ds = items.filter((x) => x.decision);
    if (!ds.length) return empty("No decisions recorded.", "/v1/calls/{id}/turns → decision", "Decisions are posted by the agent for every caller turn.");
    return h("div", { class: "stack" }, ds.map((x) => { const d = x.decision; return h("section", { class: "panel" },
      h("h2", {}, `#${x.n} · ${d.kind || "decision"}`, h("span", { class: "muted" }, d.case_status || "")),
      h("dl", { class: "kv" },
        d.filled_slots ? [h("dt", {}, "Filled"), h("dd", { class: "mono xs" }, Object.entries(d.filled_slots).map(([k, v]) => `${k}=${v}`).join(" · ") || "–")] : null,
        d.missing_slots ? [h("dt", {}, "Missing"), h("dd", { class: "mono xs" }, d.missing_slots.join(", ") || "none")] : null,
        d.confirmation_count != null ? [h("dt", {}, "Confirmations"), h("dd", { class: "mono" }, `${d.confirmation_count} · rev ${d.draft_revision ?? "–"}`)] : null,
        d.active_goal ? [h("dt", {}, "Next goal"), h("dd", { class: "mono xs" }, d.active_goal)] : null,
        d.repair ? [h("dt", {}, "Repair"), h("dd", { class: "xs" }, `${d.repair.cause} · level ${d.repair.level}`)] : null,
        d.safety_verdict && d.safety_verdict.priority && d.safety_verdict.priority !== "NONE" ? [h("dt", {}, "Safety"), h("dd", { class: "xs" }, `${d.safety_verdict.priority} ${d.safety_verdict.rule_code || ""} → ${d.safety_verdict.emergency_number || ""}`)] : null,
        d.handoff_available === false ? [h("dt", {}, "Handoff"), h("dd", { class: "xs" }, "asked; none available (said so)")] : null),
      h("details", {}, h("summary", { class: "xs muted" }, "Raw decision"), h("pre", { class: "log" }, JSON.stringify(d, null, 1)))); }));
  }

  function eventView(items) {
    if (!items.length) return empty("No events.", "/v1/calls/{id}/events");
    const brief = (e) => { const d = e.data || {}; if (d.text) return d.text; if (d.new) return `${d.old} → ${d.new}`; return d.kind || d.action || d.reason || d.error || ""; };
    return h("section", { class: "panel tbl-wrap" }, h("h2", {}, `${items.length} events`), h("table", {},
      h("thead", {}, h("tr", {}, ["Seq", "At", "Kind", "Detail"].map((x) => h("th", {}, x)))),
      h("tbody", {}, items.map((e) => h("tr", {}, h("td", { class: "mono xs" }, e.seq), h("td", { class: "mono xs" }, new Date(e.at * 1000).toLocaleTimeString()),
        h("td", {}, h("span", { class: `tag ${e.kind === "error" ? "bad" : e.kind === "decision" ? "ok" : "plain"}` }, e.kind)),
        h("td", { class: "xs" }, String(brief(e)).slice(0, 160)))))));
  }

  function callSide(c) {
    return h("div", { class: "stack" },
      h("section", { class: "panel" }, h("h2", {}, "Call"),
        h("dl", { class: "kv" },
          h("dt", {}, "Agent"), h("dd", {}, `${c.agent_id} @ rev ${c.revision}`), h("dt", {}, "Status"), h("dd", {}, c.status),
          h("dt", {}, "Disposition"), h("dd", {}, c.disposition || "pending"), h("dt", {}, "End reason"), h("dd", {}, c.end_reason || "–"),
          h("dt", {}, "Started"), h("dd", {}, fmtTime(c.started_at)), h("dt", {}, "Duration"), h("dd", {}, `${c.duration_s}s`),
          h("dt", {}, "Test call"), h("dd", {}, c.is_test ? "yes" : "no"),
          h("dt", {}, "Completion"), h("dd", {}, c.completion ? `${c.completion.status} ${c.completion.steps}` : "not queued"),
          h("dt", {}, "Audio"), h("dd", {}, c.audio.reason))),
      h("section", { class: "panel" }, h("h2", {}, "Providers (frozen at call start)"), c.providers ? h("pre", { class: "log" }, JSON.stringify(c.providers, null, 1)) : h("p", { class: "muted small" }, "Not reported (call_started missing).")),
      h("section", { class: "panel" }, h("h2", {}, "Cases & receipts"),
        c.cases.length ? c.cases.map((k) => h("p", { class: "small" }, h("a", { class: "mono", href: `#/cases/${k.id}` }, k.id), " ", h("span", { class: "tag plain" }, k.status), k.sandbox ? [" ", h("span", { class: "tag stamp" }, "sandbox · test only")] : null)) : h("p", { class: "muted small" }, "No case."),
        c.receipts.map((r) => h("p", { class: "xs mono" }, `${r.action}: ${r.outcome}${r.sandbox ? " (sandbox)" : ""} · ref ${r.external_reference || "none"}`))));
  }

  function reviewView(c, id, tags) {
    const qaSel = h("div", { class: "row" }, tags.tags.map((tg) => h("label", { class: "tag plain" }, h("input", { type: "checkbox", value: tg }), tg)));
    const qaNote = h("input", { type: "text", placeholder: "Note (no personal data)", "aria-label": "QA note" });
    const qaOut = h("div");
    const revInput = h("input", { type: "number", min: "1", value: c.revision, "aria-label": "Replay revision", style: "width:90px" });
    const replayOut = h("div");
    return h("div", { class: "stack" },
      h("section", { class: "panel stack" }, h("h2", {}, "QA review ", h("span", { class: "muted" }, c.qa ? `auto: ${c.qa.auto_tags} · sampled ${c.qa.sampled ? "yes" : "no"}` : "not sampled yet")),
        qaSel, qaNote, h("button", { class: "btn sm", onclick: async () => {
          const picked = [...qaSel.querySelectorAll("input:checked")].map((i) => i.value);
          try { await api(`/v1/calls/${id}/qa`, { method: "POST", body: { tags: picked, note: qaNote.value } }); qaOut.replaceChildren(h("div", { class: "alert ok" }, "Saved.")); } catch (e) { qaOut.replaceChildren(errorBox(e)); }
        } }, "Save review"), qaOut),
      h("section", { class: "panel stack" }, h("h2", {}, "Replay on another revision"),
        h("p", { class: "xs muted" }, "Feeds this call's caller turns (scrubbed text) to the chosen revision and compares replies."),
        h("div", { class: "row" }, revInput, h("button", { class: "btn sm", onclick: async () => {
          replayOut.replaceChildren(loading());
          try {
            const r = await api(`/v1/calls/${id}/replay`, { method: "POST", body: { revision: Number(revInput.value) } });
            replayOut.replaceChildren(h("p", { class: "small" }, `${r.changed} of ${r.turns.length} replies changed.`),
              r.turns.map((x) => h("div", { class: "small", style: "border-top:1px solid var(--line);padding:6px 0" }, h("div", { class: "muted xs" }, x.caller), h("div", {}, x.replayed), x.same ? null : h("div", { class: "xs muted" }, `was: ${x.original}`))));
          } catch (e) { replayOut.replaceChildren(errorBox(e)); }
        } }, "Replay")), replayOut));
  }

  // ---------- Cases ----------
  async function cases(params) {
    const status = params.get("status") || "";
    shell("cases", "Cases", null, loading());
    try {
      const d = await api(`/v1/cases${status ? `?status=${status}` : ""}`);
      const sel = h("select", { "aria-label": "Status", onchange: (e) => { location.hash = e.target.value ? `#/cases?status=${e.target.value}` : "#/cases"; } },
        ["", "SEALED", "QUEUED", "SENT", "FAILED"].map((x) => h("option", { value: x, selected: x === status }, x || "Any status")));
      const body = h("div", { class: "stack" },
        h("p", { class: "why" }, "A case exists only after the caller sealed it with two confirmations of the same draft revision. Sandbox cases stop at SENT with no office reference."),
        d.items.length ? h("div", { class: "panel tbl-wrap" }, h("table", {},
          h("thead", {}, h("tr", {}, ["Case", "Status", "Agent", "Channel", "Sandbox", "Office ref", "Created"].map((x) => h("th", {}, x)))),
          h("tbody", {}, d.items.map((c) => h("tr", { class: "click", tabindex: "0", onclick: () => { location.hash = `#/cases/${c.id}`; }, onkeydown: (e) => { if (e.key === "Enter") location.hash = `#/cases/${c.id}`; } },
            h("td", { class: "mono xs" }, c.id), h("td", {}, h("span", { class: `tag ${c.status === "FAILED" ? "bad" : "plain"}` }, c.status)), h("td", { class: "xs" }, c.agent_id),
            h("td", { class: "xs" }, c.channel_id || "–"), h("td", {}, c.sandbox ? h("span", { class: "tag stamp" }, "test only") : "no"),
            h("td", { class: "xs" }, c.office_reference || "none"), h("td", { class: "xs" }, fmtTime(c.created_at)))))))
          : empty("No cases.", "/v1/cases", "A case appears when a caller seals a draft."));
      shell("cases", "Cases", sel, body);
    } catch (e) { shell("cases", "Cases", null, errorBox(e)); }
  }

  async function caseDetail(id) {
    shell("cases", id, null, loading());
    try {
      const c = await api(`/v1/cases/${id}`);
      const LABEL = { category: "Issue", location_address: "Place", ward: "Ward", zone: "Zone", jurisdiction: "Jurisdiction", target_agency: "Office (derived)", duration: "Since" };
      const body = h("div", { class: "grid-side" },
        h("div", { class: "stack" },
          h("section", { class: "panel stack" }, h("h2", {}, "Formal petition ", h("span", { class: "muted" }, c.sandbox ? "sandbox · not sent to any office" : "")),
            c.petition ? h("pre", { class: "log petition-text" }, c.petition)
              : h("div", { class: "empty" }, h("b", {}, "Petition hidden for this role."), h("div", {}, c.petition_hidden || "No petition stored."))),
          h("section", { class: "panel" }, h("h2", {}, "Routing evidence ", h("span", { class: "muted" }, "slots that chose the office")),
            Object.keys(c.routing || {}).length ? h("dl", { class: "kv" }, Object.entries(c.routing).map(([k, v]) => [h("dt", {}, LABEL[k] || k), h("dd", {}, String(v))]))
              : h("p", { class: "muted small" }, "No routing slots on this case."),
            h("p", { class: "xs muted", style: "margin-top:8px" }, "Ward and office come from the civic resolver (gazetteer + department taxonomy). No resolver confidence is stored per case yet."))),
        h("div", { class: "stack" },
          h("section", { class: "panel" }, h("h2", {}, "Case"), h("dl", { class: "kv" },
            h("dt", {}, "Status"), h("dd", {}, c.status), h("dt", {}, "Sandbox"), h("dd", {}, c.sandbox ? "yes (test only)" : "no"),
            h("dt", {}, "Office ref"), h("dd", {}, c.office_reference || "none"), h("dt", {}, "Channel"), h("dd", {}, c.channel_id || "–"),
            h("dt", {}, "Call"), h("dd", {}, h("a", { href: `#/calls/${c.call_id}` }, c.call_id)), h("dt", {}, "Created"), h("dd", {}, fmtTime(c.created_at)))),
          h("section", { class: "panel" }, h("h2", {}, "Dispatch"),
            c.outbox.length ? c.outbox.map((o) => h("div", { class: "small" }, h("span", { class: "mono xs" }, o.id), " ", o.kind, " ", h("span", { class: `tag ${o.status === "dead" ? "bad" : o.status === "sent" ? "ok" : "plain"}` }, o.status), ` · ${o.attempts} attempts`, o.last_error ? h("div", { class: "xs muted" }, o.last_error) : null)) : h("p", { class: "muted small" }, "Not queued yet."),
            (c.receipts || []).map((r) => h("p", { class: "xs mono" }, `${r.action}: ${r.outcome}${r.sandbox ? " (sandbox)" : ""} · ref ${r.external_reference || "none"} · ${fmtTime(r.at)}`))),
          h("section", { class: "panel" }, h("h2", {}, "Audit trail"),
            h("ol", { class: "audit" }, c.transitions.map((t) => h("li", { class: "small" }, h("b", {}, `${t.from_status || "–"} → ${t.to_status}`), h("div", { class: "xs muted" }, `${t.actor} · ${fmtTime(t.at)}`), t.reason ? h("div", { class: "xs" }, t.reason) : null))))));
      shell("cases", id, h("a", { class: "btn sm", href: "#/cases" }, "All cases"), body);
    } catch (e) { shell("cases", "Case", null, errorBox(e)); }
  }

  // ---------- Evals ----------
  async function evals() {
    shell("evals", "Evals", null, loading());
    try {
      const [ag, runs] = await Promise.all([api("/v1/agents"), api("/v1/evals")]);
      const agentSel = h("select", { id: "ev-agent" }, ag.items.map((a) => h("option", { value: a.id }, a.name)));
      const suiteSel = h("select", { id: "ev-suite" });
      const revIn = h("input", { type: "number", id: "ev-rev", min: "1", placeholder: "latest" });
      const repIn = h("input", { type: "number", id: "ev-rep", min: "1", max: "10", value: "1" });
      const out = h("div");
      const loadSuites = async () => {
        const s = await api(`/v1/evals/suites/${agentSel.value}`);
        suiteSel.replaceChildren(...s.items.map((x) => h("option", { value: x.suite }, `${x.suite} (${x.cases} cases)`)));
      };
      agentSel.addEventListener("change", loadSuites);
      await loadSuites();
      const form = h("form", { class: "panel stack", onsubmit: async (ev) => {
        ev.preventDefault();
        try {
          const r = await api("/v1/evals/run", { method: "POST", body: { agent_id: agentSel.value, suite: suiteSel.value, repeat: Number(repIn.value || 1), revision: revIn.value ? Number(revIn.value) : null } });
          out.replaceChildren(h("div", { class: "alert ok" }, `Started ${r.run_id} on rev ${r.revision}. `, h("a", { href: `#/evals/${r.run_id}` }, "Watch it")));
        } catch (e) { out.replaceChildren(errorBox(e)); }
      } },
        h("h2", {}, "Run a suite"),
        h("div", { class: "grid2" }, h("label", { class: "f", for: "ev-agent" }, "Agent", agentSel), h("label", { class: "f", for: "ev-suite" }, "Suite", suiteSel),
          h("label", { class: "f", for: "ev-rev" }, "Revision", h("span", { class: "h" }, "Empty = latest draft"), revIn), h("label", { class: "f", for: "ev-rep" }, "Repeat", h("span", { class: "h" }, "Runs every case N times; flaky cases show as k/N"), repIn)),
        h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, "Run")), out);
      const list = runs.items.length ? h("div", { class: "panel tbl-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, ["Started", "Agent", "Rev", "Suite", "Repeat", "Status", "Pass rate"].map((x) => h("th", {}, x)))),
        h("tbody", {}, runs.items.map((r) => h("tr", { class: "click", tabindex: "0", onclick: () => { location.hash = `#/evals/${r.id}`; } },
          h("td", { class: "xs" }, fmtTime(r.created_at)), h("td", {}, r.agent_id), h("td", { class: "mono" }, r.revision), h("td", {}, r.suite), h("td", { class: "mono" }, r.repeat),
          h("td", {}, h("span", { class: `tag ${r.status === "done" ? "ok" : r.status === "failed" ? "bad" : "plain"}` }, r.status)), h("td", { class: "mono" }, pct(r.pass_rate))))))) :
        empty("No eval runs yet.", "/v1/evals", "Run a suite above. CI runs the same suites on every push.");
      shell("evals", "Evals", null, h("div", { class: "stack" }, h("p", { class: "why" }, "Scripted multi-turn cases run through the same agent classes the voice worker uses. The publish gate reads these runs."), form, list));
    } catch (e) { shell("evals", "Evals", null, errorBox(e)); }
  }

  async function evalDetail(id) {
    shell("evals", id, null, loading());
    try {
      const r = await api(`/v1/evals/${id}`);
      if (r.status === "running") setTimeout(() => { if (location.hash === `#/evals/${id}`) route(); }, 1500);
      const rep = r.report;
      const body = h("div", { class: "stack" },
        h("div", { class: "tiles" }, [["Status", r.status], ["Pass rate", pct(r.pass_rate)], ["Cases", rep ? rep.cases : "–"], ["Skipped", rep ? rep.skipped : "–"], ["Repeat", r.repeat], ["Duration", rep && rep.duration_s != null ? `${rep.duration_s}s` : "–"]].map(([k, v]) => h("div", { class: "tile" }, h("div", { class: "k" }, k), h("div", { class: "v" }, v)))),
        rep && rep.error ? h("div", { class: "alert bad" }, rep.error) : null,
        rep && rep.results ? h("div", { class: "panel tbl-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Case", "Passes", "Failures / note"].map((x) => h("th", {}, x)))),
          h("tbody", {}, rep.results.map((c) => h("tr", {},
            h("td", { class: "mono xs" }, c.id),
            h("td", {}, h("span", { class: `tag ${c.skipped === c.runs ? "plain" : c.passes === c.runs - c.skipped ? "ok" : "bad"}` }, c.skipped === c.runs ? "skipped" : `${c.passes}/${c.runs - c.skipped}`)),
            h("td", { class: "xs" }, (c.last && c.last.skipped) || ((c.last && c.last.failures) || []).slice(0, 3).join(" · ") || (c.last && c.last.reply ? `reply: ${c.last.reply}` : "")))))))
          : null);
      shell("evals", `${r.suite} · ${r.agent_id} rev ${r.revision}`, h("a", { class: "btn sm", href: "#/evals" }, "All runs"), body);
    } catch (e) { shell("evals", "Eval", null, errorBox(e)); }
  }

  // ---------- Post-call ----------
  async function postcall() {
    shell("postcall", "Post-call", null, loading());
    try {
      const [o, cs] = await Promise.all([api("/v1/outbox"), api("/v1/cases")]);
      const body = h("div", { class: "stack" },
        h("p", { class: "why" }, "A separate worker finalises each call (summary → QA sample → case outbox → webhook) under a lease with checkpoints, then drains the outbox with backoff and a dead-letter queue. Sandbox deliveries stop at SENT and never carry an office reference."),
        h("section", { class: "panel" }, h("h2", {}, "Cases"), cs.items.length ? h("div", { class: "tbl-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Case", "Status", "Channel", "Sandbox", "Office ref", "Updated"].map((x) => h("th", {}, x)))),
          h("tbody", {}, cs.items.map((c) => h("tr", {}, h("td", { class: "mono xs" }, c.id), h("td", {}, h("span", { class: "tag plain" }, c.status)), h("td", { class: "xs" }, c.channel_id || "–"),
            h("td", {}, c.sandbox ? h("span", { class: "tag stamp" }, "test only") : "no"), h("td", { class: "xs" }, c.office_reference || "none"), h("td", { class: "xs" }, fmtTime(c.updated_at))))))) : empty("No cases.", "/v1/cases", "A case appears when a caller seals it with two spoken confirmations.")),
        h("section", { class: "panel" }, h("h2", {}, "Outbox"), o.items.length ? h("div", { class: "tbl-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Item", "Kind", "Status", "Attempts", "Last error", ""].map((x) => h("th", {}, x)))),
          h("tbody", {}, o.items.map((x) => h("tr", {}, h("td", { class: "mono xs" }, x.id), h("td", {}, x.kind), h("td", {}, h("span", { class: `tag ${x.status === "dead" ? "bad" : x.status === "sent" ? "ok" : "plain"}` }, x.status)),
            h("td", { class: "mono" }, `${x.attempts}/${x.max_attempts}`), h("td", { class: "xs" }, x.last_error || "–"),
            h("td", {}, x.status === "dead" ? h("button", { class: "btn sm", onclick: async () => { try { await api(`/v1/outbox/${x.id}/retry`, { method: "POST" }); route(); } catch (e) { alert(e.message); } } }, "Retry") : null)))))) : empty("Outbox is empty.", "/v1/outbox")),
        h("section", { class: "panel" }, h("h2", {}, "Completion jobs"), o.completion.length ? h("div", { class: "tbl-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Call", "Status", "Steps", "Attempts", "Last error"].map((x) => h("th", {}, x)))),
          h("tbody", {}, o.completion.map((x) => h("tr", {}, h("td", { class: "mono xs" }, h("a", { href: `#/calls/${x.call_id}` }, x.call_id)), h("td", {}, x.status), h("td", { class: "mono xs" }, x.steps), h("td", { class: "mono" }, x.attempts), h("td", { class: "xs" }, x.last_error || "–")))))) : empty("No completion jobs.", "/v1/outbox")));
      shell("postcall", "Post-call", null, body);
    } catch (e) { shell("postcall", "Post-call", null, errorBox(e)); }
  }

  // ---------- Coverage ----------
  async function coverage(params) {
    shell("coverage", "Blueprint coverage", null, loading());
    try {
      const d = await api("/v1/coverage");
      const agentIds = d.agents;
      const layerF = params.get("layer") || "";
      const statusF = params.get("status") || "";
      const q = (params.get("q") || "").toLowerCase();
      const codes = ["V", "B", "P", "S", "M", "N", "U"];
      const colors = { V: "var(--accent)", B: "var(--accent-soft)", P: "var(--warn-soft)", S: "var(--danger-soft)", M: "var(--danger)", N: "var(--line-strong)", U: "var(--raised)" };
      const counts = {};
      for (const a of agentIds) { counts[a] = Object.fromEntries(codes.map((c) => [c, 0])); }
      for (const c of d.concepts) for (const a of agentIds) counts[a][c.per_agent[a].status] += 1;
      const summary = h("div", { class: "grid2" }, agentIds.map((a) => h("section", { class: "panel" }, h("h2", {}, a, h("span", { class: "muted" }, `${d.concepts.length} concepts`)),
        h("div", { class: "layer-bar", role: "img", "aria-label": codes.map((c) => `${d.status_codes[c]} ${counts[a][c]}`).join(", ") }, codes.map((c) => h("span", { style: `width:${(counts[a][c] / d.concepts.length) * 100}%;background:${colors[c]}` }))),
        h("div", { class: "row", style: "margin-top:8px" }, codes.map((c) => h("span", { class: "xs" }, h("span", { class: `st ${c}` }, c), ` ${d.status_codes[c]} ${counts[a][c]}`))))));
      const setParam = (k, v) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); location.hash = `#/coverage?${p}`; };
      const layerSel = h("select", { "aria-label": "Layer", onchange: (e) => setParam("layer", e.target.value) }, h("option", { value: "" }, "All layers"),
        [...new Set(d.concepts.map((c) => c.layer))].map((l) => h("option", { value: l, selected: l === layerF }, `${l} · ${d.concepts.find((c) => c.layer === l).layer_name}`)));
      const statusSel = h("select", { "aria-label": "Status", onchange: (e) => setParam("status", e.target.value) }, h("option", { value: "" }, "Any status"), codes.map((c) => h("option", { value: c, selected: c === statusF }, `${c} · ${d.status_codes[c]}`)));
      const search = h("input", { type: "text", value: q, placeholder: "Search concepts", "aria-label": "Search concepts", onchange: (e) => setParam("q", e.target.value) });
      const rows = d.concepts.filter((c) => (!layerF || c.layer === layerF) && (!statusF || agentIds.some((a) => c.per_agent[a].status === statusF)) && (!q || `${c.id} ${c.title}`.toLowerCase().includes(q)));
      const list = h("section", { class: "panel" }, h("h2", {}, `${rows.length} concepts`, h("span", { class: "muted" }, `status per agent: ${agentIds.join(" · ")} · build 5 for reference`)),
        rows.map((c, i) => [i === 0 || rows[i - 1].layer !== c.layer ? h("h3", { class: "layer-h" }, `${c.layer} · ${c.layer_name}`) : null, h("details", { class: "concept" },
          h("summary", {}, h("span", { class: "mono xs" }, c.id), h("span", { class: "small" }, c.title),
            h("span", { class: "row" }, agentIds.map((a) => h("span", { class: `st ${c.per_agent[a].status}`, title: `${a}: ${d.status_codes[c.per_agent[a].status]}` }, c.per_agent[a].status)), h("span", { class: "st U", title: "build 5" }, `b5:${c.build5 || "?"}`))),
          h("div", { class: "body" },
            h("div", {}, h("b", { class: "xs" }, "Criteria"), h("ul", { class: "crit" }, c.criteria.map((x) => h("li", { class: "small" }, x)))),
            agentIds.map((a) => { const e = c.per_agent[a]; return h("div", { class: "ev" }, h("b", { class: "xs" }, `${a}: ${d.status_codes[e.status]}`), e.note ? h("p", { class: "small" }, e.note) : null,
              e.evidence && e.evidence.length ? h("ul", { class: "evl" }, e.evidence.map((x) => h("li", { class: "xs" }, x.href ? h("a", { href: x.href, target: x.href.startsWith("#") ? null : "_blank", rel: "noopener" }, x.label) : x.label))) : null); }),
            c.references.length ? h("p", { class: "xs muted" }, "References: ", c.references.map((r) => typeof r === "string" ? r : `${r.repo || ""} ${r.path || ""}`.trim()).join(" · ")) : null))]));
      shell("coverage", "Blueprint coverage", null, h("div", { class: "stack" },
        h("p", { class: "why" }, `Reads docs/blueprint/BLUEPRINT.json (${d.concepts.length} concepts) and coverage/coverage.json (assessed ${d.coverage_generated || "never"}). "Verified" needs a test id, eval run or recorded call as evidence; everything else is a claim. Unassessed concepts show as U.`),
        summary, h("div", { class: "row" }, layerSel, statusSel, h("div", { style: "flex:1;min-width:180px" }, search)), list));
    } catch (e) { shell("coverage", "Blueprint coverage", null, errorBox(e)); }
  }

  // ---------- router ----------
  async function route() {
    clearTimeout(pollTimer);
    const raw = location.hash.replace(/^#\/?/, "") || "overview";
    const [path, qs] = raw.split("?");
    const params = new URLSearchParams(qs || "");
    const parts = path.split("/");
    if (!token) { signIn(); return; }
    if (!me) {
      try { me = await api("/v1/me"); } catch (e) { if (e.status === 401) { signOut(); return; } $app.replaceChildren(h("main", { class: "signin", id: "main" }, errorBox(e))); return; }
    }
    if (parts[0] === "signin") { location.hash = "#/overview"; return; }
    if (parts[0] === "overview") return overview(params);
    if (parts[0] === "agents" && parts[1]) return agentDetail(parts[1], params);
    if (parts[0] === "agents") return agents();
    if (parts[0] === "calls" && parts[1]) return callDetail(parts[1], params);
    if (parts[0] === "calls") return calls(params);
    if (parts[0] === "evals" && parts[1]) return evalDetail(parts[1]);
    if (parts[0] === "evals") return evals();
    if (parts[0] === "postcall") return postcall();
    if (parts[0] === "cases" && parts[1]) return caseDetail(parts[1]);
    if (parts[0] === "cases") return cases(params);
    if (parts[0] === "coverage") return coverage(params);
    shell("", "Not found", null, empty("No such screen.", null, `#/${path}`));
  }
  window.addEventListener("hashchange", route);
  route();
})();
