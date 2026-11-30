/* EN | தமிழ் | both switch for the caller page. The page is written bilingually; this only chooses what shows.
   Combined "தமிழ் · English" strings are split into two spans, Tamil-only headings get an English line, and the
   caller's and agent's live captions are never hidden. Google Translate is turned off for this page (translate="no"). */
(function () {
  "use strict";
  const KEY = "nk.uilang";
  const EN = {
    "உங்க தெருவுல என்ன பிரச்சனை? பேசினா போதும்.": "What's wrong on your street? Just say it.",
    "பதிவு செய்ய அனுமதி": "Permission to note your complaint",
    "அவசரம்! உடனே அழையுங்க": "Emergency! Call now",
    "\"உறுதி\" னு சொல்லுங்க": "Say \"உறுதி\" (yes, confirm)",
    "உங்க விவரங்களை குறித்துக்கொள்ளலாமா?": "May we note your contact details?",
    "உங்கள் புகார் மனு தயார். இது எந்த அலுவலகத்திற்கும் அனுப்பப்படவில்லை.": "Your petition is ready. It has not been sent to any office.",
    "புகார் அழைப்பு": "Complaint call",
    "என் புகார்கள்": "My requests",
    "இது சோதனை சேவை": "This is a test service",
  };
  const TAMIL = /[஀-௿]/;
  const LATIN = /[A-Za-z]/;
  let mode = "both";
  try { mode = localStorage.getItem(KEY) || "both"; } catch (_) { /* storage blocked */ }

  function span(lang, text) { const s = document.createElement("span"); s.lang = lang; s.textContent = text; return s; }

  // "இன்னும் தேவை · still needed" -> <span lang=ta>…</span><span class=nk-sep> · </span><span lang=en>…</span>
  function splitPairs(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const hits = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const p = n.parentElement;
      if (!p || p.closest(".nk-keep, .nk-langbar, script, style") || p.dataset.nkSplit) continue;
      const t = n.nodeValue;
      const i = t.indexOf(" · ");
      if (i < 0) continue;
      const left = t.slice(0, i), right = t.slice(i + 3);
      if ((TAMIL.test(left) || left.trim() === "") && LATIN.test(right) && !TAMIL.test(right)) hits.push([n, left, right]);
    }
    for (const [n, left, right] of hits) {
      const frag = document.createDocumentFragment();
      if (left.trim()) frag.append(span("ta", left));
      const sep = document.createElement("span"); sep.className = "nk-sep"; sep.textContent = " · "; frag.append(sep);
      frag.append(span("en", right));
      n.parentElement.dataset.nkSplit = "1";
      n.replaceWith(frag);
    }
  }

  // Tamil-only headings and hints get an English twin, shown in English mode.
  function addTwins(root) {
    for (const el of root.querySelectorAll('[lang="ta"]')) {
      if (el.dataset.nkTwin || el.closest(".nk-keep")) continue;
      const en = EN[el.textContent.trim()];
      if (!en) continue;
      el.dataset.nkTwin = "1";
      const twin = el.cloneNode(false);
      twin.lang = "en"; twin.removeAttribute("id"); twin.classList.add("nk-twin"); twin.textContent = en;
      el.after(twin);
    }
  }

  // English-only paragraphs with no lang mark (outside the draft card and captions) are English.
  function markEnglish(root) {
    for (const el of root.querySelectorAll("p:not([lang])")) {
      if (el.closest(".nk-keep, .slip")) continue;
      const t = el.textContent;
      if (LATIN.test(t) && !TAMIL.test(t.replace(/\(say [^)]*\)/, ""))) el.lang = "en";
    }
  }

  function keepCaptions(root) {
    for (const el of root.querySelectorAll(".caption")) el.classList.add("nk-keep");
  }

  function apply() {
    const app = document.getElementById("app");
    if (!app) return;
    keepCaptions(app); splitPairs(app); addTwins(app); markEnglish(app);
    document.documentElement.dataset.uilang = mode;
    for (const b of document.querySelectorAll(".nk-langbar button")) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  }

  function bar() {
    const nav = document.createElement("div");
    nav.className = "nk-langbar"; nav.setAttribute("role", "group"); nav.setAttribute("aria-label", "Language");
    for (const [m, label] of [["en", "EN"], ["ta", "தமிழ்"], ["both", "EN + தமிழ்"]]) {
      const b = document.createElement("button");
      b.type = "button"; b.dataset.mode = m; b.textContent = label;
      b.onclick = () => { mode = m; try { localStorage.setItem(KEY, m); } catch (_) { /* session only */ } apply(); };
      nav.append(b);
    }
    document.body.append(nav);
  }

  document.documentElement.setAttribute("translate", "no");
  bar();
  apply();
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; apply(); });
  }).observe(document.getElementById("app"), { childList: true, subtree: true, characterData: true });
})();
