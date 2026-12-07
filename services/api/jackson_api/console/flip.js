// ADR-186: the Flip Deal Desk on Home. Steady and Akeem type a property's numbers (their
// own estimates); Jackson shows the max offer two ways, the costs, profit, ROI and the
// investor's projected return, and flags thin deals. Nothing is offered, sent or bought.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const $$ = (n) => "$" + Math.round(n).toLocaleString("en-US");
  const FIELDS = [
    ["address", "Property address", "text", true],
    ["asking_price", "Asking price ($)", "num", true],
    ["offer_price", "Your offer ($, blank = asking)", "num"],
    ["arv", "ARV: after-repair value ($)", "num", true],
    ["rehab", "Rehab estimate ($)", "num", true],
    ["closing_buy", "Buying closing costs ($, incl. your transfer tax share)", "num"],
    ["holding_monthly", "Holding per month ($: taxes, insurance, utilities)", "num"],
    ["months", "Timeline (months, buy to sale)", "num"],
    ["selling_pct", "Selling costs (% of ARV: agent + seller closing)", "num"],
    ["extra_costs", "Other costs ($)", "num"],
    ["target_profit", "Your target profit ($, blank = 15% of ARV)", "num"],
    ["investor_capital", "Investor's money in ($, blank = price + closing + rehab + holding)", "num"],
    ["investor_split_pct", "Investor's share of profit (%)", "num", false, "split"],
    ["investor_rate_pct", "Investor's interest (% a year)", "num", false, "interest"],
    ["investor_points_pct", "Investor's points (%)", "num", false, "interest"],
    ["investor_min_return_pct", "Investor's minimum return (%, optional)", "num"],
    ["source", "Where Akeem found it (optional)", "text"],
  ];

  function form() {
    const f = el("div", "fl-form");
    const inputs = {};
    const terms = document.createElement("select");
    terms.className = "fl-terms";
    terms.setAttribute("aria-label", "Investor terms");
    [["split", "Investor gets a share of the profit"], ["interest", "Investor gets interest + points"]]
      .forEach(([v, t]) => { const o = document.createElement("option"); o.value = v; o.textContent = t; terms.appendChild(o); });
    FIELDS.forEach(([k, label, kind, req, only]) => {
      const w = el("label", `fl-f fl-${k}`);
      w.appendChild(el("span", "fl-l", label + (req ? " *" : "")));
      const i = document.createElement("input");
      i.type = "text"; i.name = k;
      if (kind === "num") i.inputMode = "decimal";
      i.maxLength = 200;
      w.appendChild(i);
      if (only) w.dataset.only = only;
      inputs[k] = i;
      f.appendChild(w);
      if (k === "investor_capital") f.appendChild(terms);
    });
    const scope = document.createElement("textarea");
    scope.className = "fl-scope"; scope.placeholder = "Rehab scope (roof, kitchen, 2 baths, HVAC…)";
    scope.setAttribute("aria-label", "Rehab scope"); scope.maxLength = 2000;
    f.appendChild(scope);
    const repay = document.createElement("textarea");
    repay.className = "fl-repay"; repay.placeholder = "How she gets repaid (blank = her money back, then her share, from the sale at closing)";
    repay.setAttribute("aria-label", "Repayment arrangement"); repay.maxLength = 1000;
    f.appendChild(repay);
    const sync = () => f.querySelectorAll("[data-only]").forEach((x) => { x.hidden = x.dataset.only !== terms.value; });
    terms.addEventListener("change", sync); sync();
    const read = () => {
      const b = { investor_terms: terms.value, rehab_scope: scope.value, repayment: repay.value };
      Object.entries(inputs).forEach(([k, i]) => { if (i.value.trim() !== "") b[k] = i.value.trim(); });
      return b;
    };
    const load = (d) => {
      Object.entries(inputs).forEach(([k, i]) => { i.value = d[k] == null ? "" : String(d[k]); });
      terms.value = d.investor_terms || "split"; scope.value = d.rehab_scope || ""; repay.value = d.repayment || ""; sync();
    };
    // fill only blank fields: what Steady typed always wins
    const fill = (d) => Object.entries(d).forEach(([k, v]) => { if (inputs[k] && inputs[k].value.trim() === "") inputs[k].value = String(v); });
    return { node: f, read, load, fill };
  }

  function result(a) {
    const r = el("div", `fl-result v-${a.verdict.replace(/ /g, "-")}`);
    r.appendChild(el("p", "fl-verdict", `On your estimates: ${a.verdict.toUpperCase()}`));
    const k = el("div", "kpi44");
    [["Max offer, 70% rule", $$(a.mao_70)], ["Max offer, profit-first", $$(a.mao_profit_first)],
      ["Projected profit", $$(a.profit)], ["ROI on cash in", a.roi_pct == null ? "–" : `${a.roi_pct}%`],
      ["Investor return", a.investor.return_pct == null ? "–" : `${a.investor.return_pct}%`],
      ["Investor, a year", a.investor.annualized_pct == null ? "–" : `${a.investor.annualized_pct}%`],
      ["Total cost", $$(a.total_cost)], ["Margin of ARV", `${a.margin_pct}%`]].forEach(([l, v]) => {
      const x = el("div", "kpi"); x.appendChild(el("span", "v", v)); x.appendChild(el("span", "k", l)); k.appendChild(x);
    });
    r.appendChild(k);
    const c = a.costs;
    r.appendChild(el("p", "meta", `Costs: price ${$$(c.purchase)} (${a.price_is}) + closing ${$$(c.closing_buy)} + rehab ${$$(c.rehab)} + holding ${$$(c.holding)} + selling ${$$(c.selling)} + other ${$$(c.extra)}${c.financing ? ` + investor interest/points ${$$(c.financing)}` : ""}. Target profit ${$$(a.target_profit)} (${a.target_is}).`));
    r.appendChild(el("p", "meta", `Investor puts in ${$$(a.investor.capital)} and projects ${$$(a.investor.profit)}; your side projects ${$$(a.team_profit)}. ${a.investor.loss_note}`));
    if (a.flags.length) {
      const ul = el("ul", "fl-flags");
      a.flags.forEach((t) => ul.appendChild(el("li", "", t)));
      r.appendChild(ul);
    }
    r.appendChild(el("p", "meta fl-est", `${a.inputs_are}: every number above comes from what you typed. ${a.not_advice}`));
    return r;
  }

  function dealRow(d, onLoad, onDelete) {
    const a = d.analysis;
    const li = el("li", `fl-deal v-${a.verdict.replace(/ /g, "-")}`);
    li.dataset.deal = d.id;
    li.appendChild(el("b", "", d.inputs.address));
    li.appendChild(el("p", "meta", `${a.verdict} · profit ${$$(a.profit)} · investor ${a.investor.return_pct == null ? "–" : a.investor.return_pct + "%"} · ${a.flags.length} flag(s)`));
    const row = el("div", "pv-row");
    const open = el("button", "btn44 ghost fl-open", "Open");
    open.addEventListener("click", () => onLoad(d));
    // ADR-187: the one-page investor memo (a draft you send her yourself)
    const memo = el("button", "btn44 ghost fl-memo-dl", "Download memo");
    memo.addEventListener("click", () => window.flipDownload(`/app/flip/deals/${d.id}/memo.md`, `deal-memo-${d.id}-DRAFT.md`));
    const mp = el("button", "btn44 ghost fl-memo-pv", "Memo to Preview");
    mp.addEventListener("click", async () => {
      try {
        const r = await api(`/app/flip/deals/${d.id}/memo`, { method: "POST", body: "{}" });
        window.toast44(r.message);
      } catch (e) { window.toast44(`Couldn't prepare: ${e.message}`, "err"); }
    });
    const del = el("button", "btn44 ghost fl-del", "Remove");
    del.addEventListener("click", () => onDelete(d));
    row.appendChild(open); row.appendChild(memo); row.appendChild(mp); row.appendChild(del);
    li.appendChild(row);
    return li;
  }

  // ADR-190: address first. Jackson proposes ARV (from sold comps it found, with links),
  // a rehab range by scope and a timeline; every number lands in the form, editable.
  function lookup(f, onFill) {
    const box = el("div", "fl-lookup");
    box.appendChild(el("h4", "", "Start from the address"));
    const row = el("div", "fl-lk-row");
    const addr = document.createElement("input");
    addr.type = "text"; addr.className = "fl-lk-addr"; addr.maxLength = 200;
    addr.placeholder = "Street, city, PA ZIP"; addr.setAttribute("aria-label", "Property address to look up");
    const sqft = document.createElement("input");
    sqft.type = "text"; sqft.className = "fl-lk-sqft"; sqft.inputMode = "decimal"; sqft.maxLength = 8;
    sqft.placeholder = "Sqft (optional)"; sqft.setAttribute("aria-label", "Living area in square feet");
    const scope = document.createElement("select");
    scope.className = "fl-lk-scope"; scope.setAttribute("aria-label", "Rehab scope");
    [["cosmetic", "Cosmetic rehab"], ["mid", "Mid rehab"], ["heavy", "Heavy rehab"]].forEach(([v, t]) => {
      const o = document.createElement("option"); o.value = v; o.textContent = t; scope.appendChild(o);
    });
    scope.value = "mid";
    const rates = ["low", "base", "high"].map((k) => {
      const i = document.createElement("input");
      i.type = "text"; i.inputMode = "decimal"; i.maxLength = 6; i.className = `fl-lk-rate fl-lk-${k}`;
      i.placeholder = `$/sqft ${k}`; i.setAttribute("aria-label", `Rehab dollars per sqft, ${k}`);
      return i;
    });
    const go = el("button", "btn44 fl-lk-go", "Look it up");
    const county = document.createElement("select");
    county.className = "fl-lk-county"; county.setAttribute("aria-label", "County");
    const o0 = document.createElement("option"); o0.value = ""; o0.textContent = "County (auto)"; county.appendChild(o0);
    const tax = document.createElement("input");
    tax.type = "text"; tax.className = "fl-lk-tax"; tax.inputMode = "decimal"; tax.maxLength = 9;
    tax.placeholder = "Annual property tax ($)"; tax.setAttribute("aria-label", "Annual property tax");
    const rtt = document.createElement("input");
    rtt.type = "text"; rtt.className = "fl-lk-rtt"; rtt.inputMode = "decimal"; rtt.maxLength = 6;
    rtt.placeholder = "Local transfer tax %"; rtt.setAttribute("aria-label", "Local transfer tax percent");
    [addr, sqft, scope, county, tax, rtt].forEach((x) => row.appendChild(x));
    box.appendChild(row);
    const rr = el("div", "fl-lk-row fl-lk-rates");
    rr.appendChild(el("span", "meta", "Rehab $/sqft (blank = defaults):"));
    rates.forEach((x) => rr.appendChild(x));
    rr.appendChild(go);
    box.appendChild(rr);
    const res = el("div", "fl-lk-out");
    box.appendChild(res);
    go.addEventListener("click", async () => {
      const body = { ...f.read(), address: addr.value.trim(), scope: scope.value };
      if (sqft.value.trim()) body.sqft = sqft.value.trim();
      if (county.value) body.county = county.value;
      if (tax.value.trim()) body.annual_tax = tax.value.trim();
      if (rtt.value.trim()) body.local_transfer_tax_pct = rtt.value.trim();
      if (rates.some((i) => i.value.trim())) body.per_sqft = { low: rates[0].value.trim(), base: rates[1].value.trim(), high: rates[2].value.trim() };
      go.disabled = true; go.textContent = "Looking…";
      try {
        const r = await api("/app/flip/research", { method: "POST", body: JSON.stringify(body) });
        if (county.options.length === 1) r.counties.forEach((c) => { const o = document.createElement("option"); o.value = c; o.textContent = c; county.appendChild(o); });
        if (r.pa.county) county.value = r.pa.county;
        res.textContent = ""; res.appendChild(research(r));
        onFill(r);
      } catch (e) { window.toast44(`Couldn't look it up: ${e.message}`, "err"); }
      finally { go.disabled = false; go.textContent = "Look it up"; }
    });
    return box;
  }

  function table(head, rows, cls) {
    const t = el("table", `fl-t ${cls || ""}`);
    const tr = el("tr");
    head.forEach((h) => tr.appendChild(el("th", "", h)));
    t.appendChild(tr);
    rows.forEach((r) => {
      const x = el("tr");
      r.forEach((v) => { const td = el("td"); if (v instanceof Node) td.appendChild(v); else td.textContent = v; x.appendChild(td); });
      t.appendChild(x);
    });
    const w = el("div", "fl-tw"); w.appendChild(t); return w;
  }

  function research(r) {
    const d = el("div", "fl-research");
    d.appendChild(el("p", "fl-label", r.label.toUpperCase()));
    const c = r.comps;
    if (c.comps.length) {
      d.appendChild(el("p", "meta", `${c.comps.length} sold comp(s) found in ${c.source}${c.subject ? `; subject ${c.subject.address}, ${c.subject.sqft} sqft` : ""}. Open each record to check it.`));
      d.appendChild(table(["Address", "Sold", "Date", "Sqft", "$/sqft"], c.comps.map((x) => {
        const a = el("a", "", x.address); a.href = x.link; a.target = "_blank"; a.rel = "noopener";
        return [a, $$(x.sale_price), x.sale_date, String(x.sqft), $$(x.per_sqft)];
      }), "fl-comps"));
    }
    if (c.note) d.appendChild(el("p", "fl-nocomps", c.note));
    if (r.arv) d.appendChild(el("p", "", `ARV range: ${$$(r.arv.low)} / ${$$(r.arv.base)} / ${$$(r.arv.high)} (low / base / high, from the comps' $/sqft ${$$(r.arv.per_sqft.low)}–${$$(r.arv.per_sqft.high)} × ${r.sqft} sqft).`));
    if (r.rehab) {
      d.appendChild(el("p", "", `Rehab, ${r.rehab.label}: ${$$(r.rehab.low)} / ${$$(r.rehab.base)} / ${$$(r.rehab.high)} at $${r.rehab.per_sqft.low}/$${r.rehab.per_sqft.base}/$${r.rehab.per_sqft.high} per sqft (assumptions you can change above).`));
      d.appendChild(table(["Line item (base)", "Share", "$"], r.rehab.items.map((i) => [i.item, `${Math.round(i.share * 100)}%`, $$(i.base)]), "fl-items"));
    } else if (r.rehab_note) d.appendChild(el("p", "meta", r.rehab_note));
    d.appendChild(el("p", "", `Timeline: ${r.months.low} / ${r.months.base} / ${r.months.high} months for this scope.`));
    const pa = r.pa;
    d.appendChild(el("p", "fl-pa-h", `Pennsylvania${pa.county ? `, ${pa.county} County` : ""}: closing ${pa.closing_buy_pct}%${pa.closing_buy ? ` (${$$(pa.closing_buy)})` : ""}, selling ${pa.selling_pct}%, holding ${$$(pa.holding_monthly)}/month.`));
    const pul = el("ul", "fl-pa-why");
    pa.why.forEach((t) => pul.appendChild(el("li", "meta", t)));
    d.appendChild(pul);
    d.appendChild(el("p", "meta", pa.label));
    const cases = r.cases || {};
    if (Object.keys(cases).length) {
      d.appendChild(table(["Case", "Max offer 70%", "Profit", "ROI", "Investor return"], ["low", "base", "high"].filter((k) => cases[k]).map((k) => {
        const a = cases[k];
        if (a.error) return [k, "–", a.error, "–", "–"];
        return [k, $$(a.mao_70), $$(a.profit), a.roi_pct == null ? "–" : `${a.roi_pct}%`, a.investor.return_pct == null ? "–" : `${a.investor.return_pct}%`];
      }), "fl-cases"));
      d.appendChild(el("p", "meta", r.cases_note));
    } else if (Object.keys(r.mao_70 || {}).length) {
      d.appendChild(table(["Case", "ARV", "Rehab", "Max offer 70%"], ["low", "base", "high"].filter((k) => r.mao_70[k]).map((k) => [k, $$(r.mao_70[k].arv), $$(r.mao_70[k].rehab), $$(r.mao_70[k].mao_70)]), "fl-cases"));
      d.appendChild(el("p", "meta", "Type the asking price to see profit, ROI and the investor's return for each case."));
    }
    d.appendChild(el("p", "meta", "The base numbers are filled into the form below. Change any of them; Run the numbers uses what's in the form."));
    return d;
  }

  window.flipDownload = async function (path, name) {
    try {
      const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}${path}`,
        { headers: { Authorization: `Bearer ${await bearer()}` } });
      if (!r.ok) throw new Error(String(r.status));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([await r.text()], { type: "text/markdown" }));
      a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      window.toast44("Downloaded. It's a draft; nothing was sent.");
    } catch (e) { window.toast44(`Couldn't download: ${e.message}`, "err"); }
  };

  window.flipCard = function () {
    const c = el("section", "c44 fl186");
    c.id = "flip186";
    c.appendChild(el("h3", "", "FLIP DEAL DESK (PENNSYLVANIA)"));
    c.appendChild(el("p", "meta", "Type a property's numbers: your estimates, never Jackson's. Jackson runs the max offer (70% rule and profit-first), costs, profit, ROI and the investor's projected return, and flags thin deals. Nothing is offered, sent or bought."));
    const f = form();
    let editing = null;
    c.appendChild(lookup(f, (r) => {
      const fill = { address: r.address };
      Object.entries(r.prefill).forEach(([k, v]) => { if (v != null) fill[k] = v; });
      f.fill(fill);
    }));
    c.appendChild(f.node);
    const out = el("div", "fl-out");
    const row = el("div", "pv-row");
    const run = el("button", "btn44 fl-run", "Run the numbers");
    const save = el("button", "btn44 ghost fl-save", "Save deal");
    row.appendChild(run); row.appendChild(save);
    c.appendChild(row);
    c.appendChild(out);
    c.appendChild(el("h4", "", "Saved deals"));
    const list = el("ol", "fl-deals");
    c.appendChild(list);
    const pa = el("p", "meta fl-pa", "");
    c.appendChild(pa);

    const reload = () => api("/app/flip/deals").then((r) => {
      list.textContent = "";
      pa.textContent = r.pa_note;
      if (!r.deals.length) list.appendChild(el("li", "meta", "No deals saved yet."));
      r.deals.slice().reverse().forEach((d) => list.appendChild(dealRow(d, (x) => {
        editing = x.id; f.load(x.inputs); out.textContent = ""; out.appendChild(result(x.analysis));
        save.textContent = "Save changes";
        c.scrollIntoView({ block: "start" });
      }, async (x) => {
        try { await api(`/app/flip/deals/${x.id}`, { method: "DELETE" }); window.toast44("Removed."); reload(); } catch (e) { window.toast44(`Couldn't remove: ${e.message}`, "err"); }
      })));
    }).catch((e) => { list.textContent = `Couldn't load deals: ${e.message}`; });

    run.addEventListener("click", async () => {
      try {
        const a = await api("/app/flip/analyze", { method: "POST", body: JSON.stringify(f.read()) });
        out.textContent = ""; out.appendChild(result(a));
      } catch (e) { window.toast44(`Check the numbers: ${e.message}`, "err"); }
    });
    save.addEventListener("click", async () => {
      try {
        const d = editing
          ? await api(`/app/flip/deals/${editing}`, { method: "PUT", body: JSON.stringify(f.read()) })
          : await api("/app/flip/deals", { method: "POST", body: JSON.stringify(f.read()) });
        editing = d.id; save.textContent = "Save changes";
        out.textContent = ""; out.appendChild(result(d.analysis));
        window.toast44("Deal saved. Nothing was offered or sent.");
        reload();
      } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
    });
    reload();
    return c;
  };
})();
