// ADR-236: the Real estate area as separate pages a beginner can follow, instead of one long
// screen. #re is Deals; #re/deal/<id> one deal's profit check and research; #re/money the
// cash and the safety settings; #re/flips the Flip Deal Desk; #re/buyers cash buyers;
// #re/learn how Jackson decides, in plain words; #re/team (owner) logins.
// desk.js calls window.rePages44.render(root, parts, ctx). Uses app.js helpers.
(function () {
  const usd = (n) => (n == null ? "?" : (n < 0 ? "-$" : "$") + Math.abs(Math.round(n)).toLocaleString("en-US"));
  const PAGES = [["deals", "Deals"], ["money", "Money"], ["flips", "Flips"],
    ["buyers", "Buyers"], ["learn", "Learn"]];
  const CHIP = { "GO": "go", "CHECK FIRST": "check", "NO-GO": "nogo", "NEED NUMBERS": "need" };

  function card(title, id) {
    const c = el("section", "c44 d44-card");
    if (id) c.id = id;
    if (title) c.appendChild(el("h2", "s44-h", title));
    return c;
  }

  // a real estate login (ADR-224) sees no money: no profit check, Money or Buyers pages
  const LIMITED = ["deals", "flips", "learn"];

  function nav(page, owner, limited) {
    const n = el("nav", "g44-nav");
    n.id = "g44-nav";
    n.setAttribute("aria-label", "Real estate pages");
    let list = owner ? PAGES.concat([["team", "Team"]]) : PAGES;
    if (limited) list = list.filter(([k]) => LIMITED.includes(k));
    list.forEach(([k, t]) => {
      const a = el("a", "g44-tab", t);
      a.href = k === "deals" ? "#re" : `#re/${k}`;
      a.dataset.page = k;
      if (k === page || (page === "deal" && k === "deals")) a.setAttribute("aria-current", "page");
      n.appendChild(a);
    });
    return n;
  }

  function chip(decision) {
    return el("span", `g44-chip g44-${CHIP[decision] || "need"}`, decision);
  }

  function moneyStrip(cap) {
    const c = el("div", `g44-money ${cap.over ? "over" : ""}`);
    c.id = "g44-money";
    c.appendChild(el("p", null, cap.line));
    const a = el("a", "btn44 ghost", cap.set ? "See your money" : "Set your money");
    a.href = "#re/money";
    c.appendChild(a);
    return c;
  }

  // --- Deals: every lead checked against your money, best first ---
  async function deals(root, ctx) {
    let g = null;
    if (!ctx.limited) try { g = await api("/app/re/guard"); } catch (e) {
      root.appendChild(el("p", "s44-need", `Couldn't load the profit check: ${e.message}`));
      g = null;
    }
    if (g) {
      root.appendChild(moneyStrip(g.capital));
      const c = card("Your deals, checked for profit", "g44-deals");
      const n = g.counts;
      c.appendChild(el("p", "s44-meta", `${n.GO} GO · ${n["CHECK FIRST"]} check first · ` +
        `${n["NEED NUMBERS"]} need numbers · ${n["NO-GO"]} no-go`));
      if (!g.deals.length) c.appendChild(el("p", "s44-need", "No leads yet. The sheriff sale lists are read every morning at 7."));
      const ol = el("ol", "s44-list");
      g.deals.slice(0, 25).forEach((d) => {
        const li = el("li", "g44-deal");
        li.dataset.decision = d.decision;
        const head = el("div", "s44-row");
        head.appendChild(chip(d.decision));
        head.appendChild(el("b", "s44-addr", niceAddr(d.address)));
        li.appendChild(head);
        li.appendChild(el("p", "s44-meta", [d.county && `${d.county} County`, d.sale_date && `sale ${d.sale_date}`,
          d.max_offer != null ? `max offer ${usd(d.max_offer)}` : null,
          d.profit != null ? `profit ${usd(d.profit)}` : null,
          d.worst != null ? `worst case ${usd(d.worst)}` : null].filter(Boolean).join(" · ")));
        li.appendChild(el("p", "g44-why", d.reason));
        const a = el("a", "btn44", "Open this deal");
        a.href = `#re/deal/${encodeURIComponent(d.lead_id)}`;
        li.appendChild(a);
        ol.appendChild(li);
      });
      c.appendChild(ol);
      c.appendChild(el("p", "s44-note", g.not_a_promise));
      root.appendChild(c);
    }
    root.appendChild(ctx.checkForm());
    root.appendChild(ctx.bestCard(ctx.board));
  }

  // --- one deal: the profit check, then the research report ---
  function costTable(gd) {
    const t = el("table", "g44-costs");
    const tb = el("tbody");
    gd.costs.forEach((c) => {
      const tr = el("tr");
      const th = el("th", null, c.label);
      th.appendChild(el("small", null, c.what));
      tr.appendChild(th);
      tr.appendChild(el("td", null, usd(c.amount)));
      tb.appendChild(tr);
    });
    [["All costs", gd.total_cost], ["Sells for (ARV)", gd.arv], ["Profit", gd.profit]].forEach(([k, v]) => {
      const tr = el("tr", "g44-sum");
      tr.appendChild(el("th", null, k));
      tr.appendChild(el("td", null, usd(v)));
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    return t;
  }

  function guardCard(gd) {
    const c = card(null, "g44-guard");
    const h = el("div", "s44-row");
    h.appendChild(chip(gd.decision));
    h.appendChild(el("b", "g44-means", gd.means));
    c.appendChild(h);
    if (gd.reasons && gd.reasons.length) {
      const ul = el("ul", "g44-reasons");
      gd.reasons.forEach((r) => ul.appendChild(el("li", null, r)));
      c.appendChild(ul);
    }
    if (gd.costs && gd.costs.length) {
      const nums = el("div", "d44-nums");
      [["Max offer", gd.max_offer != null ? usd(gd.max_offer) : "none works", "the most you can pay and still pass every check"],
        ["Profit", usd(gd.profit), `${gd.margin_pct}% of the sale price, at ${gd.price_is} ${usd(gd.price_used)}`],
        ["Cash you need", usd(gd.cash_needed), "to buy, close, rehab and hold"],
        ["Worst case", usd(gd.worst.profit), gd.worst.line]].forEach(([k, v, s]) => {
        const b = el("div", "d44-num");
        b.appendChild(el("span", "d44-lab", k));
        b.appendChild(el("b", null, v));
        b.appendChild(el("small", null, s));
        nums.appendChild(b);
      });
      c.appendChild(nums);
      const d = el("details", "d44-comps");
      d.appendChild(el("summary", null, "Every cost, explained"));
      d.appendChild(costTable(gd));
      if (gd.arv_source) d.appendChild(el("p", "s44-note", `ARV from ${gd.arv_source}. Rehab from ${gd.rehab_source || "an estimate"}.`));
      c.appendChild(d);
    }
    if (gd.must_be_true && gd.must_be_true.length) {
      c.appendChild(el("h3", "s44-h", "What has to be true"));
      const ul = el("ul", "g44-must");
      gd.must_be_true.forEach((m) => ul.appendChild(el("li", null, m)));
      c.appendChild(ul);
    }
    c.appendChild(el("p", "s44-note", gd.not_a_promise));
    return c;
  }

  function section(s) {
    const c = card(s.title);
    c.classList.add("g44-sec");
    const ul = el("ul", "g44-items");
    s.items.forEach((i) => {
      const li = el("li", `g44-item conf-${i.confidence}`);
      const top = el("div", "s44-row");
      top.appendChild(el("span", "g44-lab", i.label));
      top.appendChild(el("span", `g44-conf conf-${i.confidence}`, i.confidence === "none" ? "missing" : i.confidence));
      li.appendChild(top);
      if (i.value != null && i.value !== "") li.appendChild(el("b", "g44-val", typeof i.value === "number" && i.value > 999 ? usd(i.value) : String(i.value)));
      if (i.source) li.appendChild(el("small", "g44-src", `Source: ${i.source}`));
      if (i.note) li.appendChild(el("small", "g44-src", i.note));
      if (i.fill) li.appendChild(el("small", "g44-fill", `How to get it: ${i.fill}`));
      if (i.link && /^https:\/\//.test(i.link)) {
        const a = el("a", "g44-link", "Official page");
        a.href = i.link; a.target = "_blank"; a.rel = "noopener noreferrer";
        li.appendChild(a);
      }
      ul.appendChild(li);
    });
    c.appendChild(ul);
    if (s.rows && s.rows.length) {
      const d = el("details", "d44-comps");
      d.appendChild(el("summary", null, `${s.rows.length} comps`));
      const l = el("ul");
      s.rows.forEach((r) => l.appendChild(el("li", null, `${niceAddr(r.address)}: ${usd(r.price)}` +
        (r.date ? ` on ${r.date}` : "") + (r.sqft ? `, ${r.sqft.toLocaleString("en-US")} sqft` : "") +
        (r.adjusted ? ` (adjusted to this house: ${usd(r.adjusted)})` : ""))));
      d.appendChild(l);
      c.appendChild(d);
    }
    if (s.lines && s.lines.length) {
      const d = el("details", "d44-comps");
      d.appendChild(el("summary", null, "Rehab by line item"));
      const l = el("ul");
      s.lines.forEach((r) => l.appendChild(el("li", null, `${r.item}: ${usd(r.amount)}`)));
      d.appendChild(l);
      d.appendChild(el("p", "s44-note", s.lines_note));
      c.appendChild(d);
    }
    if (s.note) c.appendChild(el("p", "s44-note", s.note));
    return c;
  }

  const SOURCE_OPTS = [["", "Pick for me"], ["propstream", "PropStream export"], ["propwire", "Propwire export"],
    ["mls", "An agent's MLS export"], ["other", "Another file"]];

  function compsImport(id, r, reload) {
    const c = card("Add sold comps (PropStream, Propwire or MLS)", "g44-import");
    c.appendChild(el("p", "s44-note", "In PropStream or Propwire, search this address, filter to homes sold in the last 6 to 12 months within half a mile and close in size, then export the list as a CSV and load it here. " +
      "An agent's MLS export works too."));
    if (r.agent_comps) {
      const a = r.agent_comps;
      c.appendChild(el("p", "s44-meta", `Loaded ${a.imported || ""} from ${a.source_label}: ${a.counts.sold} sold, ${a.counts.active} for sale, ${a.counts.pending} under contract` +
        (a.dropped ? ` (${a.dropped} rows skipped${a.low_sales ? `, ${a.low_sales} of them sales under $10,000` : ""})` : "")));
    }
    const src = el("select", "d44-in");
    src.id = "g44-source";
    src.setAttribute("aria-label", "Where the file came from");
    SOURCE_OPTS.forEach(([v, t]) => { const o = el("option", null, t); o.value = v; src.appendChild(o); });
    const file = el("input");
    file.type = "file"; file.accept = ".csv,text/csv"; file.id = "g44-file";
    const ta = el("textarea", "d44-in");
    ta.id = "g44-csv"; ta.rows = 4; ta.placeholder = "Or paste the CSV here";
    file.addEventListener("change", async () => {
      const f = file.files[0];
      if (!f) return;
      ta.value = await f.text();
      const n = f.name.toLowerCase();
      if (!src.value) src.value = n.includes("propstream") ? "propstream" : n.includes("propwire") ? "propwire" : "";
    });
    const go = el("button", "btn44", "Load these comps");
    go.type = "button"; go.id = "g44-load";
    go.addEventListener("click", async () => {
      if (!ta.value.trim()) { window.toast44("Pick the CSV file or paste it first.", "err"); return; }
      go.disabled = true;
      try {
        const o = await api(`/app/re/deal/${encodeURIComponent(id)}/comps/import`, { method: "POST", body: JSON.stringify({ csv: ta.value, source: src.value || null }) });
        window.toast44(`Loaded ${o.rows} rows from ${o.source_label}.`);
        reload();
      } catch (e) { window.toast44(`Not loaded: ${e.message}`, "err"); }
      finally { go.disabled = false; }
    });
    c.appendChild(src); c.appendChild(file); c.appendChild(ta); c.appendChild(go);
    const rp = r.reapi || {};
    if (rp.mode === "ready") {
      const pull = el("button", "btn44 ghost", "Pull comps from RealEstateAPI (one paid call)");
      pull.type = "button"; pull.id = "g44-pull";
      pull.addEventListener("click", async () => {
        pull.disabled = true;
        try {
          const o = await api(`/app/re/deal/${encodeURIComponent(id)}/comps/pull`, { method: "POST", body: "{}" });
          window.toast44(o.line);
          reload();
        } catch (e) { window.toast44(`No comps pulled: ${e.message}`, "err"); }
        finally { pull.disabled = false; }
      });
      c.appendChild(pull);
    } else {
      c.appendChild(el("p", "s44-meta", "Automatic comps: add a RealEstateAPI key in Railway and a Pull comps button shows up here."));
    }
    return c;
  }

  async function deal(root, id) {
    const back = el("a", "g44-back", "Back to deals");
    back.href = "#re";
    root.appendChild(back);
    let r;
    try { r = await api(`/app/re/deal/${encodeURIComponent(id)}/report`); } catch (e) {
      root.appendChild(el("p", "s44-need", `Couldn't load this deal: ${e.message}`));
      return;
    }
    const reload = () => window.app44.show("re");
    root.appendChild(el("h2", "g44-title", niceAddr(r.lead.address)));
    root.appendChild(el("p", "s44-meta", [r.lead.county && `${r.lead.county} County`, r.lead.price != null && `price ${usd(r.lead.price)}`,
      r.lead.sale_date && `sale ${r.lead.sale_date}`, r.verdict.grade && `grade ${r.verdict.grade}`].filter(Boolean).join(" · ")));
    root.appendChild(guardCard(r.guard));
    if (r.gaps.length) {
      const c = card("What Jackson doesn't know yet", "g44-gaps");
      const ul = el("ul", "d44-missing");
      r.gaps.forEach((gp) => ul.appendChild(el("li", null, gp)));
      c.appendChild(ul);
      root.appendChild(c);
    }
    r.sections.forEach((s) => root.appendChild(section(s)));
    const fl = el("button", "btn44 ghost", "Check flood zone (FEMA, free)");
    fl.type = "button"; fl.id = "g44-flood";
    fl.addEventListener("click", async () => {
      fl.disabled = true;
      try { const o = await api(`/app/re/deal/${encodeURIComponent(id)}/flood`, { method: "POST", body: "{}" }); window.toast44(o.line); reload(); }
      catch (e) { window.toast44(`No flood check: ${e.message}`, "err"); }
      finally { fl.disabled = false; }
    });
    root.appendChild(fl);
    root.appendChild(compsImport(id, r, reload));
    const key = card("How sure is each number?");
    const ul = el("ul", "g44-key");
    Object.entries(r.confidence_words).forEach(([k, v]) => {
      const li = el("li");
      li.appendChild(el("span", `g44-conf conf-${k}`, k === "none" ? "missing" : k));
      li.appendChild(document.createTextNode(` ${v}`));
      ul.appendChild(li);
    });
    key.appendChild(ul);
    key.appendChild(el("p", "s44-note", r.mls_line));
    root.appendChild(key);
  }

  // --- Money: the cash and the safety settings, each explained ---
  const FIELDS = [["capital_total", "Cash you can put into deals ($)"], ["reserve_pct", "Keep in reserve (%)"],
    ["min_profit", "Least profit you'll take ($)"], ["min_margin_pct", "Least margin (%)"],
    ["contingency_pct", "Rehab contingency (%)"], ["months", "Months, buy to sold"],
    ["investor_return_pct", "Investor's return (%)"], ["worst_arv_drop_pct", "Worst case: sells lower by (%)"],
    ["worst_rehab_over_pct", "Worst case: rehab over by (%)"], ["worst_extra_months", "Worst case: extra months"]];

  async function money(root) {
    let g;
    try { g = await api("/app/re/guard"); } catch (e) {
      root.appendChild(el("p", "s44-need", `Couldn't load your money: ${e.message}`));
      return;
    }
    const cap = g.capital;
    root.appendChild(moneyStrip(cap));
    if (cap.set) {
      const c = card("Where the money is", "g44-cap");
      const nums = el("div", "d44-nums");
      [["Total", cap.total], ["In open deals", cap.in_use], ["Reserve", cap.reserve], ["Available", cap.available]].forEach(([k, v]) => {
        const b = el("div", "d44-num");
        b.appendChild(el("span", "d44-lab", k));
        b.appendChild(el("b", null, usd(v)));
        nums.appendChild(b);
      });
      c.appendChild(nums);
      const ul = el("ul", "g44-must");
      (cap.explain || []).forEach((t) => ul.appendChild(el("li", null, t)));
      c.appendChild(ul);
      if (cap.deals.length) {
        const l = el("ul", "d44-plist");
        cap.deals.forEach((d) => l.appendChild(el("li", null, `${niceAddr(d.address)} (${d.stage}): ${usd(d.in_use)}`)));
        c.appendChild(l);
      }
      if (cap.total_from) c.appendChild(el("p", "s44-note", `Total from ${cap.total_from}.`));
      root.appendChild(c);
    }
    const c = card("Your safety settings", "g44-settings");
    c.appendChild(el("p", "s44-note", "Jackson checks every deal against these. Change any of them; blank goes back to the default."));
    const s = g.settings;
    const f = el("form", "d44-form");
    const src = el("label", "d44-field");
    src.appendChild(el("span", "d44-lab", "Whose money is it?"));
    const sel = el("select", "d44-in");
    sel.id = "g44-source";
    [["own", "My own cash"], ["investor", "An investor's (she's paid a return)"]].forEach(([v, t]) => {
      const o = el("option", null, t); o.value = v; if (s.capital_source === v) o.selected = true; sel.appendChild(o);
    });
    src.appendChild(sel);
    src.appendChild(el("small", "g44-src", g.explain.capital_source));
    f.appendChild(src);
    const basis = el("label", "d44-field");
    basis.appendChild(el("span", "d44-lab", "Investor's return is"));
    const bs = el("select", "d44-in");
    bs.id = "g44-basis";
    [["per_deal", "A flat % per deal"], ["per_year", "A % per year"]].forEach(([v, t]) => {
      const o = el("option", null, t); o.value = v; if (s.investor_return_basis === v) o.selected = true; bs.appendChild(o);
    });
    basis.appendChild(bs);
    basis.appendChild(el("small", "g44-src", g.explain.investor_return_basis));
    f.appendChild(basis);
    FIELDS.forEach(([k, label]) => {
      const w = el("label", "d44-field");
      w.appendChild(el("span", "d44-lab", label));
      const i = el("input", "d44-in");
      i.id = `g44-${k}`; i.inputMode = "decimal"; i.autocomplete = "off";
      i.value = s[k] == null ? "" : String(s[k]);
      w.appendChild(i);
      w.appendChild(el("small", "g44-src", g.explain[k]));
      f.appendChild(w);
    });
    const save = el("button", "btn44 big", "Save");
    save.type = "submit"; save.id = "g44-save";
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = { capital_source: sel.value, investor_return_basis: bs.value };
      FIELDS.forEach(([k]) => { body[k] = $(`g44-${k}`).value.replace(/[$,%\s]/g, "") || null; });
      save.disabled = true;
      try { await api("/app/re/guard/settings", { method: "PUT", body: JSON.stringify(body) }); window.toast44("Saved."); window.app44.show("re"); }
      catch (err) { window.toast44(`Not saved: ${err.message}`, "err"); }
      finally { save.disabled = false; }
    });
    f.appendChild(save);
    c.appendChild(f);
    root.appendChild(c);
  }

  // --- Flips, Buyers, Learn ---
  function flips(root) {
    root.appendChild(el("p", "s44-note", "Deals you're actually doing: each one's stage and the money committed to it. Money in open deals counts against your cash on every profit check."));
    if (window.flipCard) root.appendChild(window.flipCard());
  }

  async function buyers(root) {
    let b;
    try { b = await api("/app/re/dispo"); } catch (e) {
      root.appendChild(el("p", "s44-need", `Couldn't load buyers: ${e.message}`));
      return;
    }
    const c = card("Deals and the buyers who fit", "g44-buyers");
    c.appendChild(el("p", "s44-meta", `${b.buyers} cash buyer(s) on file` + (b.licensed ? "" : " · no PA licensee recorded, so nothing goes to buyers yet")));
    const ol = el("ol", "s44-list");
    b.deals.forEach((d) => ol.appendChild(el("li", null, `${niceAddr(d.address)}: buyer price ${usd(d.terms && d.terms.buyer_price)}, ` +
      `${d.buyers_fit} buyer(s) fit, ${d.buyers_email} with email`)));
    if (!b.deals.length) c.appendChild(el("p", "s44-need", "No BUY deals right now."));
    c.appendChild(ol);
    root.appendChild(c);
    const imp = card("Add buyers from a list (CSV)", "g44-bimport");
    imp.appendChild(el("p", "s44-note", "Columns: name, email, phone, counties, max price, and whether each one agreed to get deals. Only buyers who agreed are added."));
    const ta = el("textarea", "d44-in"); ta.rows = 4;
    const go = el("button", "btn44", "Add buyers");
    go.type = "button";
    go.addEventListener("click", async () => {
      go.disabled = true;
      try { const o = await api("/app/re/wholesale/buyers/import", { method: "POST", body: JSON.stringify({ csv: ta.value }) }); window.toast44(`Added ${o.added}, updated ${o.updated}, skipped ${o.skipped.length || o.skipped || 0}.`); window.app44.show("re"); }
      catch (e) { window.toast44(`Not added: ${e.message}`, "err"); }
      finally { go.disabled = false; }
    });
    imp.appendChild(ta); imp.appendChild(go);
    root.appendChild(imp);
  }

  const WORDS = [
    ["ARV", "After-repair value: what the house should sell for once it's fixed. It comes from recent sales of similar homes nearby (comps)."],
    ["Comps", "Comparable sales: similar homes nearby that sold recently. The best come from the MLS, through an agent."],
    ["Max offer", "The most you can pay and still make your minimum profit, keep your margin, and not lose money in the worst case."],
    ["Rehab and contingency", "The repair cost, plus extra (15% by default) because repairs almost always run over."],
    ["Holding costs", "What it costs to own the house each month: insurance, utilities, property tax, and the money's cost."],
    ["Closing costs", "Fees to buy and to sell: transfer tax (split in PA), title and settlement, and the agent's commission when you sell."],
    ["Worst case", "The same deal if it sells 10% lower, the rehab runs 30% over and it takes 3 months longer. A good deal still breaks even."],
    ["Sheriff sale", "A court-ordered sale of a house whose owner didn't pay. You usually can't go inside, you pay a deposit on the day, and some debts can survive: get a title search."],
    ["Title search", "A title company checks every lien and mortgage on the house before you buy."],
    ["Wholesale", "Putting a house under contract and selling that contract to a cash buyer for a fee, instead of buying it yourself."],
  ];

  function learn(root) {
    const c = card("How Jackson decides", "g44-learn");
    [["GO", "The numbers work, even in the worst case, and your cash covers it."],
      ["CHECK FIRST", "The numbers work, but something isn't proven: usually the ARV (no sold comps from an agent) or the rehab (no contractor bid)."],
      ["NEED NUMBERS", "Jackson can't judge it yet. Usually the ARV or the rehab is missing."],
      ["NO-GO", "Pass at this price. The reason is always shown."]].forEach(([k, v]) => {
      const p = el("p", "g44-learnrow");
      p.appendChild(chip(k));
      p.appendChild(document.createTextNode(` ${v}`));
      c.appendChild(p);
    });
    c.appendChild(el("p", "s44-note", "No tool can promise a profit. Jackson stops deals whose numbers don't work; it can't see what the estimates miss. Before you buy: sold comps from an agent, a contractor's bid, a title search, and your own eyes on the house."));
    root.appendChild(c);
    const w = card("Words you'll see", "g44-words");
    const dl = el("dl", "g44-dl");
    WORDS.forEach(([k, v]) => { dl.appendChild(el("dt", null, k)); dl.appendChild(el("dd", null, v)); });
    w.appendChild(dl);
    root.appendChild(w);
    const m = card("Getting sold comps", "g44-mls");
    m.appendChild(el("p", null, "1. PropStream or Propwire: search the deal's address, filter to homes sold in the last 6 to 12 months within half a mile and close in size, export the list as a CSV, and load it on the deal's page."));
    m.appendChild(el("p", null, "2. Or let Jackson pull them: add a RealEstateAPI key in Railway and press Pull comps on a deal. Each press is one paid call."));
    m.appendChild(el("p", null, "3. An agent's MLS export works too, and shows which homes were fixed up. For automatic MLS comps, the agent's broker asks Bright MLS for a data license."));
    m.appendChild(el("p", "s44-note", "Sales from PropStream or Propwire are recorded prices: real, but they don't say which homes were renovated, so Jackson wants 5 recent sales before it trusts the ARV. Never use someone else's MLS login and never copy data off the MLS website: it breaks MLS rules and can cost the agent their license."));
    root.appendChild(m);
  }

  window.rePages44 = {
    page(parts) {
      const p = parts[1] || "deals";
      return ["deals", "deal", "money", "flips", "buyers", "learn", "team"].includes(p) ? p : "deals";
    },
    async render(root, parts, ctx) {
      let page = this.page(parts);
      if (ctx.limited && !LIMITED.includes(page)) page = "deals";
      root.appendChild(nav(page, ctx.owner, ctx.limited));
      const body = el("div", "g44-page");
      body.dataset.page = page;
      root.appendChild(body);
      if (page === "deal" && parts[2]) return deal(body, decodeURIComponent(parts[2]));
      if (page === "money") return money(body);
      if (page === "flips") return flips(body);
      if (page === "buyers") return buyers(body);
      if (page === "learn") return learn(body);
      if (page === "team" && ctx.owner) { body.appendChild(await ctx.teamCard()); return null; }
      return deals(body, ctx);
    },
  };
})();
