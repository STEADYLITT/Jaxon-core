// ADR-259: Jackson's org chart (Steady, Dec 18: "you have Jackson as the CEO, then ... a
// marketing manager ... a content manager that manages those four ... who makes the videos?
// Who approves the videos, and then where do the videos go after that?").
// CEO -> leg managers -> department managers (Where / How / What, workflow row) -> team
// leads -> workers, each with one job, what it makes, who approves it and where it goes next.
// Pick an offer and Run a worker or a whole department: every piece is a draft; approvers
// are AI checks; nothing posts, sends, spends or publishes. Uses app.js helpers (api, clear).
(function () {
  let offer = sessionStorage.getItem("org259.offer") || "";

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const STAGE = { idea: "IDEA", script: "SCRIPT", create: "CREATE", approve: "APPROVE",
                  "post/launch": "POST", results: "RESULTS", intake: "INTAKE", find: "FIND",
                  read: "READ", write: "WRITE", check: "CHECK", send: "SEND", track: "TRACK" };

  function chips(label, items) {
    const p = el("p", "og-chips");
    p.appendChild(el("b", null, label + ": "));
    items.forEach((t) => p.appendChild(el("span", "og-chip", t)));
    return p;
  }

  function workerRow(x, names, redraw) {
    const r = el("div", "og-w" + (x.approver ? " og-appr" : "") + (x.live ? " og-live" : ""));
    r.dataset.key = x.key;
    const top = el("div", "og-wtop");
    top.appendChild(el("span", "og-stage", STAGE[x.stage] || x.stage.toUpperCase()));
    top.appendChild(el("b", "og-wname", x.name));
    top.appendChild(el("span", "og-built", x.built));
    r.appendChild(top);
    r.appendChild(el("p", "og-job", x.job));
    const flow = [`Makes: ${x.makes}`];
    if (x.approved_by_name) flow.push(`Approved by: ${x.approved_by_name}`);
    flow.push(`Next: ${names[x.hands_to] || x.hands_to}`);
    r.appendChild(el("p", "og-flow", flow.join("  →  ")));
    if (x.live) r.appendChild(el("p", "og-yes", `Live action (${x.live}): passes the Compliance gate last, then waits for your first yes.`));
    if (x.keys_missing && x.keys_missing.length) r.appendChild(el("p", "og-keys", "Needs in Railway: " + x.keys_missing.join(", ")));
    if (x.work) {
      const d = el("details", "og-work");
      const s = x.work.passed === false ? "needs fixes" : x.work.passed ? "passed" : x.work.source;
      d.appendChild(el("summary", null, `Latest draft (${s})`));
      d.appendChild(el("pre", "og-text", x.work.text || ""));
      if (x.work.gate) d.appendChild(el("p", x.work.gate.passed ? "og-flow" : "og-keys",
        x.work.gate.passed ? "Compliance gate: passed" : "Compliance gate: " + x.work.gate.fixes.join("; ")));
      r.appendChild(d);
    }
    if (offer) {
      const b = el("button", "btn44 og-run", "Run");
      b.type = "button";
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = "Working…";
        try {
          await api(`/app/org/workers/${encodeURIComponent(x.key)}/run`, { method: "POST", body: JSON.stringify({ offer_id: offer }) });
          window.toast44 && window.toast44(`${x.name} made a draft.`);
          redraw();
        } catch (e) { b.disabled = false; b.textContent = "Run"; window.toast44 && window.toast44(`Didn't run: ${e.message}`); }
      });
      r.appendChild(b);
    }
    return r;
  }

  function deptBox(lg, d, names, redraw) {
    const box = el("details", "og-dept");
    box.dataset.dept = `${lg.key}.${d.key}`;
    const sum = el("summary", null);
    sum.appendChild(el("b", null, d.manager));
    sum.appendChild(el("span", "og-count", ` · ${d.workers.length} workers`));
    box.appendChild(sum);
    box.appendChild(el("p", "og-mission", d.mission));
    box.appendChild(chips("Where", d.where));
    box.appendChild(chips("How", d.how));
    box.appendChild(chips("What", d.what));
    const row = el("p", "og-row");
    d.flow.forEach((s, i) => { if (i) row.appendChild(el("span", "og-arrow", "→")); row.appendChild(el("span", "og-step", STAGE[s] || s)); });
    row.appendChild(el("span", "og-arrow", "→"));
    row.appendChild(el("span", "og-step og-then", names[d.then] || d.then));
    box.appendChild(row);
    const byKey = Object.fromEntries(d.workers.map((x) => [x.key, x]));
    const groups = d.teams && d.teams.length ? d.teams.map((t) => [t.lead + " (" + t.name + ")", t.workers.map((k) => byKey[k])])
                                             : [[null, d.workers]];
    groups.forEach(([lead, ws]) => {
      const g = el("div", "og-team");
      if (lead) g.appendChild(el("h5", "og-lead", lead));
      ws.forEach((x) => g.appendChild(workerRow(x, names, redraw)));
      box.appendChild(g);
    });
    if (offer && !lg.parked) {
      const b = el("button", "btn44 og-rundept", `Run the ${d.name} department`);
      b.type = "button";
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = "Working through each worker…";
        try {
          const r = await api(`/app/org/depts/${encodeURIComponent(lg.key + "." + d.key)}/run`, { method: "POST", body: JSON.stringify({ offer_id: offer }) });
          window.toast44 && window.toast44(`${r.ran.length} workers made drafts.` + (r.stopped ? ` Stopped: ${r.stopped}` : ""));
          redraw();
        } catch (e) { b.disabled = false; window.toast44 && window.toast44(`Didn't run: ${e.message}`); }
      });
      box.appendChild(b);
    }
    return box;
  }

  function render(box, d, offers) {
    clear(box);
    const wrap = el("div", "og");
    wrap.appendChild(el("h2", "mk-title", "Jackson's org chart"));
    const c = d.counts;
    wrap.appendChild(el("p", "og-counts",
      `Jackson (CEO) · ${c.leg_managers} leg managers · ${c.dept_managers} department managers · ${c.team_leads} team leads · ${c.workers} workers (${c.approvers} approvers) · ${c.total} in all`));
    wrap.appendChild(el("p", "mk-note", d.note));
    const pick = el("label", "og-pick");
    pick.appendChild(el("span", null, "Work on offer: "));
    const sel = el("select");
    sel.appendChild(new Option("(pick an offer to run agents)", ""));
    offers.forEach((o) => sel.appendChild(new Option(o.name, o.id, false, o.id === offer)));
    sel.addEventListener("change", () => { offer = sel.value; sessionStorage.setItem("org259.offer", offer); load(); });
    pick.appendChild(sel);
    wrap.appendChild(pick);
    const names = { jackson: "Jackson" };
    d.legs.forEach((lg) => lg.depts.forEach((dp) => {
      names[`${lg.key}.${dp.key}`] = `${lg.name}: ${dp.name}`;
      dp.workers.forEach((x) => { names[x.key] = x.name; });
    }));
    wrap.appendChild(el("p", "og-loop", "Loop: " + d.loop.map((k) => (d.legs.find((l) => l.key === k) || {}).name || k).join(" → ") + " → back to Offer. Budget watches all of them."));
    d.legs.forEach((lg) => {
      const leg = el("section", "og-leg");
      leg.dataset.leg = lg.key;
      leg.style.borderColor = lg.color;
      const h = el("h3", "og-legh", `${lg.manager}`);
      if (lg.parked) h.appendChild(el("span", "og-parked", " PARKED (marketing-only)"));
      leg.appendChild(h);
      leg.appendChild(el("p", "og-mission", lg.mission));
      lg.depts.forEach((dp) => leg.appendChild(deptBox(lg, dp, names, load)));
      wrap.appendChild(leg);
    });
    box.appendChild(wrap);
  }

  async function load() {
    const box = document.getElementById("tab-org");
    if (!box) return;
    try {
      const [d, o] = await Promise.all([
        api("/app/org" + (offer ? `?offer=${encodeURIComponent(offer)}` : "")),
        api("/app/marketing/offers").catch(() => ({ offers: [] }))]);
      const open = [...box.querySelectorAll("details[open]")].map((x) => x.dataset.dept).filter(Boolean);
      render(box, d, o.offers || []);
      open.forEach((k) => { const x = box.querySelector(`details[data-dept="${k}"]`); if (x) x.open = true; });
    } catch (e) {
      clear(box);
      box.appendChild(el("p", "quiet", `Couldn't load the org chart (${e.message}).`));
    }
  }

  function hook() {
    if (window.app44 && window.app44.loaders) window.app44.loaders.org = load;
  }
  hook();
  document.addEventListener("DOMContentLoaded", hook);
})();
