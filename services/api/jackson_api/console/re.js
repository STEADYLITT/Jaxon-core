// ADR-192: the Real Estate Lead Source Hub on Home. Paste or upload any list; duplicates
// merge by address; each lead runs through the analyzer and is scored; the best ten lead.
// County guides point at official pages only. Nothing is scraped, called, mailed or bid.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const $$ = (n) => "$" + Math.round(n).toLocaleString("en-US");
  const link = (u, t) => { const a = el("a", "re-link", t); a.href = u; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; };

  function leadRow(ld, onEdit, onTrace) {
    const li = el("li", `re-lead${ld.status === "watch" ? " watch" : ""}`);
    li.dataset.lead = ld.id;
    const h = el("p", "re-lh");
    h.appendChild(el("span", "re-score", String(ld.score)));
    h.appendChild(el("b", "", ld.address));
    li.appendChild(h);
    const bits = [];
    if (ld.price) bits.push(`price ${$$(ld.price)}`);
    if (ld.arv) bits.push(`ARV ${$$(ld.arv)}${ld.arv_is ? ` (${ld.arv_is})` : ""}`);
    if (ld.rehab != null) bits.push(`rehab ${$$(ld.rehab)}`);
    if (ld.sqft) bits.push(`${ld.sqft} sqft`);
    if (ld.sale_date) bits.push(`sale ${ld.sale_date}`);
    if (ld.owner) bits.push(`owner on list: ${ld.owner}`);
    bits.push(ld.sources.join(" + "));
    li.appendChild(el("p", "meta", bits.join(" · ")));
    const a = ld.analysis;
    if (a) li.appendChild(el("p", `re-an v-${a.verdict.replace(/ /g, "-")}`, `${a.verdict.toUpperCase()}: profit ${$$(a.profit)}, margin ${a.margin_pct}%, 70% max ${$$(a.mao_70)}`));
    li.appendChild(el("p", "meta re-why", ld.why.join("; ")));
    if (ld.research_note && !ld.arv) li.appendChild(el("p", "meta", ld.research_note));
    const row = el("div", "re-row");
    const inp = (cls, ph, v) => { const i = document.createElement("input"); i.type = "text"; i.inputMode = "decimal"; i.className = cls; i.placeholder = ph; i.setAttribute("aria-label", ph); i.value = v == null ? "" : String(v); return i; };
    const arv = inp("re-arv", "ARV (your estimate)", ld.arv_is === "your estimate" ? ld.arv : "");
    const reh = inp("re-rehab", "Rehab ($)", "");
    const sv = el("button", "btn44 ghost re-save", "Save");
    sv.addEventListener("click", () => {
      const b = {};
      if (arv.value.trim()) b.arv = arv.value.trim();
      if (reh.value.trim()) b.rehab = reh.value.trim();
      onEdit(ld.id, b);
    });
    const open = el("button", "btn44 ghost re-open", "Open in Deal Desk");
    open.addEventListener("click", () => {
      if (window.flipOpen) window.flipOpen({ address: ld.address, asking_price: ld.price, arv: ld.arv, rehab: ld.rehab, source: ld.sources.join(", ") });
    });
    const watch = el("button", "btn44 ghost re-watch", ld.status === "watch" ? "Unwatch" : "Watch");
    watch.addEventListener("click", () => onEdit(ld.id, { status: ld.status === "watch" ? "new" : "watch" }));
    const dis = el("button", "btn44 ghost re-dismiss", "Dismiss");
    dis.addEventListener("click", () => onEdit(ld.id, { status: "dismissed" }));
    const tr = el("button", "btn44 ghost re-trace", "Trace owner");
    tr.addEventListener("click", () => onTrace && onTrace(ld.id));
    const lt = el("button", "btn44 ghost re-letter", "Letter draft");
    lt.addEventListener("click", () => window.reDraft && window.reDraft({ lead_id: ld.id, channel: "letter" }));
    [arv, reh, sv, open, tr, lt, watch, dis].forEach((x) => row.appendChild(x));
    li.appendChild(row);
    return li;
  }

  function guideList(g) {
    const d = el("details", "re-guides");
    d.appendChild(el("summary", "", `County source guides (${g.counties.length} PA counties, checked ${g.checked})`));
    d.appendChild(el("p", "meta", g.confirm));
    const sw = el("ul", "re-sw");
    g.statewide.forEach((x) => { const li = el("li", "", `${x.what}: `); li.appendChild(link(x.url, "open")); sw.appendChild(li); });
    d.appendChild(sw);
    g.counties.forEach((c) => {
      const s = el("details", "re-county");
      s.dataset.county = c.county;
      s.appendChild(el("summary", "", `${c.county} County`));
      const sh = c.sheriff;
      const p = el("p", "", `Sheriff sale: ${sh.format}. ${sh.cadence}.${sh.deposit ? ` Deposit: ${sh.deposit}.` : ""} Next click: ${sh.next} `);
      p.appendChild(link(sh.url, "Sheriff page"));
      s.appendChild(p);
      const ul = el("ul", "");
      [["Tax sales", c.tax], ["Legal notices (foreclosure, lis pendens, estates)", c.notices && c.notices.url, c.notices && c.notices.name],
        ["Register of Wills (probate)", c.wills], ["Property / assessment search", c.assessment], ["Recorder of Deeds", c.recorder],
        ["Court dockets", c.dockets], ["Code violations (open data)", c.code]].forEach(([label, url, name]) => {
        if (!url && !name) return;
        const li = el("li", "", `${label}${name ? `: ${name}` : ""} `);
        if (url) li.appendChild(link(url, "open"));
        ul.appendChild(li);
      });
      s.appendChild(ul);
      if (c.tax_note) s.appendChild(el("p", "meta", c.tax_note));
      if (c.free) s.appendChild(el("p", "meta", c.free));
      d.appendChild(s);
    });
    d.appendChild(el("p", "meta", g.other));
    return d;
  }

  // ADR-193: skip trace, manual and free; paid providers stay MOCK without Steady's yes
  function txt(cls, ph, v, max) {
    const i = document.createElement("input");
    i.type = "text"; i.className = cls; i.placeholder = ph; i.setAttribute("aria-label", ph);
    i.value = v || ""; i.maxLength = max || 200; return i;
  }
  function pick(cls, label, opts, v) {
    const s = document.createElement("select");
    s.className = cls; s.setAttribute("aria-label", label);
    opts.forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; s.appendChild(o); });
    if (v) s.value = v; return s;
  }
  function traceItem(t, save, ask, open) {
    const d = el("details", "re-ti");
    d.dataset.lead = t.lead_id;
    if (open) d.open = true;
    d.appendChild(el("summary", "", `${t.address} · ${t.status.replace("_", " ")} · ${t.contacts.length} contact(s)`));
    if (t.owner_on_list) d.appendChild(el("p", "meta", `Owner as the list printed it: ${t.owner_on_list}`));
    const st = pick("re-t-status", "Trace status", [["queued", "Queued"], ["tracing", "Tracing"], ["found", "Found"], ["not_found", "Not found"], ["closed", "Closed"]], t.status);
    st.addEventListener("change", () => save(t.lead_id, { status: st.value }));
    const bd = el("button", "btn44 ghost re-bd", "Ask BatchData (paid)");
    bd.addEventListener("click", () => ask(t.lead_id, "batchdata"));
    const r0 = el("div", "re-row"); [st, bd].forEach((x) => r0.appendChild(x)); d.appendChild(r0);
    const ol = el("ol", "re-steps");
    t.checklist.forEach((c) => {
      const have = t.steps[c.key] || {};
      const li = el("li", `re-step${have.done ? " done" : ""}`);
      li.dataset.step = c.key;
      const h = el("p", "", `${c.priority ? "Start here: " : ""}${c.what} `);
      if (c.url) h.appendChild(link(c.url, "open"));
      li.appendChild(h);
      li.appendChild(el("p", "meta", c.hint ? `${c.look_for} ${c.hint}` : c.look_for));
      const done = document.createElement("input");
      done.type = "checkbox"; done.className = "re-s-done"; done.checked = !!have.done; done.setAttribute("aria-label", `${c.what} done`);
      const found = txt("re-s-found", "What you found", have.found, 500);
      const where = txt("re-s-where", "Where (page, document, docket #)", have.where, 300);
      const b = el("button", "btn44 ghost re-s-save", "Save");
      b.addEventListener("click", () => save(t.lead_id, { steps: { [c.key]: { done: done.checked, found: found.value, where: where.value } } }));
      const r = el("div", "re-row"); [done, found, where, b].forEach((x) => r.appendChild(x));
      li.appendChild(r);
      ol.appendChild(li);
    });
    d.appendChild(ol);
    d.appendChild(el("h4", "", "Contacts found"));
    const cl = el("ul", "re-contacts");
    if (!t.contacts.length) cl.appendChild(el("li", "meta", "None yet. Add only what a public record shows, with where you found it."));
    t.contacts.forEach((c) => {
      const a = c.allowed;
      const li = el("li", "re-contact");
      li.appendChild(el("p", "", `${c.name} (${c.role})${c.phone ? ` · ${c.phone}` : ""}${c.email ? ` · ${c.email}` : ""}${c.mail ? ` · ${c.mail}` : ""}`));
      li.appendChild(el("p", "meta", `Source: ${c.source}. DNC: ${c.dnc}${c.dnc_checked ? ` (checked ${c.dnc_checked})` : ""}. Consent: ${c.consent}.`));
      li.appendChild(el("p", `re-ok meta`, `Mail ${a.mail ? "OK" : "no address"} · Call ${a.call ? "OK" : "NO"} · Text ${a.text ? "OK" : "NO"}${a.why.length ? ` (${a.why.join("; ")})` : ""}`));
      const orow = el("div", "re-row");
      [["letter", "Letter", a.mail], ["text", "Text draft", a.text], ["call", "Call script", a.call]].forEach(([ch, label, okd]) => {
        if (!okd) return;
        const b = el("button", `btn44 ghost re-o-${ch}`, label);
        b.addEventListener("click", () => window.reDraft && window.reDraft({ lead_id: t.lead_id, contact_id: c.id, channel: ch }));
        orow.appendChild(b);
      });
      li.appendChild(orow);
      const rm = el("button", "btn44 ghost re-c-rm", "Remove");
      rm.addEventListener("click", () => save(t.lead_id, { remove_contact: c.id }));
      li.appendChild(rm);
      cl.appendChild(li);
    });
    d.appendChild(cl);
    const f = el("div", "re-cform");
    const name = txt("re-c-name", "Name as the record shows it", "", 120);
    const role = pick("re-c-role", "Role", [["owner", "Owner"], ["heir", "Heir"], ["executor", "Executor / administrator"], ["attorney", "Attorney"], ["other", "Other"]]);
    const phone = txt("re-c-phone", "Phone", "", 30);
    const email = txt("re-c-email", "Email", "", 120);
    const mail = txt("re-c-mail", "Mailing address", "");
    const src = txt("re-c-src", "Where you found it", "", 300);
    const dnc = pick("re-c-dnc", "Do-Not-Call", [["unknown", "DNC: not checked"], ["clear", "DNC: checked, not listed"], ["listed", "DNC: on a list"]]);
    const chk = txt("re-c-chk", "DNC checked on (date)", "", 20);
    const con = pick("re-c-consent", "Text consent", [["none", "No text consent"], ["written", "Written text consent"]]);
    const add = el("button", "btn44 re-c-add", "Add contact");
    add.addEventListener("click", () => save(t.lead_id, { contact: { name: name.value, role: role.value, phone: phone.value, email: email.value, mail: mail.value, source: src.value, dnc: dnc.value, dnc_checked: chk.value, consent: con.value } }));
    [name, role, phone, email, mail, src, dnc, chk, con, add].forEach((x) => f.appendChild(x));
    d.appendChild(f);
    return d;
  }
  function skipSection() {
    const box = el("div", "re-skip");
    let openId = null;
    const render = (b) => {
      box.textContent = "";
      box.appendChild(el("h4", "", `Skip trace queue (${b.queue.length})`));
      box.appendChild(el("p", "meta", b.never));
      const pv = el("ul", "re-prov");
      b.providers.forEach((p) => pv.appendChild(el("li", "meta", `${p.name}: ${p.status}. Cost: ${p.cost}.`)));
      box.appendChild(pv);
      const rl = el("details", "re-trules");
      rl.appendChild(el("summary", "", "Contact rules (have a lawyer verify)"));
      const ul = el("ul", ""); b.rules.forEach((r) => ul.appendChild(el("li", "meta", r))); rl.appendChild(ul);
      box.appendChild(rl);
      if (!b.queue.length) box.appendChild(el("p", "meta", "Nothing queued. Press Trace owner on a lead."));
      b.queue.forEach((t) => box.appendChild(traceItem(t, save, ask, t.lead_id === openId)));
    };
    const save = async (id, body) => {
      openId = id;
      try { render(await api(`/app/re/skip/${id}`, { method: "PUT", body: JSON.stringify(body) })); window.toast44("Saved."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
    };
    const ask = async (id, key) => {
      try { const o = await api(`/app/re/skip/${id}/provider/${key}`, { method: "POST", body: "{}" }); window.toast44(o.note || "Done."); } catch (e) { window.toast44(`${e.message}`, "err"); }
    };
    box.load = () => api("/app/re/skip").then(render).catch((e) => { box.textContent = `Couldn't load skip trace: ${e.message}`; });
    box.queue = async (id) => {
      openId = id;
      try { const o = await api("/app/re/skip/queue", { method: "POST", body: JSON.stringify({ lead_id: id }) }); render(o.board); window.toast44(o.already ? "Already on the trace queue." : "Added to the trace queue."); box.scrollIntoView({ block: "start" }); } catch (e) { window.toast44(`Not queued: ${e.message}`, "err"); }
    };
    return box;
  }

  // ADR-194: seller outreach drafts into Preview; Jackson never calls, texts or mails
  function outreachSection() {
    const box = el("div", "re-out");
    box.appendChild(el("h4", "", "Seller outreach drafts"));
    const shown = el("pre", "re-draft re-shown");
    shown.hidden = true;
    window.reDraft = async (b) => {
      try {
        const o = await api("/app/re/outreach/draft", { method: "POST", body: JSON.stringify(b) });
        shown.hidden = false; shown.textContent = `${o.title}\n\n${o.body}`;
        window.toast44(o.added ? "Draft is in Preview. Jackson won't send it." : "That draft is already in Preview.");
        box.scrollIntoView({ block: "start" });
      } catch (e) { window.toast44(`No draft: ${e.message}`, "err"); }
    };
    api("/app/re/outreach").then((t) => {
      const ul = el("ul", "re-orules"); t.rules.forEach((r) => ul.appendChild(el("li", "meta", r))); box.insertBefore(ul, shown);
      const d = el("details", "re-tpl");
      d.appendChild(el("summary", "", `Templates for every lead type (${t.templates.length})`));
      t.templates.forEach((x) => {
        const s2 = el("details", "re-tpl-type"); s2.dataset.type = x.type;
        s2.appendChild(el("summary", "", x.label));
        [["Letter", x.letter], ["Text", x.text], ["Call script", x.call]].forEach(([l, b]) => { s2.appendChild(el("h5", "", l)); s2.appendChild(el("pre", "re-draft", b)); });
        d.appendChild(s2);
      });
      box.insertBefore(d, shown);
    }).catch(() => {});
    box.appendChild(shown);
    return box;
  }

  window.reHubCard = function () {
    const c = el("section", "c44 re192");
    c.id = "rehub192";
    c.appendChild(el("h3", "", "REAL ESTATE LEAD HUB"));
    c.appendChild(el("p", "meta", "Plug in any list: Akeem's MLS export, sheriff sale, tax, foreclosure / lis pendens, probate, code violations, absentee owners, driving-for-dollars notes. Duplicates merge by address, each lead is scored, the best ten lead. Nothing is scraped, called, mailed or bid."));
    const box = el("div", "re-in");
    const sel = document.createElement("select");
    sel.className = "re-type"; sel.setAttribute("aria-label", "List type");
    const county = document.createElement("input");
    county.type = "text"; county.className = "re-county-in"; county.placeholder = "County (optional)"; county.setAttribute("aria-label", "County"); county.maxLength = 40;
    const ta = document.createElement("textarea");
    ta.className = "re-text"; ta.setAttribute("aria-label", "Paste a list");
    ta.placeholder = "Paste a CSV export (Address, Price, Sqft, Owner, Sale Date…) or lines like:\n12/14/2026, 123 Main St, Philadelphia, PA 19121, $45,000";
    const file = document.createElement("input");
    file.type = "file"; file.accept = ".csv,.txt,.tsv,text/csv,text/plain"; file.className = "re-file"; file.setAttribute("aria-label", "Upload a CSV");
    file.addEventListener("change", async () => {
      const f = file.files && file.files[0];
      if (!f) return;
      if (f.size > 2_000_000) { window.toast44("That file is over 2 MB: split it.", "err"); return; }
      ta.value = await f.text();
      window.toast44(`${f.name} loaded. Pick the list type, then Import.`);
    });
    const imp = el("button", "btn44 re-import", "Import list");
    const res = el("button", "btn44 ghost re-research", "Find public comps (Philadelphia)");
    const r1 = el("div", "re-row"); [sel, county].forEach((x) => r1.appendChild(x));
    const r2 = el("div", "re-row"); [file, imp, res].forEach((x) => r2.appendChild(x));
    box.appendChild(r1); box.appendChild(ta); box.appendChild(r2);
    c.appendChild(box);
    const body = el("div", "re-body");
    c.appendChild(body);
    const skip = skipSection();
    c.appendChild(skip);
    c.appendChild(outreachSection());
    let guidesNode = null;

    const render = (h) => {
      if (!sel.options.length) h.list_types.forEach((t) => { const o = document.createElement("option"); o.value = t.key; o.textContent = t.label; sel.appendChild(o); });
      body.textContent = "";
      const k = el("div", "kpi44");
      [["Leads", String(h.total)], ["New today", String(h.new_today)], ["Sheriff sales this week", String(h.sales_this_week.length)], ["Best score", h.best.length ? String(h.best[0].score) : "–"]].forEach(([l, v]) => {
        const x = el("div", "kpi"); x.appendChild(el("span", "v", v)); x.appendChild(el("span", "k", l)); k.appendChild(x);
      });
      body.appendChild(k);
      if (h.sales_this_week.length) {
        body.appendChild(el("h4", "", "Sheriff sales this week"));
        const ul = el("ul", "re-sales");
        h.sales_this_week.forEach((s) => ul.appendChild(el("li", "", `${s.sale_date} · ${s.address}${s.price ? ` · ${$$(s.price)}` : ""}${s.county ? ` · ${s.county}` : ""}`)));
        body.appendChild(ul);
      }
      body.appendChild(el("h4", "", "Best deals today"));
      body.appendChild(el("p", "meta", h.score_rule));
      const ol = el("ol", "re-best");
      if (!h.best.length) ol.appendChild(el("li", "meta", "No leads yet. Import a list above."));
      const edit = async (id, b) => {
        try { render(await api(`/app/re/hub/leads/${id}`, { method: "PUT", body: JSON.stringify(b) })); window.toast44("Saved."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      };
      h.best.forEach((ld) => ol.appendChild(leadRow(ld, edit, skip.queue)));
      body.appendChild(ol);
      if (h.leads.length > h.best.length) {
        const more = el("details", "re-more");
        more.appendChild(el("summary", "", `All ${h.leads.length} leads, ranked`));
        const all = el("ol", "re-all");
        h.leads.slice(10).forEach((ld) => all.appendChild(leadRow(ld, edit, skip.queue)));
        more.appendChild(all);
        body.appendChild(more);
      }
      const rl = el("ul", "re-rules");
      h.rules.forEach((t) => rl.appendChild(el("li", "meta", t)));
      body.appendChild(rl);
      if (guidesNode) body.appendChild(guidesNode);
    };
    let last = null;
    const load = () => api("/app/re/hub").then((h) => { last = h; render(h); }).catch((e) => { body.textContent = `Couldn't load the hub: ${e.message}`; });
    imp.addEventListener("click", async () => {
      try {
        const o = await api("/app/re/hub/import", { method: "POST", body: JSON.stringify({ text: ta.value, list_type: sel.value, county: county.value.trim() || null }) });
        ta.value = ""; file.value = "";
        window.toast44(`${o.added} new lead(s), ${o.merged} merged with leads you had.`);
        last = o.hub; render(o.hub);
      } catch (e) { window.toast44(`Not imported: ${e.message}`, "err"); }
    });
    res.addEventListener("click", async () => {
      res.disabled = true; res.textContent = "Looking up…";
      try {
        const o = await api("/app/re/hub/research", { method: "POST", body: JSON.stringify({ limit: 20 }) });
        window.toast44(`${o.looked_up} Philadelphia lead(s) checked, ${o.arv_found} got an ARV range from public comps.`);
        last = o.hub; render(o.hub);
      } catch (e) { window.toast44(`Couldn't look up: ${e.message}`, "err"); }
      finally { res.disabled = false; res.textContent = "Find public comps (Philadelphia)"; }
    });
    api("/app/re/guides").then((g) => { guidesNode = guideList(g); if (last) render(last); }).catch(() => {});
    load();
    skip.load();
    return c;
  };
})();
