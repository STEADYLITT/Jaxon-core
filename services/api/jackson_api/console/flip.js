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
    const sync = () => f.querySelectorAll("[data-only]").forEach((x) => { x.hidden = x.dataset.only !== terms.value; });
    terms.addEventListener("change", sync); sync();
    const read = () => {
      const b = { investor_terms: terms.value, rehab_scope: scope.value };
      Object.entries(inputs).forEach(([k, i]) => { if (i.value.trim() !== "") b[k] = i.value.trim(); });
      return b;
    };
    const load = (d) => {
      Object.entries(inputs).forEach(([k, i]) => { i.value = d[k] == null ? "" : String(d[k]); });
      terms.value = d.investor_terms || "split"; scope.value = d.rehab_scope || ""; sync();
    };
    return { node: f, read, load };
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
    const del = el("button", "btn44 ghost fl-del", "Remove");
    del.addEventListener("click", () => onDelete(d));
    row.appendChild(open); row.appendChild(del);
    li.appendChild(row);
    return li;
  }

  window.flipCard = function () {
    const c = el("section", "c44 fl186");
    c.id = "flip186";
    c.appendChild(el("h3", "", "FLIP DEAL DESK (PENNSYLVANIA)"));
    c.appendChild(el("p", "meta", "Type a property's numbers: your estimates, never Jackson's. Jackson runs the max offer (70% rule and profit-first), costs, profit, ROI and the investor's projected return, and flags thin deals. Nothing is offered, sent or bought."));
    const f = form();
    let editing = null;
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
