// Jackson OS owner console: the command center (phase 19, redesigned in phase 22).
// Plain DOM, no innerHTML with data: every value from the API is set with textContent,
// so nothing it returns can run. Shows only real records; empty states otherwise.
"use strict";

const $ = (id) => document.getElementById(id);
const money = (c) => (c < 0 ? "-$" : "$") + (Math.abs(c) / 100).toLocaleString(undefined,
  { minimumFractionDigits: 2, maximumFractionDigits: 2 });
let state = { token: "", tenant: "", clerk: null, me: null, feedStarted: false,
  eventsTimeout: 25 };
// What the 3D core draws (read every frame by core.js). Only real records go in here.
window.__jackson = { state: { agents: [], thinking: false, stopped: false } };
let lastDash = null;

async function bearer() {
  // Clerk session tokens are short-lived; ask Clerk for a fresh one on every call.
  if (state.clerk && state.clerk.session) return state.clerk.session.getToken();
  return state.token;
}

function li(list, text, cls) {
  const el = document.createElement("li");
  el.textContent = text;
  if (cls) el.className = cls;
  list.appendChild(el);
  return el;
}

function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); }

async function api(path, opts = {}) {
  const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}${path}`, {
    ...opts,
    headers: { Authorization: `Bearer ${await bearer()}`, "Content-Type": "application/json" },
  });
  if (!r.ok) throw new Error(await reasonOf(r));
  const j = await r.json();
  // ADR-217: an approval's answer carries its job; show it until it finishes.
  if (j && j.job && j.job.run_id && window.jobChip44) window.jobChip44(j.job);
  return j;
}

/** The server's own reason, readable ("409: approval is already approved"). */
async function reasonOf(r) {
  const raw = (await r.text()).slice(0, 400);
  let why = raw;
  try {
    const j = JSON.parse(raw);
    const d = j.detail ?? j;
    why = typeof d === "string" ? d : d.message || d.code || raw;
  } catch (_) { /* not JSON: show it as is */ }
  if (r.status === 401) why = `you're signed out (${why}): sign in again`;
  return `${r.status}: ${why}`;
}

// ADR-124: never the browser's confirm()/prompt()/alert(). Embedded and automated browsers
// suppress them (confirm() returns false at once), so a click looked like it did nothing.
// An in-page dialog and a toast always show, on every screen size.
function ask44(title, body, { ok = "Confirm", input = null } = {}) {
  let d = $("ask44");
  if (!d) {
    d = document.createElement("dialog");
    d.id = "ask44";
    d.setAttribute("aria-modal", "true");
    document.body.appendChild(d);
  }
  clear(d);
  const h = document.createElement("h3"); h.textContent = title; d.appendChild(h);
  const p = document.createElement("p"); p.className = "ask-body"; p.textContent = body; d.appendChild(p);
  let field = null;
  if (input) {
    field = document.createElement("input");
    field.type = "text"; field.placeholder = input; field.className = "ask-input";
    d.appendChild(field);
  }
  const row = document.createElement("div"); row.className = "ask-row";
  const no = document.createElement("button"); no.type = "button"; no.className = "cancel secondary";
  no.textContent = "Cancel";
  const yes = document.createElement("button"); yes.type = "button"; yes.className = "ok";
  yes.textContent = ok;
  row.appendChild(no); row.appendChild(yes); d.appendChild(row);
  return new Promise((resolve) => {
    const done = (v) => { d.close(); resolve(v); };
    no.addEventListener("click", () => done(input ? null : false));
    yes.addEventListener("click", () => {
      if (input && !field.value.trim()) { field.focus(); return; }
      done(input ? field.value.trim() : true);
    });
    d.addEventListener("cancel", () => resolve(input ? null : false), { once: true });
    if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
    (field || yes).focus();
  });
}

function toast44(text, kind = "ok") {
  let t = $("toast44");
  if (!t) {
    t = document.createElement("div");
    t.id = "toast44"; t.setAttribute("role", "status"); t.setAttribute("aria-live", "assertive");
    document.body.appendChild(t);
  }
  t.className = kind; t.textContent = text; t.hidden = false;
  clearTimeout(toast44.timer);
  toast44.timer = setTimeout(() => { t.hidden = true; }, kind === "err" ? 12000 : 5000);
}
window.ask44 = ask44;
window.toast44 = toast44;
// any click whose request fails without its own handler still says why
window.addEventListener("unhandledrejection", (e) => {
  toast44(`Something failed: ${(e.reason && e.reason.message) || e.reason}`, "err");
});

// Content: ask for a short UGC clip. The button shows the cost; the request then waits in
// Approvals for that amount (or runs inside an active Launch approval's budget).
async function renderContent(d) {
  const ct = $("content"); clear(ct);
  if (!(d.content || []).length) li(ct, "No drafts yet.", "empty");
  let est = null;
  try { est = await api("/video/estimate?duration_s=8&resolution=1080p&audio=true"); }
  catch (e) { est = null; }
  (d.content || []).forEach((c) => {
    const el = li(ct, `${c.channel} · ${c.title || "(untitled)"} · ${c.status}` +
      (c.has_video ? " · has video" : "") + " ");
    if (c.has_video || !est) return;
    const b = document.createElement("button");
    b.className = "secondary video";
    b.textContent = `Make 8s video (${money(est.estimate_cents)}` +
      (est.connector === "mock" ? ", MOCK)" : ")");
    b.addEventListener("click", async () => {  // ADR-161: ask first; one request per draft
      const ok = await window.ask44(`Make an 8s video for ${money(est.estimate_cents)}?`,
        "The script (this draft's words), a shot plan and the cost wait in Approvals. " +
        "Nothing is paid until you say yes there, and you watch the clip in Preview " +
        "before it can be posted. No real people's faces, no money or wins on screen.",
        { ok: "Ask for the script" });
      if (!ok) return;
      b.disabled = true;
      try {
        await api(`/content/${c.id}/video`, { method: "POST", body: JSON.stringify({
          idempotency_key: `${c.id}-8s-1080p` }) });
        window.toast44("Asked: the script, shots and cost wait in Approvals for your yes.");
      } catch (e) { b.disabled = false; window.toast44(`Couldn't ask: ${e.message}`, "err"); }
      load();
    });
    el.appendChild(b);
  });
}

// Connections: LIVE / MOCK / ERROR, missing variable NAMES, and a real harmless Test.
function describeResult(r) {
  if (!r) return "not tested yet";
  if (!r.ok) return `last test failed: ${r.error}`;
  const s = r.summary || r.result || {};
  return "last test OK: " + Object.entries(s).filter(([, v]) => v !== null && v !== "")
    .filter(([, v]) => !(Array.isArray(v) && !v.length))
    .map(([k, v]) => `${k.replace(/_/g, " ")} ${plain(v)}`).join(" · ");
}

// Any test value as plain words: lists joined, objects as "name value" (never "[object Object]").
function plain(v) {
  if (v === null || v === undefined) return "";
  if (Array.isArray(v)) return v.map(plain).filter(Boolean).join(", ");
  if (typeof v === "object") {
    return Object.entries(v).filter(([, x]) => x !== null && x !== "")
      .map(([k, x]) => `${k.replace(/_/g, " ")} ${plain(x)}`).join(" ");
  }
  return typeof v === "number" ? v.toLocaleString("en-US") : String(v);
}

// The exact URL each service posts its events to, with this tenant's id, ready to copy.
function webhookRow(w) {
  const box = document.createElement("div");
  box.className = "cx-hook";
  const label = document.createElement("span");
  label.className = "cx-hook-label";
  label.textContent = "Webhook URL";
  const code = document.createElement("code");
  code.textContent = w.url || w.path;
  const copy = document.createElement("button");
  copy.className = "secondary cx-copy";
  copy.textContent = "Copy";
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(w.url || w.path);
      copy.textContent = "Copied";
    } catch (_) { // no clipboard permission: select it so Ctrl/Cmd+C works
      const r = document.createRange(); r.selectNodeContents(code);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
      copy.textContent = "Selected: press Ctrl/Cmd+C";
    }
    setTimeout(() => { copy.textContent = "Copy"; }, 2500);
  });
  const where = document.createElement("p");
  where.className = "cx-hook-where";
  where.textContent = w.where + (w.note ? ` (${w.note})` : "");
  box.append(label, code, copy, where);
  return box;
}

// ADR-084: Launch readiness. Each step / connection: LIVE or MOCK, the variable that
// unblocks it, and three plain steps.
function rdRow(ul, title, state, why, fixes) {
  const row = li(ul, "");
  row.dataset.state = state;
  const b = document.createElement("span");
  b.className = `badge ${state.toLowerCase().replace(/\s+/g, "-")}`;
  b.textContent = state;
  const n = document.createElement("strong");
  n.textContent = ` ${title} `;
  row.append(b, n);
  if (why) row.appendChild(el("span", "hint", why));
  fixes.forEach((f) => {
    const box = el("div", "rd-fix");
    if (f.variables.length) box.appendChild(el("code", "", f.variables.join(" + ")));
    const ol = el("ol", "");
    f.instructions.forEach((x) => ol.appendChild(el("li", "", x)));
    box.appendChild(ol);
    row.appendChild(box);
  });
}

async function renderReadiness() {
  let r;
  try { r = await api("/readiness"); } catch (e) {
    $("rd-sum").textContent = `Couldn't load readiness (${e.message}).`; return;
  }
  const s = r.summary;
  $("rd-sum").textContent = `Launch steps: ${s.steps_ready} ready · ${s.steps_drafts_only} ` +
    `drafts only · ${s.steps_blocked} blocked. Connections: ${s.live} LIVE · ${s.mock} MOCK · ` +
    `${s.error} ERROR.`;
  const st = $("rd-steps"); clear(st);
  r.steps.forEach((x) => rdRow(st, x.kind.replace(/_/g, " "), x.state, x.why, x.fix));
  const cs = $("rd-conns"); clear(cs);
  r.connectors.forEach((c) => rdRow(cs, c.name, c.mode, c.missing.length ? "" : c.note,
    c.instructions.length ? [{ variables: c.missing, instructions: c.instructions }] : []));
}

/** ADR-141: Whop / Shopify / Stripe states and each company's "where it sells" setting. */
async function renderPayments() {
  const ul = $("payments");
  if (!ul) return;
  let p;
  try { p = await api("/app/payments"); } catch (e) {
    clear(ul); li(ul, `Payments couldn't load (${e.message}).`); return;
  }
  clear(ul);
  p.providers.forEach((x) => {
    const row = li(ul, "", "pay-prov");
    row.dataset.provider = x.id;
    const badge = document.createElement("span");
    badge.className = `badge ${x.state === "LIVE" ? "live" : x.state === "NOT BUILT" ? "error"
      : x.state === "DRAFT ONLY" ? "drafts-only" : "mock"}`;
    badge.textContent = x.state;
    const name = document.createElement("strong"); name.textContent = ` ${x.name} `;
    const info = document.createElement("div"); info.className = "cx-info";
    info.textContent = x.what;
    row.append(badge, name, info);
  });
  const names = { whop: "Whop", shopify: "Shopify", stripe: "Stripe" };
  p.companies.forEach((c) => {
    const row = li(ul, "", "pay-co");
    row.dataset.company = c.business_id;
    const name = document.createElement("strong"); name.textContent = c.name;
    const lab = document.createElement("label"); lab.className = "pay-pick";
    lab.textContent = "Sells on ";
    const sel = document.createElement("select");
    sel.setAttribute("aria-label", `Where ${c.name} sells`);
    [["", c.set ? "Not set" : c.sells_on ? `${names[c.sells_on]} (Jackson's guess)` : "Not set"],
      ["whop", "Whop"], ["shopify", "Shopify"], ["stripe", "Stripe (not built)"]]
      .forEach(([v, t]) => {
        const o = document.createElement("option"); o.value = v; o.textContent = t;
        if (v === "stripe") o.disabled = true;
        sel.appendChild(o);
      });
    sel.value = c.set ? c.sells_on : "";
    lab.appendChild(sel);
    const info = document.createElement("div"); info.className = "cx-info pay-link";
    const say = (x) => {
      clear(info);
      if (x.checkout) {
        info.append("Checkout in the drafts: ");
        const a = document.createElement("a");
        a.href = x.checkout; a.target = "_blank"; a.rel = "noopener"; a.textContent = x.checkout;
        info.appendChild(a);
      } else {
        info.textContent = `No checkout link yet: ${x.problem || "unknown"}. Drafts carry the PLACEHOLDER.`;
      }
    };
    say(c);
    sel.addEventListener("change", async () => {
      sel.disabled = true;
      try {
        const r = await api(`/companies/${c.business_id}/sells-on`, {
          method: "PUT", body: JSON.stringify({ sells_on: sel.value || null }) });
        say(r);
        if (window.toast44) window.toast44(`${c.name} sells on ${names[r.sells_on] || "nothing yet"}`
          + (r.drafts_updated ? ` · ${r.drafts_updated} drafts updated` : ""));
      } catch (e) { info.textContent = `Couldn't save (${e.message}).`; }
      sel.disabled = false;
    });
    row.append(name, lab, info);
  });
}

/** ADR-142: the first-sale self-check: every step, done or not, who it's for, where to go. */
// ADR-152: first-sale rehearsal (a TEST sale down the real path, never counted)
document.addEventListener("click", async (e) => {
  const b = e.target.closest && e.target.closest("#rehearse-go");
  if (!b) return;
  const ol = $("rehearse-steps");
  b.disabled = true; b.textContent = "Running…";
  try {
    const r = await api("/rehearsal/sale", { method: "POST", body: "{}" });
    clear(ol);
    r.steps.forEach((s) => {
      const it = document.createElement("li");
      it.className = s.ok ? "ok" : (s.skipped ? "skip" : "no");
      it.dataset.step = s.key;
      it.textContent = `${s.ok ? "✓" : (s.skipped ? "–" : "✗")} ${s.words}`;
      ol.appendChild(it);
    });
    const city = document.createElement("li"); city.className = "ok city-only";
    const a = document.createElement("a"); a.href = "/city"; a.textContent = "Open the City to see the TEST beam";
    city.appendChild(a); ol.appendChild(city);
  } catch (err) { clear(ol); li(ol, `Couldn't run the rehearsal (${err.message}).`); }
  b.disabled = false; b.textContent = "Run a TEST sale";
});

async function renderFirstSale() {
  const ol = $("fs-steps");
  if (!ol) return;
  let d;
  try { d = await api("/app/next"); } catch (e) {
    clear(ol); $("fs-sum").textContent = `Couldn't check (${e.message}).`; return;
  }
  clear(ol);
  const steps = d.steps.filter((s) => s.key !== "stop" || !s.done);
  const left = steps.filter((s) => !s.done).length;
  $("fs-sum").textContent = left === 0 ? "Nothing left: the first real sale is in."
    : `${steps.length - left} of ${steps.length} done, ${left} left. The highlighted one is next.`;
  const sc = $("fs-sc");  // ADR-155
  if (sc) {
    clear(sc);
    const line = window.salesCheckLine ? window.salesCheckLine(d.sales_check) : null;
    if (line) sc.appendChild(line);
    sc.hidden = !line;
  }
  const WHO = { steady: "YOU", jackson: "JACKSON", wait: "WAIT" };
  steps.forEach((s) => {
    const row = document.createElement("li");
    row.className = `fs-step ${s.done ? "done" : "open"} who-${s.who}`;
    row.dataset.step = s.key;
    if (d.next && d.next.key === s.key) row.classList.add("is-next");
    const mark = document.createElement("span");
    mark.className = "fs-mark"; mark.textContent = s.done ? "✓" : "✗";
    mark.setAttribute("aria-label", s.done ? "done" : "not done");
    const body = document.createElement("div"); body.className = "fs-body";
    const top = document.createElement("div"); top.className = "fs-top";
    const name = document.createElement("strong"); name.textContent = s.label;
    top.appendChild(name);
    if (s.track) { const t = document.createElement("span"); t.className = "fs-tag"; t.textContent = `Track ${s.track}`; top.appendChild(t); }
    if (!s.done) { const w = document.createElement("span"); w.className = `fs-who who-${s.who}`; w.textContent = WHO[s.who] || s.who; top.appendChild(w); }
    body.appendChild(top);
    if (s.done && s.note) {
      const p = document.createElement("p"); p.className = "fs-text fs-note"; p.textContent = s.note;
      body.appendChild(p);
    }
    if (!s.done) {
      const p = document.createElement("p"); p.className = "fs-text"; p.textContent = s.text;
      body.appendChild(p);
      if (s.where) {
        const a = document.createElement("a"); a.className = "fs-go";
        a.href = `#${s.where.tab}/${s.where.anchor}`; a.textContent = `Go: ${s.where.label}`;
        body.appendChild(a);
      }
    }
    row.append(mark, body);
    ol.appendChild(row);
  });
}
window.renderFirstSale = renderFirstSale;

/** ADR-145: proposed agents as plain-words cards; Approve is one tap (tests first). */
async function renderProposals() {
  const ol = $("pa-list");
  if (!ol) return;
  let d;
  try { d = await api("/app/agent-proposals"); } catch (e) {
    clear(ol); $("pa-sum").textContent = `Couldn't load proposals (${e.message}).`; return;
  }
  clear(ol);
  $("pa-sum").textContent = d.proposals.length
    ? `${d.proposals.length} waiting · ${d.active} of ${d.cap} agents on.`
    : "No proposals waiting.";
  d.proposals.forEach((p) => {
    const row = document.createElement("li");
    row.className = `pa-card state-${p.state}`;
    row.dataset.agent = p.name;
    const top = document.createElement("div"); top.className = "pa-top";
    const name = document.createElement("strong"); name.textContent = p.role || p.name;
    const risk = document.createElement("span");
    risk.className = `pa-risk risk-${p.risk.level}`; risk.textContent = `${p.risk.level} risk`;
    top.append(name, risk);
    const dl = document.createElement("dl"); dl.className = "pa-dl";
    const add = (k, v, cls) => {
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = v; if (cls) dd.className = cls;
      dl.append(dt, dd);
    };
    add("What it would do", `${p.what} It makes ${p.makes}; it ${p.reads.join(" and ")}.`);
    add("Cost", p.cost.words + (p.cost.test_words ? `; ${p.cost.test_words}` : ""), `cost-${p.cost.basis}`);
    add("Risk", p.risk.why);
    if (p.blockers.length) add("Before it can start", p.blockers.join("; "), "pa-block");
    const foot = document.createElement("div"); foot.className = "pa-foot";
    const btn = document.createElement("button");
    btn.className = "pa-approve";
    btn.textContent = p.state === "test_failed" ? "Test again & approve" : "Approve";
    btn.disabled = ["testing", "blocked", "approved"].includes(p.state);
    const say = document.createElement("span"); say.className = "pa-state"; say.textContent = p.state_words;
    btn.addEventListener("click", async () => {
      btn.disabled = true; say.textContent = "…";
      try {
        const r = await api(`/agents/${p.id}/approve`, { method: "POST", body: "{}" });
        say.textContent = r.message;
        toast44(r.message, r.status === "blocked" ? "error" : "ok");
        if (r.status !== "blocked") setTimeout(renderProposals, 4000);
      } catch (e) { say.textContent = e.message; toast44(e.message, "error"); btn.disabled = false; }
    });
    foot.append(btn, say);
    const meta = document.createElement("div"); meta.className = "pa-meta";
    meta.textContent = `${p.name} · v${p.version}${p.upgrade ? " (update)" : ""} · from ${p.source}`;
    row.append(top, meta, dl, foot);
    ol.appendChild(row);
  });
}
window.renderProposals = renderProposals;

// ADR-151: a guided setup card: each missing Railway name (copy it), where to get the
// value, what it looks like, then paste, Deploy, Test. Names only, never a value.
function setupCard(g) {
  const box = document.createElement("div");
  box.className = "su51";
  const h = document.createElement("p"); h.className = "su-h";
  h.textContent = `Set it up: ${g.title} (${g.summary})`;
  box.appendChild(h);
  if (g.before) { const p = document.createElement("p"); p.className = "su-note"; p.textContent = `First: ${g.before}`; box.appendChild(p); }
  const ol = document.createElement("ol"); ol.className = "su-steps";
  g.vars.forEach((v) => {
    const it = document.createElement("li");
    it.className = v.set ? "done" : "todo";
    it.dataset.var = v.name;
    const top = document.createElement("div"); top.className = "su-top";
    const mark = document.createElement("span"); mark.className = "su-mark";
    mark.textContent = v.set ? "✓ set" : (v.optional ? "optional" : "to set");
    const code = document.createElement("code"); code.textContent = v.name;
    top.append(mark, code);
    if (!v.set) {
      const cp = document.createElement("button");
      cp.className = "secondary su-copy"; cp.textContent = "Copy name";
      cp.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(v.name); cp.textContent = "Copied ✓"; }
        catch (e) { cp.textContent = "Select and copy the name"; }
      });
      top.appendChild(cp);
    }
    it.appendChild(top);
    if (!v.set) {
      const w = document.createElement("p"); w.className = "su-where"; w.textContent = v.where;
      it.appendChild(w);
      const lk = document.createElement("p"); lk.className = "su-looks";
      lk.textContent = `Looks like: ${v.looks_like}`;
      it.appendChild(lk);
      if (v.link) {
        const a = document.createElement("a"); a.className = "su-get";
        a.href = v.link; a.target = "_blank"; a.rel = "noopener";
        a.textContent = `Get it: ${v.link.replace(/^https:\/\//, "").replace(/\/$/, "")}`;
        it.appendChild(a);
      }
    }
    ol.appendChild(it);
  });
  box.appendChild(ol);
  const rw = document.createElement("div"); rw.className = "su-railway";
  const rh = document.createElement("p"); rh.className = "su-rh"; rh.textContent = "Then in Railway:";
  rw.appendChild(rh);
  const rs = document.createElement("ol");
  g.railway.steps.forEach((t) => { const x = document.createElement("li"); x.textContent = t; rs.appendChild(x); });
  rw.appendChild(rs);
  const ra = document.createElement("a"); ra.className = "su-get"; ra.href = g.railway.link;
  ra.target = "_blank"; ra.rel = "noopener"; ra.textContent = "Open Railway";
  rw.appendChild(ra);
  box.appendChild(rw);
  if (g.after) { const p = document.createElement("p"); p.className = "su-note"; p.textContent = g.after; box.appendChild(p); }
  return box;
}

async function renderConnections() {
  renderPayments();
  renderFirstSale();
  renderProposals();
  const ul = $("connections");
  let rows;
  try { rows = await api("/admin/connectors"); } catch (e) {
    clear(ul); li(ul, "Only the owner or an admin can see connections."); return;
  }
  clear(ul);
  rows.forEach((c) => {
    const el = li(ul, "");
    el.dataset.connector = c.id;
    const badge = document.createElement("span");
    badge.className = `badge ${c.mode.toLowerCase()}`;
    badge.textContent = c.mode;
    const name = document.createElement("strong");
    name.textContent = ` ${c.name} `;
    el.append(badge, name);
    const info = document.createElement("div");
    info.className = "cx-info";
    const parts = [];
    if (c.missing.length) parts.push(`needs ${c.missing.join(" + ")} in Railway`);
    if (c.note) parts.push(c.note);
    if (c.mode !== "LIVE" && c.without) parts.push(`without it: ${c.without}`);
    if (c.testable && !c.missing.length) parts.push(describeResult(c.last_test));
    info.textContent = parts.join(" — ");
    el.appendChild(info);
    if (c.webhook) el.appendChild(webhookRow(c.webhook));
    if (c.setup) el.appendChild(setupCard(c.setup));  // ADR-151
    if (c.id === "gateway_telegram" || c.id === "gateway_discord") {  // ADR-138
      const g = document.createElement("button");
      g.className = "secondary cx-connect";
      g.textContent = "Connect";
      g.disabled = c.missing.length > 0;
      g.title = c.missing.length ? "Set its variables in Railway first" : "Point the chat at Jackson";
      g.addEventListener("click", async () => {
        g.disabled = true; g.textContent = "Connecting…";
        try {
          const which = c.id === "gateway_telegram" ? "telegram" : "discord";
          const r = await api(`/gateway/${which}/setup`, { method: "POST" });
          info.textContent = r.how + (r.interactions_url ? ` URL: ${r.interactions_url}` : "");
        } catch (e) { info.textContent = `couldn't connect (${e.message})`; }
        g.disabled = false; g.textContent = "Connect";
      });
      el.appendChild(g);
    }
    if (c.testable) {
      const b = document.createElement("button");
      b.className = "secondary cx-test";
      b.textContent = "Test";
      b.disabled = c.missing.length > 0;
      b.title = c.missing.length ? "Set its variables in Railway first" : "One harmless real call";
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = "Testing…";
        try {
          const r = await api(`/admin/connectors/${c.id}/test`, { method: "POST" });
          info.textContent = describeResult(r);
          badge.className = `badge ${r.status.mode.toLowerCase()}`;
          badge.textContent = r.status.mode;
        } catch (e) { info.textContent = `test couldn't run (${e.message})`; }
        b.disabled = false; b.textContent = "Test";
      });
      el.appendChild(b);
    }
  });
  // ADR-135: the core settings, by name only (never a value), and what breaks without each
  try {
    const st = await api("/admin/settings");
    const h = document.createElement("li"); h.className = "cx-core-h";
    h.textContent = "Core settings (names only; values are never shown)";
    ul.appendChild(h);
    st.forEach((x) => {
      const el = li(ul, "");
      el.dataset.setting = x.name; el.className = "cx-core";
      const badge = document.createElement("span");
      badge.className = `badge ${x.set ? "live" : x.required ? "error" : "mock"}`;
      badge.textContent = x.set ? "SET" : x.required ? "MISSING" : "NOT SET";
      const name = document.createElement("strong"); name.textContent = ` ${x.name} `;
      const info = document.createElement("div"); info.className = "cx-info";
      info.textContent = x.set ? "" : `without it: ${x.without}`;
      el.append(badge, name, info);
    });
  } catch (_) { /* settings are admin-only; the connectors above still show */ }
}

function render(d) {
  $("signin").hidden = true;
  $("dash").hidden = false;
  $("banner").textContent = d.stop.active
    ? `GLOBAL STOP is on — ${d.stop.reason || ""}` : "Running normally.";
  $("banner").className = d.stop.active ? "critical" : "";
  $("stop").hidden = d.stop.active;
  $("resume").hidden = !d.stop.active;
  lastDash = d;
  greet(d);
  coreStatus(d);
  businesses(d.portfolio);

  const al = $("alerts"); clear(al);
  if (!d.alerts.length) li(al, "No alerts.", "empty");
  d.alerts.forEach((a) => li(al, a.message, a.level));

  const tb = $("pnl").tBodies[0]; clear(tb);
  [...d.portfolio.businesses, { business: "Total", ...d.portfolio.total }].forEach((b) => {
    const tr = tb.insertRow();
    [b.business, money(b.actual_revenue_cents), money(b.refunds_cents), money(b.spend_cents),
      money(b.model_cost_cents), money(b.actual_profit_cents), money(b.held_cents),
      money(b.estimated_revenue_cents)].forEach((v) => { tr.insertCell().textContent = v; });
  });

  const ap = $("approvals"); clear(ap);
  if (!d.approvals.items.length) li(ap, "Nothing waiting for you.");
  d.approvals.items.forEach((a) => {
    const el = li(ap, `${a.category}: ${a.description}` +
      (a.amount_cents ? ` (${money(a.amount_cents)})` : "") + " ");
    // ADR-129: an Apify card made before the fix asks for less than Apify's $0.50 minimum
    if (/via Apify/.test(a.description) && a.amount_cents > 0 && a.amount_cents < 50) {
      const n = document.createElement("div"); n.className = "ap-note";
      n.textContent = `Apify's smallest allowed cap is $0.50, so this ${money(a.amount_cents)} cap ` +
        "would be refused. If you approve, Jackson asks once more at $0.50 (still capped; nothing " +
        "else is spent). Reject it if you don't want the search.";
      el.appendChild(n);
    }
    [["Approve", "approve", ""], ["Reject", "reject", "secondary"]].forEach(([label, dec, cls]) => {
      const b = document.createElement("button");
      b.textContent = label; b.className = cls;
      b.addEventListener("click", async () => {
        const sure = await ask44(dec === "approve" ? "Approve this?" : "Reject this?",
          `${a.category}: ${a.description}` + (a.amount_cents ? ` (${money(a.amount_cents)})` : ""),
          { ok: label });
        if (!sure) return;
        el.querySelectorAll("button").forEach((x) => { x.disabled = true; });
        b.textContent = dec === "approve" ? "Approving…" : "Rejecting…";
        try {
          await api(`/approvals/${a.id}/decision`, { method: "POST",
            body: JSON.stringify({ decision: dec }) });
          toast44(dec === "approve" ? "Approved: the agent continues." : "Rejected: the run stops.");
          el.classList.add(dec === "approve" ? "decided-ok" : "decided-no");
        } catch (e) {
          toast44(`Couldn't ${dec}: ${e.message}`, "err");
          el.querySelectorAll("button").forEach((x) => { x.disabled = false; });
          b.textContent = label;
          return;
        }
        load();
      });
      el.appendChild(b);
    });
  });

  const m = $("metrics"); clear(m);
  const pct = (x) => (x === null ? "no data" : `${Math.round(x * 1000) / 10}%`);
  const dur = (s) => {
    if (s === null || s === undefined) return "no data";
    if (s < 60) return `${Math.round(s)}s`;
    if (s < 3600) return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
    return `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;
  };
  [["Verified success rate", pct(d.metrics.verified_success_rate)],
    ["Failure rate", pct(d.metrics.failure_rate)],
    ["Cost per run", d.metrics.cost_per_run_cents === null ? "no data"
      : money(d.metrics.cost_per_run_cents)],
    // ADR-125: medians in plain time, each saying what it includes
    ["Typical task work time (median)", dur(d.metrics.median_task_work_seconds)],
    ["Typical run, start to finish (median, includes waiting on you)",
      dur(d.metrics.median_run_seconds)],
    ["Typical wait for your yes (median, from ask to your decision)",
      dur(d.metrics.median_approval_wait_seconds)],
    ["Gross margin", pct(d.metrics.gross_margin_pct)],
    ["Refund rate", pct(d.metrics.refund_rate)],
    ["Conversion / CAC", "not measured: " + d.metrics.not_measured_reason]].forEach(([k, v]) => {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); dd.textContent = v;
    m.append(dt, dd);
  });

  const runs = $("runs"); clear(runs);
  if (!d.runs.length) li(runs, "No runs yet.");
  d.runs.forEach((r) => li(runs, `${r.created_at.slice(0, 16).replace("T", " ")} · ${r.status}` +
    ` · ${r.objective} · ${money(r.cost_cents)}` +
    (r.model_cost_usd > 0 ? ` (AI $${r.model_cost_usd.toFixed(4)})` : "")));

  const op = $("opps"); clear(op);
  Object.entries(d.opportunities.by_status).forEach(([s, n]) => li(op, `${s}: ${n}`));
  d.opportunities.top.forEach((o) => {
    const el = li(op, `★ ${o.title} — score ${o.score}${o.model_estimate ? " (model est.)" : ""} `);
    const b = document.createElement("button");
    b.textContent = "Launch"; b.className = "launch";
    b.addEventListener("click", () => openLaunch(o, d.portfolio.businesses));
    el.appendChild(b);
  });
  if (!d.opportunities.top.length) li(op, "No opportunities yet.", "empty");

  const la = $("launches"); clear(la);
  if (!d.launches.length) li(la, "No launches yet. Use Launch on an opportunity.");
  d.launches.forEach((x) => {
    const el = li(la, `${x.title} · ${x.status}` +
      (x.status_reason ? ` (${x.status_reason})` : "") +
      ` · spent ${money(x.spend_cents)} of ${money(x.total_budget_cents)}` +
      ` · cap ${money(x.daily_cap_cents)}/day · ${x.sales} sale(s) `,
      ["paused", "killed"].includes(x.status) ? "warning" : "");
    const acts = x.status === "active" ? ["pause", "revoke"]
      : ["paused", "killed", "completed"].includes(x.status) ? ["resume", "revoke"] : [];
    acts.forEach((a) => {
      const b = document.createElement("button");
      b.textContent = a[0].toUpperCase() + a.slice(1); b.className = "secondary";
      b.addEventListener("click", async () => {
        await api(`/launches/${x.id}/${a}`, { method: "POST" }); load();
      });
      el.appendChild(b);
    });
  });

  const ag = $("agents"); clear(ag);
  if (!d.agents.length) li(ag, "No agents yet. Jackson creates them as work needs them.");
  d.agents.forEach((a) => {
    const item = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.agent = a.id;
    const st = document.createElement("span");
    st.className = `st st-${a.state}`; st.textContent = STATE_LABEL[a.state] || a.state;
    const name = document.createElement("strong"); name.textContent = `${a.name} v${a.version}`;
    const task = document.createElement("div");
    // ADR-125: say what this agent has really done, not the same filler on every row
    const done = (a.tasks || {}).succeeded || 0, failed = (a.tasks || {}).failed || 0;
    task.textContent = a.current_task ? a.current_task
      : done || failed ? `Idle · ${done} task(s) done${failed ? `, ${failed} failed` : ""}`
        : "Idle · has not run yet";
    const cost = document.createElement("div");
    cost.textContent = `Cost today $${Number(a.cost_today_usd || 0).toFixed(4)}`;
    b.append(st, name, task, cost);
    b.addEventListener("click", () => showAgent(a.id));
    item.appendChild(b);
    ag.appendChild(item);
  });
  window.__jackson.state = {
    agents: d.agents.map((a) => ({ id: a.id, name: a.name, state: a.state })),
    thinking: d.activity.active_runs > 0, stopped: d.stop.active,
  };
  if (!state.feedStarted) { state.feedStarted = true; feed(d.activity.last_event_id); }

  const lv = $("live"); clear(lv);
  if (!d.live_visual_work.length) li(lv, "No browser sessions running.", "empty");
  d.live_visual_work.forEach((s) => li(lv, `${s.status} · ${s.url || ""} · ${s.last_action || ""}`));

  const ar = $("artifacts"); clear(ar);
  if (!d.artifacts.length) li(ar, "No artifacts yet.", "empty");
  d.artifacts.forEach((a) => li(ar, `${a.type || a.kind} · ${a.content_type} · ${a.size_bytes} bytes`));

  renderContent(d);
  renderConnections();
  renderReadiness();
  systemStatus();

  const co = $("connectors"); clear(co);
  d.connectors.forEach((c) => li(co, `${c.name}: ${c.mode.toUpperCase()}` +
    (c.needs ? ` — needs ${c.needs}` : "") + (c.setup ? ` — ${c.setup}` : ""),
    c.mode === "mock" ? "mock" : ""));

  const au = $("audit"); clear(au);
  d.audit.forEach((e) => li(au, `${e.at.slice(0, 16).replace("T", " ")} · ${e.action}`));
}

const STATE_LABEL = { idle: "idle", running: "running", waiting_approval: "waiting approval",
  error: "error" };

function greet(d) {
  const h = new Date().getHours();
  const part = h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  const name = (state.me && state.me.display_name) || "Steady";
  const n = d.approvals.pending + d.launches.filter((x) => x.status === "proposed").length +
    d.alerts.filter((a) => a.level !== "info").length + (state.asks || 0) +
    (state.interrupts || 0);
  const g = $("greeting"); clear(g);
  g.append(`${part}, ${name} — `);
  const strong = document.createElement("strong");
  strong.textContent = n === 0 ? "nothing needs you right now"
    : `${n} thing${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} you today`;
  g.appendChild(strong);
  g.append(".");
}

// ADR-086: last deploy, worker alive, unexpected restarts (real records only).
const ago = (iso) => {
  if (!iso) return "never";
  const m = Math.round((Date.now() - Date.parse(iso)) / 60000);
  return m < 60 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
};

async function systemStatus() {
  const el2 = $("sysstatus");
  try {
    const s = await api("/system");
    const w = s.worker;
    const parts = [`Deploy ${s.api.commit || s.api.deployment || "(no deploy id)"} · API up ${ago(s.api.started_at)}`,
      w.alive ? `worker alive${w.started_at ? ` (started ${ago(w.started_at)})` : ""}`
        : `worker OFFLINE (last beat ${ago(w.last_heartbeat_at)})`];
    if (w.last_start === "unexpectedly") parts.push("worker restarted unexpectedly");
    else if (w.restart_without_deploy) parts.push("worker restarted without a deploy");
    if (w.unexpected_restarts_7d) parts.push(`${w.unexpected_restarts_7d} unexpected restart(s) in 7 days`);
    const c = s.claude || {};  // ADR-090: proof Claude is really used
    if (c.key_set !== undefined) {
      parts.push(c.problem ? `Claude: ${c.problem}` :
        `Claude LIVE · ${c.live_calls_24h} calls today ($${(c.cost_usd_24h || 0).toFixed(2)})` +
        (c.last_live_call_at ? `, last ${ago(c.last_live_call_at)}` : ", none yet") +
        ` · drafts by Claude ${c.drafts_by_claude_24h}, template ${c.drafts_by_template_24h}`);
    }
    el2.textContent = parts.join(" · ");
    el2.className = "sys-status" + ((!w.alive || w.last_start === "unexpectedly" ||
      (s.claude || {}).problem) ? " warn" : "");
  } catch (e) { el2.textContent = `System status unavailable (${e.message}).`; }
}

function coreStatus(d) {
  const cs = $("corestatus");
  const active = d.activity.active_runs;
  cs.className = "core-status" + (d.stop.active ? " stopped" : "");
  cs.textContent = d.stop.active ? "STOPPED — nothing new will start"
    : active ? `Thinking — ${active} run${active === 1 ? "" : "s"} in progress`
      : "Standing by";
  document.body.classList.toggle("thinking", !d.stop.active && active > 0);
  document.body.classList.toggle("stopped", d.stop.active);
}

function businesses(p) {
  const box = $("biz"); clear(box);
  const rows = p.businesses.filter((b) => b.business_id);
  if (!rows.length) { box.textContent = "No businesses yet."; return; }
  rows.forEach((b) => {
    const card = document.createElement("article"); card.className = "biz-card";
    const h = document.createElement("h3"); h.textContent = b.business;
    card.appendChild(h);
    [["Revenue", b.actual_revenue_cents - b.refunds_cents, ""],
      ["Spend", b.spend_cents + b.model_cost_cents, ""],
      ["Profit", b.actual_profit_cents, b.actual_profit_cents >= 0 ? "profit" : "loss"]]
      .forEach(([k, v, cls]) => {
        const row = document.createElement("div"); row.className = `num ${cls}`;
        const label = document.createElement("span"); label.textContent = k;
        const val = document.createElement("b"); val.textContent = money(v);
        row.append(label, val); card.appendChild(row);
      });
    if (b.estimated_revenue_cents) {
      const est = document.createElement("div"); est.className = "est";
      est.textContent = `Estimate (not actual): ${money(b.estimated_revenue_cents)}`;
      card.appendChild(est);
    }
    box.appendChild(card);
  });
}

function showAgent(id) {
  const a = lastDash && lastDash.agents.find((x) => x.id === id);
  if (!a) return;
  $("ad-name").textContent = `${a.name} v${a.version}`;
  $("ad-state").textContent = STATE_LABEL[a.state] || a.state;
  $("ad-task").textContent = a.current_task || "No task yet";
  $("ad-cost").textContent = `$${Number(a.cost_today_usd || 0).toFixed(4)}`;
  $("ad-role").textContent = a.role || "";
  $("ad-tasks").textContent = Object.entries(a.tasks).map(([s, n]) => `${s} ${n}`)
    .join(", ") || "none yet";
  $("agentdetail").hidden = false;
  $("agentdetail").focus();
}

// Live feed: the tenant event stream (SSE) read with fetch so the sign-in token can be sent.
async function feed(after) {
  const list = $("feed");
  if (!list.children.length) li(list, "Waiting for activity…", "mock");
  let last = after || 0;
  for (;;) {
    try {
      const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/events?after=${last}` +
        `&timeout=${state.eventsTimeout}`,
        { headers: { Authorization: `Bearer ${await bearer()}` } });
      if (!r.ok || !r.body) throw new Error(String(r.status));
      $("feedstate").textContent = "live"; $("feedstate").className = "pill live";
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
          const id = /^id: (\d+)/m.exec(chunk);
          const data = /^data: (.*)$/m.exec(chunk);
          if (id) last = Number(id[1]);
          if (data) addFeed(JSON.parse(data[1]));
        }
      }
    } catch (_) {
      $("feedstate").textContent = "reconnecting"; $("feedstate").className = "pill";
    }
    await new Promise((res) => { setTimeout(res, 1500); });
  }
}

function addFeed(ev) {
  const list = $("feed");
  if (list.firstChild && list.firstChild.classList.contains("mock")) clear(list);
  const item = document.createElement("li");
  const t = document.createElement("time");
  t.textContent = (ev.created_at || "").slice(11, 19);
  item.append(t, `${ev.type} · run ${String(ev.run_id).slice(0, 8)}`);
  list.insertBefore(item, list.firstChild);
  while (list.children.length > 60) list.removeChild(list.lastChild);
  if (/^(run\.|approval\.|launch\.|policy\.checked)/.test(ev.type)) scheduleReload();
}

let reloadTimer = null;
function scheduleReload() {
  clearTimeout(reloadTimer);
  reloadTimer = setTimeout(load, 1200);
}

// 3D only where it helps: wide screen, WebGL, no reduced-motion or low-power hint.
function pickMode() {
  const wide = window.matchMedia("(min-width: 900px)").matches;
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const lowPower = (navigator.deviceMemory && navigator.deviceMemory <= 2) ||
    (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 2);
  let gl = false;
  try { gl = !!document.createElement("canvas").getContext("webgl2"); } catch (_) { gl = false; }
  return wide && !calm && !lowPower && gl ? "3d" : "2d";
}

async function startCore() {
  if (pickMode() !== "3d") { document.body.dataset.mode = "2d"; return; }
  try {
    const mod = await import("/console/core.js");
    mod.start($("core3d"), $("corelabels"), () => window.__jackson.state, showAgent);
    document.body.dataset.mode = "3d";
  } catch (_) {
    document.body.dataset.mode = "2d"; // any failure: the 2D core is always there
  }
}

async function loadMe() {
  try {
    const r = await fetch("/me", { headers: { Authorization: `Bearer ${await bearer()}` } });
    if (r.ok) state.me = await r.json();
  } catch (_) { /* the greeting falls back to the owner's first name */ }
}

function openLaunch(opp, businesses) {
  const sel = $("lf-business"); clear(sel);
  businesses.filter((b) => b.business_id).forEach((b) => {
    const o = document.createElement("option");
    o.value = b.business_id; o.textContent = b.business;
    if (b.business_id === opp.business_id) o.selected = true;
    sel.appendChild(o);
  });
  $("lf-title").value = `Launch: ${opp.title}`.slice(0, 200);
  $("lf-err").textContent = "";
  $("launchform").dataset.opportunity = opp.id;
  delete $("launchform").dataset.launch;
  $("lf-steps").hidden = true;
  $("launchdlg").showModal();
}

const dollars = (id) => Math.round(Number($(id).value || 0) * 100);
const list = (id) => $(id).value.split(",").map((x) => x.trim()).filter(Boolean);

async function submitLaunch(ev) {
  if (ev.submitter && ev.submitter.value === "cancel") return;
  ev.preventDefault();
  const body = {
    title: $("lf-title").value, business_id: $("lf-business").value,
    opportunity_id: $("launchform").dataset.opportunity || null, plan: $("lf-plan").value,
    total_budget_cents: dollars("lf-budget"), daily_cap_cents: dollars("lf-cap"),
    duration_days: Number($("lf-days").value),
    channels: { shopify_publish: $("lf-shopify").checked, ads: $("lf-ads").checked,
      community_admin: $("lf-community").checked,
      social_accounts: list("lf-social"), email_lists: list("lf-email") },
    kill_rules: {
      max_cac_cents: $("lf-cac").value ? dollars("lf-cac") : null,
      zero_sales_after_days: $("lf-zero").value ? Number($("lf-zero").value) : null },
  };
  try {
    const lid = $("launchform").dataset.launch;
    if (lid) { // approving a venture Jackson proposed: its steps start right away
      const scope = { total_budget_cents: body.total_budget_cents,
        daily_cap_cents: body.daily_cap_cents, duration_days: body.duration_days,
        channels: body.channels, kill_rules: body.kill_rules };
      await api(`/launches/${lid}/approve`, { method: "POST", body: JSON.stringify(scope) });
    } else {
      await api("/launches", { method: "POST", body: JSON.stringify(body) });
    }
    $("launchdlg").close();
    load();
  } catch (e) {
    $("lf-err").textContent = `Couldn't approve the launch (${e.message}).`;
  }
}

// --- Jackson's home (ADR-061) -------------------------------------------------------------
const pct = (p) => `${Math.round((p || 0) * 100)}%`;
const LINE_NAMES = { rnd: "R&D", courses: "Courses", marketing: "Marketing", agency: "Agency",
  sales: "Sales", factory: "App Factory", clips: "Clips", creators: "Creators",
  influencers: "AI Influencers", ecommerce: "E-commerce", community: "Community",
  realestate: "Real Estate", legal: "Legal", finance: "Finance" };

// ADR-230: sheriff lists shout ('45 PINE RD YORK PA 17401'). Show '45 Pine Rd, York, PA 17401'.
const ADDR_SUFFIX = new Set(["ST", "RD", "AVE", "DR", "LN", "CT", "PL", "BLVD", "WAY", "TER",
  "CIR", "PIKE", "HWY", "PKWY", "ALY", "SQ", "TRL", "ROW", "XING", "RUN", "PATH", "LOOP",
  "STREET", "ROAD", "AVENUE", "DRIVE", "LANE", "COURT", "PLACE"]);
function niceAddr(a) {
  a = String(a || "");
  if (!a || a !== a.toUpperCase() || !/[A-Z]/.test(a)) return a;
  const cap = (w) => (/^[A-Z]{2,}$/.test(w) ? w[0] + w.slice(1).toLowerCase() : w);
  if (a.includes(",")) return a.split(",").map((p) => p.trim()).map((p) =>
    (/^[A-Z]{2}( \d{5})?$/.test(p) ? p : p.split(/\s+/).map(cap).join(" "))).join(", ");
  const w = a.split(/\s+/);
  let cut = w.findIndex((x, i) => i >= 2 && ADDR_SUFFIX.has(x));
  if (cut < 0) return w.map(cap).join(" ");
  const street = w.slice(0, cut + 1).map(cap).join(" ");
  const rest = w.slice(cut + 1);
  if (!rest.length) return street;
  const zip = /^\d{5}(-\d{4})?$/.test(rest[rest.length - 1]) ? rest.pop() : null;
  const st = rest.length && /^[A-Z]{2}$/.test(rest[rest.length - 1]) ? rest.pop() : null;
  const town = rest.map(cap).join(" ");
  return [street, town, [st, zip].filter(Boolean).join(" ")].filter(Boolean).join(", ");
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

async function command(type, idea) {
  const ev = (idea.evidence || []).slice(0, 3).map((x) => x.url).join(", ");
  const verb = type === "SIMULATE" ? "Simulate" : "Plan";
  const objective = `${verb} idea: ${idea.title}. ${idea.thesis || ""} Sources: ${ev}`.slice(0, 1900);
  try {
    const r = await api("/commands", { method: "POST", body: JSON.stringify({
      type, objective, route: true, idempotency_key: `${type}-${idea.id}-${Date.now()}` }) });
    $("jk-msg").textContent = `${verb} started (run ${String(r.run_id || r.id).slice(0, 8)}). ` +
      "Follow it in the Workflow timeline.";
  } catch (e) { $("jk-msg").textContent = `Couldn't start it (${e.message}).`; }
}

async function proposeVenture(i) {
  $("jk-msg").textContent = "Preparing the venture…";
  try {
    const la = await api(`/ideas/${i.id}/propose`, { method: "POST", body: "{}" });
    const sc = la.suggested_scope;
    openLaunch({ id: i.id, title: i.title, business_id: la.business_id },
      (lastDash && lastDash.portfolio && lastDash.portfolio.businesses) || []);
    $("launchform").dataset.launch = la.id;
    $("lf-title").value = la.title;
    $("lf-plan").value = la.plan;
    $("lf-budget").value = String(sc.total_budget_cents / 100);
    $("lf-cap").value = String(sc.daily_cap_cents / 100);
    const days = $("lf-days"), dv = String(sc.duration_days);
    if (![...days.options].some((o) => o.value === dv)) {
      const o = document.createElement("option");
      o.value = dv; o.textContent = `${dv} days`; days.appendChild(o);
    }
    days.value = dv;
    $("lf-social").value = (sc.channels.social_accounts || []).join(", ");
    $("lf-ads").checked = !!sc.channels.ads;
    $("lf-community").checked = !!sc.channels.community_admin;
    const ol = $("lf-steplist"); clear(ol);
    la.steps.forEach((st) => li(ol, `${st.title}` + (st.kind === "human" ? " (asks you)" :
      st.hands_missing.length ? ` (needs ${st.hands_missing.join(", ")})` : "")));
    $("lf-steps").hidden = false;
    $("jk-msg").textContent = "";
  } catch (e) { $("jk-msg").textContent = `Couldn't prepare it (${e.message}).`; }
}

async function stepDone(a, how = "done") {
  try {
    await api(`/launches/${a.launch_id}/steps/${a.step_id}/${how}`, { method: "POST" });
    $("jk-msg").textContent = how === "skip" ? "Skipped: Jackson moves on to the next step."
      : "Thanks: Jackson continues by himself.";
    loadHome();
  } catch (e) { $("jk-msg").textContent = `Couldn't do that (${e.message}).`; }
}

function ideaCard(i) {
  const c = el("article", "jk-card");
  c.dataset.line = i.line;
  const top = el("div", "jk-idea-top");
  top.appendChild(el("span", "jk-line", LINE_NAMES[i.line] || i.line));
  top.appendChild(el("span", "jk-prob", `est. ${pct(i.probability)} probability (model estimate)`));
  c.appendChild(top);
  c.appendChild(el("h4", "", i.title));
  if (i.thesis) c.appendChild(el("p", "jk-thesis", i.thesis));
  const e = i.economics || {};
  const n = (x) => Number(x).toLocaleString();
  c.appendChild(el("p", "jk-econ", e.monthly_profit_usd != null
    ? `$${n(e.price_usd)} price - $${n(e.unit_cost_usd)} cost x ${n(e.units_per_month)}/month = $${n(e.monthly_profit_usd)}/month` +
      (e.assumptions ? ` (${e.assumptions} input(s) are assumptions)` : " (all inputs sourced)")
    : "Unit economics: not enough sourced numbers yet"));
  const src = el("ul", "jk-src");
  (i.evidence || []).slice(0, 4).forEach((x) => {
    const item = el("li");
    const a = el("a", "", x.fact || x.url);
    a.href = x.url; a.target = "_blank"; a.rel = "noopener noreferrer";
    item.appendChild(a); src.appendChild(item);
  });
  c.appendChild(src);
  if (i.next_step) c.appendChild(el("p", "jk-next", `Next: ${i.next_step}`));
  if (i.plan && i.plan.steps && i.plan.steps.length) {
    const pl = el("ol", "jk-plan");
    i.plan.steps.forEach((st) => pl.appendChild(el("li", "", st.title)));
    c.appendChild(el("p", "jk-plan-h", i.kind === "improvement"
      ? "Improvement to your business · Jackson's plan:" : "Jackson's plan:"));
    c.appendChild(pl);
  }
  const act = el("div", "jk-buttons");
  const sim = el("button", "btn", "Simulate");
  sim.addEventListener("click", () => command("SIMULATE", i));
  const plan = el("button", "btn", "Plan");
  plan.addEventListener("click", () => command("PLAN", i));
  act.append(sim, plan);
  if (i.line !== "realestate") { // real estate stays research only
    const go = el("button", "btn btn-primary", "Propose Launch");
    go.addEventListener("click", () => ((i.plan && i.plan.steps && i.plan.steps.length)
      ? proposeVenture(i)
      : openLaunch(i, (lastDash && lastDash.portfolio && lastDash.portfolio.businesses) || [])));
    act.appendChild(go);
  }
  c.appendChild(act);
  return c;
}

// ADR-088: the daily Money page (real Whop rows only).
async function loadMoney() {
  const codes = encodeURIComponent($("of-codes").value);
  const ends = encodeURIComponent(`${$("of-ends").value}:00Z`);
  try {
    const m = await api(`/money?codes=${codes}&ends_at=${ends}`);
    const usd = (c) => `$${(c / 100).toFixed(2)}`;
    $("mn-sum").textContent = `${m.business || "All businesses"} · today ${m.today.sales} sales ` +
      `(${usd(m.today.revenue_cents)}) · 7 days ${m.sales_7d} sales (${usd(m.revenue_7d_cents)}) · ` +
      `members ${m.members.active} active, ${m.members.lapsed} lapsed, ${m.members.new_7d} new ` +
      `this week · codes ${m.codes.names.join(" + ") || "none"}: ${m.codes.state} · uses: ` +
      `${m.codes.uses_note}`;
    const wk = $("mn-week"); clear(wk);
    m.week.forEach((d) => li(wk, `${d.date.slice(5)} · ${d.sales} · ${usd(d.revenue_cents)}`));
    const nx = $("mn-next"); clear(nx);
    m.next.forEach((x) => li(nx, x));
    const wp = await api(`/money/week?codes=${codes}&ends_at=${ends}`);  // ADR-096
    const ol = $("mn-weekplan"); clear(ol);
    const t0 = wp.days[0];
    $("mn-wp-today").textContent = t0 ? `· today: ${t0.contact.length ? t0.contact.map((c) => `${c.count} ${c.who}`).join(", ") : "no one to contact"}; post: ${t0.post}` : "";
    wp.days.forEach((d) => {
      const item = li(ol, "");
      item.appendChild(el("b", "", d.day));
      item.appendChild(el("div", "", `Contact: ${d.contact.length ? d.contact.map((c) => c.why).join("; ") : "no one due"}`));
      d.contact.forEach((c) => (c.people || []).forEach((p) => {  // ADR-098: owner only
        const last = p.purchases[0];
        item.appendChild(el("div", "mn-person", `· ${p.label}: ${p.purchases_total} purchase(s), ` +
          `${money(p.spent_cents)} total` + (last ? `, last ${last.product || "a product"} ` +
          `${money(last.amount_cents)}${last.at ? ` on ${String(last.at).slice(0, 10)}` : ""}` : "")));
      }));
      item.appendChild(el("div", "", `Post: ${d.post}`));
      item.appendChild(el("div", "", `Offer: ${d.offer}`));
    });
  } catch (e) { $("mn-sum").textContent = `Couldn't load the Money page (${e.message}).`; }
}

function renderHome(h) {
  state.asks = (h.asks || []).length;
  if (lastDash) greet(lastDash);
  const f = $("jk-feed"); clear(f);
  if (!h.feed.length) li(f, "Jackson has nothing new yet. Scan for ideas to start.", "jk-quiet");
  h.feed.forEach((m) => {
    const row = li(f, m.text, `jk-m jk-${m.kind}`);
    if (m.kind === "ask") {
      const b = el("button", "btn jk-done", "Done");
      b.addEventListener("click", () => stepDone(m));
      const sk = el("button", "btn jk-skip", "Skip");
      sk.title = "Skip this step; Jackson moves on (nothing is done for it)";
      sk.addEventListener("click", () => stepDone(m, "skip"));
      row.append(b, sk);
    }
  });
  $("jk-directive").textContent = h.directive;
  const t = $("jk-tiles"); clear(t);
  h.tiles.forEach((x) => {
    const tile = el("div", "jk-tile"); tile.dataset.tile = x.key;
    const v = x.value == null ? "—" : x.unit === "cents" ? money(x.value) : x.value.toLocaleString();
    tile.appendChild(el("span", "v", v));
    tile.appendChild(el("span", "k", x.label));
    if (x.note) tile.appendChild(el("span", "n", x.note));
    t.appendChild(tile);
  });
  const ideas = $("jk-ideas"); clear(ideas);
  if (!h.ideas.length) {
    ideas.appendChild(el("p", "jk-quiet", h.mock.length
      ? `No sourced ideas yet. Scanning is MOCK until you set ${h.mock.join(", ")}.`
      : "No sourced ideas yet. Run a scan."));
  }
  h.ideas.forEach((i) => ideas.appendChild(ideaCard(i)));
  topIdea = h.ideas[0] || null;
  ["jk-q-sim", "jk-q-plan"].forEach((id) => { $(id).disabled = !topIdea; });
  const a = $("jk-activity"); clear(a);
  if (!h.activity.length) li(a, "No activity yet.");
  h.activity.forEach((x) => li(a, `${new Date(x.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}  ${x.text}`));
  $("jk-daily").checked = !!h.daily.on;
  loadMoney();
  loadScans();
  loadTiles(false);
  loadWebhook();
  loadN8n();
  loadCustomers();
  loadWork();
  loadSafety();
}

// ADR-091: the last scans: what they found, from which real sources, what they cost.
function scanLine(s) {
  const src = Object.entries(s.sources || {}).map(([k, n]) => `${k} ${n}`).join(", ");
  const cost = s.cost ? ` · cost $${s.cost.total_usd.toFixed(4)}` +
    (s.cost.apify_usd_max ? ` (Apify up to $${s.cost.apify_usd_max.toFixed(2)})` : "") : "";
  return `${ago(s.at)} · ${s.apify_step ? "Google search step" : "scan"}: ${s.summary}` +
    (src ? ` · sources: ${src}` : "") + cost;
}

async function loadScans() {
  const ol = $("jk-scans"); clear(ol);
  try {
    const r = await api("/ideas/scans");
    if (!r.scans.length) li(ol, "No scan has run yet.");
    r.scans.forEach((s) => {
      const x = li(ol, scanLine(s));
      if (x) x.dataset.status = s.status;
    });
  } catch (e) { li(ol, `Couldn't load the last scans (${e.message}).`); }
}

// ADR-092: live tiles: real reads from every LIVE connector, with last-updated times.
function fmtVal(v) {
  if (v.value == null) return "—";
  if (v.unit === "cents") return money(v.value);
  const n = Number(v.value);  // big counts in compact form (1.45M) so tiles stay one line
  return n >= 100000 ? new Intl.NumberFormat(undefined, { notation: "compact",
    maximumFractionDigits: 2 }).format(n) : n.toLocaleString();
}

async function loadTiles(refresh) {
  const box = $("lt-tiles");
  try {
    const r = await api(`/tiles${refresh ? "?refresh=true" : ""}`);
    clear(box);
    r.tiles.forEach((t) => {
      const d = el("div", `lt-tile ${t.state.toLowerCase()}`); d.dataset.tile = t.key;
      const h = el("div", "lt-top");
      h.appendChild(el("b", "", t.label));
      h.appendChild(el("span", `badge ${t.state.toLowerCase()}`, t.state));
      d.appendChild(h);
      if (t.values.length) {
        const dl = el("dl", "");
        t.values.forEach((v) => {
          const cell = el("div", "");
          cell.appendChild(el("dd", "", fmtVal(v))); cell.appendChild(el("dt", "", v.label));
          dl.appendChild(cell);
        });
        d.appendChild(dl);
      }
      if (t.note) d.appendChild(el("p", "lt-note", t.note));
      d.appendChild(el("p", "lt-when", t.updated_at ? `updated ${ago(t.updated_at)}${t.source ? ` · ${t.source}` : ""}`
        : t.state === "MOCK" ? "not connected" : "no reading yet"));
      box.appendChild(d);
    });
  } catch (e) { clear(box); box.appendChild(el("p", "jk-quiet", `Couldn't load live data (${e.message}).`)); }
}

// ADR-093: the work timeline: what each agent actually did, refreshed every 10 seconds.
let workTimer = null;
async function loadWork() {
  const ol = $("wk-rows");
  try {
    const r = await api("/activity?limit=25");
    $("wk-sum").textContent = `${r.running} running · ${r.waiting} waiting for your yes · ` +
      `$${r.cost_usd.toFixed(4)} on these tasks`;
    clear(ol);
    if (!r.rows.length) li(ol, "No work yet.");
    r.rows.forEach((x) => {
      const row = el("li", `wk-row ${x.status}`); row.dataset.task = x.task_id;
      const top = el("div", "wk-top");
      top.appendChild(el("span", `wk-dot ${x.status}`, ""));
      top.appendChild(el("b", "", x.agent));
      top.appendChild(el("span", "wk-title", x.title));
      top.appendChild(el("span", "wk-when", x.started_at ? `${ago(x.started_at)}` +
        (x.seconds != null ? ` · ${x.seconds}s` : "") : "not started"));
      row.appendChild(top);
      if (x.tools.length) {
        const t = el("div", "wk-tools");
        x.tools.forEach((c) => t.appendChild(el("span", `wk-tool${c.ok ? "" : " bad"}`, `${c.tool}: ${c.detail}`)));
        row.appendChild(t);
      }
      x.logs.forEach((l) => row.appendChild(el("div", "wk-log", l)));
      row.appendChild(el("div", "wk-out", `${x.outcome}${x.cost_usd ? ` · $${x.cost_usd.toFixed(4)}` : ""}`));
      ol.appendChild(row);
    });
  } catch (e) { clear(ol); li(ol, `Couldn't load the work timeline (${e.message}).`); }
  if (!workTimer) workTimer = setInterval(() => { if (!document.hidden) loadWork(); }, 10000);
}

// ADR-095: hands-off safety: failed work, key ages, backup check, the week.
async function loadSafety() {
  try {
    const r = await api("/safety");
    const f = $("sf-failed"); clear(f);
    if (!r.failed.length) li(f, "No failed work.");
    r.failed.forEach((g) => {
      const x = li(f, `${g.count}× ${g.kind.replace(/_/g, " ")}: ${g.error.slice(0, 140)} → ${g.fix}`);
      if (g.retryable) {
        const b = el("button", "btn mini", "Retry");
        b.addEventListener("click", async () => {
          b.disabled = true;
          try { await api(`/safety/retry/${g.task_ids[0]}`, { method: "POST" }); b.textContent = "Retried"; }
          catch (e) { b.textContent = `Couldn't (${e.message})`; }
        });
        x.appendChild(b);
      }
    });
    const k = $("sf-keys"); clear(k);
    if (!r.keys.length) li(k, "No keys configured.");
    r.keys.forEach((x) => li(k, `${x.name}: ${x.days == null ? "not tested yet" : `${x.days} days`} · ${x.note}`,
      x.rotate ? "warn" : ""));
    const b = $("sf-backup"); clear(b);
    r.backup.checks.forEach((c) => li(b, `${c.ok ? "OK" : "PROBLEM"} · ${c.detail}`, c.ok ? "" : "warn"));
    li(b, `Railway backups: ${r.backup.railway_backups}`);
    const w = r.weekly, wk = $("sf-week"); clear(wk);
    li(wk, `AI spend: $${w.spend.month_usd.toFixed(2)} this month` +
      (w.spend.budget_usd ? ` of $${w.spend.budget_usd.toFixed(0)}` : ""));
    li(wk, `Went out: ${w.went_out.posts} posts, ${w.went_out.emails} emails` +
      (w.went_out.posts_mock || w.went_out.emails_mock ? ` (MOCK, not counted: ${w.went_out.posts_mock} posts, ${w.went_out.emails_mock} emails)` : ""));
    li(wk, `Approvals: ${w.approvals.approved} approved, ${w.approvals.rejected} rejected, ${w.approvals.waiting} waiting`);
    li(wk, `Connections changed: ${w.connection_changes.length ? w.connection_changes.map((c) => `${c.connector} → ${c.to}`).join(", ") : "none"}`);
    li(wk, `Unexpected restarts: ${w.unexpected_restarts} · failed tasks: ${w.failed_tasks}`);
    const rot = r.keys.filter((x) => x.rotate).length;
    $("sf-sum").textContent = `${r.failed.length} failure cause(s) · ${rot} key(s) to rotate · ` +
      `backup check ${r.backup.ok ? "OK" : "has problems"}`;
  } catch (e) { $("sf-sum").textContent = `Couldn't load safety (${e.message}).`; }
}

// ADR-099: the Whop webhook: is the secret set, and the last calls (signature, reason).
async function loadWebhook() {
  try {
    const r = await api("/webhooks/whop");
    const last = r.receipts[0];
    $("wh-sum").textContent = (r.secret_set ? "WHOP_WEBHOOK_SECRET is set." :
      "WHOP_WEBHOOK_SECRET is not set: Whop's calls are refused until it is.") +
      (last ? ` Last call ${ago(last.at)}: ${last.signature_ok ? "signature OK" : "REFUSED"}.` :
        " No call received yet.");
    const ol = $("wh-log"); clear(ol);
    r.receipts.forEach((x) => li(ol, `${ago(x.at)} · ${x.test ? "TEST · " : ""}` +
      `${x.event_type || "(no event type)"} · ${x.signature_ok ? "signature OK" : "refused"}` +
      ` (${x.status_code})` + (x.signature_ok ? (x.result ? ` · ${x.result}` : "") : ` · ${x.reason}`),
      x.signature_ok ? "" : "warn"));
  } catch (e) { $("wh-sum").textContent = `Couldn't load the webhook log (${e.message}).`; }
}

// ADR-239: n8n is Jackson's hands. Install a workflow (it goes in switched off), turn it on
// or off, and see the last calls n8n made to Jackson. Owner only for the buttons.
async function n8nAct(path, body, done) {
  try {
    await api(path, { method: "POST", body: JSON.stringify(body) });
    $("jk-msg").textContent = done;
  } catch (e) { $("jk-msg").textContent = `n8n: ${e.message}`; }
  loadN8n();
}

async function loadN8n() {
  try {
    const r = await api("/n8n");
    $("n8-sum").textContent = !r.connected
      ? "n8n isn't connected yet: set N8N_BASE_URL, N8N_API_KEY and JACKSON_N8N_KEY (docs/N8N.md)."
      : (r.n8n_reachable === false ? "n8n is set but didn't answer just now. "
        : "n8n is connected. ") + (r.key_set ? "" : "JACKSON_N8N_KEY is not set: n8n's calls are refused. ") +
        "Workflows install switched off; turn each on after its account is connected in n8n.";
    const ul = $("n8-list"); clear(ul);
    r.templates.forEach((t) => {
      const el = li(ul, `${t.name}: ${t.what}` + (t.you_connect_in_n8n.length
        ? ` Connect in n8n: ${t.you_connect_in_n8n.join(", ")}.` : "") +
        (t.installed ? (t.on === true ? " · ON" : t.on === false ? " · off" : " · installed") : ""));
      const b = document.createElement("button");
      b.className = "btn"; b.type = "button";
      if (!t.installed) {
        b.textContent = "Install (off)";
        b.disabled = !r.connected;
        b.addEventListener("click", () => n8nAct("/n8n/install", { template: t.id },
          `${t.name}: installed in n8n, switched off.`));
      } else {
        const on = t.on === true;
        b.textContent = on ? "Turn off" : "Turn on";
        b.addEventListener("click", () => n8nAct("/n8n/switch", { template: t.id, on: !on },
          `${t.name}: turned ${on ? "off" : "on"}.`));
      }
      el.appendChild(document.createTextNode(" "));
      el.appendChild(b);
    });
    const ol = $("n8-log"); clear(ol);
    r.receipts.forEach((x) => li(ol, `${ago(x.at)} · ${x.test ? "TEST · " : ""}` +
      `${x.event_type || "(no event type)"} · ${x.key_ok ? "key OK" : "refused"} (${x.status_code})` +
      (x.status_code === 200 ? (x.result ? ` · ${x.result}` : "") : ` · ${x.reason}`),
      x.status_code === 200 ? "" : "warn"));
  } catch (e) { $("n8-sum").textContent = `Couldn't load automations (${e.message}).`; }
}

// ADR-102: who the customers are (real Whop purchase history; owner only).
async function loadCustomers() {
  const box = $("mn-cu");
  try {
    const r = await api("/money/customers");
    box.hidden = false;
    $("mn-cu-sum").textContent = `· ${r.paying} paying of ${r.members} members`;
    const fill = (id, rows, f) => {
      const ol = $(id); clear(ol);
      if (!rows.length) li(ol, "none yet");
      rows.forEach((p) => li(ol, f(p)));
    };
    const spent = (p) => `${p.label}: ${money(p.spent_cents)} over ${p.purchases_total} purchase(s)`;
    fill("mn-cu-top", r.top, spent);
    fill("mn-cu-recent", r.recent, (p) => `${p.label}: ${p.last ? `${p.last.product || "a product"} ` +
      `${money(p.last.amount_cents)}` : ""} ${p.last_paid_at ? ago(p.last_paid_at) : ""}`);
    fill("mn-cu-lapsed", r.lapsed_valuable, spent);
    $("mn-cu-note").textContent = r.note;
  } catch (e) { box.hidden = true; }  // not the owner: names stay hidden
}

async function loadHome() {
  try { renderHome(await api("/jackson/home")); } catch (e) {
    $("jk-directive").textContent = `Couldn't load Jackson's home (${e.message}).`;
  }
}

let topIdea = null;

function wireHome() {
  $("jk-q-sim").addEventListener("click", () => topIdea && command("SIMULATE", topIdea));
  $("jk-q-plan").addEventListener("click", () => topIdea && command("PLAN", topIdea));
  $("mn-today").addEventListener("click", async () => {  // ADR-096
    const codes = $("of-codes").value.split(",").map((c) => c.trim()).filter(Boolean);
    try {
      const r = await api("/money/week/today", { method: "POST", body: JSON.stringify({
        codes, ends_at: `${$("of-ends").value}:00Z` }) });
      $("jk-msg").textContent = `${r.runs.length} draft(s) for today will wait in Approvals; nothing is sent.`;
    } catch (e) { $("jk-msg").textContent = `Couldn't draft today's actions (${e.message}).`; }
  });
  $("mn-shop").addEventListener("click", async () => {  // ADR-094
    try {
      await api("/shop/batch", { method: "POST", body: "{}" });
      $("jk-msg").textContent = "Shopify drafts staged: one approval in your inbox creates " +
        "them as DRAFT products. Nothing is published.";
    } catch (e) { $("jk-msg").textContent = `Couldn't stage Shopify drafts (${e.message}).`; }
  });
  $("mn-posts").addEventListener("click", async () => {
    const codes = $("of-codes").value.split(",").map((c) => c.trim()).filter(Boolean);
    try {
      await api("/money/posts", { method: "POST", body: JSON.stringify({
        codes, ends_at: `${$("of-ends").value}:00Z` }) });
      $("jk-msg").textContent = "3 dated post drafts will wait in Approvals; nothing is posted.";
    } catch (e) { $("jk-msg").textContent = `Couldn't start the post drafts (${e.message}).`; }
  });
  $("of-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const codes = $("of-codes").value.split(",").map((c) => c.trim()).filter(Boolean);
    try {
      const r = await api("/offers/push", { method: "POST", body: JSON.stringify({
        codes, ends_at: `${$("of-ends").value}:00Z` }) });
      const f = r.facts;
      $("jk-msg").textContent = `Offer push started: ${r.drafts.length} drafts will wait in ` +
        `Approvals. Real Whop data: ${f.sales_90d} sales in 90 days, ${f.members_active} active ` +
        `and ${f.members_lapsed} lapsed members. Code uses: ${f.code_uses_note}.`;
    } catch (e) { $("jk-msg").textContent = `Couldn't start the offer push (${e.message}).`; }
  });
  $("jk-q-brief").addEventListener("click", async () => {
    try { // a preview only: nothing is sent from this button
      const b = await api("/ideas/brief/preview");
      $("jk-brief").textContent = `To: ${b.to || "(no email on file)"}\nSubject: ${b.subject}\n` +
        (b.mode === "MOCK" ? `(MOCK: set ${b.missing.join(" + ")} to send for real)\n` : "") +
        `\n${b.text}`;
      $("jk-brief").hidden = false;
    } catch (e) { $("jk-msg").textContent = `Couldn't build the preview (${e.message}).`; }
  });
  $("lt-refresh").addEventListener("click", () => loadTiles(true));
  $("wh-test").addEventListener("click", async () => {  // ADR-099: changes nothing
    try {
      const r = await api("/webhooks/whop/test", { method: "POST" });
      $("jk-msg").textContent = r.ok ? "Test event: signature OK. Nothing was changed."
        : `Test event refused: ${r.reason}`;
    } catch (e) { $("jk-msg").textContent = `Couldn't run the test (${e.message}).`; }
    loadWebhook();
  });
  $("n8-test").addEventListener("click", async () => {  // ADR-239: changes nothing
    try {
      const r = await api("/n8n/test", { method: "POST" });
      $("jk-msg").textContent = r.ok ? "n8n test event: key OK. Nothing was changed."
        : `n8n test refused: ${r.reason}`;
    } catch (e) { $("jk-msg").textContent = `Couldn't run the n8n test (${e.message}).`; }
    loadN8n();
  });
  $("jk-scan").addEventListener("click", async () => {
    $("jk-msg").textContent = "Scanning...";
    try {
      const r = await api("/ideas/scan", { method: "POST",
        body: JSON.stringify({ idempotency_key: `scan-${Date.now()}` }) });
      $("jk-msg").textContent = `Scan started (run ${r.run_id.slice(0, 8)}). Ideas appear here when it finishes.`;
    } catch (e) { $("jk-msg").textContent = `Couldn't start a scan (${e.message}).`; }
  });
  $("jk-daily").addEventListener("change", async (ev) => {
    try {
      const r = await api("/ideas/daily", { method: "POST",
        body: JSON.stringify({ enabled: ev.target.checked }) });
      $("jk-msg").textContent = r.on
        ? `Morning scan on: the brief goes to ${r.email || "you"} each morning.`
        : "Morning scan off.";
    } catch (e) {
      ev.target.checked = !ev.target.checked;
      $("jk-msg").textContent = `Couldn't change it (${e.message}).`;
    }
  });
}


// Finance (ADR-071): which model ran, what it cost, what the cheap lane saved (estimate).
async function loadLanes() {
  try {
    const f = await api("/finance/model-lanes");
    $("ml-sum").textContent = `Saved by the cheap lane: ~$${f.month_saved_estimate_usd.toFixed(4)} ` +
      `(estimate: same tokens at ${f.compared_with} list price) · fallbacks to Claude: ${f.fallbacks_this_month}`;
    const l = $("ml-lanes"); clear(l);
    if (!f.lanes.length) li(l, "No model calls this month.");
    f.lanes.forEach((x) => li(l, `${x.provider}/${x.model} · ${x.profile} · ${x.calls} calls · ` +
      `$${x.cost_usd.toFixed(4)}` + (x.saved_vs_claude_usd !== null ? ` · saved ~$${x.saved_vs_claude_usd.toFixed(4)}` : "")));
    const r = $("ml-recent"); clear(r);
    f.recent.forEach((x) => li(r, `${(x.task || x.kind || "call")} → ${x.ran_on} (${x.profile})` +
      (x.saved_vs_claude_usd !== null ? ` · saved ~$${x.saved_vs_claude_usd.toFixed(4)}` : ` · $${x.cost_usd.toFixed(4)}`)));
  } catch (e) { $("ml-sum").textContent = `Couldn't load model lanes (${e.message}).`; }
}

let coreStarted = false;
let homeWired = false;
async function load() {
  try {
    $("err").textContent = "";
    if (!state.me) await loadMe();
    // ADR-224: a real estate login sees the real estate screen and nothing else
    const mine = ((state.me && state.me.memberships) || []).find((x) =>
      String(x.tenant_id).toLowerCase() === String(state.tenant).toLowerCase());
    if (mine && mine.role === "realestate" && window.reOnly44) {
      $("greeting").textContent = `Real estate · ${state.me.display_name || state.me.email}`;
      window.reOnly44();
      return;
    }
    render(await api("/dashboard"));
    if (!homeWired) { homeWired = true; wireHome(); }
    loadHome();
    if (window.loadCompanies) window.loadCompanies();
    loadLanes();
    if (!coreStarted) { coreStarted = true; startCore(); }
    if (window.app44Ready) window.app44Ready();  // ADR-104: the Jackson app tabs
  } catch (e) {
    $("signin").hidden = false; $("dash").hidden = true;
    $("err").textContent = `Couldn't load the dashboard (${e.message}).`;
  }
}

function loadScript(src, attrs = {}) {
  return new Promise((resolve, reject) => {
    const el = document.createElement("script");
    el.src = src; el.async = true; el.crossOrigin = "anonymous";
    Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
    el.onload = resolve;
    el.onerror = () => reject(new Error(`couldn't load ${src}`));
    document.head.appendChild(el);
  });
}

// ADR-224: a one-time login link ("/console#join=<tenant>.<code>"). Kept in this browser until
// the person is signed in (sign-in can leave the page and lose the #), then used once.
const JOIN_RE = /^#join=([0-9a-fA-F-]{36}\.[A-Za-z0-9_-]{16,})$/;
function keepJoin() {
  const m = JOIN_RE.exec(location.hash || "");
  if (!m) return;
  try { localStorage.setItem("join224", m[1]); } catch (_) { /* private mode: the # still works */ }
  history.replaceState(null, "", location.pathname);
  keepJoin.code = m[1];
}
async function useJoin() {
  let code = keepJoin.code;
  try { code = code || localStorage.getItem("join224"); } catch (_) { /* none */ }
  if (!code) return;
  try { localStorage.removeItem("join224"); } catch (_) { /* none */ }
  keepJoin.code = null;
  const r = await fetch("/join", { method: "POST", body: JSON.stringify({ join: code }),
    headers: { Authorization: `Bearer ${await bearer()}`, "Content-Type": "application/json" } });
  if (!r.ok) $("err").textContent = `That login link didn't work (${await reasonOf(r)}). ` +
    "Ask for a new one.";
}

async function startWithClerk(key) {
  keepJoin();
  // Per Clerk's JavaScript quickstart: the Frontend API host is encoded in the key.
  const host = atob(key.split("_")[2]).slice(0, -1);
  await loadScript(`https://${host}/npm/@clerk/ui@1/dist/ui.browser.js`);
  await loadScript(`https://${host}/npm/@clerk/clerk-js@6/dist/clerk.browser.js`,
    { "data-clerk-publishable-key": key });
  // Always come back to the console after signing in, up or out (never the bare site root).
  await window.Clerk.load({
    ui: { ClerkUI: window.__internal_ClerkUICtor },
    signInForceRedirectUrl: "/console",
    signUpForceRedirectUrl: "/console",
    afterSignOutUrl: "/console",
  });
  state.clerk = window.Clerk;
  $("manual").hidden = true;
  if (!state.clerk.isSignedIn) {
    state.clerk.mountSignIn($("clerk"), {
      forceRedirectUrl: "/console", signUpForceRedirectUrl: "/console",
    });
    state.clerk.addListener(({ session }) => { if (session) window.location.reload(); });
    return;
  }
  state.clerk.mountUserButton($("userbtn"));
  await useJoin();
  const r = await fetch("/me", { headers: { Authorization: `Bearer ${await bearer()}` } });
  if (r.status === 403) {
    $("err").textContent = "You're signed in, but this Jackson OS isn't set up for you yet. " +
      `Put this value in OWNER_AUTH_SUBJECT on the host and redeploy: ${state.clerk.user.id}`;
    return;
  }
  if (!r.ok) { $("err").textContent = `Sign-in check failed (${r.status}).`; return; }
  const me = await r.json();
  state.me = me;
  const m = me.memberships.find((x) => x.role === "owner") || me.memberships[0];
  if (!m) { $("err").textContent = "Your account isn't a member of any workspace."; return; }
  state.tenant = m.tenant_id;
  load();
}

document.addEventListener("DOMContentLoaded", async () => {
  $("launchform").addEventListener("submit", submitLaunch);
  $("ad-close").addEventListener("click", () => { $("agentdetail").hidden = true; });
  $("stop").addEventListener("click", async () => {
    const reason = await ask44("GLOBAL STOP", "All running work is cancelled and nothing new " +
      "starts until you resume. Why are you stopping?", { ok: "Stop everything", input: "reason" });
    if (!reason) return;
    try {
      const out = await api("/stop", { method: "POST", body: JSON.stringify({ reason }) });
      toast44(`Stopped. ${out.runs_canceled.length} run(s) cancelled. Check the reconcile list ` +
        "in the audit log.", "err");
    } catch (e) { toast44(`Couldn't stop: ${e.message}`, "err"); }
    load();
  });
  $("resume").addEventListener("click", async () => {
    try { await api("/resume", { method: "POST" }); toast44("Resumed: work can start again."); }
    catch (e) { toast44(`Couldn't resume: ${e.message}`, "err"); }
    load();
  });
  $("go").addEventListener("click", () => {
    state.token = $("token").value.trim();
    state.tenant = $("tenant").value.trim();
    try {
      sessionStorage.setItem("jackson.token", state.token);
      sessionStorage.setItem("jackson.tenant", state.tenant);
    } catch (_) { /* fine: this tab only */ }
    load();
  });
  try {
    const cfg = await (await fetch("/console/config.json")).json();
    if (cfg.events_timeout) state.eventsTimeout = cfg.events_timeout;
    if (cfg.clerk_publishable_key) {
      startWithClerk(cfg.clerk_publishable_key).catch((e) => {
        $("err").textContent = `Sign-in couldn't start (${e.message}).`;
      });
      return;
    }
  } catch (_) { /* fall back to a pasted token */ }
  try {
    state.token = sessionStorage.getItem("jackson.token") || "";
    state.tenant = sessionStorage.getItem("jackson.tenant") || "";
  } catch (_) { /* storage blocked: ask again */ }
  if (state.token && state.tenant) load();
});
