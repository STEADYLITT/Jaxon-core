// ADR-244: Jackson's Safeguards on one screen (More > Safeguards).
// What Jackson may never do, what always waits for your yes, spend limits, the AI router's
// state, and the last decisions. Importing history lives in teach.js (ADR-245).
// Uses app.js helpers (state, bearer, api, reasonOf, clear). Values set with textContent only.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const $ = (id) => document.getElementById(id);
  const n = (x) => Number(x || 0).toLocaleString();
  const dollars = (c) => (c == null ? "" : String(c / 100));
  const cents = (v) => {
    const t = String(v || "").replace(/[$,\s]/g, "");
    if (!t) return null;
    const x = Number(t);
    return Number.isFinite(x) && x >= 0 ? Math.round(x * 100) : NaN;
  };

  async function safeguardsCard() {
    const c = el("section", "c44 br-safe");
    c.appendChild(el("h3", "c44-h", "Safeguards"));
    let g;
    try { g = await api("/safeguards"); } catch (e) {
      c.appendChild(el("p", "quiet", `Couldn't load Safeguards (${e.message}).`));
      return c;
    }
    c.appendChild(el("p", "meta", `Always waits for your yes, whatever you set: ${g.always_needs_your_yes.join(", ")}. Never allowed: ${g.never.join(", ")}.`));
    const tbl = el("div", "br-grid");
    const hdr = el("div", "br-r br-h");
    ["", "Never", "Always ask"].forEach((t) => hdr.appendChild(el("span", "", t)));
    tbl.appendChild(hdr);
    const boxes = [];
    g.choices.forEach((ch) => {
      const r = el("div", "br-r");
      r.appendChild(el("span", "", ch.label));
      ["blocked", "always_ask"].forEach((kind) => {
        const cb = el("input"); cb.type = "checkbox";
        cb.dataset.kind = kind; cb.dataset.cat = ch.category;
        cb.checked = (g[kind] || []).includes(ch.category);
        cb.setAttribute("aria-label", `${kind === "blocked" ? "Never" : "Always ask"}: ${ch.label}`);
        const cell = el("span", ""); cell.appendChild(cb); r.appendChild(cell);
        boxes.push(cb);
      });
      tbl.appendChild(r);
    });
    c.appendChild(tbl);
    const limits = [
      ["max_single_spend_cents", "Any one spend over ($) waits for you"],
      ["daily_spend_cap_cents", "Daily spend cap ($)"],
      ["ai_monthly_cap_cents", "Monthly AI cap ($), can only be lower than the server's"],
    ];
    const inputs = {};
    limits.forEach(([k, label]) => {
      const id = `br-${k}`;
      const l = el("label", "br-lab", label); l.htmlFor = id;
      const i = el("input", "br-num"); i.id = id; i.inputMode = "decimal"; i.placeholder = "no limit";
      i.value = dollars(g[k]);
      inputs[k] = i;
      c.appendChild(l); c.appendChild(i);
    });
    c.appendChild(el("p", "meta", `Spent today: $${dollars(g.spent_today_cents) || "0"}.`));
    const save = el("button", "btn44 br-save", "Save Safeguards");
    save.addEventListener("click", async () => {
      const body = { blocked: [], always_ask: [] };
      boxes.forEach((b) => { if (b.checked) body[b.dataset.kind].push(b.dataset.cat); });
      for (const [k] of limits) {
        const v = cents(inputs[k].value);
        if (Number.isNaN(v)) { window.toast44("Limits are dollar amounts, like 50 or 12.50.", "err"); return; }
        body[k] = v;
      }
      try {
        await api("/safeguards", { method: "PUT", body: JSON.stringify(body) });
        window.toast44("Safeguards saved. Jackson checks them before every action.");
      } catch (e) { window.toast44(`Couldn't save: ${e.message}`, "err"); }
    });
    c.appendChild(save);
    return c;
  }

  // --- 3. Decision log and AI routing ------------------------------------------------------
  async function logCard() {
    const c = el("section", "c44 br-log");
    c.appendChild(el("h3", "c44-h", "Recent decisions"));
    try {
      const d = await api("/safeguards/log?limit=20");
      const ol = el("ol", "br-dec");
      (d.decisions || []).forEach((x) => {
        const when = x.at ? new Date(x.at).toLocaleString() : "";
        ol.appendChild(el("li", "", `${when} · ${x.what || x.kind}`));
      });
      if (!ol.childNodes.length) c.appendChild(el("p", "quiet", "No decisions logged yet."));
      else c.appendChild(ol);
    } catch (e) { c.appendChild(el("p", "quiet", `Couldn't load the log (${e.message}).`)); }
    return c;
  }

  async function routesCard() {
    const c = el("section", "c44 br-ai");
    c.appendChild(el("h3", "c44-h", "AI models"));
    try {
      const a = await api("/ai/routes");
      c.appendChild(el("p", a.router_on ? "ok" : "meta",
        a.router_on ? "Model router is on: each job uses its own model." : `Model router is off. ${a.how_to_turn_on}.`));
      const m = (a.this_month || []).map((x) => `${x.model}: ${x.calls} calls, $${x.usd.toFixed(2)}`);
      c.appendChild(el("p", "meta", m.length ? `This month: ${m.join(" · ")}` : "No AI calls logged this month."));
    } catch (e) { c.appendChild(el("p", "quiet", `Couldn't load AI models (${e.message}).`)); }
    return c;
  }

  async function load() {
    const box = $("tab-brain");
    if (!box) return;
    clear(box);
    box.appendChild(el("h2", "br-title", "Safeguards"));
    box.appendChild(await safeguardsCard());
    box.appendChild(await routesCard());
    box.appendChild(await logCard());
  }

  function hook() {
    if (window.app44 && window.app44.loaders) window.app44.loaders.brain = load;
  }
  // jackson.js (loaded first) has set window.app44; hook again once the page is ready
  hook();
  document.addEventListener("DOMContentLoaded", hook);
})();
