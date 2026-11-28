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
      const rev = s.revenue_30d.value === null ? "—" : `$${Number(s.revenue_30d.value).toLocaleString()}`;
      [["Revenue 30d", rev], ["Humans", s.humans], ["AI agents", `${s.agents_ready}/${s.ai_agents} ready`],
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
    ["Escalates", a.escalates.length ? a.escalates.join("; ") : "nothing (runs without you)"],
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
      `${s.humans} human · ${s.ai_agents} AI agents (${s.agents_ready} ready) · ${s.waiting_on_yes} waiting on your yes`;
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
  $("co-close").addEventListener("click", () => { $("codlg").close(); loadCompanies(); });
}
document.addEventListener("DOMContentLoaded", wireCompanies);
