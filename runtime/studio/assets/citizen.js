/* NammaKural citizen app (/call): welcome & consent, live call, safety interrupt, read-back & seal, receipt, history.
   Real data only: the live slip is the agent's nk.card packet; status comes from GET /v1/public/cases/{id}.
   Text-only DOM (never innerHTML with data). History is per-browser (localStorage) and holds case ids only. */
(() => {
  "use strict";
  const $app = document.getElementById("app");
  const agent = new URLSearchParams(location.search).get("agent") || "civic-grievance";
  const HIST_KEY = "nk.cases";

  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  const PATHS = {
    mic: "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3",
    check: "M20 6 9 17l-5-5",
    arrow: "M5 12h14M13 6l6 6-6 6",
    alert: "M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01",
    phone: "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z",
    end: "M18 6 6 18M6 6l12 12",
    key: "M4 6h16v12H4zM8 10h.01M12 10h.01M16 10h.01M8 14h8",
    clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
    inbox: "M22 12h-6l-2 3h-4l-2-3H2M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z",
    list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    back: "M15 18l-6-6 6-6",
    copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  };
  function icon(name, cls) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", `i ${cls || ""}`);
    svg.setAttribute("aria-hidden", "true");
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("d", PATHS[name]);
    svg.append(p);
    return svg;
  }
  const fmt = (t) => (t ? new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
  const telNumbers = (s) => [...new Set(String(s || "").match(/\b\d{3,4}\b/g) || [])];

  function readHist() { try { return JSON.parse(localStorage.getItem(HIST_KEY) || "[]"); } catch (_) { return []; } }
  function saveHist(item) {
    try {
      const list = readHist().filter((x) => x.case_id !== item.case_id);
      list.unshift(item);
      localStorage.setItem(HIST_KEY, JSON.stringify(list.slice(0, 30)));
    } catch (_) { /* storage blocked: the receipt still shows */ }
  }

  function top(title, ...right) {
    return h("header", { class: "ph-top" }, ...[].concat(title), h("span", { class: "spacer" }), ...right);
  }
  function histBtn() { return h("a", { class: "btn sm quiet", href: "#/history", "aria-label": "என் புகார்கள் · My requests" }, icon("list"), h("span", { class: "hide-narrow", lang: "ta" }, "என் புகார்கள்")); }
  function page(...kids) { $app.replaceChildren(h("div", { class: "c-wrap" }, ...kids)); }

  // ---------- 01 welcome & consent ----------
  function welcome() {
    stopCall();
    page(
      top(h("span", { class: "title" }, "நம்ம குரல்"), histBtn()),
      h("main", { class: "ph-body", id: "main", style: "justify-content:center" },
        h("h1", { class: "ta-lead", lang: "ta" }, "உங்க தெருவுல என்ன பிரச்சனை? பேசினா போதும்."),
        h("p", { class: "en-sub" }, "Tell us what's wrong on your street, in Tamil, Tanglish or English. We write it up as a petition draft."),
        h("ol", { class: "timeline", style: "margin-top:var(--s3)" },
          h("li", {}, h("span", { class: "dot done" }, icon("mic")), h("div", {}, h("b", { lang: "ta" }, "நீங்க பேசுங்க"), h("small", {}, "Describe the problem and the place"))),
          h("li", {}, h("span", { class: "dot done" }, icon("check")), h("div", {}, h("b", { lang: "ta" }, "நாங்க படிச்சு காட்டுவோம்"), h("small", {}, "We read it back; you confirm twice"))),
          h("li", {}, h("span", { class: "dot done" }, icon("arrow")), h("div", {}, h("b", { lang: "ta" }, "மனு வரைவு உங்களுக்கு"), h("small", {}, "You get the petition text to submit on the official portal or 1913. This test service does not send it to any office.")))),
      ),
      h("section", { class: "sheet", "aria-labelledby": "consent-h" },
        h("h2", { id: "consent-h", lang: "ta" }, "பதிவு செய்ய அனுமதி"),
        h("p", { class: "hint", lang: "ta" }, "நீங்க பேசுறது ஒரு AI உதவியாளரிடம், அரசு அதிகாரியிடம் அல்ல. உங்க சம்மதம் இல்லாமல் எதுவும் குறிக்கப்படாது. ஒலிப்பதிவு செய்யப்படாது."),
        h("p", { class: "hint" }, "You are talking to an AI, not an officer. Nothing is noted until you agree on the call (say ஆமா or tap the button). No audio is recorded."),
        h("button", { class: "btn primary big block", type: "button", onclick: () => startCall(true) }, icon("mic"), h("span", { lang: "ta" }, "சரி, பேசலாம்"), " · Start talking"),
        h("button", { class: "btn quiet block", type: "button", onclick: () => startCall(false) }, icon("key"), "Type instead (no microphone)"),
        h("p", { class: "hint c-msg", id: "msg", "aria-live": "polite" })));
  }

  // ---------- 02-05 live call ----------
  const STATE = {
    connecting: ["இணைக்கிறேன்", "Connecting…"], initializing: ["இணைக்கிறேன்", "Connecting…"],
    listening: ["கேட்டுட்டு இருக்கேன்", "Listening · speak any time, even over me"],
    thinking: ["யோசிக்கிறேன்", "Thinking"], speaking: ["பேசுறேன்", "Speaking · talk over me to interrupt"],
    idle: ["அழைப்பு முடிந்தது", "Call ended"],
  };
  let call = null; // {room, timer, t0, card, caps, mic, sealedShown, hazardDismissed}

  function stopCall() {
    if (!call) return;
    clearInterval(call.timer);
    try { if (call.room) call.room.disconnect(); } catch (_) { /* gone */ }
    call = null;
  }

  async function startCall(mic) {
    const msg = document.getElementById("msg");
    if (!window.LivekitClient) { msg.textContent = "The call library did not load. Check your connection and reload."; return; }
    msg.textContent = "Connecting…";
    let c;
    try {
      const r = await fetch("/v1/public/calls", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ agent_id: agent }) });
      c = await r.json();
      if (!r.ok) throw new Error((c.error && c.error.message) || r.statusText);
    } catch (e) { msg.textContent = `Could not start: ${e.message}`; return; }
    const LK = window.LivekitClient;
    const room = new LK.Room({ audioCaptureDefaults: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    call = { room, t0: Date.now(), state: "connecting", card: { stage: "consent", facts: [], missing: [] }, you: "", them: "", mic, hazardDismissed: false, note: "" };
    if (location.hash !== "#/live") location.hash = "#/live"; else renderLive();
    call.timer = setInterval(() => { const el = document.getElementById("timer"); if (el && call) { const s = Math.floor((Date.now() - call.t0) / 1000); el.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; } }, 1000);
    room.on(LK.RoomEvent.TrackSubscribed, (t) => { if (t.kind === "audio") { const el = t.attach(); el.setAttribute("data-agent-audio", ""); document.body.append(el); } });
    room.on(LK.RoomEvent.ParticipantAttributesChanged, (ch) => { const s = ch["lk.agent.state"]; if (s && call) { call.state = s; paintState(); } });
    room.on(LK.RoomEvent.Disconnected, () => {
      if (!call) return;
      clearInterval(call.timer); call.state = "idle"; call.ended = true;
      if (call.card && call.card.stage === "sealed" && call.card.case_id) { location.hash = `#/case/${call.card.case_id}`; return; }
      renderLive();
    });
    room.on(LK.RoomEvent.DataReceived, (payload, _p, _k, topic) => {
      if (topic !== "nk.card" || !call) return;
      try { call.card = JSON.parse(new TextDecoder().decode(payload)); } catch (_) { return; }
      if (call.card.stage === "sealed" && call.card.case_id) {
        saveHist({ case_id: call.card.case_id, subject_ta: call.card.subject_ta || "புகார்", at: Date.now() / 1000 });
      }
      renderLive();
    });
    room.registerTextStreamHandler("lk.transcription", async (reader, info) => {
      const mine = info.identity === room.localParticipant.identity;
      let text = "";
      for await (const chunk of reader) {
        text += chunk;
        if (!call) return;
        if (mine) call.you = text; else call.them = text;
        const el = document.getElementById(mine ? "cap-you" : "cap-them");
        if (el) el.textContent = text;
      }
    });
    try {
      await room.connect(c.livekit_url, c.token);
      if (mic) await room.localParticipant.setMicrophoneEnabled(true);
    } catch (e) { call.note = `Could not connect: ${e.message}`; renderLive(); }
  }

  function agentIdentity() {
    if (!call || !call.room) return null;
    const LK = window.LivekitClient;
    for (const p of call.room.remoteParticipants.values()) if (p.kind === LK.ParticipantKind.AGENT || p.attributes["lk.agent.state"]) return p.identity;
    return null;
  }
  async function control(payload) {
    const id = agentIdentity();
    if (!id) { call.note = "The helper hasn't joined yet. Try again in a moment."; renderLive(); return null; }
    try { return await call.room.localParticipant.performRpc({ destinationIdentity: id, method: "nk.control", payload: JSON.stringify(payload) }); }
    catch (e) { call.note = `Could not send: ${e.message}`; renderLive(); return null; }
  }

  function paintState() {
    const ring = document.getElementById("ring");
    if (!ring || !call) return;
    ring.dataset.state = call.state;
    const [ta, en] = STATE[call.state] || [call.state, ""];
    document.getElementById("st-ta").textContent = ta;
    document.getElementById("st-en").textContent = en;
  }

  function hazardBlock(hz) {
    const nums = telNumbers(hz.emergency_number);
    return h("section", { class: "hazard", role: "alert" },
      icon("alert", "big"),
      h("h2", { lang: "ta" }, "அவசரம்! உடனே அழையுங்க"),
      h("p", { lang: "ta" }, hz.message_ta),
      h("p", {}, `Emergency: ${hz.emergency_number}. Call first; the complaint can wait.`),
      nums.slice(0, 1).map((n) => h("a", { class: "btn big block", href: `tel:${n}` }, icon("phone"), `Call ${n}`)),
      nums.slice(1, 3).map((n) => h("a", { class: "btn ghost block", href: `tel:${n}` }, `Call ${n}`)),
      h("button", { class: "btn ghost block", type: "button", onclick: () => { call.hazardDismissed = true; renderLive(); } }, "Continue the complaint"));
  }

  function slip(card) {
    const rows = [];
    for (const f of card.facts || []) rows.push(h("dt", {}, f.label_ta, h("small", {}, f.label_en)), h("dd", {}, f.value));
    if (card.stage !== "sealed") for (const m of card.missing || []) rows.push(h("dt", {}, m.label_ta, h("small", {}, m.label_en)), h("dd", { class: "pending" }, "இன்னும் தேவை · still needed"));
    if (!rows.length) rows.push(h("dt", {}, "பிரச்சனை", h("small", {}, "Issue")), h("dd", { class: "pending" }, card.stage === "consent" ? "சம்மதத்துக்குப் பிறகு · after you agree" : "கேட்டுட்டு இருக்கேன் · listening…"));
    return h("section", { class: "slip", "aria-live": "polite", "aria-labelledby": "slip-h" },
      h("div", { class: "slip-head" }, h("h2", { id: "slip-h", lang: "ta" }, "உங்க புகார் · Your complaint"), h("span", { class: "stamp" }, `திருத்தம் ${card.revision || 0}`)),
      h("dl", {}, rows));
  }

  function confirmBox(card) {
    const need = card.required || 2, got = card.confirmations || 0;
    return h("section", { class: "inline-sheet", "aria-labelledby": "cf-h" },
      h("div", { class: "confirm-box" },
        h("div", {}, h("b", { id: "cf-h", lang: "ta" }, "\"உறுதி\" னு சொல்லுங்க"),
          h("div", { class: "hint" }, card.screen_confirm_used ? "Screen confirm counted. Now say உறுதி (or 'confirm') once." : "Tap Confirm once and say உறுதி once. Changing any detail resets the ticks.")),
        h("div", { class: "ticks", role: "img", "aria-label": `${got} of ${need} confirmations` },
          Array.from({ length: need }, (_, i) => h("span", { class: `tick ${i < got ? "done" : ""}` }, i < got ? icon("check") : null)))),
      h("button", { class: "btn primary block", type: "button", disabled: !card.can_confirm, onclick: (e) => { e.currentTarget.disabled = true; control({ action: "confirm" }); } }, icon("check"), "உறுதி · Confirm"));
  }

  function consentBox() {
    return h("section", { class: "inline-sheet", "aria-labelledby": "cs-h" },
      h("b", { id: "cs-h", lang: "ta" }, "உங்க விவரங்களை குறித்துக்கொள்ளலாமா?"),
      h("p", { class: "hint" }, "Say ஆமா (yes) or வேண்டாம் (no), or tap below. Saying no erases everything and ends the call."),
      h("button", { class: "btn primary block", type: "button", onclick: (e) => { e.currentTarget.disabled = true; control({ action: "consent" }); } }, "ஆமா, சம்மதம் · I agree"));
  }

  function sealedBox(card) {
    const s = card.submission || {};
    return h("section", { class: "inline-sheet", "aria-labelledby": "sd-h" },
      h("div", { class: "slip-head" }, h("h2", { id: "sd-h" }, card.case_id || "Draft"), h("span", { class: "tag stamp" }, "sealed · not sent")),
      h("p", { lang: "ta" }, "உங்கள் புகார் மனு தயார். இது எந்த அலுவலகத்திற்கும் அனுப்பப்படவில்லை."),
      s.note_ta ? h("p", { class: "small", lang: "ta" }, s.note_ta) : null,
      h("div", { class: "row" },
        s.portal ? h("a", { class: "btn sm", href: s.portal, target: "_blank", rel: "noopener" }, "Open the portal") : null,
        s.helpline ? h("a", { class: "btn sm", href: `tel:${s.helpline}` }, icon("phone"), `Call ${s.helpline}`) : null,
        card.case_id ? h("a", { class: "btn sm primary", href: `#/case/${card.case_id}` }, "Receipt & status") : null),
      card.petition ? h("details", {}, h("summary", { class: "small" }, "Petition text"), h("pre", { class: "petition" }, card.petition)) : null);
  }

  function renderLive() {
    if (!call) return;
    const card = call.card || {};
    const hz = card.hazard && !call.hazardDismissed ? hazardBlock(card.hazard) : null;
    const typeForm = h("form", { onsubmit: (e) => { e.preventDefault(); const i = e.currentTarget.querySelector("input"); const t = i.value.trim(); if (t) { control({ action: "text", text: t }); call.you = t; i.value = ""; const el = document.getElementById("cap-you"); if (el) el.textContent = t; } } },
      h("label", { class: "sr", for: "type-in" }, "Type instead of speaking"),
      h("input", { type: "text", id: "type-in", placeholder: "இங்கே டைப் செய்யுங்க · type here", autocomplete: "off", disabled: call.ended || card.stage === "sealed" }),
      h("button", { class: "btn", type: "submit", disabled: call.ended || card.stage === "sealed" }, "Send"));
    page(
      top([h("a", { class: "btn sm quiet", href: "#/", "aria-label": "Leave the call" }, icon("back")), h("span", { class: "title", lang: "ta" }, "புகார் அழைப்பு")], h("span", { class: "mono muted", id: "timer" }, "00:00")),
      hz,
      h("main", { class: "ph-body", id: "main" },
        h("div", { class: "voice" },
          h("div", { class: "ring", id: "ring", "data-state": call.state }, h("div", { class: "core" }, icon("mic"))),
          h("div", { class: "meter", "aria-hidden": "true" }, h("i"), h("i"), h("i"), h("i"), h("i")),
          h("div", { class: "state-label", role: "status", "aria-live": "polite" }, h("span", { class: "ta", id: "st-ta", lang: "ta" }), h("span", { class: "en", id: "st-en" })),
          call.mic ? null : h("p", { class: "hint" }, "Microphone off: type below. You will still hear the helper.")),
        h("div", { class: "caption" }, h("span", { class: "who" }, "நீங்க · You"), h("span", { id: "cap-you" }, call.you || "…")),
        h("div", { class: "caption agent" }, h("span", { class: "who" }, "நம்ம குரல்"), h("span", { id: "cap-them", lang: "ta" }, call.them || "…")),
        card.stage === "consent" && !call.ended ? consentBox() : null,
        slip(card),
        card.stage === "confirm" ? confirmBox(card) : null,
        card.stage === "sealed" ? sealedBox(card) : null,
        call.ended && card.stage !== "sealed" ? h("div", { class: "inline-sheet" }, h("b", {}, "Call ended"), h("p", { class: "hint" }, card.stage === "consent" ? "Nothing was recorded." : "The draft was not confirmed, so no case was created."), h("a", { class: "btn primary", href: "#/" }, "Start again")) : null,
        call.note ? h("p", { class: "hint", role: "status" }, call.note) : null),
      h("footer", { class: "ph-dock" }, typeForm,
        h("button", { class: "btn danger", type: "button", disabled: call.ended, onclick: () => { if (call && call.room) call.room.disconnect(); } }, icon("end"), h("span", { lang: "ta" }, "முடி"), " · End")));
    paintState();
  }

  // ---------- 06 receipt & status ----------
  const STEP = {
    SEALED: ["நீங்க உறுதி செய்தீங்க", "You confirmed the complaint twice", "check"],
    QUEUED: ["அனுப்ப வரிசையில்", "Queued by our post-call worker", "clock"],
    SENT: ["அனுப்பப்பட்டது (சோதனை)", "Sent to the sandbox only. No office received it.", "inbox"],
    ACKNOWLEDGED: ["அலுவலகம் பெற்றது", "Office receipt", "inbox"],
    RESOLVED: ["சரி செய்யப்பட்டது", "Resolved", "check"],
    CLOSED: ["முடிக்கப்பட்டது", "Closed", "check"],
    FAILED: ["அனுப்ப முடியவில்லை", "Sending failed", "alert"],
  };
  async function receipt(caseId) {
    stopCall();
    const body = h("main", { class: "ph-body", id: "main" }, h("p", { class: "muted" }, "Loading…"));
    page(top([h("a", { class: "btn sm quiet", href: "#/history", "aria-label": "Back to my requests" }, icon("back")), h("span", { class: "title mono" }, caseId)], histBtn()), body);
    let d;
    try {
      const r = await fetch(`/v1/public/cases/${encodeURIComponent(caseId)}`);
      d = await r.json();
      if (!r.ok) throw new Error((d.error && d.error.message) || r.statusText);
    } catch (e) { body.replaceChildren(h("div", { class: "alert bad", role: "alert" }, `Could not load the status: ${e.message}`), h("p", { class: "hint" }, "Reads GET /v1/public/cases/{case_id}")); return; }
    const local = readHist().find((x) => x.case_id === caseId);
    const done = new Set(d.timeline.map((x) => x.status));
    const lastAt = Object.fromEntries(d.timeline.map((x) => [x.status, x]));
    const order = d.sandbox ? ["SEALED", "QUEUED", "SENT"] : ["SEALED", "QUEUED", "SENT", "ACKNOWLEDGED", "RESOLVED"];
    for (const st of d.timeline.map((x) => x.status)) if (!order.includes(st)) order.push(st);
    const firstOpen = order.find((s) => !done.has(s));
    const by = { caller: "you", system: "our system", office: "the office" };
    body.replaceChildren(...[
      h("div", { class: "row" }, h("h1", { class: "ta-lead", style: "font-size:var(--t-lg)", lang: "ta" }, local ? local.subject_ta : "புகார்"), h("span", { class: `tag ${d.status === "FAILED" ? "bad" : "ok"}` }, d.status)),
      h("ol", { class: "timeline" }, order.map((s) => {
        const [ta, en, ic] = STEP[s] || [s, s, "clock"];
        const x = lastAt[s];
        return h("li", {}, h("span", { class: `dot ${x ? "done" : s === firstOpen ? "now" : ""}` }, icon(x ? ic : "clock")),
          h("div", {}, h("b", { lang: "ta" }, ta), h("small", {}, en, x ? ` · by ${by[x.by] || x.by} · ${fmt(x.at)}` : " · not yet")));
      })),
      d.office_reference ? h("p", {}, "Office reference ", h("span", { class: "mono" }, d.office_reference)) : null,
      d.sandbox ? h("div", { class: "honest" }, h("b", { lang: "ta" }, "இது சோதனை சேவை"),
        h("p", { class: "hint" }, "No office has received this complaint and none will reply. To file it, copy the petition from the call screen into the official portal, or call 1913 (Chennai) with the case details.")) : null,
      h("a", { class: "btn primary block", href: "#/" }, icon("mic"), h("span", { lang: "ta" }, "புதிய புகார்"), " · New complaint")].filter(Boolean));
  }

  // ---------- 07 my requests ----------
  async function history() {
    stopCall();
    const list = readHist();
    const body = h("main", { class: "ph-body", id: "main" });
    page(top(h("h1", { class: "title", lang: "ta" }, "என் புகார்கள்"), h("a", { class: "btn sm primary", href: "#/" }, icon("mic"), "New")), body);
    if (!list.length) {
      body.append(h("div", { class: "empty" }, h("b", {}, "No complaints on this device yet."), h("div", {}, "Sealed complaints are listed here by case id only (kept in this browser). Nothing is listed for drafts you didn't confirm.")));
      return;
    }
    const rows = list.map((x) => {
      const tag = h("span", { class: "tag plain" }, "…");
      fetch(`/v1/public/cases/${encodeURIComponent(x.case_id)}`).then((r) => r.ok ? r.json() : null).then((d) => {
        tag.textContent = d ? (d.sandbox && d.status === "SENT" ? "SENT · test" : d.status) : "not found";
        tag.className = `tag ${d ? "ok" : "warn"}`;
      }).catch(() => { tag.textContent = "offline"; });
      return h("a", { class: "list-item", href: `#/case/${x.case_id}` }, h("div", { class: "grow" }, h("b", { lang: "ta" }, x.subject_ta), h("div", { class: "hint mono" }, `${x.case_id} · ${fmt(x.at)}`)), tag);
    });
    body.append(h("div", {}, rows), h("p", { class: "hint" }, "Listed from this browser only. Clearing site data removes the list, not the cases."));
  }

  function route() {
    const raw = location.hash.replace(/^#\/?/, "");
    const parts = raw.split("/");
    if (parts[0] === "history") return history();
    if (parts[0] === "case" && parts[1]) return receipt(parts[1]);
    if (call && !call.ended && raw === "live") return renderLive();
    return welcome();
  }
  // UI gate hook (scripts/ui_check.py): render a card the real civic agent produced through the studio's
  // text-test API, to check each live stage's layout without a LiveKit call. It never sends anything.
  window.NKCitizenPreview = (card) => {
    if (!call) call = { room: null, t0: Date.now(), state: "listening", you: "", them: "", mic: true, hazardDismissed: false, preview: true, note: "Preview of a card from the studio text test (no call)." };
    call.card = card;
    renderLive();
  };
  window.addEventListener("hashchange", route);
  route();
})();
