// ADR-164: the Steady Ventures founder-led pilot card on Home (Reality-Test style).
// Steady calls by hand; Jackson scores public leads, drafts demos and counts real numbers.
// Nothing here calls, texts, emails or charges anyone.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function bar(label, now, max) {
    const w = el("div", "pl-bar");
    w.appendChild(el("span", "pl-bar-k", `${label}: ${now} of ${max}`));
    const t = el("div", "pl-track");
    const f = el("div", "pl-fill");
    f.style.width = `${Math.min(100, Math.round((now / max) * 100))}%`;
    t.appendChild(f); w.appendChild(t);
    return w;
  }

  const LEAD_BTNS = [["called", "No answer"], ["answered", "Answered"], ["interested", "Interested"],
    ["booked", "Consult booked"], ["demo_sent", "Demo sent"], ["closed", "Closed"],
    ["not_now", "Not now"], ["do_not_call", "Do not call"]];

  function leadRow(l, reload) {
    const li = el("li", `pl-lead${l.do_not_call ? " dnc" : ""}`);
    li.dataset.lead = l.id;
    const head = el("div", "pl-lead-h");
    head.appendChild(el("b", "", l.name));
    head.appendChild(el("span", "chip", l.warm ? "warm lead" : `score ${l.score}`));
    head.appendChild(el("span", "chip", l.do_not_call ? "do not call" : l.stage));
    li.appendChild(head);
    const facts = [l.phone || "no phone listed", l.category, l.address,
      l.rating != null ? `${l.rating}★ (${l.reviews ?? 0} reviews)` : "no rating"].filter(Boolean);
    li.appendChild(el("p", "meta", facts.join(" · ")));
    if (l.why.length) li.appendChild(el("p", "meta pl-why", `Why: ${l.why.join("; ")}.`));
    if (l.do_not_call) return li;
    const row = el("div", "pl-btns");
    // a warm lead came from a DM, not a call: no call buttons for it
    LEAD_BTNS.filter(([what]) => !(l.warm && ["called", "answered"].includes(what))).forEach(([what, label]) => {
      const b = el("button", `btn44 ghost pl-mark pl-${what}`, label);
      b.addEventListener("click", async () => {
        if (what === "do_not_call" && !(await window.ask44("Mark Do not call?",
          `${l.name} won't be shown to call again.`, { ok: "Do not call" }))) return;
        try {
          await api(`/app/pilot/leads/${l.id}/mark`, { method: "POST", body: JSON.stringify({ what }) });
          window.toast44(`${l.name}: ${label.toLowerCase()}.`); reload();
        } catch (e) { window.toast44(`Couldn't save: ${e.message}`, "err"); }
      });
      row.appendChild(b);
    });
    const d = el("button", "btn44 pl-demo", "Draft demo");
    d.addEventListener("click", async () => {
      try {
        await api(`/app/pilot/leads/${l.id}/demo`, { method: "POST", body: "{}" });
        window.toast44("Demo draft is in Preview. You send it yourself.");
      } catch (e) { window.toast44(`Couldn't draft it: ${e.message}`, "err"); }
    });
    row.appendChild(d);
    li.appendChild(row);
    return li;
  }

  window.pilotCard = function (p, reload) {
    const c = el("section", "c44 pl164");
    c.id = "pl164";
    c.appendChild(el("h3", "", "STEADY VENTURES PILOT: YOU CALL, JACKSON PREPS"));
    c.appendChild(el("p", "pl-line", p.line));
    c.appendChild(el("p", "meta", `One offer: ${p.offer.name} (${p.offer.parts.length} parts). ` +
      `${p.offer.price}. One niche: ${p.niche}${p.city ? ` in ${p.city}` : ""}. ` +
      `${p.targets.calls_per_day[0]} to ${p.targets.calls_per_day[1]} calls a day, demo first. ` +
      "Jackson never calls, texts, emails or charges anyone."));
    // the stop rule, as progress
    const day = p.day ? Math.min(p.day, p.targets.days) : 0;
    c.appendChild(bar("Days", day, p.targets.days));
    c.appendChild(bar("Calls", p.numbers.total.calls, p.targets.stop_calls));
    c.appendChild(el("p", `pl-stop${p.state === "stop rule" ? " hit" : ""}`, `Stop rule: ${p.stop}`));
    c.appendChild(el("p", "meta", `Success: ${p.success}`));
    // the tracker
    const k = el("div", "kpi44 pl-kpi");
    p.fields.forEach((f) => {
      const t = el("div", "kpi"); t.dataset.kpi = f.key;
      t.appendChild(el("span", "v", String(p.numbers.total[f.key])));
      t.appendChild(el("span", "k", `${f.label} (today ${p.numbers.today[f.key]})`));
      const plus = el("button", "pl-plus", "+1");
      plus.setAttribute("aria-label", `add one to ${f.label}`);
      plus.addEventListener("click", async () => {
        try { await api("/app/pilot/log", { method: "POST", body: JSON.stringify({ field: f.key }) }); reload(); }
        catch (e) { window.toast44(`Couldn't save: ${e.message}`, "err"); }
      });
      t.appendChild(plus);
      k.appendChild(t);
    });
    const rev = el("div", "kpi"); rev.dataset.kpi = "revenue";
    rev.appendChild(el("span", "v", p.numbers.revenue));
    rev.appendChild(el("span", "k", "revenue (real payments only)"));
    k.appendChild(rev);
    c.appendChild(k);
    // setup + start
    const set = el("div", "pl-set");
    const city = document.createElement("input");
    city.id = "pl-city"; city.placeholder = "Pilot city, e.g. Tampa, FL"; city.value = p.city || "";
    const niche = document.createElement("input");
    niche.id = "pl-niche"; niche.value = p.niche;
    niche.setAttribute("aria-label", "niche");
    city.setAttribute("aria-label", "city");
    const save = el("button", "btn44 ghost pl-save", "Save city and niche");
    save.addEventListener("click", async () => {
      try {
        await api("/app/pilot/setup", { method: "POST", body: JSON.stringify({ city: city.value, niche: niche.value }) });
        window.toast44("Saved."); reload();
      } catch (e) { window.toast44(`Couldn't save: ${e.message}`, "err"); }
    });
    set.appendChild(city); set.appendChild(niche); set.appendChild(save);
    c.appendChild(set);
    if (p.niche_why) c.appendChild(el("p", "meta", `Why this niche: ${p.niche_why}`));
    const row = el("div", "pv-row");
    const find = el("button", "btn44 ghost pl-find", "Find leads (public listings)");
    find.addEventListener("click", async () => {
      try {
        const r = await api("/app/pilot/leads/find", { method: "POST",
          body: JSON.stringify({ idempotency_key: `${Date.now()}-pilot` }) });
        window.toast44(r.message);
      } catch (e) { window.toast44(`Can't search yet: ${e.message}`, "err"); }
    });
    row.appendChild(find);
    if (!p.started) {
      const go = el("button", "btn44 pl-start", "Start the 14 days");
      go.addEventListener("click", async () => {
        if (!(await window.ask44("Start the pilot today?", "Day 1 is today. Press it on the day you make the first call.", { ok: "Start" }))) return;
        try { await api("/app/pilot/start", { method: "POST", body: "{}" }); window.toast44("Pilot started: day 1."); reload(); }
        catch (e) { window.toast44(`Couldn't start: ${e.message}`, "err"); }
      });
      row.appendChild(go);
    }
    const dl = el("button", "btn44 ghost pl-script-dl", "Download the script");
    dl.addEventListener("click", async () => {
      try {
        const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/app/pilot/script.md`,
          { headers: { Authorization: `Bearer ${await bearer()}` } });
        if (!r.ok) throw new Error(String(r.status));
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([await r.text()], { type: "text/markdown" }));
        a.download = "steady-ventures-call-script.md";
        document.body.appendChild(a); a.click(); a.remove();
      } catch (e) { window.toast44(`Couldn't download: ${e.message}`, "err"); }
    });
    row.appendChild(dl);
    c.appendChild(row);
    // details: warm lead, leads, script, demo checklist
    const more = el("div", "pl-more");
    c.appendChild(more);
    api("/app/pilot").then((full) => {
      if (full.warm.length) {
        const w = el("details", "pl-warm"); w.open = true;
        w.appendChild(el("summary", "", `Warm lead${full.warm.length > 1 ? "s" : ""} (${full.warm.length})`));
        const ul = el("ul", "pl-leads");
        full.warm.forEach((x) => {
          const li = leadRow({ id: x.id, name: x.name, warm: true, stage: x.status, why: [],
            do_not_call: false, category: "", address: "", phone: "", rating: null }, reload);
          li.querySelector(".meta").textContent = x.note;
          li.querySelector(".pl-demo").remove();
          ul.appendChild(li);
        });
        w.appendChild(ul); more.appendChild(w);
      }
      const l = el("details", "pl-list");
      l.appendChild(el("summary", "", `Lead list (${full.leads.length}, best first)`));
      if (!full.leads.length) {
        l.appendChild(el("p", "quiet", p.city ? "No leads yet. Press Find leads: it asks for your yes on the cost first."
          : "No leads yet. Save the city, then press Find leads."));
      } else {
        const ul = el("ul", "pl-leads");
        full.leads.slice(0, 40).forEach((x) => ul.appendChild(leadRow(x, reload)));
        l.appendChild(ul);
        if (full.leads.length > 40) l.appendChild(el("p", "meta", `Showing the top 40 of ${full.leads.length}.`));
      }
      more.appendChild(l);
      const s = full.script;
      const sc = el("details", "pl-script");
      sc.appendChild(el("summary", "", "The one-page call script and objections"));
      s.rules.forEach((r) => sc.appendChild(el("p", "meta", `• ${r}`)));
      [["Open", s.opener], ["Problem", s.problem], ["Pitch", s.pitch], ["Demo", s.demo],
        ["Close", s.close], ["Voicemail", s.voicemail]].forEach(([k, v]) => {
        const p2 = el("p", ""); p2.appendChild(el("b", "", `${k}: `)); p2.appendChild(document.createTextNode(v));
        sc.appendChild(p2);
      });
      sc.appendChild(el("h4", "", "Objections"));
      const ob = el("ul", "plan-list");
      s.objections.forEach((o) => {
        const li = el("li", ""); li.appendChild(el("b", "", `"${o.they}" `));
        li.appendChild(document.createTextNode(o.you)); ob.appendChild(li);
      });
      sc.appendChild(ob);
      more.appendChild(sc);
      const dc = el("details", "pl-checklist");
      dc.appendChild(el("summary", "", "Demo builder checklist"));
      const ol = el("ol", "plan-list");
      full.demo_checklist.forEach((x) => ol.appendChild(el("li", "", x)));
      dc.appendChild(ol);
      more.appendChild(dc);
    }).catch((e) => more.appendChild(el("p", "quiet", `Couldn't load the lead list: ${e.message}`)));
    return c;
  };
})();
