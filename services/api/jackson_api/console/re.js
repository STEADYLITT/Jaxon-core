// ADR-192: the Real Estate Lead Source Hub on Home. Paste or upload any list; duplicates
// merge by address; each lead runs through the analyzer and is scored; the best ten lead.
// County guides point at official pages only. The Deal Finder (ADR-221) reads only the
// sheriff's public sale list. Nothing is called, mailed or bid.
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
    h.appendChild(el("b", "", niceAddr(ld.address)));
    li.appendChild(h);
    const bits = [];
    if (ld.price) bits.push(`price ${$$(ld.price)}`);
    if (ld.arv) bits.push(`ARV ${$$(ld.arv)}${ld.arv_is ? ` (${ld.arv_is})` : ""}`);
    if (ld.rehab != null) bits.push(`rehab ${$$(ld.rehab)}`);
    if (ld.sqft) bits.push(`${ld.sqft} sqft`);
    if (ld.sale_date) bits.push(`sale ${ld.sale_date}`);
    if (ld.owner) bits.push(`owner on list: ${ld.owner}`);
    if (ld.est_value) bits.push(`list est. value ${$$(ld.est_value)} (as-is, not ARV)`);
    if (ld.equity_pct != null) bits.push(`equity ~${ld.equity_pct}% (list's estimate)`);
    if (ld.owner_occupied === false) bits.push("owner doesn't live there");
    bits.push(ld.sources.join(" + "));
    li.appendChild(el("p", "meta", bits.join(" · ")));
    const m = ld.market;
    if (m) {  // ADR-214: where it is and its price band, each with its basis
      const mb = [];
      if (m.county) mb.push(`${m.county} County${m.in_target ? "" : " (outside your target counties)"}`);
      if (m.miles != null) mb.push(`${m.miles} mi to Harrisburg (${m.located_from})`); else mb.push(`distance unknown: ${m.located_from}`);
      if (m.band) mb.push(`price band ${m.band} (${m.band_basis})`);
      li.appendChild(el("p", `meta re-mk${m.in_target === false ? " out" : ""}`, mb.join(" · ")));
    }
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
    const ws = el("button", "btn44 ghost re-ws", "Wholesale");
    ws.addEventListener("click", () => window.reWholesale && window.reWholesale(ld));
    // ADR-221: work the lead: its property record (comps, ARV, rehab), then the Deal Desk
    const wk = el("button", "btn44 ghost re-work", ld.prop_id ? "Property record ✓" : "Work this lead");
    wk.addEventListener("click", async () => {
      try {
        await api(`/app/re/hub/leads/${ld.id}/record`, { method: "POST", body: "{}" });
        window.toast44("Property record open. Add comps, ARV and rehab there, then send it to the Deal Desk.");
        const t = document.getElementById("intake206"); if (t) t.scrollIntoView({ block: "start" });
        onEdit(ld.id, {});
      } catch (e) { window.toast44(`Not opened: ${e.message}`, "err"); }
    });
    [arv, reh, sv, wk, open, tr, lt, ws, watch, dis].forEach((x) => row.appendChild(x));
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

  // ADR-214: the target-county source checklist. Every link UNVERIFIED until Steady confirms.
  function marketSection(onChange) {
    const d = el("details", "re-market");
    d.id = "remarket214";
    const sum = el("summary", "", "Target counties and source checklist");
    d.appendChild(sum);
    const body = el("div", "re-mk-body");
    d.appendChild(body);
    const opened = new Set();
    const render = (k) => {
      body.querySelectorAll(".re-mk-county").forEach((x) => { if (x.open) opened.add(x.dataset.county); else opened.delete(x.dataset.county); });
      body.textContent = "";
      sum.textContent = `Target counties and source checklist (${k.confirmed} of ${k.links} links confirmed)`;
      body.appendChild(el("p", "meta", k.rule));
      k.counties.forEach((c) => {
        const s = el("details", "re-mk-county");
        s.dataset.county = c.county;
        s.open = opened.has(c.county);
        s.appendChild(el("summary", "", `${c.county} County${c.towns && c.towns.length ? ` (${c.towns.join(", ")})` : ""}`));
        if (c.note) s.appendChild(el("p", "meta", c.note));
        const ul = el("ul", "re-mk-items");
        c.items.forEach((it) => {
          const li = el("li", `re-mk-item st-${it.status.replace(/ /g, "-").toLowerCase()}`);
          li.dataset.source = it.key;
          const top = el("p", "");
          top.appendChild(el("b", "", it.label));
          top.appendChild(el("span", "re-mk-st", ` ${it.status}${it.confirmed_at ? ` ${it.confirmed_at}` : ""} `));
          if (it.url) top.appendChild(link(it.url, it.where || "open"));
          li.appendChild(top);
          li.appendChild(el("p", "meta", `How: ${it.how}${it.note ? `. ${it.note}` : ""}`));
          if (it.url) {
            const b = el("button", "btn44 ghost re-mk-confirm", it.status === "confirmed" ? "Un-confirm" : "Confirm link works");
            b.addEventListener("click", async () => {
              try {
                render(await api(`/app/re/market/sources/${encodeURIComponent(c.county)}/${it.key}`, { method: "POST", body: JSON.stringify({ ok: it.status !== "confirmed" }) }));
                window.toast44(it.status === "confirmed" ? "Marked unverified." : "Confirmed.");
              } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
            });
            li.appendChild(b);
          }
          ul.appendChild(li);
        });
        s.appendChild(ul);
        body.appendChild(s);
      });
      const zr = el("div", "re-row re-mk-zip");
      const zi = document.createElement("input"); zi.type = "text"; zi.className = "re-mk-zipin"; zi.placeholder = "ZIP"; zi.maxLength = 5; zi.setAttribute("aria-label", "ZIP");
      const zm = document.createElement("input"); zm.type = "text"; zm.inputMode = "decimal"; zm.className = "re-mk-med"; zm.placeholder = "Neighborhood median sale price"; zm.setAttribute("aria-label", "Neighborhood median sale price");
      const zn = document.createElement("input"); zn.type = "text"; zn.className = "re-mk-note"; zn.placeholder = "Where it's from (e.g. Akeem's MLS, 12 months)"; zn.setAttribute("aria-label", "Source of the median");
      const zb = el("button", "btn44 ghost re-mk-save", "Save median");
      zb.addEventListener("click", async () => {
        const z = zi.value.trim();
        try {
          await api("/app/re/market", { method: "PUT", body: JSON.stringify({ zip_medians: { [z]: zm.value.trim() || null }, zip_notes: { [z]: zn.value.trim() } }) });
          zi.value = ""; zm.value = ""; zn.value = "";
          window.toast44(`Median saved for ${z}.`);
          onChange();
        } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
      [zi, zm, zn, zb].forEach((x) => zr.appendChild(x));
      body.appendChild(el("h5", "", "Neighborhood price bands"));
      body.appendChild(el("p", "meta", "Type a ZIP's median sale price from Akeem's MLS or a public source you trust. Until you do, a lead's band is its own ARV or list price, and it says so."));
      body.appendChild(zr);
    };
    const load = () => api("/app/re/market/sources").then(render).catch((e) => { body.textContent = `Couldn't load the checklist: ${e.message}`; });
    return { node: d, load };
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
      // ADR-199: the compliance gate, per channel, with why it blocks
      const grow = el("div", "re-row re-gate-row");
      const gout = el("ul", "re-gate-out");
      [["mail", "Gate: letter"], ["email", "email"], ["text", "text"], ["call", "call"], ["ai_call", "AI call"]].forEach(([ch, label]) => {
        const b = el("button", `btn44 ghost re-g-${ch}`, label);
        b.addEventListener("click", async () => {
          try {
            const o = await api("/app/re/gate/check", { method: "POST", body: JSON.stringify({ lead_id: t.lead_id, contact_id: c.id, channel: ch }) });
            gout.textContent = "";
            gout.appendChild(el("li", o.ok ? "re-pass" : "re-block", `${o.ok ? "PASSES" : "BLOCKED"}: ${ch.replace("_", " ")}`));
            o.checks.forEach((x) => gout.appendChild(el("li", `meta ${x.ok ? "re-pass" : "re-block"}`, `${x.ok ? "✓" : "✗"} ${x.label}: ${x.why}`)));
          } catch (e) { window.toast44(`Gate: ${e.message}`, "err"); }
        });
        grow.appendChild(b);
      });
      const oo = el("button", "btn44 ghost re-c-optout", "Opt out");
      oo.addEventListener("click", async () => {
        try { const o = await api("/app/re/gate/opt-out", { method: "POST", body: JSON.stringify({ lead_id: t.lead_id, contact_id: c.id, how: "marked by hand" }) }); window.toast44(o.opted_out ? "Opted out on every channel, for good." : o.why); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
      grow.appendChild(oo);
      li.appendChild(grow);
      li.appendChild(gout);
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
    const cAt = txt("re-c-cat", "Consent given on (date)", "", 20);
    const cHow = txt("re-c-chow", "How consent was given (form, signed note…)", "", 200);
    const kind = pick("re-c-kind", "Consumer or business", [["consumer", "Consumer"], ["business", "Business"]]);
    const tz = txt("re-c-tz", "Time zone (e.g. America/New_York)", "", 40);
    const add = el("button", "btn44 re-c-add", "Add contact");
    add.addEventListener("click", () => save(t.lead_id, { contact: { name: name.value, role: role.value, phone: phone.value, email: email.value, mail: mail.value, source: src.value, dnc: dnc.value, dnc_checked: chk.value, consent: con.value, consent_at: cAt.value, consent_how: cHow.value, kind: kind.value, tz: tz.value } }));
    [name, role, phone, email, mail, src, dnc, chk, con, cAt, cHow, kind, tz, add].forEach((x) => f.appendChild(x));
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

  // ADR-198: paid data (BatchData) inside Steady's per-run and daily cap; MOCK without a key
  function dataSection(getLeads) {
    const box = el("div", "re-data");
    const money = (ct) => "$" + (ct / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const render = (d) => {
      box.textContent = "";
      box.appendChild(el("h4", "", "Paid data (BatchData)"));
      const st = el("p", `meta re-dmode ${d.mode}`, d.line);
      st.dataset.mode = d.mode;
      box.appendChild(st);
      box.appendChild(el("p", "meta", `Price: ${d.cents_per_record != null ? `${d.cents_per_record}¢ per record` : "not set"} · Spent today: ${money(d.spent_today_cents)}${d.cap ? ` · Left today: ${money(d.left_today_cents)}` : ""} · Fallback: ${d.fallback}`));
      const cap = el("div", "re-row re-cap");
      const per = document.createElement("input"); per.type = "number"; per.min = "0"; per.step = "1"; per.className = "re-cap-run"; per.placeholder = "Per run $"; per.setAttribute("aria-label", "Per-run cap in dollars");
      const day = document.createElement("input"); day.type = "number"; day.min = "0"; day.step = "1"; day.className = "re-cap-day"; day.placeholder = "Per day $"; day.setAttribute("aria-label", "Daily cap in dollars");
      if (d.cap) { per.value = String(d.cap.per_run_cents / 100); day.value = String(d.cap.daily_cents / 100); }
      const save = el("button", "btn44 ghost re-cap-save", d.cap ? "Change cap" : "Set cap (owner)");
      save.addEventListener("click", async () => {
        try { render(await api("/app/re/data/cap", { method: "PUT", body: JSON.stringify({ per_run: per.value, daily: day.value }) })); window.toast44(per.value && Number(per.value) > 0 ? "Cap saved. Every run still needs your yes." : "Paid data is off."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
      [per, day, save].forEach((x) => cap.appendChild(x));
      box.appendChild(cap);
      if (d.mode === "ready") {
        const r = el("div", "re-row re-drun");
        const kind = document.createElement("select"); kind.className = "re-d-kind"; kind.setAttribute("aria-label", "What to look up");
        d.kinds.forEach((k) => { const o = document.createElement("option"); o.value = k.key; o.textContent = k.label; kind.appendChild(o); });
        const n = document.createElement("input"); n.type = "number"; n.min = "1"; n.max = String(d.max_batch); n.value = "5"; n.className = "re-d-n"; n.setAttribute("aria-label", "How many top leads");
        const est = el("span", "meta re-d-est");
        const upd = () => { const recs = Number(n.value || 0) * (kind.value === "comps" ? d.comps_per_lead : 1); est.textContent = `est. ${money(recs * d.cents_per_record)} for the top ${n.value || 0} lead(s)`; };
        kind.addEventListener("change", upd); n.addEventListener("input", upd); upd();
        const go = el("button", "btn44 re-d-go", "Ask for this run");
        go.addEventListener("click", async () => {
          const ids = getLeads().slice(0, Number(n.value || 0)).map((l) => l.id);
          try { const o = await api("/app/re/data/run", { method: "POST", body: JSON.stringify({ kind: kind.value, lead_ids: ids }) }); window.toast44(`Waiting for your yes in Approvals: est. ${money(o.estimate_cents)}. ${o.how}`); } catch (e) { window.toast44(`Not started: ${e.message}`, "err"); }
        });
        [kind, n, est, go].forEach((x) => r.appendChild(x));
        box.appendChild(r);
      }
      box.appendChild(el("p", "meta", d.never));
    };
    box.load = () => api("/app/re/data").then(render).catch((e) => { box.textContent = `Couldn't load paid data: ${e.message}`; });
    return box;
  }

  // ADR-199: the compliance gate panel: owner attestations, registry, rules, decision log
  function gateSection() {
    const box = el("div", "re-gate");
    const render = (g) => {
      box.textContent = "";
      box.appendChild(el("h4", "", "Compliance gate (every outbound)"));
      const ul = el("ul", "re-grules"); g.rules.forEach((r) => ul.appendChild(el("li", "meta", r))); box.appendChild(ul);
      box.appendChild(el("p", "meta re-greg", g.registry.line));
      const st = g.settings;
      const row = el("div", "re-row re-gset");
      const cb = (cls, label, on) => { const w = el("label", `meta ${cls}`); const i = document.createElement("input"); i.type = "checkbox"; i.checked = !!on; w.appendChild(i); w.appendChild(document.createTextNode(` ${label}`)); w.input = i; return w; };
      const a2p = cb("re-g-a2p", "Texting number is 10DLC/A2P registered", st.a2p_registered);
      const camp = txt("re-g-camp", "A2P campaign ID", st.a2p_campaign, 200);
      const ws = cb("re-g-ws", "We wholesale (assign contracts): require the Act 52 disclosure", st.wholesaling);
      const ai = cb("re-g-ai", "A lawyer reviewed AI-voice calls", st.ai_voice_lawyer_ok);
      const note = txt("re-g-ainote", "Who reviewed it, when", st.ai_voice_note, 200);
      const save = el("button", "btn44 ghost re-g-save", "Save (owner)");
      save.addEventListener("click", async () => {
        try { render(await api("/app/re/gate/settings", { method: "PUT", body: JSON.stringify({ a2p_registered: a2p.input.checked, a2p_campaign: camp.value, wholesaling: ws.input.checked, ai_voice_lawyer_ok: ai.input.checked, ai_voice_note: note.value }) })); window.toast44("Saved."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
      [a2p, camp, ws, ai, note, save].forEach((x) => row.appendChild(x));
      box.appendChild(row);
      const d = el("details", "re-gdisc"); d.appendChild(el("summary", "", "Disclosure placeholders (have a lawyer verify)"));
      Object.entries(g.disclosures).forEach(([k, v]) => d.appendChild(el("p", "meta", `${k.replace("_", " ")}: ${v}`)));
      box.appendChild(d);
      const lg = el("details", "re-glog"); lg.appendChild(el("summary", "", `Decision log (${g.log.length})`));
      g.log.forEach((x) => lg.appendChild(el("p", "meta", `${x.at} · ${x.action.replace("re.", "")}${x.channel ? ` · ${x.channel}` : ""}${x.address ? ` · ${x.address}` : ""}${x.ok === true ? " · passed" : x.ok === false ? ` · blocked: ${(x.blocked_by || []).join("; ")}` : ""}`)));
      box.appendChild(lg);
    };
    box.load = () => api("/app/re/gate").then(render).catch((e) => { box.textContent = `Couldn't load the gate: ${e.message}`; });
    return box;
  }

  // ADR-200: seller email through Resend. One campaign, every message in view, one yes.
  function emailSection() {
    const box = el("div", "re-email");
    const msgs = (k, wrap) => {
      k.messages.forEach((m) => {
        const d = el("details", `re-em re-em-${m.status}`); d.dataset.msg = m.id;
        d.appendChild(el("summary", "", `${m.status.toUpperCase()} · to ${m.to} · ${m.subject}${m.sent_at ? ` · sent ${m.sent_at}` : ""}`));
        d.appendChild(el("pre", "re-draft", m.body));
        if (m.problems.length) d.appendChild(el("p", "meta re-block", `Blocked: ${m.problems.join("; ")}`));
        if (m.skipped) d.appendChild(el("p", "meta re-block", `Skipped: ${m.skipped}`));
        if (m.status === "sent" && m.lead_id && m.contact_id) {
          const r = el("div", "re-row");
          const t = txt("re-em-reply", "Paste their reply", "", 1000);
          const b = el("button", "btn44 ghost re-em-log", "Log reply");
          b.addEventListener("click", async () => {
            try {
              const o = await api("/app/re/email/reply", { method: "POST", body: JSON.stringify({ lead_id: m.lead_id, contact_id: m.contact_id, text: t.value }) });
              window.toast44(o.kind === "opted_out" ? "Opt-out: suppressed everywhere, lead marked dead." : "Reply logged. Lead moved to replied.");
              box.load();
            } catch (e) { window.toast44(`Not logged: ${e.message}`, "err"); }
          });
          [t, b].forEach((x) => r.appendChild(x)); d.appendChild(r);
        }
        wrap.appendChild(d);
      });
    };
    const render = (s) => {
      box.textContent = "";
      box.appendChild(el("h4", "", "Seller email (Resend)"));
      const mode = el("p", "meta re-emode", s.mode === "LIVE" ? "LIVE: approved emails go out through Resend." : "MOCK: no Resend key yet, so approved emails are recorded but nothing leaves.");
      mode.dataset.mode = s.mode; box.appendChild(mode);
      box.appendChild(el("p", "meta", `${s.owners_with_email} traced owner(s) with an email. Every one is checked by the compliance gate; anyone who fails is left out with the reason. Nothing sends until you press Approve and send, and then at most your daily cap per day.`));
      if (s.needs.length) { const ul = el("ul", "re-emneeds"); s.needs.forEach((n) => ul.appendChild(el("li", "meta", `Needs: ${n}`))); box.appendChild(ul); }
      const r1 = el("div", "re-row");
      const who = txt("re-em-name", "Signed by (e.g. Steady)", "", 100);
      const from = txt("re-em-from", "Sender email on your verified domain", s.sender_email || "", 320);
      const cap = txt("re-em-cap", `Daily cap (1-${s.max_daily})`, "", 3); cap.inputMode = "numeric";
      const tot = txt("re-em-total", `Most in this campaign (1-${s.max_total})`, "", 3); tot.inputMode = "numeric";
      [who, from, cap, tot].forEach((x) => r1.appendChild(x)); box.appendChild(r1);
      const subj = txt("re-em-subj", "Subject", s.default_subject, 200); box.appendChild(subj);
      const bd = document.createElement("textarea"); bd.className = "re-em-body"; bd.rows = 8; bd.value = s.default_body; box.appendChild(bd);
      const go = el("button", "btn44 re-em-prep", "Prepare campaign (sends nothing)");
      const out = el("div", "re-em-out");
      go.addEventListener("click", async () => {
        try {
          const o = await api("/app/re/email/campaign", { method: "POST", body: JSON.stringify({ sender_name: who.value, sender_email: from.value, daily_cap: cap.value, max_total: tot.value || cap.value, subject: subj.value, body: bd.value }) });
          await box.load();
          const lo = box.querySelector(".re-em-out");
          if (o.left_out.length) { const ul = el("ul", "re-emleft"); o.left_out.forEach((x) => ul.appendChild(el("li", "meta re-block", `Left out: ${x.name} · ${x.address} · ${x.why.join("; ")}`))); lo.appendChild(ul); }
          window.toast44(o.campaign ? `Preparing ${o.campaign.owners} email(s). Read them, then Approve and send.` : `Nothing prepared: ${o.why}`, o.campaign ? undefined : "err");
        } catch (e) { window.toast44(`Not prepared: ${e.message}`, "err"); }
      });
      const rf = el("button", "btn44 ghost re-em-refresh", "Refresh");
      rf.addEventListener("click", () => box.load());
      const r2 = el("div", "re-row"); [go, rf].forEach((x) => r2.appendChild(x));
      box.appendChild(r2); box.appendChild(out);
      s.campaigns.forEach((k) => {
        const c = el("div", "re-emc"); c.dataset.status = k.status;
        const n = k.counts;
        c.appendChild(el("h5", "", `${k.name} · ${k.status} · ${n.queued || 0} ready, ${n.sent || 0} sent, ${n.blocked || 0} blocked, ${n.skipped || 0} skipped · cap ${k.daily_cap}/day · from ${k.sender}`));
        if (k.status === "preparing") c.appendChild(el("p", "meta", `Jackson is writing ${k.owners} email(s) for you to read. Nothing is sent. Press Refresh in a moment.`));
        if (k.status === "prepared" && n.queued) {
          const ap = el("button", "btn44 re-em-approve", `Approve and send ${n.queued} (max ${k.daily_cap} a day)`);
          ap.addEventListener("click", async () => {
            try {
              await api(`/campaigns/${k.id}/approve`, { method: "POST", body: JSON.stringify({ idempotency_key: `re-email-${k.id}` }) });
              window.toast44("Approved. Jackson sends within your daily cap."); box.load();
            } catch (e) { window.toast44(`Not approved: ${e.message}`, "err"); }
          });
          c.appendChild(ap);
        }
        if (["preparing", "prepared", "approved", "sending"].includes(k.status)) {
          const st = el("button", "btn44 ghost re-em-cancel", "Cancel campaign");
          st.addEventListener("click", async () => {
            try { await api(`/campaigns/${k.id}/cancel`, { method: "POST" }); window.toast44("Cancelled. Nothing more goes out."); box.load(); } catch (e) { window.toast44(`Not cancelled: ${e.message}`, "err"); }
          });
          c.appendChild(st);
        }
        msgs(k, c);
        box.appendChild(c);
      });
    };
    box.load = () => api("/app/re/email").then(render).catch((e) => { box.textContent = `Couldn't load seller email: ${e.message}`; });
    return box;
  }

  // ADR-201: the call sheet (people dial); texts and AI calls through Twilio, each with a yes
  function callSection() {
    const box = el("div", "re-calls");
    const render = (o) => {
      box.textContent = "";
      box.appendChild(el("h4", "", "Call sheet"));
      const mode = el("p", "meta re-cmode", o.mode === "LIVE" ? "Twilio LIVE: approved texts and AI calls really go out." : "Twilio MOCK: no Twilio keys yet, so approved texts and AI calls are recorded but nothing leaves.");
      mode.dataset.mode = o.mode; box.appendChild(mode);
      const ul = el("ul", "re-crules"); o.rules.forEach((r) => ul.appendChild(el("li", "meta", r))); box.appendChild(ul);
      const st = o.settings;
      const row = el("div", "re-row re-cset");
      const cb = (cls, label, on) => { const w = el("label", `meta ${cls}`); const i = document.createElement("input"); i.type = "checkbox"; i.checked = !!on; w.appendChild(i); w.appendChild(document.createTextNode(` ${label}`)); w.input = i; return w; };
      const tOn = cb("re-c-texts", `Texts on (${o.today.texts} today)`, st.texts_on);
      const tCap = txt("re-c-tcap", "Texts per day (0-200)", String(st.texts_per_day || ""), 3);
      const aOn = cb("re-c-ai", `AI calls on (${o.today.ai_calls} today)`, st.ai_calls_on);
      const aCap = txt("re-c-acap", "AI calls per day (0-50)", String(st.ai_calls_per_day || ""), 2);
      const save = el("button", "btn44 ghost re-c-save", "Save (owner)");
      save.addEventListener("click", async () => {
        try { render(await api("/app/re/calls/settings", { method: "PUT", body: JSON.stringify({ texts_on: tOn.input.checked, texts_per_day: tCap.value || 0, ai_calls_on: aOn.input.checked, ai_calls_per_day: aCap.value || 0 }) })); window.toast44("Saved."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
      [tOn, tCap, aOn, aCap, save].forEach((x) => row.appendChild(x));
      box.appendChild(row);
      const ob = el("details", "re-cobj"); ob.appendChild(el("summary", "", `Objection answers (${o.objections.length})`));
      o.objections.forEach((x) => { ob.appendChild(el("p", "", `"${x.q}"`)); ob.appendChild(el("p", "meta", x.a)); });
      box.appendChild(ob);
      if (!o.sheet.length) box.appendChild(el("p", "meta re-cnone", "No one to call yet: trace an owner and record a phone number with its Do-Not-Call check."));
      o.sheet.forEach((r, i) => {
        const d = el("details", "re-crow"); d.dataset.contact = r.contact_id; if (i === 0) d.open = true;
        d.appendChild(el("summary", "", `${r.callback_due ? "CALL BACK NOW · " : ""}${r.name} · ${r.address} · score ${r.score}${r.tries ? ` · ${r.tries} tr${r.tries === 1 ? "y" : "ies"}, last: ${r.last.disposition.replace(/_/g, " ")}` : ""}`));
        if (r.gate.ok) {
          const a = el("a", "btn44 re-c-dial", `Dial ${r.phone}`); a.href = `tel:${r.dial || r.phone}`; d.appendChild(a);
        } else {
          d.appendChild(el("p", "meta re-block re-c-blocked", `Don't dial: ${r.gate.blocked_by.join("; ")}`));
        }
        if (r.facts.length) d.appendChild(el("p", "meta", r.facts.join(" · ")));
        const sc = el("details", "re-cscript"); sc.appendChild(el("summary", "", "Script")); sc.appendChild(el("pre", "re-draft", r.script)); d.appendChild(sc);
        const note = txt("re-c-note", "Note", "", 500);
        const when = document.createElement("input"); when.type = "datetime-local"; when.className = "re-c-when"; when.setAttribute("aria-label", "Callback time");
        const nr = el("div", "re-row"); [note, when].forEach((x) => nr.appendChild(x)); d.appendChild(nr);
        const btns = el("div", "re-row re-cdisp");
        o.dispositions.forEach((x) => {
          const b = el("button", `btn44 ghost re-c-d re-c-d-${x.key}`, x.label);
          b.addEventListener("click", async () => {
            try { await api("/app/re/calls/log", { method: "POST", body: JSON.stringify({ lead_id: r.lead_id, contact_id: r.contact_id, disposition: x.key, note: note.value, callback_at: when.value }) }); window.toast44(x.key === "do_not_call" ? "Opted out on every channel, for good." : "Logged."); box.load(); } catch (e) { window.toast44(`Not logged: ${e.message}`, "err"); }
          });
          btns.appendChild(b);
        });
        d.appendChild(btns);
        const words = document.createElement("textarea"); words.className = "re-c-words"; words.rows = 3; words.placeholder = "Exact words for a text or AI call (who you are, your company, and how to opt out)"; d.appendChild(words);
        const sr = el("div", "re-row");
        [["text", "Text (needs your yes)"], ["ai_call", "AI call (needs your yes)"]].forEach(([ch, label]) => {
          const b = el("button", `btn44 ghost re-c-send-${ch}`, label);
          b.addEventListener("click", async () => {
            try { const x = await api("/app/re/calls/send", { method: "POST", body: JSON.stringify({ lead_id: r.lead_id, contact_id: r.contact_id, channel: ch, body: words.value }) }); window.toast44(x.how); } catch (e) { window.toast44(`Not queued: ${e.message}`, "err"); }
          });
          sr.appendChild(b);
        });
        d.appendChild(sr);
        box.appendChild(d);
      });
      const lg = el("details", "re-clog"); lg.appendChild(el("summary", "", `Call log (${o.log.length}) · sent texts and AI calls (${o.sent.length})`));
      o.log.forEach((x) => lg.appendChild(el("p", "meta", `${x.at} · ${x.name} · ${x.address} · ${x.disposition.replace(/_/g, " ")}${x.callback_at ? ` · call back ${x.callback_at}` : ""}${x.note ? ` · ${x.note}` : ""}`)));
      o.sent.forEach((x) => lg.appendChild(el("p", "meta", `${x.at} · ${x.channel === "text" ? "text" : "AI call"} · ${x.address} · ${x.backend}`)));
      box.appendChild(lg);
    };
    box.load = () => api("/app/re/calls").then(render).catch((e) => { box.textContent = `Couldn't load the call sheet: ${e.message}`; });
    return box;
  }

  // ADR-202: direct mail batches; every piece waits in Preview, Steady mails them
  function mailSection() {
    const box = el("div", "re-mail");
    const render = (o) => {
      box.textContent = "";
      box.appendChild(el("h4", "", "Direct mail (letters, postcards)"));
      const ul = el("ul", "re-mrules"); o.rules.forEach((r) => ul.appendChild(el("li", "meta", r))); box.appendChild(ul);
      box.appendChild(el("p", "meta", `${o.owners_with_mail} traced owner(s) with a mailing address of record.${o.postal_address ? "" : " Type your mailing address once (sales kit card) so the letters can carry it."}`));
      const r1 = el("div", "re-row");
      const fmt = document.createElement("select"); fmt.className = "re-m-fmt"; fmt.setAttribute("aria-label", "Letter or postcard");
      o.formats.forEach((f) => { const op = document.createElement("option"); op.value = f.key; op.textContent = f.label; fmt.appendChild(op); });
      const who = txt("re-m-name", "Your name", "", 100);
      const co = txt("re-m-co", "Company", "", 100);
      const ph = txt("re-m-phone", "Phone for replies", "", 40);
      const most = txt("re-m-most", `Most pieces (1-${o.max})`, "", 3); most.inputMode = "numeric";
      [fmt, who, co, ph, most].forEach((x) => r1.appendChild(x)); box.appendChild(r1);
      const go = el("button", "btn44 re-m-go", "Make mail batch (into Preview)");
      go.addEventListener("click", async () => {
        try {
          const x = await api("/app/re/mail/batch", { method: "POST", body: JSON.stringify({ format: fmt.value, sender_name: who.value, company: co.value, phone: ph.value, most: most.value || 50 }) });
          await box.load();
          if (x.left_out.length) { const lo = el("ul", "re-mleft"); x.left_out.forEach((y) => lo.appendChild(el("li", "meta re-block", `Left out: ${y.name} · ${y.address} · ${y.why.join("; ")}`))); box.appendChild(lo); }
          window.toast44(x.batch ? `${x.batch.pieces.length} piece(s) in Preview. Approve them, then mail them.` : `No batch: ${x.why}`, x.batch ? undefined : "err");
        } catch (e) { window.toast44(`No batch: ${e.message}`, "err"); }
      });
      box.appendChild(go);
      o.batches.forEach((b) => {
        const c = el("div", "re-mb"); c.dataset.batch = b.id; c.dataset.status = b.status;
        c.appendChild(el("h5", "", `${b.label} batch ${b.id} · ${b.status} · ${b.pieces.length} piece(s): ${b.waiting} waiting for your yes, ${b.approved} approved to mail, ${b.mailed_n} mailed`));
        const row = el("div", "re-row");
        const dl = el("button", "btn44 ghost re-m-csv", "Download CSV (for you or a mail vendor)");
        dl.addEventListener("click", () => window.flipDownload(`/app/re/mail/batch/${b.id}.csv`, `mail-batch-${b.id}.csv`));
        row.appendChild(dl);
        if (b.approved) {
          const cost = txt("re-m-cost", "Real cost per piece, $", "", 6);
          const mk = el("button", "btn44 re-m-mailed", `Mark ${b.approved} mailed`);
          mk.addEventListener("click", async () => {
            try { const x = await api(`/app/re/mail/batch/${b.id}/mailed`, { method: "POST", body: JSON.stringify({ cost_per_piece: cost.value }) }); window.toast44(`${x.mailed} marked mailed.`); box.load(); } catch (e) { window.toast44(`Not marked: ${e.message}`, "err"); }
          });
          [cost, mk].forEach((x) => row.appendChild(x));
        }
        c.appendChild(row);
        const ul2 = el("ul", "re-mpieces");
        b.pieces.forEach((p) => ul2.appendChild(el("li", "meta", `${p.name} · ${p.mail} · ${p.address} · ${p.mailed ? `mailed ${p.mailed_on}` : p.preview.replace("_", " ")}`)));
        c.appendChild(ul2);
        box.appendChild(c);
      });
    };
    box.load = () => api("/app/re/mail").then(render).catch((e) => { box.textContent = `Couldn't load direct mail: ${e.message}`; });
    return box;
  }

  // ADR-203: the live seller form, instant follow-up, marketing money only after a yes
  function funnelSection() {
    const box = el("div", "re-funnel");
    const render = (o) => {
      box.textContent = "";
      box.appendChild(el("h4", "", "Seller marketing"));
      const ul = el("ul", "re-frules"); o.rules.forEach((r) => ul.appendChild(el("li", "meta", r))); box.appendChild(ul);
      const st = o.settings;
      const row = el("div", "re-row re-fset");
      const cb = (cls, label, on) => { const w = el("label", `meta ${cls}`); const i = document.createElement("input"); i.type = "checkbox"; i.checked = !!on; w.appendChild(i); w.appendChild(document.createTextNode(` ${label}`)); w.input = i; return w; };
      const on = cb("re-f-on", "Seller form is live", st.form_on);
      const auto = cb("re-f-auto", "Queue the first text at once (still gated, still needs your yes)", st.auto_text);
      const nm = txt("re-f-name", "Your name on follow-ups", st.your_name, 100);
      const co = txt("re-f-co", "Company on the page", st.company, 100);
      const ph = txt("re-f-phone", "Phone on the page", st.phone, 40);
      const save = el("button", "btn44 ghost re-f-save", "Save (owner)");
      save.addEventListener("click", async () => {
        try { render(await api("/app/re/funnel/settings", { method: "PUT", body: JSON.stringify({ form_on: on.input.checked, auto_text: auto.input.checked, your_name: nm.value, company: co.value, phone: ph.value }) })); window.toast44("Saved."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
      [on, auto, nm, co, ph, save].forEach((x) => row.appendChild(x));
      box.appendChild(row);
      if (o.page) {
        const p = el("p", "meta re-f-page"); p.appendChild(document.createTextNode("Live page: "));
        const a = el("a", "", `${location.origin}${o.page}`); a.href = o.page; a.target = "_blank"; a.rel = "noopener"; p.appendChild(a);
        box.appendChild(p);
      } else box.appendChild(el("p", "meta re-f-page", "The form is off: nothing is public."));
      box.appendChild(el("p", "meta", `Form leads today: ${o.leads_today} (most ${o.max_per_day} a day).`));
      if (o.leads.length) { const l = el("ul", "re-fleads"); o.leads.forEach((x) => l.appendChild(el("li", "meta", `${x.at} · ${x.name} · ${x.address} · ${x.text_consent ? "texts OK (consent recorded)" : "no text consent"}`))); box.appendChild(l); }
      box.appendChild(el("h5", "", `Marketing tests · ${o.marketing}`));
      o.tests.forEach((t) => {
        const d = el("div", "re-ftest"); d.dataset.test = t.key; d.dataset.verdict = t.verdict;
        d.appendChild(el("p", "", `${t.key}: ${t.what}`));
        d.appendChild(el("p", "meta", `Round 1: $${t.budget.toLocaleString()} · approved $${t.approved.toLocaleString()} · paid $${t.spent.toLocaleString()} · open $${t.open.toLocaleString()} · ${t.verdict}: ${t.why}`));
        const r = el("div", "re-row");
        const amt = txt("re-f-amt", "$ amount", "", 9); amt.inputMode = "decimal";
        const what = txt("re-f-what", "What it buys", "", 200);
        const ask = el("button", "btn44 ghost re-f-ask", "Ask for a yes");
        ask.addEventListener("click", async () => {
          try { const x = await api("/app/re/funnel/spend", { method: "POST", body: JSON.stringify({ test: t.key, amount: amt.value, what: what.value }) }); window.toast44(x.how); } catch (e) { window.toast44(`Not asked: ${e.message}`, "err"); }
        });
        const paid = el("button", "btn44 ghost re-f-paid", "Record what I paid");
        paid.addEventListener("click", async () => {
          try { await api("/app/re/funnel/paid", { method: "POST", body: JSON.stringify({ test: t.key, amount: amt.value, what: what.value }) }); window.toast44("Recorded."); box.load(); } catch (e) { window.toast44(`Not recorded: ${e.message}`, "err"); }
        });
        [amt, what, ask, paid].forEach((x) => r.appendChild(x));
        d.appendChild(r);
        box.appendChild(d);
      });
    };
    box.load = () => api("/app/re/funnel").then(render).catch((e) => { box.textContent = `Couldn't load seller marketing: ${e.message}`; });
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

  // ADR-195: wholesale: buyers, matching, fee math, deal packet (Act 52 gate)
  function wholesaleSection() {
    const box = el("div", "re-wsale");
    let cur = null;
    const lic = el("div", "re-lic");
    const blist = el("ul", "re-buyers");
    const deal = el("div", "re-wdeal");
    const head = el("h4", "", "Wholesale");
    const rules = el("ul", "re-wrules");
    const renderOv = (o) => {
      rules.textContent = ""; o.rules.forEach((r) => rules.appendChild(el("li", "meta", r)));
      lic.textContent = "";
      const L = o.license;
      lic.appendChild(el("p", `meta re-lic-state${L.licensed ? " ok" : ""}`, L.licensed ? `Licensee on record: ${L.name}, PA license ${L.license_no}${L.broker ? `, ${L.broker}` : ""}.` : "No licensee recorded: deal packets are INTERNAL ONLY (Act 52)."));
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.className = "re-lic-on"; cb.checked = L.licensed; cb.setAttribute("aria-label", "A PA licensee markets our contracts");
      const lab = el("label", "re-cb"); lab.appendChild(cb); lab.appendChild(document.createTextNode(" A PA licensee markets our contracts"));
      const nm = txt("re-lic-name", "Licensee name", L.name, 120), no = txt("re-lic-no", "PA license #", L.license_no, 40), br = txt("re-lic-broker", "Broker", L.broker, 120);
      const sv = el("button", "btn44 ghost re-lic-save", "Save licensee");
      sv.addEventListener("click", async () => { try { renderOv(await api("/app/re/wholesale/license", { method: "PUT", body: JSON.stringify({ licensed: cb.checked, name: nm.value, license_no: no.value, broker: br.value }) })); window.toast44("Saved."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); } });
      const r = el("div", "re-row"); [lab, nm, no, br, sv].forEach((x) => r.appendChild(x)); lic.appendChild(r);
      blist.textContent = "";
      if (!o.buyers.length) blist.appendChild(el("li", "meta", "No buyers yet. Add investors you know who agreed to get deals."));
      o.buyers.forEach((b) => {
        const li = el("li", "re-buyer");
        const crit = [b.counties.length ? b.counties.join("/") : "any county", b.zips.length ? `ZIP ${b.zips.join(",")}` : "", b.max_price ? `up to ${$$(b.max_price)}` : "", b.max_rehab ? `rehab up to ${$$(b.max_rehab)}` : "", b.min_beds ? `${b.min_beds}+ beds` : "", b.strategy].filter(Boolean).join(" · ");
        li.appendChild(el("span", "", `${b.name}${b.company ? ` (${b.company})` : ""}: ${crit}`));
        const rm = el("button", "btn44 ghost re-b-rm", "Remove");
        rm.addEventListener("click", async () => { try { renderOv(await api(`/app/re/wholesale/buyers/${b.id}`, { method: "DELETE" })); } catch (e) { window.toast44(e.message, "err"); } });
        li.appendChild(rm); blist.appendChild(li);
      });
    };
    const f = el("div", "re-cform re-bform");
    const bn = txt("re-b-name", "Buyer name", "", 120), bc = txt("re-b-co", "Company", "", 120), be = txt("re-b-email", "Email", "", 120), bp = txt("re-b-phone", "Phone", "", 30);
    const bco = txt("re-b-counties", "Counties (comma separated)", ""), bz = txt("re-b-zips", "ZIPs (optional)", "");
    const bmax = txt("re-b-max", "Max price", "", 12), brh = txt("re-b-rehab", "Max rehab", "", 12), bbd = txt("re-b-beds", "Min beds", "", 3);
    const bst = pick("re-b-strat", "Strategy", [["any", "Any strategy"], ["flip", "Flip"], ["rental", "Rental"], ["brrrr", "BRRRR"]]);
    const pof = txt("re-b-pof", "Proof of funds seen (what, when)", "", 120);
    const oi = document.createElement("input"); oi.type = "checkbox"; oi.className = "re-b-optin"; oi.setAttribute("aria-label", "Agreed to get deals");
    const oil = el("label", "re-cb"); oil.appendChild(oi); oil.appendChild(document.createTextNode(" Agreed to get deals from us"));
    const ba = el("button", "btn44 re-b-add", "Add buyer");
    ba.addEventListener("click", async () => {
      try {
        renderOv(await api("/app/re/wholesale/buyers", { method: "POST", body: JSON.stringify({ name: bn.value, company: bc.value, email: be.value, phone: bp.value, counties: bco.value, zips: bz.value, max_price: bmax.value, max_rehab: brh.value, min_beds: bbd.value, strategy: bst.value, proof_of_funds: pof.value, opted_in: oi.checked }) }));
        [bn, bc, be, bp, bco, bz, bmax, brh, bbd, pof].forEach((x) => { x.value = ""; }); oi.checked = false;
        window.toast44("Buyer added.");
        if (cur) run();
      } catch (e) { window.toast44(`Not added: ${e.message}`, "err"); }
    });
    [bn, bc, be, bp, bco, bz, bmax, brh, bbd, bst, pof, oil, ba].forEach((x) => f.appendChild(x));
    // ADR-235: a whole buyers list from a spreadsheet (CSV); only rows marked agreed are added
    const imp = document.createElement("textarea"); imp.className = "re-b-import"; imp.rows = 3;
    imp.placeholder = "Or paste a CSV: name,email,counties,max price,agreed (yes)"; imp.setAttribute("aria-label", "Buyers CSV");
    const ib = el("button", "btn44 ghost re-b-import-go", "Import buyers");
    ib.addEventListener("click", async () => {
      try {
        const o = await api("/app/re/wholesale/buyers/import", { method: "POST", body: JSON.stringify({ csv: imp.value }) });
        renderOv(o.overview); imp.value = "";
        window.toast44(o.line + (o.skipped.length ? `. Row ${o.skipped[0].row}: ${o.skipped[0].why}` : "."));
      } catch (e) { window.toast44(`Not imported: ${e.message}`, "err"); }
    });
    f.appendChild(imp); f.appendChild(ib);
    const contract = txt("re-w-contract", "Your contract price", "", 12), fee = txt("re-w-fee", "Assignment fee (blank = half the room)", "", 12);
    const go = el("button", "btn44 re-w-run", "Run the numbers");
    const out = el("div", "re-w-out");
    const run = async () => {
      if (!cur) return;
      const b = { contract: contract.value || undefined, fee: fee.value || undefined };
      try {
        const v = await api(`/app/re/wholesale/deal/${cur.id}`, { method: "POST", body: JSON.stringify(b) });
        out.textContent = "";
        const c = v.calc;
        const k = el("div", "kpi44");
        [["Buyer price", $$(c.buyer_price)], ["Your fee", $$(c.fee)], ["Room under 70%", $$(c.room_under_70)], ["Buyer profit", $$(c.buyer.profit)]].forEach(([l, val]) => { const x = el("div", "kpi"); x.appendChild(el("span", "v", val)); x.appendChild(el("span", "k", l)); k.appendChild(x); });
        out.appendChild(k);
        out.appendChild(el("p", "meta", `${c.label}. Buyer's 70% max ${$$(c.buyer_mao_70)}; buyer margin ${c.buyer.margin_pct}% (${c.buyer.verdict}); ${c.buyer.assumed}.`));
        out.appendChild(el("p", "meta", `Assignment: you get ${$$(c.assignment.you_get)}. Double close: about ${$$(c.double_close.you_get)} after ${$$(c.double_close.extra_cost)} more buying costs. ${c.double_close.note}`));
        c.flags.forEach((x) => out.appendChild(el("p", "re-flag", x)));
        out.appendChild(el("h5", "", "Buyer matches"));
        const ml = el("ul", "re-matches");
        if (!v.matches.length) ml.appendChild(el("li", "meta", "No buyers on the list yet."));
        v.matches.forEach((m) => ml.appendChild(el("li", `re-match${m.fits ? " fits" : ""}`, `${m.fits ? "FITS" : "NO"}: ${m.name}${m.company ? ` (${m.company})` : ""}. ${[...m.fit, ...m.miss.map((x) => `✗ ${x}`), ...m.unknown.map((x) => `? ${x}`)].join("; ")}`)));
        out.appendChild(ml);
        const pre = el("pre", "re-draft re-packet", v.packet);
        const dl = el("button", "btn44 ghost re-p-dl", "Download packet");
        dl.addEventListener("click", () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([v.packet], { type: "text/markdown" })); a.download = `deal-packet-${cur.id}-DRAFT.md`; a.click(); URL.revokeObjectURL(a.href); });
        const pv = el("button", "btn44 ghost re-p-pv", "Packet to Preview");
        pv.addEventListener("click", async () => { try { const o = await api(`/app/re/wholesale/deal/${cur.id}/packet`, { method: "POST", body: JSON.stringify(b) }); window.toast44(`${o.added ? "Packet is in Preview" : "Already in Preview"}${o.internal_only ? " (INTERNAL ONLY: no licensee yet)" : ""}. Jackson won't send it.`); } catch (e) { window.toast44(e.message, "err"); } });
        const r = el("div", "re-row"); [dl, pv].forEach((x) => r.appendChild(x));
        out.appendChild(r); out.appendChild(pre);
      } catch (e) { out.textContent = `Can't run it yet: ${e.message}`; }
    };
    go.addEventListener("click", run);
    const dr = el("div", "re-row"); [contract, fee, go].forEach((x) => dr.appendChild(x));
    deal.appendChild(el("p", "meta re-w-lead", "Press Wholesale on a lead to run the fee math and match buyers."));
    deal.appendChild(dr); deal.appendChild(out);
    window.reWholesale = (ld) => {
      cur = ld;
      deal.querySelector(".re-w-lead").textContent = `${ld.address}${ld.arv ? ` · ARV ${$$(ld.arv)}` : " · type ARV on the lead first"}${ld.rehab != null ? ` · rehab ${$$(ld.rehab)}` : ""}`;
      contract.value = ld.price ? String(ld.price) : "";
      fee.value = "";
      run(); box.scrollIntoView({ block: "start" });
    };
    const bd = el("details", "re-bd-add"); bd.appendChild(el("summary", "", "Add a buyer")); bd.appendChild(f);
    [head, rules, lic, el("h5", "", "Buyers"), blist, bd, el("h5", "", "Deal"), deal].forEach((x) => box.appendChild(x));
    api("/app/re/wholesale").then(renderOv).catch((e) => { lic.textContent = `Couldn't load wholesale: ${e.message}`; });
    return box;
  }

  // ADR-196: Real Estate morning brief on Home
  // ADR-221: the Deal Finder reads the sheriff's public sale list into the hub
  function finderSection(onFound) {
    const d = el("details", "re-finder");
    d.open = true;
    const sum = el("summary", "", "Find deals: sheriff sale lists");
    d.appendChild(sum);
    const body = el("div", "");
    d.appendChild(body);
    const go = el("button", "btn44 re-find", "Find deals now");
    const auto = document.createElement("input");
    auto.type = "checkbox"; auto.className = "re-find-auto"; auto.setAttribute("aria-label", "Find automatically once a day");
    const al = el("label", "meta re-find-al", " Find automatically once a day (when the pipeline runs)");
    al.prepend(auto);
    const render = (b) => {
      body.textContent = "";
      auto.checked = b.settings.auto;
      const r = el("div", "re-row"); r.appendChild(go); r.appendChild(al); body.appendChild(r);
      const ul = el("ul", "re-feeds");
      b.feeds.forEach((f) => {
        const li = el("li", `meta re-feed${f.reads ? "" : " off"}`, f.reads ? `${f.county}: reads the sheriff's sale list · ` : `${f.county}: paste-only. ${f.why}`);
        if (f.reads) { const a = el("a", "", "source"); a.href = f.source; a.target = "_blank"; a.rel = "noopener"; li.appendChild(a); }
        ul.appendChild(li);
      });
      body.appendChild(ul);
      const last = b.runs[0];
      if (last) {
        sum.textContent = `Find deals: last looked ${last.date} · ${last.added} new`;
        body.appendChild(el("p", "meta re-find-last", `Last look ${last.at.replace("T", " ")} (${last.trigger === "daily" ? "automatic" : "by you"}): ${last.line}.`));
        const off = last.counties.flatMap((c2) => c2.now_off || []);
        if (off.length) {
          body.appendChild(el("h4", "", "Sales now off the list (you may want to dismiss these leads)"));
          const ol = el("ul", "re-find-off");
          off.forEach((x) => ol.appendChild(el("li", "meta", `${x.address}: ${x.status}`)));
          body.appendChild(ol);
        }
      } else body.appendChild(el("p", "meta", "Not run yet. Press Find deals now to read the next sheriff sales into the hub."));
      body.appendChild(el("p", "meta", b.rule));
    };
    go.addEventListener("click", async () => {
      go.disabled = true; go.textContent = "Reading the sale lists…";
      try { const o = await api("/app/re/finder/run", { method: "POST", body: "{}" }); render(o); window.toast44(`${o.run.line}.`); onFound && onFound(); }
      catch (e) { window.toast44(`Didn't run: ${e.message}`, "err"); }
      finally { go.disabled = false; go.textContent = "Find deals now"; }
    });
    auto.addEventListener("change", async () => {
      try { render(await api("/app/re/finder", { method: "PUT", body: JSON.stringify({ auto: auto.checked }) })); window.toast44(auto.checked ? "Jackson will read the sale lists once a day." : "Automatic finding is off."); }
      catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
    });
    d.load = () => api("/app/re/finder").then(render).catch((e) => { body.textContent = `Couldn't load the finder: ${e.message}`; });
    return d;
  }

  window.reBriefCard = function () {
    const c = el("section", "c44 re192 re-brief");
    c.id = "rebrief196";
    c.appendChild(el("h3", "", "REAL ESTATE THIS MORNING"));
    const body = el("div", "re-body");
    c.appendChild(body);
    const go = (id) => { const t = document.getElementById(id); if (t) t.scrollIntoView({ block: "start" }); };
    api("/app/re/brief").then((b) => {
      const k = el("div", "kpi44");
      [["New leads", String(b.leads.new)], ["Leads", String(b.leads.total)], ["Sheriff sales this week", String(b.sales_this_week.length)], ["Deals in pipeline", String(b.pipeline.deals)]].forEach(([l, v]) => {
        const x = el("div", "kpi"); x.appendChild(el("span", "v", v)); x.appendChild(el("span", "k", l)); k.appendChild(x);
      });
      body.appendChild(k);
      body.appendChild(el("h4", "", "Do next"));
      const nx = el("ol", "re-next");
      (b.next.length ? b.next : ["Nothing waiting. Import a new list when you have one."]).forEach((t) => nx.appendChild(el("li", "", t)));
      body.appendChild(nx);
      if (b.best.length) {
        body.appendChild(el("h4", "", "Best deals"));
        const ol = el("ol", "re-bb");
        b.best.forEach((d) => ol.appendChild(el("li", "", `${d.score} · ${d.address}${d.verdict ? ` · ${d.verdict}, profit ${$$(d.profit)}` : ` · ${d.needs}`}${d.sale_date ? ` · sale ${d.sale_date}` : ""}${d.miles != null ? ` · ${d.miles} mi` : ""}`)));
        body.appendChild(ol);
      }
      const mk = b.market;
      body.appendChild(el("p", "meta re-bmk", `Target counties: ${mk.counties.map((c) => `${c} ${mk.by_county[c] || 0}`).join(" · ")}. Source links confirmed: ${mk.confirmed} of ${mk.links}.`));
      if (mk.nearest.length) {
        body.appendChild(el("h4", "", "Closest to Harrisburg"));
        const ol = el("ol", "re-near");
        mk.nearest.forEach((d) => ol.appendChild(el("li", "", `${d.address} · ${d.miles} mi · ${d.county}${d.band ? ` · ${d.band}` : ""}`)));
        body.appendChild(ol);
      }
      if (b.sales_this_week.length) {
        body.appendChild(el("h4", "", "Sheriff sales this week"));
        const ul = el("ul", "re-sales");
        b.sales_this_week.forEach((s2) => ul.appendChild(el("li", "", `${s2.sale_date} · ${s2.address}`)));
        body.appendChild(ul);
      }
      const st = b.pipeline.stages.filter((x) => x.n).map((x) => `${x.label} ${x.n}`).join(" · ");
      body.appendChild(el("p", "meta re-pipe", `Pipeline: ${st || "no deals saved yet"}. Trace queue: ${b.trace.queued} queued, ${b.trace.tracing} tracing, ${b.trace.found} found.`));
      body.appendChild(el("p", "meta re-fund", `Investor fund: ${b.fund.line}`));
      body.appendChild(el("p", "meta re-mkt", `Marketing: ${b.marketing.line}`));
      const r = el("div", "re-row");
      [["Lead Hub", "rehub192"], ["Deal Desk", "flip186"]].forEach(([l, id]) => { const x = el("button", "btn44 ghost", l); x.addEventListener("click", () => go(id)); r.appendChild(x); });
      body.appendChild(r);
      const ny = el("details", "re-yes");
      ny.appendChild(el("summary", "", `Needs your yes (${b.needs_yes.length} paid services, none added)`));
      const ul = el("ul", "");
      b.needs_yes.forEach((n) => ul.appendChild(el("li", "meta", `${n.what}: ${n.why}. Keys: ${n.keys}. Cost: ${n.cost}.`)));
      ny.appendChild(ul);
      body.appendChild(ny);
      body.appendChild(el("p", "meta", b.rule));
    }).catch((e) => { body.textContent = `Couldn't load the brief: ${e.message}`; });
    return c;
  };

  // ADR-197: the daily pipeline run and stage board. Real counts and real costs only.
  window.rePipeCard = function () {
    const c = el("section", "c44 re192 re-pipe197");
    c.id = "repipe197";
    c.appendChild(el("h3", "", "REAL ESTATE PIPELINE"));
    c.appendChild(el("p", "meta", "From a list to a contract. Each stage shows the real count and the real money spent there. Empty stages stay at 0 and $0."));
    const runBtn = el("button", "btn44 re-run", "Run today's pipeline");
    const r0 = el("div", "re-row"); r0.appendChild(runBtn); c.appendChild(r0);
    const body = el("div", "re-body");
    c.appendChild(body);
    const money = (ct) => "$" + (ct / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const render = (b) => {
      body.textContent = "";
      const ol = el("ol", "re-stages");
      b.stages.forEach((s2) => {
        const li = el("li", `re-stage${s2.n ? "" : " zero"}`);
        li.dataset.stage = s2.key;
        li.appendChild(el("span", "v", String(s2.n)));
        li.appendChild(el("span", "k", s2.label));
        li.appendChild(el("span", "n", money(s2.cost_cents)));
        li.title = s2.from;
        ol.appendChild(li);
      });
      body.appendChild(ol);
      // ADR-211: the same pipeline as a wholesaler sees it, lead to sold
      if (b.wholesale_stages) {
        const ws = el("ol", "re-wstages");
        b.wholesale_stages.forEach((s2) => {
          const li = el("li", `re-wstage${s2.n ? "" : " zero"}`);
          li.dataset.stage = s2.key;
          li.appendChild(el("span", "v", String(s2.n)));
          li.appendChild(el("span", "k", s2.label));
          ws.appendChild(li);
        });
        body.appendChild(el("h4", "", "As the wholesaler: lead to sold"));
        body.appendChild(ws);
      }
      const x = b.extra;
      body.appendChild(el("p", "meta re-extra", `${x.stacked} on more than one list · ${x.with_comps} with public comps · ${x.blocked_contacts} contact(s) blocked · ${x.dead} dead · ${x.dismissed} dismissed`));
      body.appendChild(el("p", "meta re-spent", `Spent: ${money(b.spent_cents)}${b.cost_per_lead_cents != null ? ` · per lead ${money(b.cost_per_lead_cents)}` : ""}${b.cost_per_contract_cents != null ? ` · per contract ${money(b.cost_per_contract_cents)}` : ""}. Deal Desk: ${b.deal_desk.offer} at offer, ${b.deal_desk.under_contract} under contract, ${b.deal_desk.sold} sold.`));
      if (b.runs.length) {
        const last = b.runs[0];
        const d = el("details", "re-lastrun");
        d.open = true;
        d.appendChild(el("summary", "", `Last run ${last.date} (${last.trigger === "daily" ? "daily, on opening Home" : "by you"})`));
        const ul = el("ul", "");
        last.steps.forEach((st) => { const li = el("li", "meta", `${st.did}. `); li.appendChild(el("span", "re-why", st.note)); ul.appendChild(li); });
        d.appendChild(ul);
        body.appendChild(d);
      } else body.appendChild(el("p", "meta re-norun", "The pipeline hasn't run yet. It runs once a day when you open Home with leads, or press Run."));
      // log an outcome
      const f = el("div", "re-outcome");
      f.appendChild(el("h4", "", "Log what happened"));
      if (!b.leads.length) f.appendChild(el("p", "meta", "Import a list first: outcomes belong to a lead."));
      else {
        const sel = (cls, label, opts) => { const s3 = document.createElement("select"); s3.className = cls; s3.setAttribute("aria-label", label); opts.forEach(([v, t]) => { const o = document.createElement("option"); o.value = v; o.textContent = t; s3.appendChild(o); }); return s3; };
        const lead = sel("re-o-lead", "Lead", b.leads.map((l) => [l.id, l.address]));
        const kind = sel("re-o-kind", "What happened", b.outcome_kinds.map((k) => [k.key, k.label]));
        const ch = sel("re-o-ch", "Channel", b.channels.map((k) => [k, k.replace("_", " ")]));
        const note = document.createElement("input"); note.type = "text"; note.className = "re-o-note"; note.placeholder = "Note (optional)"; note.maxLength = 300; note.setAttribute("aria-label", "Note");
        const go = el("button", "btn44 ghost re-o-log", "Log it");
        go.addEventListener("click", async () => {
          try { render(await api("/app/re/pipeline/outcome", { method: "POST", body: JSON.stringify({ lead_id: lead.value, kind: kind.value, channel: ch.value, note: note.value }) })); window.toast44("Logged."); } catch (e) { window.toast44(`Not logged: ${e.message}`, "err"); }
        });
        const r1 = el("div", "re-row"); [lead, kind, ch].forEach((y) => r1.appendChild(y));
        const r2 = el("div", "re-row"); [note, go].forEach((y) => r2.appendChild(y));
        f.appendChild(r1); f.appendChild(r2);
      }
      if (b.outcomes.length) {
        const ul = el("ul", "re-olist");
        b.outcomes.slice(0, 8).forEach((o) => ul.appendChild(el("li", "meta", `${o.date} · ${o.kind} · ${o.channel.replace("_", " ")} · ${o.address}${o.note ? ` · ${o.note}` : ""}`)));
        f.appendChild(ul);
      }
      body.appendChild(f);
      const rl = el("ul", "re-rules"); b.rules.forEach((t) => rl.appendChild(el("li", "meta", t))); body.appendChild(rl);
    };
    runBtn.addEventListener("click", async () => {
      runBtn.disabled = true; runBtn.textContent = "Running…";
      try { const o = await api("/app/re/pipeline/run", { method: "POST", body: "{}" }); render(o); window.toast44("Pipeline ran: free steps only, nothing sent or bought."); } catch (e) { window.toast44(`Didn't run: ${e.message}`, "err"); }
      finally { runBtn.disabled = false; runBtn.textContent = "Run today's pipeline"; }
    });
    api("/app/re/pipeline").then((b) => {
      render(b);
      // the once-a-day run: the first time an owner or admin opens Home with leads
      if (!b.ran_today && b.leads.length) api("/app/re/pipeline/run", { method: "POST", body: JSON.stringify({ auto: true }) }).then(render).catch(() => {});
    }).catch((e) => { body.textContent = `Couldn't load the pipeline: ${e.message}`; });
    return c;
  };

  // ADR-204: the outcomes dashboard. Real rows and real money only; blanks stay blank.
  window.reOutcomesCard = function () {
    const c = el("section", "c44 re192 re-out204");
    c.id = "reout204";
    c.appendChild(el("h3", "", "REAL ESTATE OUTCOMES"));
    c.appendChild(el("p", "meta", "Is it working? Leads to closed deals, what each step cost, which channels and lists pay off, and her fund. Only real rows and money really spent."));
    const body = el("div", "re-body");
    c.appendChild(body);
    const money = (ct) => ct == null ? "—" : "$" + (ct / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const pct = (p) => p == null ? "—" : `${p}%`;
    const table = (cls, head, rows) => {
      const w = el("div", "re-tw"); const t = el("table", cls);
      const tr = el("tr", ""); head.forEach((h) => tr.appendChild(el("th", "", h))); t.appendChild(tr);
      rows.forEach((r) => { const x = el("tr", ""); r.forEach((v) => x.appendChild(el("td", "", String(v)))); t.appendChild(x); });
      w.appendChild(t); return w;
    };
    const render = (o) => {
      body.textContent = "";
      const ol = el("ol", "re-ofun");
      o.funnel.forEach((f) => {
        const li = el("li", `re-of${f.n ? "" : " zero"}`); li.dataset.k = f.key; li.title = f.from;
        li.appendChild(el("span", "v", String(f.n)));
        li.appendChild(el("span", "k", f.label));
        li.appendChild(el("span", "n", f.of_prev_pct == null ? " " : `${pct(f.of_prev_pct)} of previous`));
        ol.appendChild(li);
      });
      body.appendChild(ol);
      if (o.empty) body.appendChild(el("p", "meta re-oempty", "Nothing yet: import a list in the Lead Hub and log what happens. Every number here starts at 0."));
      const m = o.money;
      const mp = el("div", "re-omoney");
      mp.appendChild(el("h4", "", `Spent ${money(m.spent_cents)}`));
      mp.appendChild(el("p", "meta", `Pipeline ${money(m.pipeline_cents)} · marketing ${money(m.marketing_cents)} (${m.marketing_line})`));
      const per = el("ul", "re-oper");
      m.per.forEach((p) => { const li = el("li", ""); li.dataset.k = p.key; li.appendChild(el("span", "v", money(p.cents))); li.appendChild(el("span", "k", p.label)); per.appendChild(li); });
      mp.appendChild(per);
      if (m.closed_profit != null) mp.appendChild(el("p", "meta re-oprofit", `Closed deals: sale minus buy and rehab $${m.closed_profit.toLocaleString("en-US")} (${m.closed_with_actuals} deal(s) with actuals entered).`));
      body.appendChild(mp);
      body.appendChild(el("h4", "", "Channels"));
      if (o.channels.length) body.appendChild(table("re-ochan", ["Channel", "Contacted", "Replied", "Reply rate", "Appointments"], o.channels.map((x) => [x.channel.replace("_", " "), x.contacted, x.replied, pct(x.reply_pct), x.appointment])));
      else body.appendChild(el("p", "meta re-ochan-none", "No sends logged yet."));
      body.appendChild(el("h4", "", "Lists"));
      if (o.sources.length) body.appendChild(table("re-osrc", ["List", "Leads", "Contacted", "Replied", "Appts", "Contracts"], o.sources.map((x) => [x.label, x.leads, x.contacted, x.replied, x.appointment, x.contract])));
      else body.appendChild(el("p", "meta", "No leads yet."));
      body.appendChild(el("h4", "", "Last 8 weeks"));
      body.appendChild(table("re-oweeks", ["Week of", "Leads", "Contacted", "Replied", "Appts", "Contracts"], o.weeks.map((w) => [w.start.slice(5), w.leads, w.contacted, w.replied, w.appointment, w.contract])));
      const f = o.fund;
      const fd = el("div", "re-ofund");
      fd.appendChild(el("h4", "", "Her fund"));
      fd.appendChild(el("p", "meta", f.line));
      if (f.entered) {
        const bar = el("div", "re-obar"); const used = f.total ? Math.min(100, Math.round(100 * Math.max(f.committed, f.deployed) / f.total)) : 0;
        const fill = el("span", ""); fill.style.width = `${used}%`; bar.appendChild(fill); fd.appendChild(bar);
      }
      body.appendChild(fd);
      if (o.recent.length) {
        const ul = el("ul", "re-orecent");
        o.recent.forEach((e) => ul.appendChild(el("li", "meta", `${e.date} · ${e.kind} · ${e.channel.replace("_", " ")} · ${e.address}`)));
        body.appendChild(ul);
      }
      const rl = el("ul", "re-rules"); o.rules.forEach((t) => rl.appendChild(el("li", "meta", t))); body.appendChild(rl);
    };
    api("/app/re/outcomes").then(render).catch((e) => { body.textContent = `Couldn't load outcomes: ${e.message}`; });
    return c;
  };

  // ADR-205: the Real Estate Team (proposed agents) and the make-it-real checklist
  window.reTeamCard = function () {
    const c = el("section", "c44 re192 re-team205");
    c.id = "reteam205";
    c.appendChild(el("h3", "", "REAL ESTATE TEAM"));
    c.appendChild(el("p", "meta", "Six agents that work the pages above, and everything still needed to go from MOCK to real. The agents only draft; every send, call, purchase and signature waits for your yes."));
    const body = el("div", "re-body");
    c.appendChild(body);
    const render = (o) => {
      body.textContent = "";
      const ul = el("ul", "re-tagents");
      o.agents.forEach((a) => {
        const li = el("li", "re-tagent"); li.dataset.agent = a.name; li.dataset.state = a.state;
        const h = el("p", ""); h.appendChild(el("b", "", a.role)); h.appendChild(el("span", "re-tstate", ` · ${a.state}`)); li.appendChild(h);
        li.appendChild(el("p", "meta", a.what));
        li.appendChild(el("p", "meta re-twhere", `Works in: ${a.works_in} · risk ${a.risk}${a.risk_why ? `: ${a.risk_why}` : ""}`));
        ul.appendChild(li);
      });
      body.appendChild(ul);
      const missing = o.agents.filter((a) => a.state === "not proposed").length;
      const r = el("div", "re-row");
      if (missing) {
        const b = el("button", "btn44 re-t-propose", `Propose the ${missing} to the Agent Factory`);
        b.addEventListener("click", async () => { try { await api("/app/re/team/propose", { method: "POST", body: "{}" }); window.toast44("Proposed. Approve each card in More → Proposed agents."); load(); } catch (e) { window.toast44(`Not proposed: ${e.message}`, "err"); } });
        r.appendChild(b);
      } else r.appendChild(el("p", "meta re-t-where", "Approve or skip each one in More → Proposed agents (one tap tests it, then switches it on)."));
      body.appendChild(r);
      const k = o.checklist;
      body.appendChild(el("h4", "re-mr-h", `Make it real · ${k.done} of ${k.total} done`));
      k.groups.forEach((g) => {
        body.appendChild(el("h5", "", g.group));
        const l = el("ul", "re-mr");
        g.items.forEach((it) => {
          const li = el("li", `re-mri${it.done ? " done" : ""}`); li.dataset.key = it.key;
          const top = el("p", "");
          if (it.manual) {
            const lab = el("label", ""); const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = it.done; cb.className = "re-mr-tick";
            cb.addEventListener("change", async () => { try { render({ agents: o.agents, checklist: await api("/app/re/team/checklist", { method: "PUT", body: JSON.stringify({ key: it.key, done: cb.checked }) }) }); } catch (e) { cb.checked = !cb.checked; window.toast44(`Not saved: ${e.message}`, "err"); } });
            lab.appendChild(cb); lab.appendChild(document.createTextNode(" ")); lab.appendChild(el("b", "", it.what)); top.appendChild(lab);
          } else { top.appendChild(el("span", "re-mr-mark", it.done ? "✓ " : "○ ")); top.appendChild(el("b", "", it.what)); }
          li.appendChild(top);
          li.appendChild(el("p", "meta", `Who: ${it.who} · Cost: ${it.cost}`));
          if (it.vars.length) li.appendChild(el("p", "meta re-mr-vars", `Railway variables (names only): ${it.vars.join(", ")}`));
          if (it.note) li.appendChild(el("p", "meta", it.note));
          l.appendChild(li);
        });
        body.appendChild(l);
      });
      body.appendChild(el("p", "meta", k.rule));
    };
    const load = () => api("/app/re/team").then(render).catch((e) => { body.textContent = `Couldn't load the team: ${e.message}`; });
    load();
    return c;
  };

  window.reHubCard = function () {
    const c = el("section", "c44 re192");
    c.id = "rehub192";
    c.appendChild(el("h3", "", "REAL ESTATE LEAD HUB"));
    c.appendChild(el("p", "meta", "Plug in any list: Akeem's MLS export, sheriff sale, tax, foreclosure / lis pendens, probate, code violations, absentee owners, driving-for-dollars notes. Duplicates merge by address, each lead is scored, the best ten lead. The only automatic read is the sheriff's public sale list. Nothing is called, mailed or bid."));
    const box = el("div", "re-in");
    const sel = document.createElement("select");
    sel.className = "re-type"; sel.setAttribute("aria-label", "List type");
    const county = document.createElement("input");
    county.type = "text"; county.className = "re-county-in"; county.placeholder = "County (blank: from the ZIP)"; county.setAttribute("aria-label", "County"); county.maxLength = 40;
    county.setAttribute("list", "re-county-list");
    const cl = document.createElement("datalist"); cl.id = "re-county-list";
    const sortSel = document.createElement("select");
    sortSel.className = "re-sort"; sortSel.setAttribute("aria-label", "Rank leads by");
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
    const r1 = el("div", "re-row"); [sel, county, cl].forEach((x) => r1.appendChild(x));
    const r2 = el("div", "re-row"); [file, imp, res].forEach((x) => r2.appendChild(x));
    box.appendChild(r1); box.appendChild(ta); box.appendChild(r2);
    c.appendChild(box);
    const finder = finderSection(() => load());
    c.appendChild(finder);
    const body = el("div", "re-body");
    c.appendChild(body);
    const skip = skipSection();
    c.appendChild(skip);
    const data = dataSection(() => (last ? last.leads : []));
    c.appendChild(data);
    const gateBox = gateSection();
    c.appendChild(gateBox);
    const emailBox = emailSection();
    c.appendChild(emailBox);
    const callBox = callSection();
    c.appendChild(callBox);
    const mailBox = mailSection();
    c.appendChild(mailBox);
    const funnelBox = funnelSection();
    c.appendChild(funnelBox);
    c.appendChild(outreachSection());
    c.appendChild(wholesaleSection());
    let guidesNode = null;
    const mkt = marketSection(() => load());

    const render = (h) => {
      if (!sel.options.length) h.list_types.forEach((t) => { const o = document.createElement("option"); o.value = t.key; o.textContent = t.label; sel.appendChild(o); });
      if (!sortSel.options.length) h.sorts.forEach((t) => { const o = document.createElement("option"); o.value = t.key; o.textContent = `Rank: ${t.label}`; sortSel.appendChild(o); });
      sortSel.value = h.sort;
      if (!cl.options.length) h.market.counties.forEach((c) => { const o = document.createElement("option"); o.value = c; cl.appendChild(o); });
      body.textContent = "";
      const mk = h.market;
      body.appendChild(el("p", "re-mk-head", `Target counties: ${mk.counties.map((c) => `${c} ${mk.by_county[c] || 0}`).join(" · ")}${mk.outside ? ` · outside ${mk.outside}` : ""}${mk.unplaced ? ` · no county yet ${mk.unplaced}` : ""}`));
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
      if (h.leads.length) {
        const more = el("details", "re-more");
        if (h.sort !== "score") more.open = true;
        more.appendChild(el("summary", "", `All ${h.leads.length} leads, ranked`));
        const sr = el("div", "re-row"); sr.appendChild(sortSel); more.appendChild(sr);
        more.appendChild(el("p", "meta", `${mk.dist_rule} ${mk.band_rule}`));
        const all = el("ol", "re-all");
        (h.sort === "score" ? h.leads.slice(10) : h.leads).forEach((ld) => all.appendChild(leadRow(ld, edit, skip.queue)));
        more.appendChild(all);
        body.appendChild(more);
      }
      body.appendChild(mkt.node);
      const rl = el("ul", "re-rules");
      h.rules.forEach((t) => rl.appendChild(el("li", "meta", t)));
      body.appendChild(rl);
      if (guidesNode) body.appendChild(guidesNode);
    };
    let last = null;
    const load = () => api(`/app/re/hub?sort=${encodeURIComponent(sortSel.value || "score")}`).then((h) => { last = h; render(h); }).catch((e) => { body.textContent = `Couldn't load the hub: ${e.message}`; });
    sortSel.addEventListener("change", () => load());
    imp.addEventListener("click", async () => {
      try {
        const o = await api("/app/re/hub/import", { method: "POST", body: JSON.stringify({ text: ta.value, list_type: sel.value, county: county.value.trim() || null }) });
        ta.value = ""; file.value = "";
        const left = (o.contacts_left_out || []).length ? ` Left out ${o.contacts_left_out.join(", ")}: add a number through Trace owner so its Do-Not-Call check runs.` : "";
        window.toast44(`${o.added} new lead(s), ${o.merged} merged with leads you had.${left}`);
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
    finder.load();
    mkt.load();
    skip.load();
    data.load();
    gateBox.load();
    emailBox.load();
    callBox.load();
    mailBox.load();
    funnelBox.load();
    return c;
  };
})();
