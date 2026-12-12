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
    ["closing_buy", "Purchase closing costs ($, incl. your transfer tax share)", "num"],
    ["holding_monthly", "Holding per month ($: taxes, insurance, utilities)", "num"],
    ["months", "Timeline (months, buy to sale)", "num"],
    ["selling_pct", "Selling costs (% of ARV: agent + seller closing)", "num"],
    ["extra_costs", "Other costs ($)", "num"],
    ["target_profit", "Your target profit ($, blank = 15% of ARV)", "num"],
    ["investor_capital", "Investor's money in ($, blank = price + purchase closing costs + rehab + holding)", "num"],
    ["investor_split_pct", "Investor's share of profit (%)", "num", false, "split"],
    ["investor_rate_pct", "Investor's interest (% a year)", "num", false, "interest"],
    ["investor_points_pct", "Investor's points (%)", "num", false, "interest"],
    ["investor_min_return_pct", "Investor's minimum return (%, optional)", "num"],
    ["deal_source", "Where the deal came from", [["jackson", "Found by Jackson"], ["akeem", "Brought by Akeem"], ["manual", "Entered by hand"], ["other", "Other"]]],
    ["source", "Where Akeem found it (optional)", "text"],
    ["assignment_fee", "Assignment fee ($, only when Akeem wholesales it to another buyer)", "num"],
    ["property_type", "Property type (sfh, multi, condo, land; optional)", "text"],
    ["county", "County (optional; for your buy box)", "text"],
  ];

  // ADR-207/213: fixed-return funding. She funds F (price line + the Jackson sourcing service fee, two lines)
  // into escrow and is paid F x (1 + r) at the sale closing whatever the price. Blank = Steady's defaults.
  const WF = [
    ["fee", "Jackson sourcing service fee ($, blank = from the schedule)"],
    ["return_pct", "Her fixed return r (%, blank = tier default)"],
    ["buffer", "Buffer for overruns ($, inside what she funds)"],
    ["days", "Timeline (days, blank = 60)"],
    ["scope", "Rehab scope", [["mid", "Mid (kitchen, baths, floors)"], ["cosmetic", "Cosmetic"], ["heavy", "Heavy"]]],
    ["commission_pct", "Agent commission on the sale (%, blank = 5)"],
    ["transfer_tax_pct", "Seller's PA transfer tax (%, blank = 1)"],
    ["closing_sell", "Sale closing costs, other ($, blank = 1,500)"],
    ["taxes_annual", "Property taxes ($ a year)"],
    ["insurance_annual", "Insurance ($ a year)"],
    ["utilities_monthly", "Utilities ($ a month)"],
    ["costs_paid_by", "Selling and holding costs are paid", [["sale", "From the sale, before team profit"], ["team", "By the team during the hold"], ["investor", "By her, funded up front"]]],
    ["overrun_pct", "Rehab overrun to test (%, blank = 15)"],
    ["min_team_profit", "Least the team should make ($, blank = your default)"],
  ];

  function form() {
    const f = el("div", "fl-form");
    const inputs = {};
    const terms = document.createElement("select");
    terms.className = "fl-terms";
    terms.setAttribute("aria-label", "Investor terms");
    [["flat", "Fixed-return funding (our structure: fee + F x (1 + r))"], ["split", "Investor gets a share of the profit"], ["interest", "Investor gets interest + points"]]
      .forEach(([v, t]) => { const o = document.createElement("option"); o.value = v; o.textContent = t; terms.appendChild(o); });
    FIELDS.forEach(([k, label, kind, req, only]) => {
      const w = el("label", `fl-f fl-${k}`);
      w.appendChild(el("span", "fl-l", label + (req ? " *" : "")));
      let i;
      if (Array.isArray(kind)) {
        i = document.createElement("select");
        kind.forEach(([v, t]) => { const o = document.createElement("option"); o.value = v; o.textContent = t; i.appendChild(o); });
      } else {
        i = document.createElement("input");
        i.type = "text";
        if (kind === "num") i.inputMode = "decimal";
        i.maxLength = 200;
      }
      i.name = k;
      w.appendChild(i);
      if (only) w.dataset.only = only;
      inputs[k] = i;
      f.appendChild(w);
      if (k === "investor_capital") f.appendChild(terms);
    });
    const wfIn = {};
    WF.forEach(([k, label, opts]) => {
      const w = el("label", `fl-f fl-wf-${k}`);
      w.dataset.only = "flat";
      w.appendChild(el("span", "fl-l", label));
      let i;
      if (opts) {
        i = document.createElement("select");
        opts.forEach(([v, t]) => { const o = document.createElement("option"); o.value = v; o.textContent = t; i.appendChild(o); });
      } else { i = document.createElement("input"); i.type = "text"; i.inputMode = "decimal"; i.maxLength = 20; }
      i.name = `wf_${k}`;
      w.appendChild(i);
      wfIn[k] = i;
      f.appendChild(w);
    });
    const scope = document.createElement("textarea");
    scope.className = "fl-scope"; scope.placeholder = "Rehab scope (roof, kitchen, 2 baths, HVAC…)";
    scope.setAttribute("aria-label", "Rehab scope"); scope.maxLength = 2000;
    f.appendChild(scope);
    const repay = document.createElement("textarea");
    repay.className = "fl-repay"; repay.placeholder = "How she gets repaid (blank = her money back, then her share, from the sale closing)";
    repay.setAttribute("aria-label", "Repayment arrangement"); repay.maxLength = 1000;
    f.appendChild(repay);
    const sync = () => f.querySelectorAll("[data-only]").forEach((x) => { x.hidden = x.dataset.only !== terms.value; });
    terms.addEventListener("change", sync); sync();
    const read = () => {
      const b = { investor_terms: terms.value, rehab_scope: scope.value, repayment: repay.value };
      Object.entries(inputs).forEach(([k, i]) => { if (i.value.trim() !== "") b[k] = i.value.trim(); });
      if (terms.value === "flat") {
        b.wf = {};
        Object.entries(wfIn).forEach(([k, i]) => { if (String(i.value).trim() !== "") b.wf[k] = String(i.value).trim(); });
      }
      return b;
    };
    const load = (d) => {
      Object.entries(inputs).forEach(([k, i]) => { i.value = d[k] == null ? (i.tagName === "SELECT" ? i.options[0].value : "") : String(d[k]); });
      const w = d.wf || {};
      Object.entries(wfIn).forEach(([k, i]) => { i.value = w[k] == null ? (i.tagName === "SELECT" ? i.options[0].value : "") : String(w[k]); });
      terms.value = d.investor_terms || "flat"; scope.value = d.rehab_scope || ""; repay.value = d.repayment || ""; sync();
    };
    // fill only blank fields: what Steady typed always wins
    const fill = (d) => Object.entries(d).forEach(([k, v]) => { if (inputs[k] && inputs[k].tagName !== "SELECT" && inputs[k].value.trim() === "") inputs[k].value = String(v); });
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
    if (a.waterfall) r.appendChild(wfPanel(a.waterfall));
    r.appendChild(el("p", "meta fl-est", `${a.inputs_are}: every number above comes from what you typed. ${a.not_advice}`));
    return r;
  }

  function wfPanel(w) {
    const p = el("div", "fl-wf");
    p.appendChild(el("h4", "", "Fixed-return funding (projected)"));
    p.appendChild(gateBox(w.gate));
    const k = el("div", "kpi44");
    [["funds", "She funds F", $$(w.funds_required)], ["price", "Price line", $$(w.price_line)], ["fee", "Fee line", $$(w.fee_off_top)],
      ["payout", "Her payout F x (1 + r)", $$(w.investor_payout)], ["margin", "Team margin (sale net - payout)", $$(w.team_margin)],
      ["team", "Team after costs (incl. fee)", $$(w.team_profit)],
      ["breakeven", "Her payout covered down to", $$(w.breakeven.her_payback)], ["zero", "Team breaks even at", $$(w.breakeven.team_zero)]].forEach(([key, l, v]) => {
      const x = el("div", "kpi"); x.dataset.k = key; x.appendChild(el("span", "v", v)); x.appendChild(el("span", "k", l)); k.appendChild(x);
    });
    p.appendChild(k);
    const f = w.fee, rt = w.return;
    p.appendChild(el("p", "meta", `Fee ${$$(f.amount)} (${f.is}${f.is === "suggested" ? `: ${f.suggested.why}` : ""}) = ${f.pct_of_funded}% of her money in${f.pct_of_spread == null ? "" : `, ${f.pct_of_spread}% of the ${$$(f.suggested.spread)} spread`}. ${f.schedule_label}.`));
    p.appendChild(el("p", "meta", `Her fixed return: ${rt.pct}% of F (${rt.is}${rt.is === "tier default" ? `: ${rt.tier.why}` : ""}) = ${$$(rt.usd)}, whatever the sale price; about ${rt.annualized_simple_pct}% a year simple over ${w.inputs.days} days${rt.very_high ? ` (above the ${rt.flag_pct}% flag)` : ""}.`));
    p.appendChild(el("p", "meta fl-lending", rt.lending_note));
    p.appendChild(el("p", "meta", `Costs: selling ${$$(w.costs.selling)}, holding ${$$(w.costs.holding)}, paid ${w.costs.paid_by_words}. Rehab ${w.overrun.pct}% over (+${$$(w.overrun.extra)}) is paid by ${w.overrun.who_pays}: team after costs ${$$(w.overrun.team_profit)}.`));
    if (w.warnings.length) { const ul = el("ul", "fl-flags"); w.warnings.forEach((t) => ul.appendChild(el("li", "", t))); p.appendChild(ul); }
    p.appendChild(el("p", "meta fl-note", f.note));
    const t = w.timeline;
    const tm = el("div", "fl-wf-time");
    tm.appendChild(el("b", "", t.fit));
    const ol = el("ul", "");
    t.stages.forEach((x) => ol.appendChild(el("li", "meta", `${x.stage}: ${x.days[0]}-${x.days[1]} days`)));
    ol.appendChild(el("li", "meta", `Planned: ${w.inputs.days} days (typical ${t.total[0]}-${t.total[1]})`));
    tm.appendChild(ol);
    tm.appendChild(el("p", "meta", t.warning));
    p.appendChild(tm);
    p.appendChild(el("h4", "", "If the sale comes in lower"));
    p.appendChild(table(["Drop", "Sale", "Her payout", "Team covers", "Team"], w.downside.map((x) => [`-${x.drop_pct}%`, $$(x.sale_price), $$(x.to_her + x.team_covers), $$(x.team_covers), $$(x.team)]), "fl-wf-down"));
    p.appendChild(el("p", "meta", w.guarantee));
    p.appendChild(el("h4", "", "Timeline sensitivity"));
    p.appendChild(table(["Days", "Holding", "Her % a year", "Team"], w.sensitivity.map((x) => [String(x.days), $$(x.holding), `${x.annualized_pct}%`, $$(x.team)]), "fl-wf-sens"));
    const sv = w.solver;
    const sd = el("details", "fl-wf-solver");
    sd.appendChild(el("summary", "", `Solver: highest return keeping the team at ${$$(sv.min_team_profit)} is ${sv.max_return_pct == null ? "n/a" : sv.max_return_pct + "%"}`));
    sd.appendChild(el("p", "meta", sv.max_return_why));
    sd.appendChild(table(["Fee \\ return"].concat(sv.returns.map((x) => `${x}%`)), sv.grid.map((row) => [$$(row.fee)].concat(row.cells.map((c) => $$(c.team)))), "fl-wf-grid"));
    sd.appendChild(el("p", "meta", sv.best ? `Best mix: ${$$(sv.best.fee)} fee + ${sv.best.return_pct}% return, team ${$$(sv.best.team)}. ${sv.best_why}` : sv.best_why));
    p.appendChild(sd);
    p.appendChild(el("p", "meta fl-est", w.projected));
    return p;
  }

  // ADR-213: the protected return gate. PROTECTED or BLOCKED; nothing in the UI overrides it.
  function gateBox(g) {
    const b = el("div", `fl-gate ${g.passed ? "pass" : "block"}`);
    b.appendChild(el("b", "fl-gate-status", g.status));
    b.appendChild(el("p", "meta fl-gate-words", g.words));
    b.appendChild(el("p", "meta fl-gate-max", g.max_fee_words));
    const u = g.inputs_used;
    b.appendChild(el("p", "meta fl-gate-inputs", `Worst case used: sale ${$$(g.worst_sale_price)} (ARV ${$$(u.arv)} less ${u.haircut_pct}%), sale closing costs ${$$(g.worst_selling)}, rehab ${u.overrun_pct}% over (${$$(g.worst_overrun)}, buffer pays ${$$(g.overrun_from_buffer)}), ${u.days} days of holding ${$$(g.worst_holding)}: net ${$$(g.worst_net)} against her ${$$(g.payout)} + ${$$(g.cushion_needed)} cushion.`));
    if (!g.passed) b.appendChild(el("p", "meta fl-note", "Change the inputs (price, return, fee or rehab) until it passes. It can't be presented, approved or sent to the portal until then."));
    return b;
  }

  // ADR-208: split, ledger, tax set-aside, refi-hold, agreement draft for one deal
  function moneyPanel(m, reload) {
    const p = el("div", "fl-money");
    p.appendChild(el("h4", "", `Money: ${m.address}`));
    const s = m.split;
    const k = el("div", "kpi44");
    [["investor", "Investor payout", s.investor], ["llc1", `Service company (fee payee)${s.payee ? `: ${s.payee}` : ""}`, s.llc1], ["llc2", "LLC 2 (rehab/sale)", s.llc2],
      ["steady", "Steady (both)", s.people.steady.total], ["akeem", "Akeem (both)", s.people.akeem.total]].forEach(([key, l, v]) => {
      const x = el("div", "kpi"); x.dataset.k = key; x.appendChild(el("span", "v", $$(v))); x.appendChild(el("span", "k", l)); k.appendChild(x);
    });
    p.appendChild(k);
    p.appendChild(el("p", s.agreed ? "meta" : "meta fl-note", s.agreed_words));
    p.appendChild(el("p", "meta fl-fee-what", s.path));
    p.appendChild(el("p", "meta fl-fee-terms", `${s.fee_name}: ${s.terms}`));
    p.appendChild(el("p", "meta fl-fee-lic", s.licensing_note));
    const num = (cls, ph, v) => { const i = document.createElement("input"); i.type = "text"; i.inputMode = "decimal"; i.className = cls; i.placeholder = ph; i.setAttribute("aria-label", ph); i.value = v == null ? "" : String(v); return i; };
    const o = m.settings.ownership;
    const g = el("div", "fl-bgrid");
    const o1 = num("fl-o1", "Service company: Steady %", o.llc1.steady), o2 = num("fl-o2", "LLC 2: Steady %", o.llc2.steady);
    [o1, o2].forEach((x) => g.appendChild(x));
    p.appendChild(el("p", "meta", "Ownership, Steady's %: the service company (fee payee), then LLC 2 (rehab/sale). Akeem gets the rest."));
    p.appendChild(g);
    // ADR-212: the fee's terms: who charges it, when it is earned, refund if no close
    const fs = m.settings.fee;
    const fg = el("div", "fl-bgrid fl-fee");
    const txt = (cls, ph, v) => { const i = document.createElement("input"); i.type = "text"; i.className = cls; i.placeholder = ph; i.setAttribute("aria-label", ph); i.value = v || ""; return i; };
    const payee = txt("fl-fee-payee", "Fee payee: your service company (e.g. Steady Ventures LLC)", fs.payee);
    const inv = txt("fl-fee-investor", "Investor entity (as it appears on the agreement)", m.settings.investor_entity);
    const ew = document.createElement("select"); ew.className = "fl-fee-earned"; ew.setAttribute("aria-label", "Fee earned when");
    const sel = (cls, label, opts, cur) => { const x = document.createElement("select"); x.className = cls; x.setAttribute("aria-label", label); opts.forEach(([v, l]) => { const o = document.createElement("option"); o.value = v; o.textContent = l; if (v === cur) o.selected = true; x.appendChild(o); }); return x; };
    [["purchase_closing", "Earned at purchase closing (default)"], ["approval", "Earned on investor approval + escrow"], ["analysis", "Earned on analysis delivered"]].forEach(([v, l]) => { const o2x = document.createElement("option"); o2x.value = v; o2x.textContent = l; if (v === fs.earned_when) o2x.selected = true; ew.appendChild(o2x); });
    const rp = sel("fl-fee-refund", "Refund policy if the purchase never closes", [["yes", "Refund the fee: yes"], ["no", "Refund the fee: no"], ["partial", "Refund the fee: partial %"]], fs.refund_policy);
    const rpct = num("fl-fee-refund-pct", "Partial refund %", fs.refund_pct);
    const ndf = num("fl-fee-nodeal", "Fee charged if no deal ($, default 0)", fs.no_deal_fee);
    const sec = sel("fl-security", "Security for her payout", [["mortgage", "Secured: recorded mortgage (recommended)"], ["unsecured", "Unsecured note"]], m.settings.security);
    [payee, inv, ew, rp, rpct, ndf, sec].forEach((x) => fg.appendChild(x));
    p.appendChild(el("p", "meta", "Fee terms (you fill these): who charges the fee, the investor's entity, when it is earned, the refund policy, a fee if no deal, and the security."));
    p.appendChild(fg);
    p.appendChild(el("p", "meta fl-refund-words", m.refund_policy));
    const ag = document.createElement("label"); ag.className = "fl-agree";
    const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!s.agreed; ag.appendChild(cb); ag.appendChild(document.createTextNode(" Everyone agreed to these splits (Steady records it)"));
    p.appendChild(ag);
    const put = async (body, msg) => { try { await api(`/app/flip/deals/${m.deal_id}/money`, { method: "PUT", body: JSON.stringify(body) }); window.toast44(msg); reload(); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); } };
    const sv = el("button", "btn44 ghost fl-money-save", "Save fee terms and split");
    sv.addEventListener("click", () => put({ ownership: { llc1: { steady: o1.value, akeem: 100 - Number(o1.value) }, llc2: { steady: o2.value, akeem: 100 - Number(o2.value) } }, fee: { payee: payee.value, earned_when: ew.value, refund_policy: rp.value, refund_pct: rpct.value, no_deal_fee: ndf.value }, security: sec.value, investor_entity: inv.value, split_agreed: cb.checked }, "Saved."));
    const r1 = el("div", "pv-row"); r1.appendChild(sv); p.appendChild(r1);
    // ADR-213: additional funds she must approve in the portal
    p.appendChild(el("h4", "", "Additional funds (she approves in the portal)"));
    if (m.capital_calls.length) p.appendChild(table(["Asked", "Amount", "Why", "Her answer"], m.capital_calls.map((c) => [String(c.requested_at || "").slice(0, 10), $$(c.amount), c.reason, c.status]), "fl-calls"));
    const cg = el("div", "fl-bgrid");
    const ca = num("fl-call-amount", "Amount ($)", ""), cr = txt("fl-call-reason", "Reason (what it pays for)", "");
    [ca, cr].forEach((x) => cg.appendChild(x));
    p.appendChild(cg);
    const cb2 = el("button", "btn44 ghost fl-call-add", "Ask her for additional funds");
    cb2.addEventListener("click", async () => { try { await api(`/app/flip/deals/${m.deal_id}/capital-calls`, { method: "POST", body: JSON.stringify({ amount: ca.value, reason: cr.value }) }); window.toast44("Asked. Nothing is added until she approves it in the portal."); reload(); } catch (e) { window.toast44(`Not asked: ${e.message}`, "err"); } });
    const rc = el("div", "pv-row"); rc.appendChild(cb2); p.appendChild(rc);
    // ADR-213: the documents list
    p.appendChild(el("h4", "", "Documents"));
    const dl = el("ul", "fl-docs");
    m.documents.forEach((x) => { const li = el("li", "meta"); const lab = document.createElement("label"); const c = document.createElement("input"); c.type = "checkbox"; c.checked = x.done; c.dataset.doc = x.key; lab.appendChild(c); lab.appendChild(document.createTextNode(` ${x.item}`)); li.appendChild(lab); li.title = x.why; dl.appendChild(li); });
    p.appendChild(dl);
    const ds = el("button", "btn44 ghost fl-docs-save", "Save documents");
    ds.addEventListener("click", () => put({ docs_done: Array.from(dl.querySelectorAll("input:checked")).map((c) => c.dataset.doc) }, "Saved."));
    const rd = el("div", "pv-row"); rd.appendChild(ds); p.appendChild(rd);
    // tax set-aside
    const t = m.tax;
    p.appendChild(el("h4", "", `Tax set-aside (ESTIMATE, ${t.rate_pct}%)`));
    p.appendChild(table(["Who", "Income", "Set aside", "Federal", "SE", "PA", "Local"], ["steady", "akeem"].map((w) => { const x = t.people[w]; return [w === "steady" ? "Steady" : "Akeem", $$(x.income), $$(x.set_aside), $$(x.parts.federal), $$(x.parts.self_employment), $$(x.parts.pa), $$(x.parts.local)]; }), "fl-tax"));
    p.appendChild(el("p", "meta", `${t.not_advice} ${t.s_corp_note} Transfer tax: about ${$$(t.transfer_tax.buy_side)} when you buy and ${$$(t.transfer_tax.sell_side)} when you sell.`));
    // refi-hold
    const r = m.refi;
    p.appendChild(el("h4", "", "Refi-hold instead of selling"));
    p.appendChild(el("p", "meta", `Pay her off at ${r.days} days: ${$$(r.payoff)} (${r.payoff_why}). Loan ${r.ltv_pct}% of ${$$(r.appraisal)} = ${$$(r.loan)}, closing ${$$(r.closing)}: ${r.cash_short ? `SHORT ${$$(r.cash_short)}` : `cash left ${$$(r.cash_left)}`}. ${r.monthly_payment == null ? "" : `Payment ${$$(r.monthly_payment)}/mo`}${r.cash_flow_monthly == null ? "" : `, cash flow ${$$(r.cash_flow_monthly)}/mo`}${r.need.length ? ` Needs: ${r.need.join(", ")}.` : ""}`));
    const rg = el("div", "fl-bgrid");
    const rf = { days: num("fl-r-days", "Days to refinance", m.settings.refi.days), ltv_pct: num("fl-r-ltv", "LTV %", m.settings.refi.ltv_pct), rate_pct: num("fl-r-rate", "Lender rate %", m.settings.refi.rate_pct), rent_monthly: num("fl-r-rent", "Rent $/mo", m.settings.refi.rent_monthly), taxes_ins_monthly: num("fl-r-ti", "Taxes + insurance $/mo", m.settings.refi.taxes_ins_monthly) };
    Object.values(rf).forEach((x) => rg.appendChild(x));
    p.appendChild(rg);
    const rb = el("button", "btn44 ghost fl-refi-save", "Run refi");
    rb.addEventListener("click", () => { const b = {}; Object.entries(rf).forEach(([kk, i]) => { b[kk] = i.value.trim(); }); put({ refi: b }, "Refi re-run."); });
    const r2 = el("div", "pv-row"); r2.appendChild(rb); p.appendChild(r2);
    p.appendChild(el("p", "meta", r.note));
    // ledger
    const lg = m.ledger;
    p.appendChild(el("h4", "", `Ledger: balance ${$$(lg.balance)}`));
    p.appendChild(el("p", "meta", `${lg.account}. ${lg.rule}`));
    const rows = lg.entries.map((e) => {
      const acts = el("span", "");
      if (e.status === "pending") { const c = el("button", "btn44 ghost fl-l-confirm", "Confirm (owner/admin)"); c.addEventListener("click", async () => { try { await api(`/app/flip/deals/${m.deal_id}/ledger/${e.id}/confirm`, { method: "POST", body: "{}" }); window.toast44("Confirmed against the escrow statement."); reload(); } catch (er) { window.toast44(`Not confirmed: ${er.message}`, "err"); } }); acts.appendChild(c); }
      const x = el("button", "btn44 ghost fl-l-rm", "Remove"); x.addEventListener("click", async () => { try { await api(`/app/flip/deals/${m.deal_id}/ledger/${e.id}`, { method: "DELETE" }); reload(); } catch (er) { window.toast44(`Couldn't remove: ${er.message}`, "err"); } }); acts.appendChild(x);
      const what = e.label + (e.status === "pending" ? " (PENDING: not counted)" : "") + (e.principal != null ? ` (principal ${$$(e.principal)} + return ${$$(e.return)})` : "");
      return [e.date, what, e.direction === "in" ? `+${$$(e.amount)}` : `-${$$(e.amount)}`, $$(e.balance), e.party, acts];
    });
    p.appendChild(table(["Date", "What", "Amount", "Balance", "Who", ""], rows, "fl-ledger"));
    p.appendChild(el("p", "meta fl-to-investor", `To her so far: principal ${$$(lg.to_investor.principal)}, return ${$$(lg.to_investor.return)} (paid ${$$(lg.to_investor.paid_out)}, rolled ${$$(lg.to_investor.rolled)}).`));
    const lgf = el("div", "fl-bgrid");
    const ld = document.createElement("input"); ld.type = "date"; ld.className = "fl-l-date"; ld.value = new Date().toISOString().slice(0, 10); ld.setAttribute("aria-label", "Date");
    const lk = document.createElement("select"); lk.className = "fl-l-kind"; lk.setAttribute("aria-label", "What");
    Object.entries(Object.assign({}, lg.kinds.in, lg.kinds.out)).forEach(([v, tx]) => { const op = document.createElement("option"); op.value = v; op.textContent = tx; lk.appendChild(op); });
    const la = num("fl-l-amount", "Amount ($)", ""), lp = document.createElement("input");
    lp.type = "text"; lp.className = "fl-l-party"; lp.placeholder = "Paid to / from"; lp.setAttribute("aria-label", "Paid to or from"); lp.maxLength = 120;
    const lpr = num("fl-l-principal", "Her principal ($, payout/rollover)", ""), lrt = num("fl-l-return", "Her return ($, payout/rollover)", "");
    const lin = txt("fl-l-into", "Rolled into deal (id)", "");
    const syncKind = () => { const sp = lg.split_kinds.includes(lk.value); la.hidden = sp; lpr.hidden = !sp; lrt.hidden = !sp; lin.hidden = lk.value !== "rolled_into_deal"; };
    lk.addEventListener("change", syncKind);
    [ld, lk, la, lpr, lrt, lin, lp].forEach((x) => lgf.appendChild(x));
    syncKind();
    p.appendChild(lgf);
    const lb = el("button", "btn44 ghost fl-l-add", "Add to ledger");
    lb.addEventListener("click", async () => { try { await api(`/app/flip/deals/${m.deal_id}/ledger`, { method: "POST", body: JSON.stringify({ date: ld.value, kind: lk.value, amount: la.value, principal: lpr.value, return: lrt.value, into_deal: lin.value, party: lp.value }) }); window.toast44(lg.confirm_kinds.includes(lk.value) ? "Added as PENDING: an owner or admin confirms it." : "Added."); reload(); } catch (e) { window.toast44(`Not added: ${e.message}`, "err"); } });
    const csv = el("button", "btn44 ghost fl-l-csv", "CSV for the CPA");
    csv.addEventListener("click", () => window.flipDownload(`/app/flip/deals/${m.deal_id}/ledger.csv`, `deal-ledger-${m.deal_id}.csv`));
    const agr = el("button", "btn44 ghost fl-agreement", "Investor agreement DRAFT");
    agr.addEventListener("click", () => window.flipDownload(`/app/flip/deals/${m.deal_id}/agreement.md`, `investor-agreement-${m.deal_id}-DRAFT.md`));
    const r3 = el("div", "pv-row"); [lb, csv, agr].forEach((x) => r3.appendChild(x)); p.appendChild(r3);
    return p;
  }

  // ADR-209: the investor portal: connected or MOCK, what is shared, money she reported
  function portalBox() {
    const b = el("details", "fl-portal");
    const sum = el("summary", "", "Investor portal");
    b.appendChild(sum);
    const body = el("div", "");
    b.appendChild(body);
    b.reload = () => api("/app/flip/portal").then((st) => {
      sum.textContent = `Investor portal · ${st.mode} · ${st.shared.length} shared · ${(st.ready || []).length} ready · ${st.waiting.length} waiting`;
      body.textContent = "";
      if (st.note) body.appendChild(el("p", "meta fl-note", st.note));
      body.appendChild(el("p", "meta", `The portal (a separate Base44 app) reads only deals you share, only her side of the numbers. Auth: ${st.auth}. Variables (names only): ${st.vars.join(", ")}.`));
      if (st.waiting.length) {
        body.appendChild(el("h4", "", "She says money landed: check the bank"));
        const ul = el("ul", "fl-landed");
        st.waiting.forEach((x) => {
          const li = el("li", "meta", `${x.address}: ${$$(x.amount)} on ${x.date}, ref ${x.reference}`);
          li.dataset.landed = x.id;
          [[true, "It's in the bank", "fl-landed-yes"], [false, "Not received", "fl-landed-no"]].forEach(([ok, t, cls]) => {
            const btn = el("button", `btn44 ghost ${cls}`, t);
            btn.addEventListener("click", async () => {
              try { await api(`/app/flip/deals/${x.deal_id}/landed/${x.id}`, { method: "POST", body: JSON.stringify({ received: ok }) }); window.toast44(ok ? "Confirmed: in the ledger as investor funding." : "Marked not received."); b.reload(); window.flipReload && window.flipReload(); } catch (e) { window.toast44(`Couldn't save: ${e.message}`, "err"); }
            });
            li.appendChild(btn);
          });
          ul.appendChild(li);
        });
        body.appendChild(ul);
      }
      // ADR-221: what could go to her next. Presenting is still your tap.
      if (st.ready && st.ready.length) {
        body.appendChild(el("h4", "", "Ready to present"));
        const ul = el("ul", "fl-ready");
        st.ready.forEach((x) => {
          const li = el("li", "meta", `${x.address}${x.verdict ? ` · ${x.verdict}` : ""}${x.profit != null ? `, profit ${$$(x.profit)}` : ""} `);
          li.dataset.deal = x.id;
          const btn = el("button", "btn44 ghost fl-present", "Present to investor");
          btn.addEventListener("click", async () => {
            try { await api(`/app/flip/deals/${x.id}/portal`, { method: "PUT", body: JSON.stringify({ share: true }) }); window.toast44("Presented: her portal can read her side of these numbers."); b.reload(); window.flipReload && window.flipReload(); } catch (e) { window.toast44(`Not presented: ${e.message}`, "err"); }
          });
          li.appendChild(btn);
          ul.appendChild(li);
        });
        body.appendChild(ul);
      }
      if (st.not_yet && st.not_yet.length) {
        body.appendChild(el("h4", "", "Not ready for her yet"));
        const ul = el("ul", "fl-notyet");
        st.not_yet.forEach((x) => ul.appendChild(el("li", "meta", `${x.address}: ${x.needs.join("; ")}`)));
        body.appendChild(ul);
      }
    }).catch((e) => { sum.textContent = `Investor portal: couldn't load (${e.message})`; });
    return b;
  }

  // ADR-207: Steady's defaults: fee schedule, return tiers, minimum team profit
  // ADR-211: the wholesaler's side of one deal: two price views, the buy box, other buyers
  function wholesalePanel(w) {
    const p = el("div", "fl-whs");
    p.appendChild(el("h4", "", `Wholesale: ${w.address}`));
    const two = el("div", "fl-whs-two");
    const side = (title, cls, rows) => {
      const b = el("div", `fl-whs-side ${cls}`);
      b.appendChild(el("h5", "", title));
      const t = el("dl", "");
      rows.forEach(([k, v, key]) => { const dt = el("dt", "", k); const dd = el("dd", "", v); if (key) dd.dataset.k = key; t.appendChild(dt); t.appendChild(dd); });
      b.appendChild(t);
      return b;
    };
    const ws = w.wholesaler, by = w.buyer;
    two.appendChild(side("Jackson view", "fl-whs-w", [["Contract price to the seller", $$(ws.contract_price), "contract"],
      [`Fee (${ws.fee_kind})`, $$(ws.fee), "fee"], ["Spread (ARV − contract − rehab)", $$(ws.spread), "spread"],
      ["Fee as % of spread", ws.fee_pct_of_spread == null ? "–" : `${ws.fee_pct_of_spread}%`, "share"]]));
    two.appendChild(side(`Buyer view (${w.buyer_1})`, "fl-whs-b", [["All-in incl. the fee", $$(by.all_in), "all_in"], ["ARV", $$(by.arv)], ["Rehab", $$(by.rehab)],
      ["Profit", $$(by.profit), "profit"], ["ROI", by.roi_pct == null ? "–" : `${by.roi_pct}%`, "roi"],
      ["Investor return", by.investor_return_pct == null ? "–" : `${by.investor_return_pct}%`]]));
    p.appendChild(two);
    if (w.thin) p.appendChild(el("p", "fl-note fl-whs-thin", "THIN FLIP: " + w.thin_why.join(" ")));
    const bb = w.buybox;
    p.appendChild(el("p", `meta fl-whs-fit ${bb.fits ? "ok" : "miss"}`, bb.note || (bb.fits ? `Fits your buy box: ${bb.fit.join("; ") || "no limits set"}` : `Misses your buy box: ${bb.miss.join("; ")}`)));
    const ob = w.other_buyers.filter((x) => x.fits);
    p.appendChild(el("p", "meta fl-whs-others", ob.length ? `Other buyers who fit: ${ob.map((x) => x.name).join(", ")}. If you pass, this deal can be assigned to them.` : "No other buyer on your list fits yet. Add cash buyers in the Wholesale section."));
    const ul = el("ul", "fl-whs-flags");
    w.flags.forEach((f) => ul.appendChild(el("li", "meta", f)));
    p.appendChild(ul);
    p.appendChild(el("p", "meta", w.assign_language));
    return p;
  }

  // ADR-211: Steady's BUY BOX (buyer #1: the investor LLC)
  function buyBox() {
    const d = el("details", "fl-buybox");
    d.appendChild(el("summary", "", "Your buy box (buyer #1: the investor LLC)"));
    const g = el("div", "fl-bgrid");
    const F = [["counties", "Counties (comma separated)"], ["price_min", "Contract price from ($)"], ["price_max", "Contract price up to ($)"], ["arv_min", "ARV from ($)"], ["arv_max", "ARV up to ($)"],
      ["max_rehab", "Most rehab ($)"], ["min_roi_pct", "Least ROI (%)"], ["types", "Types: sfh, multi, condo, land"]];
    const ins = {};
    F.forEach(([k, l]) => { const i = document.createElement("input"); i.type = "text"; i.className = `fl-bb-${k}`; i.placeholder = l; i.setAttribute("aria-label", l); ins[k] = i; g.appendChild(i); });
    d.appendChild(g);
    const fill = (v) => { F.forEach(([k]) => { const x = v[k]; ins[k].value = x == null ? "" : Array.isArray(x) ? x.join(", ") : String(x); }); };
    const b = el("button", "btn44 ghost fl-bb-save", "Save buy box");
    b.addEventListener("click", async () => {
      const body = {};
      F.forEach(([k]) => { body[k] = ins[k].value; });
      try { fill(await api("/app/flip/buybox", { method: "PUT", body: JSON.stringify(body) })); window.toast44("Buy box saved. Every deal is checked against it."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
    });
    const row = el("div", "pv-row"); row.appendChild(b); d.appendChild(row);
    d.appendChild(el("p", "meta", "Deals that miss your box can still go to other cash buyers on your list, so the fund is never the limit."));
    api("/app/flip/buybox").then(fill).catch(() => {});
    return d;
  }

  function wfSettings() {
    const d = el("details", "fl-wfs");
    d.appendChild(el("summary", "", "Fee schedule, return tiers and the protected return gate (Steady to set)"));
    const g = el("div", "fl-bgrid");
    const F = [["fee_pct_of_spread", "Fee % of spread"], ["fee_floor", "Fee floor ($)"], ["fee_cap", "Fee cap ($)"], ["min_team_profit", "Least team profit ($)"],
      ["cosmetic", "Return %: cosmetic"], ["mid", "Return %: mid"], ["heavy", "Return %: heavy"], ["per_extra_30_days", "+% per 30 days past 60"],
      ["gate_haircut_pct", "Gate: sale under ARV by (%)"], ["gate_overrun_pct", "Gate: rehab over by (%)"], ["gate_days", "Gate: worst-case days"], ["gate_cushion_pct", "Gate: cushion (% of F)"], ["annual_flag_pct", "Flag a return above (% a year)"]];
    const GATE = ["gate_haircut_pct", "gate_overrun_pct", "gate_days", "gate_cushion_pct", "annual_flag_pct"];
    const ins = {};
    F.forEach(([k, l]) => { const i = document.createElement("input"); i.type = "text"; i.inputMode = "decimal"; i.className = `fl-wfs-${k}`; i.placeholder = l; i.setAttribute("aria-label", l); ins[k] = i; g.appendChild(i); });
    d.appendChild(g);
    const fill = (v) => { const e = v.effective; ["fee_pct_of_spread", "fee_floor", "fee_cap", "min_team_profit"].forEach((k) => { ins[k].value = e[k]; }); ["cosmetic", "mid", "heavy"].forEach((k) => { ins[k].value = e.tiers.by_scope[k]; }); ins.per_extra_30_days.value = e.tiers.per_extra_30_days; GATE.forEach((k) => { ins[k].value = e[k]; }); };
    const b = el("button", "btn44 ghost fl-wfs-save", "Save defaults");
    b.addEventListener("click", async () => {
      try {
        const v = await api("/app/flip/waterfall/settings", { method: "PUT", body: JSON.stringify({
          fee_pct_of_spread: ins.fee_pct_of_spread.value, fee_floor: ins.fee_floor.value, fee_cap: ins.fee_cap.value, min_team_profit: ins.min_team_profit.value,
          ...Object.fromEntries(GATE.map((k) => [k, ins[k].value])),
          tiers: { by_scope: { cosmetic: ins.cosmetic.value, mid: ins.mid.value, heavy: ins.heavy.value }, per_extra_30_days: ins.per_extra_30_days.value } }) });
        fill(v); window.toast44("Saved. New and re-saved deals use these.");
      } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
    });
    const row = el("div", "pv-row"); row.appendChild(b); d.appendChild(row);
    d.appendChild(el("p", "meta", "Every deal can still override its own fee and return %. The gate's worst case is set here only, never per deal: a BLOCKED deal changes its inputs, not the gate."));
    api("/app/flip/waterfall/settings").then(fill).catch(() => {});
    return d;
  }

  function dealRow(d, onLoad, onDelete) {
    const a = d.analysis;
    const li = el("li", `fl-deal v-${a.verdict.replace(/ /g, "-")}`);
    li.dataset.deal = d.id;
    li.appendChild(el("b", "", d.inputs.address));
    li.appendChild(el("p", "meta", `${a.verdict} · profit ${$$(a.profit)} · investor ${a.investor.return_pct == null ? "–" : a.investor.return_pct + "%"} · ${a.flags.length} flag(s)`));
    const g = a.waterfall && a.waterfall.gate;
    if (g) { const gb = el("span", `fl-gate-badge ${g.passed ? "pass" : "block"}`, g.status); gb.title = g.words; li.appendChild(gb); }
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
    row.appendChild(open);
    if (!g || g.passed) { row.appendChild(memo); row.appendChild(mp); }  // ADR-213: no investor memo while BLOCKED
    // ADR-211: the wholesaler's side, on every deal
    const wh = el("button", "btn44 ghost fl-whs-open", "Wholesale");
    wh.addEventListener("click", () => window.flipWholesale && window.flipWholesale(d.id));
    row.appendChild(wh);
    if (a.waterfall) {
      // ADR-208: the money on this deal
      const mo = el("button", "btn44 ghost fl-money-open", "Money");
      mo.addEventListener("click", () => window.flipMoney && window.flipMoney(d.id));
      row.appendChild(mo);
      // ADR-213: the team memo (ARV, comps, margin, the gate). Never sent to her.
      const tmm = el("button", "btn44 ghost fl-team-memo", "Team memo");
      tmm.addEventListener("click", () => window.flipDownload(`/app/flip/deals/${d.id}/team-memo.md`, `team-memo-${d.id}-INTERNAL.md`));
      row.appendChild(tmm);
      // ADR-209/213: present to the investor portal, only when the gate says PROTECTED
      if (g.passed || d.portal_share) {
        const sh = el("button", `btn44 ghost fl-share${d.portal_share ? " on" : ""}`, d.portal_share ? (g.passed ? "In her portal ✓ (stop)" : "Stop sharing (BLOCKED: hidden from her)") : "Present to investor (portal)");
        sh.addEventListener("click", async () => {
          try {
            await api(`/app/flip/deals/${d.id}/portal`, { method: "PUT", body: JSON.stringify({ share: !d.portal_share }) });
            window.toast44(d.portal_share ? "Not shared any more." : "Presented: her portal can read her side of these numbers.");
            window.flipReload && window.flipReload();
          } catch (e) { window.toast44(`Couldn't change: ${e.message}`, "err"); }
        });
        row.appendChild(sh);
      }
    }
    row.appendChild(del);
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
      d.appendChild(el("p", "meta", `${c.comps.length} sold comp(s) found in ${c.source}${c.subject ? `; subject ${c.subject.address}${c.subject.sqft ? `, ${c.subject.sqft} sqft` : ""}` : ""}.${c.comps.some((x) => x.link) ? " Open each record to check it." : ""}`));
      d.appendChild(table(["Address", "Sold", "Date", "Sqft", "$/sqft"], c.comps.map((x) => {
        let a = x.address;
        if (x.link) { a = el("a", "", x.address); a.href = x.link; a.target = "_blank"; a.rel = "noopener"; }
        return [a, $$(x.sale_price), x.sale_date, x.sqft ? String(x.sqft) : "not recorded", x.per_sqft ? $$(x.per_sqft) : "–"];
      }), "fl-comps"));
    }
    if (c.note) d.appendChild(el("p", "fl-nocomps", c.note));
    if (r.arv) d.appendChild(el("p", "", `ARV range: ${$$(r.arv.low)} / ${$$(r.arv.base)} / ${$$(r.arv.high)} (low / base / high, ` + (r.arv.per_sqft ? `from the comps' $/sqft ${$$(r.arv.per_sqft.low)}–${$$(r.arv.per_sqft.high)} × ${r.sqft} sqft).` : `from the comps' ${r.arv.basis || "sale prices"}).`)));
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

  // ADR-188: the pipeline board and the investor fund, from what Steady enters
  function fundBox(f, onSave) {
    const s = el("div", "fl-fund");
    s.appendChild(el("h4", "", "Investor fund"));
    const k = el("div", "kpi44");
    [["Made available", $$(f.total)], ["Committed", $$(f.committed)], ["Deployed", $$(f.deployed)],
      ["Available", $$(f.available)], ["Returned to her", $$(f.returned)]].forEach(([l, v]) => {
      const x = el("div", "kpi"); x.appendChild(el("span", "v", v)); x.appendChild(el("span", "k", l)); k.appendChild(x);
    });
    s.appendChild(k);
    s.appendChild(el("p", `meta fl-fund-line${f.over ? " over" : ""}`, f.line));
    s.appendChild(el("p", "meta", f.rule));
    const i = document.createElement("input");
    i.type = "text"; i.inputMode = "decimal"; i.className = "fl-fund-total";
    i.placeholder = "Amount she made available ($)"; i.setAttribute("aria-label", "Amount she made available");
    i.value = f.entered ? String(f.total) : "";
    s.appendChild(i);
    const b = el("button", "btn44 ghost fl-fund-save", "Save amount");
    b.addEventListener("click", () => onSave(i.value));
    const row = el("div", "pv-row"); row.appendChild(b); s.appendChild(row);
    return s;
  }

  function marketingBox(m, onBudget, onSpend, onDrop) {
    const s = el("div", "fl-mkt");
    s.appendChild(el("h4", "", "Marketing budget (separate from her deal money)"));
    const k = el("div", "kpi44");
    [["Budget", $$(m.budget)], ["From sourcing fees", $$(m.from_fees)], ["Spent", $$(m.spent)], ["Left", $$(m.remaining)]].forEach(([l, v]) => {
      const x = el("div", "kpi"); x.appendChild(el("span", "v", v)); x.appendChild(el("span", "k", l)); k.appendChild(x);
    });
    s.appendChild(k);
    s.appendChild(el("p", `meta fl-mkt-line${m.over ? " over" : ""}`, m.line));
    s.appendChild(el("p", "meta", m.rule));
    const inp = (cls, ph) => { const i = document.createElement("input"); i.type = "text"; i.className = cls; i.placeholder = ph; i.setAttribute("aria-label", ph); return i; };
    const b = inp("fl-mkt-budget", "Marketing budget ($)");
    b.inputMode = "decimal"; b.value = m.entered ? String(m.budget) : "";
    const bs = el("button", "btn44 ghost fl-mkt-save", "Save budget");
    bs.addEventListener("click", () => onBudget(b.value));
    const r1 = el("div", "fl-lk-row"); r1.appendChild(b); r1.appendChild(bs); s.appendChild(r1);
    // ADR-210: optionally fund marketing from a % of each Jackson sourcing service fee (default 0)
    const fp = inp("fl-mkt-feepct", "% of each Jackson sourcing service fee to marketing (default 0)");
    fp.inputMode = "decimal"; fp.value = m.fee_pct ? String(m.fee_pct) : "";
    const fs = el("button", "btn44 ghost fl-mkt-feesave", "Save %");
    fs.addEventListener("click", () => onBudget(null, fp.value));
    const r1b = el("div", "fl-lk-row"); r1b.appendChild(fp); r1b.appendChild(fs); s.appendChild(r1b);
    const amt = inp("fl-spend-amt", "Spent ($)"); amt.inputMode = "decimal";
    const what = inp("fl-spend-what", "On what (e.g. 1,000 postcards)");
    const test = inp("fl-spend-test", "Test name (optional)");
    const add = el("button", "btn44 ghost fl-spend-add", "Record spend");
    add.addEventListener("click", () => onSpend({ amount: amt.value, what: what.value, test: test.value }));
    const r2 = el("div", "fl-lk-row"); [amt, what, test, add].forEach((x) => r2.appendChild(x)); s.appendChild(r2);
    if (m.spend.length) {
      const ul = el("ul", "fl-spends");
      m.spend.slice().reverse().forEach((x) => {
        const li = el("li", "", `${x.at} · ${$$(x.amount)} · ${x.what}${x.test ? ` (${x.test})` : ""} `);
        const rm = el("button", "btn44 ghost fl-spend-rm", "Remove");
        rm.addEventListener("click", () => onDrop(x.id));
        li.appendChild(rm); ul.appendChild(li);
      });
      s.appendChild(ul);
    }
    return s;
  }

  function boardCard(d, stages, onMove) {
    const li = el("li", "fl-bcard");
    li.dataset.deal = d.id;
    li.appendChild(el("b", "", d.address));
    const ret = d.est_investor_return_pct == null ? "–" : `${d.est_investor_return_pct}%`;
    let line = `Estimate: ${d.verdict}, profit ${$$(d.est_profit)}, her return ${ret}`;
    if (d.funds_required) line += ` · she funds ${$$(d.funds_required)} (incl. ${$$(d.fee)} fee)`;
    if (d.decision) line += ` · her answer: ${d.decision.toUpperCase()}`;
    if (d.committed) line += ` · committed ${$$(d.committed)}`;
    if (d.deployed) line += ` · deployed ${$$(d.deployed)}`;
    if (d.returned) line += ` · returned ${$$(d.returned)}`;
    if (d.sale_minus_buy_and_rehab != null) line += ` · actual sale − buy − rehab: ${$$(d.sale_minus_buy_and_rehab)}`;
    li.appendChild(el("p", "meta", line));
    const sel = document.createElement("select");
    sel.className = "fl-stage"; sel.setAttribute("aria-label", "Stage");
    stages.forEach((s) => { const o = document.createElement("option"); o.value = s.key; o.textContent = s.label; sel.appendChild(o); });
    sel.value = d.stage;
    const dec = document.createElement("select");
    dec.className = "fl-decision"; dec.setAttribute("aria-label", "Her answer");
    [["", "Her answer: not yet"], ["yes", "She said YES"], ["no", "She said NO"]].forEach(([v, t]) => {
      const o = document.createElement("option"); o.value = v; o.textContent = t; dec.appendChild(o);
    });
    dec.value = d.decision || "";
    const num = (cls, ph, v) => {
      const i = document.createElement("input");
      i.type = "text"; i.inputMode = "decimal"; i.className = cls; i.placeholder = ph;
      i.setAttribute("aria-label", ph); i.value = v == null ? "" : String(v);
      return i;
    };
    const com = num("fl-committed", d.funds_required ? `Her money committed ($, incl. fee: ${Math.round(d.funds_required).toLocaleString("en-US")})` : "Her money committed ($)", d.committed);
    const dep = num("fl-deployed", "Her money deployed ($)", d.deployed);
    const ret2 = num("fl-returned", "Paid back to her ($)", d.returned);
    const act = d.actuals || {};
    const cp = num("fl-act-contract", "Actual contract price ($)", act.contract_price);
    const rs = num("fl-act-rehab", "Actual rehab spent ($)", act.rehab_spent);
    const sp = num("fl-act-sale", "Actual sale price ($)", act.sale_price);
    const g = el("div", "fl-bgrid");
    [sel, dec, com, dep, ret2, cp, rs, sp].forEach((x) => g.appendChild(x));
    li.appendChild(g);
    const save = el("button", "btn44 ghost fl-move", "Update");
    save.addEventListener("click", () => onMove(d.id, {
      stage: sel.value, decision: dec.value, committed: com.value, deployed: dep.value, returned: ret2.value,
      actuals: { contract_price: cp.value, rehab_spent: rs.value, sale_price: sp.value },
    }));
    const row = el("div", "pv-row"); row.appendChild(save); li.appendChild(row);
    return li;
  }

  function boardSection() {
    const s = el("div", "fl-board");
    s.appendChild(el("h4", "", "Deal pipeline"));
    const body = el("div", "fl-bbody");
    s.appendChild(body);
    const render = (b) => {
      body.textContent = "";
      body.appendChild(fundBox(b.fund, async (v) => {
        try { render(await api("/app/flip/fund", { method: "PUT", body: JSON.stringify({ total: v }) })); window.toast44("Saved."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      }));
      const call = async (path, method, payload) => {
        try { render(await api(path, { method, body: payload ? JSON.stringify(payload) : undefined })); window.toast44("Saved. Nothing was spent or sent."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      };
      body.appendChild(marketingBox(b.marketing,
        (v, pct) => call("/app/flip/marketing", "PUT", pct == null ? { budget: v } : { fee_pct: pct }),
        (x) => call("/app/flip/marketing/spend", "POST", x),
        (id) => call(`/app/flip/marketing/spend/${id}`, "DELETE")));
      const stages = b.columns.map((c) => ({ key: c.key, label: c.label }));
      const cols = el("div", "fl-cols");
      b.columns.forEach((c) => {
        const col = el("section", "fl-col");
        col.dataset.stage = c.key;
        col.appendChild(el("p", "fl-col-h", `${c.label} (${c.deals.length})`));
        const ul = el("ol", "fl-col-list");
        c.deals.forEach((d) => ul.appendChild(boardCard(d, stages, async (id, body2) => {
          try {
            render(await api(`/app/flip/deals/${id}/stage`, { method: "PUT", body: JSON.stringify(body2) }));
            window.toast44("Updated. Nothing was offered, signed or sent.");
          } catch (e) { window.toast44(`Not updated: ${e.message}`, "err"); }
        })));
        col.appendChild(ul);
        cols.appendChild(col);
      });
      body.appendChild(cols);
    };
    s.reload = () => api("/app/flip/board").then(render).catch((e) => { body.textContent = `Couldn't load the board: ${e.message}`; });
    return s;
  }

  // ADR-189: Pennsylvania lead sources for Akeem (public only) and the paste-in lead inbox
  // ADR-191: the seller funnel, drafts only: landing page, form, follow-ups, test plan
  function funnelSection() {
    const s = el("div", "fl-funnel");
    s.appendChild(el("h4", "", "Seller-lead funnel (drafts)"));
    const body = el("div", "fl-fn-body");
    s.appendChild(body);
    const render = (r) => {
      body.textContent = "";
      body.appendChild(el("p", "meta", `${r.note} ${r.draft}`));
      const row = el("div", "pv-row");
      const dl = el("button", "btn44 ghost fl-fn-dl", "Download landing page draft");
      dl.addEventListener("click", () => window.flipDownload("/app/flip/funnel/landing.html", "we-buy-houses-landing-DRAFT.html"));
      const fu = el("button", "btn44 ghost fl-fn-fu", "Follow-ups to Preview");
      fu.addEventListener("click", async () => {
        try {
          const x = await api("/app/flip/funnel/followups", { method: "POST", body: "{}" });
          window.toast44(x.added ? `${x.added} follow-up draft(s) in Preview. Jackson never sends them.` : "Already in Preview.");
        } catch (e) { window.toast44(`Couldn't prepare: ${e.message}`, "err"); }
      });
      row.appendChild(dl); row.appendChild(fu); body.appendChild(row);
      body.appendChild(el("p", "meta", `Lead form fields: ${r.form.map((f) => f.label.split(".")[0]).join(" · ")}`));
      body.appendChild(el("p", "meta", r.rules_note));
      const p = r.plan;
      body.appendChild(el("p", "fl-label", "MARKETING TEST PLAN"));
      const k = el("div", "kpi44");
      [["Budget", $$(p.budget)], ["Round 1 tests", $$(p.round1)], ["Reserve", $$(p.reserve)], ["Max per contract", $$(p.max_cost_per_contract)]].forEach(([l, v]) => {
        const x = el("div", "kpi"); x.appendChild(el("span", "v", v)); x.appendChild(el("span", "k", l)); k.appendChild(x);
      });
      body.appendChild(k);
      const ul = el("ul", "fl-fn-rules");
      p.rules.forEach((t) => ul.appendChild(el("li", "", t)));
      body.appendChild(ul);
      const inp = (cls, ph, v) => { const i = document.createElement("input"); i.type = "text"; i.inputMode = "decimal"; i.className = cls; i.placeholder = ph; i.setAttribute("aria-label", ph); i.value = v == null ? "" : String(v); return i; };
      const bud = inp("fl-fn-budget", "Marketing budget ($)", p.budget);
      const ppd = inp("fl-fn-profit", "Your profit per deal ($, estimate)", p.profit_per_deal);
      const sv = el("button", "btn44 ghost fl-fn-save", "Save plan");
      const r1 = el("div", "fl-lk-row"); [bud, ppd, sv].forEach((x) => r1.appendChild(x)); body.appendChild(r1);
      const v = Object.fromEntries(r.verdicts.map((x) => [x.key, x]));
      const fields = {};
      body.appendChild(table(["Test", "Budget", "Spent", "Leads", "Appts", "Contracts", "Verdict"], p.tests.map((t) => {
        const x = v[t.key];
        fields[t.key] = ["leads", "appointments", "contracts"].map((f) => inp(`fl-fn-${f}`, `${t.key} ${f}`, x[f]));
        const verdict = el("span", `fl-v fl-v-${x.verdict.replace(/ /g, "-")}`, x.verdict.toUpperCase());
        verdict.title = x.why;
        return [t.key, $$(t.budget), $$(x.spent), ...fields[t.key], verdict];
      }), "fl-fn-tests"));
      const dl2 = el("dl", "fl-fn-what");
      p.tests.forEach((t) => { dl2.appendChild(el("dt", "", `${t.key}: ${t.what}`)); dl2.appendChild(el("dd", "meta", `${t.kill} ${t.scale}`)); });
      body.appendChild(dl2);
      body.appendChild(el("p", "meta", "Record spend on the marketing budget line with the test name (mail, ppc, social, d4d, calls); type leads, appointments and contracts here."));
      sv.addEventListener("click", async () => {
        const results = {};
        Object.entries(fields).forEach(([key, [l, a, c2]]) => { results[key] = { leads: l.value, appointments: a.value, contracts: c2.value }; });
        try {
          const x = await api("/app/flip/funnel/plan", { method: "PUT", body: JSON.stringify({ budget: bud.value, profit_per_deal: ppd.value, results }) });
          render({ ...r, plan: x.plan, verdicts: x.verdicts }); window.toast44("Plan saved. Nothing was spent or launched.");
        } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
    };
    s.reload = () => api("/app/flip/funnel").then(render).catch((e) => { body.textContent = `Couldn't load the funnel: ${e.message}`; });
    return s;
  }

  function sourcesSection(onAnalyze) {
    const s = el("div", "fl-sources");
    s.appendChild(el("h4", "", "Where Akeem finds deals (Pennsylvania, public sources)"));
    const body = el("div", "");
    s.appendChild(body);
    const render = (r) => {
      body.textContent = "";
      const rules = el("ul", "fl-rules");
      r.rules.forEach((t) => rules.appendChild(el("li", "meta", t)));
      body.appendChild(rules);
      const ol = el("ol", "fl-src-list");
      r.sources.forEach((x) => {
        const li = el("li", "fl-src");
        li.dataset.source = x.key;
        li.appendChild(el("b", "", x.title));
        li.appendChild(el("p", "meta", `${x.who} · ${x.cadence} · ${x.where}`));
        const st = el("ol", "fl-steps");
        x.steps.forEach((t) => st.appendChild(el("li", "", t)));
        li.appendChild(st);
        li.appendChild(el("p", "meta", x.note));
        x.links.forEach((u) => {
          const a = el("a", "fl-link", u.replace(/^https:\/\//, "").split("/")[0]);
          a.href = u; a.target = "_blank"; a.rel = "noopener noreferrer";
          li.appendChild(a);
        });
        const last = el("p", "meta fl-last", x.last_done ? `Last done: ${x.last_done.slice(0, 10)}${x.last_note ? ` (${x.last_note})` : ""}` : "Not done yet.");
        li.appendChild(last);
        const b = el("button", "btn44 ghost fl-src-done", "Mark done today");
        b.addEventListener("click", async () => {
          try { render({ ...(await api(`/app/flip/sources/${x.key}/done`, { method: "POST", body: "{}" })), leads: r.leads }); window.toast44("Marked done."); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
        });
        const row = el("div", "pv-row"); row.appendChild(b); li.appendChild(row);
        ol.appendChild(li);
      });
      body.appendChild(ol);
      body.appendChild(el("p", "meta fl-to-hub", "Paste or upload lists in the Real Estate Lead Hub card below: it merges duplicates, runs the numbers and ranks the best deals."));
    };
    s.reload = () => api("/app/flip/sources").then(render).catch((e) => { body.textContent = `Couldn't load the sources: ${e.message}`; });
    return s;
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
    c.appendChild(wfSettings());
    c.appendChild(buyBox());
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
    const money = el("div", "fl-money-box");
    c.appendChild(money);
    const pbox = portalBox();
    c.appendChild(pbox);
    window.flipWholesale = (id) => api(`/app/flip/deals/${id}/wholesale`).then((w) => {
      money.textContent = ""; money.appendChild(wholesalePanel(w)); money.scrollIntoView({ block: "start" });
    }).catch((e) => { window.toast44(`Couldn't load: ${e.message}`, "err"); });
    window.flipMoney = (id) => {
      const load = () => api(`/app/flip/deals/${id}/money`).then((m) => { money.textContent = ""; money.appendChild(moneyPanel(m, load)); }).catch((e) => { window.toast44(`Couldn't load: ${e.message}`, "err"); });
      return load().then(() => money.scrollIntoView({ block: "start" }));
    };
    const pa = el("p", "meta fl-pa", "");
    c.appendChild(pa);
    const bd = boardSection();
    c.appendChild(bd);
    const srcs = sourcesSection((ld, src) => {
      editing = null; save.textContent = "Save deal"; out.textContent = "";
      f.load({ address: ld.address, asking_price: ld.price, source: src });
      window.toast44("Address in the form. Look it up or type your own ARV and rehab estimates, then Run the numbers.");
      c.scrollIntoView({ block: "start" });
    });
    c.appendChild(srcs);
    srcs.reload();
    window.flipOpen = (d) => {
      editing = null; save.textContent = "Save deal"; out.textContent = "";
      f.load(d); c.scrollIntoView({ block: "start" });
    };
    const fn = funnelSection();
    c.appendChild(fn);
    fn.reload();

    const reload = () => { bd.reload(); pbox.reload(); return loadDeals(); };
    window.flipReload = reload;
    const loadDeals = () => api("/app/flip/deals").then((r) => {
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
