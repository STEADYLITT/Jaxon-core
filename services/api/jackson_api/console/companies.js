// Companies (ADR-067): every business is its own company. The Brain, four chiefs and their
// 12 agents each, with real KPIs, autonomy (owner sets it), the knowledge layer, servers
// and Human Handoff. Plain DOM; every API value goes in with textContent.
"use strict";

const CO_LEVELS = ["off", "drafts only", "acts inside a Launch", "standing rules"];

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}

function kpiText(k) {
  if (k.value === null || k.value === undefined) return `${k.label}: — (${k.note})`;
  const v = k.unit === "USD" ? `$${Number(k.value).toLocaleString(undefined,
    { maximumFractionDigits: 2 })}` : Number(k.value).toLocaleString();
  return `${k.label}: ${v}`;
}

async function loadCompanies() {
  const box = $("co-list"); if (!box) return;
  loadSignal();
  loadMorning();
  try {
    const d = await api("/companies");
    $("co-yes").textContent = String(d.holding.waiting_on_yes);
    clear(box);
    if (!d.companies.length) box.appendChild(el("p", "hint", "No companies yet."));
    d.companies.forEach((c) => {
      const card = el("button", "co-card"); card.type = "button";
      card.dataset.company = c.id;
      card.appendChild(el("h4", "", c.name));
      const s = c.stats;
      // ADR-125: only this company's own numbers; the same-for-all catalog counts
      // (humans, agents ready) live on the company page, labelled as setup
      const rev = s.revenue_30d.value === null ? "no sales yet"
        : `$${Number(s.revenue_30d.value).toLocaleString()}`;
      card.classList.toggle("co-quiet", !s.runs_7d && !s.posted && !s.drafts && !s.waiting_on_yes);
      [["Revenue 30d", rev], ["Work runs (7 days)", s.runs_7d],
        ["Posted / drafts", `${s.posted} / ${s.drafts}`],
        ["Waiting on your yes", s.waiting_on_yes]].forEach(([k, v]) => {
        const row = el("div", "co-stat"); row.append(el("span", "", k), el("b", "", v));
        card.appendChild(row);
      });
      card.addEventListener("click", () => openCompany(c.id));
      box.appendChild(card);
    });
    const sug = $("co-suggest"); clear(sug);
    if (d.suggested.length) {
      sug.appendChild(el("span", "hint", `Not set up yet: ${d.suggested.join(", ")}`));
      const b = el("button", "btn", "Set up my companies"); b.type = "button";
      b.addEventListener("click", async () => {
        try {
          await api("/companies/setup", { method: "POST", body: JSON.stringify({
            companies: d.suggested.map((name) => ({ name })) }) });
          loadCompanies();
        } catch (e) { $("co-msg").textContent = `Couldn't set them up (${e.message}).`; }
      });
      sug.appendChild(b);
    }
  } catch (e) { $("co-msg").textContent = `Couldn't load companies (${e.message}).`; }
}

const KIND_LABEL = { hot_lead: "Hot lead", angry_customer: "Angry customer",
  invoice_late_30: "Invoice 30 days late", weird_payment: "Weird payment",
  refund_over_limit: "Refund over the limit", ai_credits_low: "AI credits low" };

function btn(text, fn) {
  const b = el("button", "btn", text); b.type = "button";
  b.addEventListener("click", fn); return b;
}

async function loadSignal() {
  const list = $("sg-ints"); if (!list) return;
  try {
    const s = await api("/signal");
    $("sg-scan").checked = !!s.scanning;
    state.interrupts = s.interrupts.length;
    if (lastDash) greet(lastDash);
    clear(list);
    if (!s.interrupts.length) li(list, "Nothing needs you. Everything else runs without you.");
    s.interrupts.forEach((i) => {
      const row = li(list, "", `sg-int sg-${i.kind}`);
      row.dataset.interrupt = i.id;
      row.append(el("b", "", KIND_LABEL[i.kind] || i.kind), ` ${i.summary} `);
      row.appendChild(btn("Resolved", async () => {
        try {
          await api(`/interrupts/${i.id}/resolve`, { method: "POST", body: "{}" });
          loadCompanies();
        } catch (e) { $("co-msg").textContent = `Couldn't resolve it (${e.message}).`; }
      }));
    });
  } catch (e) { $("co-msg").textContent = `Couldn't load interrupts (${e.message}).`; }
}

async function companySignal(c) {
  const s = await api(`/signal?business_id=${c.id}`);
  const tk = $("co-tickets"); clear(tk);
  if (!s.tickets.length) li(tk, "No open tickets.");
  s.tickets.forEach((t) => {
    const row = li(tk, "", `sg-t mood-${t.mood}`);
    row.append(el("span", "co-chip", t.mood),
      ` ${t.from || t.channel}: ${(t.subject || t.body).slice(0, 120)} → ${t.routed_to || "routing…"} `);
    row.appendChild(btn("Close", async () => {
      await api(`/tickets/${t.id}`, { method: "PUT", body: JSON.stringify({ status: "closed" }) });
      companySignal(c);
    }));
  });
  const iv = $("co-invoices"); clear(iv);
  if (!s.invoices.length) li(iv, "No open invoices.");
  s.invoices.forEach((v) => {
    const row = li(iv, `${v.number} · ${v.customer} · $${(v.amount_cents / 100).toLocaleString()} · ${v.status}` +
      (v.days_late ? ` · ${v.days_late} days late · ${v.reminders_sent} reminder(s)` : ""));
    row.dataset.invoice = v.id;
    if (v.status === "draft") {
      row.appendChild(btn("Mark sent", async () => {
        await api(`/invoices/${v.id}/sent`, { method: "POST", body: "{}" }); companySignal(c);
      }));
    }
    if (v.status === "sent") {
      row.appendChild(btn("Mark paid", async () => {
        await api(`/invoices/${v.id}/paid`, { method: "POST" }); companySignal(c);
      }));
    }
  });
  const rf = $("co-refunds"); clear(rf);
  if (!s.refunds.length) li(rf, "No refund requests.");
  s.refunds.forEach((r) => {
    const row = li(rf, `${r.customer} · $${(r.amount_cents / 100).toLocaleString()} · ${r.status} · ${r.reason}`);
    if (r.status === "approved") {
      row.appendChild(btn("Mark refunded", async () => {
        await api(`/refunds/${r.id}/refunded`, { method: "POST" }); companySignal(c);
      }));
    }
  });
}


const CHIEF_T = { cmo: "AI CMO", cro: "AI CRO", coo: "AI COO", cfo: "AI CFO" };

async function loadMorning() {
  try {
    const m = await api("/companies-morning");
    $("mp-text").textContent = m.text;
    $("wk-on").checked = !!m.weekly_on;
  } catch (e) { $("mp-text").textContent = `Couldn't load it (${e.message}).`; }
}

async function companyWeek(c) {
  const box = $("co-week"); clear(box);
  const w = (await api(`/companies/${c.id}/week`)).plan;
  if (!w) { box.appendChild(el("p", "hint", "No weekly plan yet. Turn on the weekly plan above.")); return; }
  if (w.status === "skipped") { box.appendChild(el("p", "hint", `Week of ${w.week_start}: skipped — ${w.reason}`)); return; }
  box.appendChild(el("p", "", `Week of ${w.week_start} · goals: ${w.plan.goals.join(" · ")}`));
  ["cmo", "cro", "coo", "cfo"].forEach((ch) => {
    const col = el("section", "co-wcol"); col.dataset.week = ch;
    col.appendChild(el("h4", "", CHIEF_T[ch]));
    (w.plan[ch] || []).forEach((t, i) => {
      const p = el("p", "co-wtask"); p.append(el("b", "", t.task), ` — ${t.measure} `);
      p.appendChild(btn("Start", async () => {
        try {
          await api(`/companies/${c.id}/assignments`, { method: "POST", body: JSON.stringify({ chief: ch, index: i }) });
          $("co-dmsg").textContent = `${CHIEF_T[ch]} started: ${t.task}`;
        } catch (e) { $("co-dmsg").textContent = `Couldn't start it (${e.message}).`; }
      }));
      col.appendChild(p);
    });
    box.appendChild(col);
  });
}

function agentRow(c, a) {
  const row = el("details", `co-agent st-${a.status.replace(" ", "-")}`);
  row.dataset.agent = a.key;
  const sum = el("summary");
  sum.append(el("span", "co-aname", a.name), el("span", "co-chip", a.status));
  const k = a.kpis && a.kpis[0];
  if (k) sum.appendChild(el("span", "co-kpi", kpiText(k)));
  row.appendChild(sum);
  const body = el("div", "co-abody");
  body.appendChild(el("p", "", a.role));
  const pb = el("ol"); a.playbook.forEach((p) => pb.appendChild(el("li", "", p)));
  body.append(el("b", "", "Playbook"), pb);
  const facts = [
    ["Hands", a.hands.length ? a.hands.join(", ") : "none needed"],
    ["Triggers", a.triggers.join("; ")],
    ["Escalation", a.escalation + (a.escalates.length ? ` (raises: ${a.escalates.join("; ")})` : "")],
    ["Shared service", a.shared_service],
  ];
  if (a.needs.length) facts.push(["Needs", a.needs.join(", ")]);
  if (a.gap) facts.push(["Not built yet", a.gap]);
  facts.forEach(([kk, v]) => { const p = el("p", "co-fact"); p.append(el("b", "", `${kk}: `), v); body.appendChild(p); });
  (a.kpis || []).slice(1).forEach((x) => body.appendChild(el("p", "co-fact", kpiText(x))));
  const lab = el("label", "co-auto", "Autonomy ");
  const sel = el("select"); sel.dataset.autonomy = a.key;
  CO_LEVELS.forEach((t, i) => { const o = el("option", "", `${i} · ${t}`); o.value = String(i); sel.appendChild(o); });
  sel.value = String(a.autonomy);
  sel.addEventListener("change", async () => {
    try {
      const r = await api(`/companies/${c.id}/agents/${a.key}`, { method: "PUT",
        body: JSON.stringify({ autonomy: Number(sel.value) }) });
      row.querySelector(".co-chip").textContent = r.status;
      $("co-dmsg").textContent = `${a.name}: ${r.autonomy_label}.`;
    } catch (e) { sel.value = String(a.autonomy); $("co-dmsg").textContent = `Couldn't change it (${e.message}).`; }
  });
  lab.appendChild(sel); body.appendChild(lab);
  row.appendChild(body);
  return row;
}

async function openCompany(id) {
  const dlg = $("codlg");
  $("co-dmsg").textContent = "";
  try {
    const c = await api(`/companies/${id}`);
    $("co-name").textContent = c.name;
    const s = c.stats;
    $("co-top").textContent = `Revenue 30d ${s.revenue_30d.value === null ? "— (" + s.revenue_30d.note + ")" : "$" + Number(s.revenue_30d.value).toLocaleString()} · ` +
      `${s.runs_7d} work run(s) in 7 days · ${s.posted} posted, ${s.drafts} draft(s) · ` +
      `${s.waiting_on_yes} waiting on your yes · setup: ${s.ai_agents} agent roles ` +
      `(${s.agents_ready} have their tools connected), ${s.humans} human(s) on the account`;
    const brain = $("co-brain"); clear(brain);
    brain.appendChild(agentRow(c, c.brain));
    const chiefs = $("co-chiefs"); clear(chiefs);
    c.chiefs.forEach((ch) => {
      const col = el("section", "co-chief"); col.dataset.chief = ch.key;
      col.append(el("h4", "", ch.title), el("p", "hint", ch.focus));
      ch.agents.forEach((a) => col.appendChild(agentRow(c, a)));
      chiefs.appendChild(col);
    });
    const kn = $("co-knowledge"); clear(kn);
    c.knowledge.forEach((f) => {
      const d = el("details", "co-folder"); d.dataset.folder = f.folder;
      d.appendChild(el("summary", "", `/${f.folder} (${f.docs.length})`));
      f.docs.forEach((doc) => { const p = el("p", "co-doc"); p.append(el("b", "", doc.title), ` — ${doc.body.slice(0, 200)}`); d.appendChild(p); });
      kn.appendChild(d);
    });
    const sv = $("co-servers"); clear(sv);
    c.servers.forEach((x) => li(sv, `${x.name} (${x.what}): ${x.connected.length ? "connected " + x.connected.join(", ") : "nothing connected"}${x.missing.length ? " · missing " + x.missing.join(", ") : ""}`));
    const ho = $("co-handoff"); clear(ho);
    li(ho, `You: ${c.handoff.you} waiting on your yes`);
    li(ho, `Customers: ${c.handoff.customers}`);
    li(ho, `Vendors: ${c.handoff.vendors}`);
    $("co-kform").dataset.company = c.id;
    $("co-iform").dataset.company = c.id;
    await companySignal(c);
    await companyWeek(c);
    $("co-export").onclick = async (ev) => {
      ev.preventDefault();
      const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/companies/${c.id}/export.csv`,
        { headers: { Authorization: `Bearer ${await bearer()}` } });
      const url = URL.createObjectURL(new Blob([await r.text()], { type: "text/csv" }));
      const a = document.createElement("a"); a.href = url; a.download = `${c.name}-tax-export.csv`; a.click();
    };
    if (!dlg.open) dlg.showModal();
  } catch (e) { $("co-msg").textContent = `Couldn't open it (${e.message}).`; }
}

function wireCompanies() {
  const f = $("co-kform"); if (!f) return;
  f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      await api(`/companies/${f.dataset.company}/knowledge`, { method: "POST", body: JSON.stringify({
        folder: $("co-kfolder").value, title: $("co-ktitle").value, body: $("co-kbody").value }) });
      $("co-ktitle").value = ""; $("co-kbody").value = "";
      openCompany(f.dataset.company);
    } catch (e) { $("co-dmsg").textContent = `Couldn't save it (${e.message}).`; }
  });
  $("co-iform").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const id = $("co-iform").dataset.company;
    try {
      await api("/invoices", { method: "POST", body: JSON.stringify({ business_id: id,
        customer: $("co-icust").value, email: $("co-iemail").value || null,
        amount_cents: Math.round(Number($("co-iamt").value) * 100) }) });
      $("co-icust").value = ""; $("co-iemail").value = ""; $("co-iamt").value = "";
      openCompany(id);
    } catch (e) { $("co-dmsg").textContent = `Couldn't draft it (${e.message}).`; }
  });
  $("wk-on").addEventListener("change", async (ev) => {
    try {
      await api("/companies/weekly", { method: "POST", body: JSON.stringify({ enabled: ev.target.checked }) });
    } catch (e) {
      ev.target.checked = !ev.target.checked;
      $("co-msg").textContent = `Couldn't change it (${e.message}).`;
    }
  });
  $("sg-scan").addEventListener("change", async (ev) => {
    try {
      await api("/signal/scan", { method: "POST", body: JSON.stringify({ enabled: ev.target.checked }) });
    } catch (e) {
      ev.target.checked = !ev.target.checked;
      $("co-msg").textContent = `Couldn't change it (${e.message}).`;
    }
  });
  $("co-close").addEventListener("click", () => { $("codlg").close(); loadCompanies(); });
}
document.addEventListener("DOMContentLoaded", wireCompanies);
