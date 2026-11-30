/* Live grievance draft card, shared by the citizen /call page and the studio test panel.
   window.NKCard.render(container, card, {onConsent, onConfirm, onType}) — text only, never innerHTML. */
(() => {
  "use strict";
  function el(tag, cls, ...kids) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    for (const k of kids.flat(Infinity)) if (k !== null && k !== undefined && k !== false) e.append(k instanceof Node ? k : document.createTextNode(String(k)));
    return e;
  }
  const STAGE = {
    consent: ["Waiting for your consent", "உங்கள் சம்மதத்திற்காக காத்திருக்கிறது"],
    collecting: ["Collecting details", "விவரங்கள் சேகரிக்கப்படுகிறது"],
    confirm: ["Check and confirm", "சரிபார்த்து உறுதி செய்யுங்கள்"],
    sealed: ["Draft ready (not sent)", "வரைவு தயார் (அனுப்பப்படவில்லை)"],
    ended: ["Call ended", "அழைப்பு முடிந்தது"],
  };
  function render(box, card, h) {
    h = h || {};
    if (!card) { box.replaceChildren(); return; }
    const [en, ta] = STAGE[card.stage] || [card.stage, ""];
    const kids = [el("div", "nk-head", el("b", "", ta), el("span", "tag " + (card.stage === "sealed" ? "stamp" : card.stage === "confirm" ? "ok" : "plain"), en))];
    if (card.stage === "consent" && h.onConsent) {
      kids.push(el("p", "small", "இந்த அழைப்பில் உங்கள் புகார் விவரங்கள் குறித்துக்கொள்ளப்படும். ஒலிப்பதிவு செய்யப்படாது."));
      const b = el("button", "btn primary", "ஆமா, சம்மதம் · I agree");
      b.type = "button";
      b.addEventListener("click", () => { b.disabled = true; h.onConsent(); });
      kids.push(b);
    }
    if (card.facts && card.facts.length) {
      const dl = el("dl", "nk-facts");
      for (const f of card.facts) dl.append(el("dt", "", f.label_ta, el("span", "xs muted", " · " + f.label_en)), el("dd", "", f.value));
      kids.push(dl);
    }
    if (card.missing && card.missing.length && card.stage !== "sealed") {
      kids.push(el("p", "small muted", "இன்னும் தேவை · Still needed: ", card.missing.map((m) => m.label_ta).join(", ")));
    }
    if (card.stage === "confirm") {
      const dots = el("div", "nk-dots", Array.from({ length: card.required || 2 }, (_, i) => el("span", i < (card.confirmations || 0) ? "on" : "", "")));
      kids.push(el("div", "row", dots, el("span", "small", `உறுதி ${card.confirmations || 0}/${card.required || 2}`)));
      kids.push(el("p", "small", card.screen_confirm_used ? "இப்போது 'உறுதி' என்று ஒருமுறை சொல்லுங்க." : "சரியாக இருந்தால் கீழே உறுதி அழுத்தி, பிறகு 'உறுதி' என்று ஒருமுறை சொல்லுங்க."));
      if (h.onConfirm) {
        const b = el("button", "btn primary", "உறுதி · Confirm");
        b.type = "button";
        b.disabled = !card.can_confirm;
        b.addEventListener("click", () => { b.disabled = true; h.onConfirm(); });
        kids.push(b);
      }
    }
    if (card.stage === "sealed" && card.petition) {
      kids.push(el("p", "small", "உங்கள் புகார் மனு தயார். இது எந்த அலுவலகத்திற்கும் அனுப்பப்படவில்லை."));
      if (card.submission) {
        const s = card.submission;
        kids.push(el("p", "small", s.note_ta));
        const links = el("div", "row");
        if (s.portal) { const a = el("a", "btn sm", "Open portal"); a.href = s.portal; a.target = "_blank"; a.rel = "noopener"; links.append(a); }
        if (s.helpline) { const a = el("a", "btn sm", "Call " + s.helpline); a.href = "tel:" + s.helpline; links.append(a); }
        const c = el("button", "btn sm", "Copy petition");
        c.type = "button";
        c.addEventListener("click", async () => { try { await navigator.clipboard.writeText(card.petition); c.textContent = "Copied"; } catch (_) { c.textContent = "Select the text below"; } });
        links.append(c);
        kids.push(links);
      }
      kids.push(el("pre", "nk-petition", card.petition));
    }
    if (h.onType && card.stage !== "sealed" && card.stage !== "ended") {
      const inp = el("input", "");
      inp.type = "text"; inp.placeholder = "பேச முடியலையா? இங்கே டைப் செய்யுங்க"; inp.setAttribute("aria-label", "Type instead of speaking");
      const f = el("form", "row nk-type", el("div", "grow", inp), el("button", "btn sm", "Send"));
      f.addEventListener("submit", (e) => { e.preventDefault(); const t = inp.value.trim(); if (t) { h.onType(t); inp.value = ""; } });
      kids.push(f);
    }
    box.replaceChildren(el("section", "panel nk-card", kids));
  }
  window.NKCard = { render };
})();
