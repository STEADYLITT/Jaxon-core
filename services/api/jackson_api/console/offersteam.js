// ADR-250: the Offers team (the Offers leg) on Home. A simple board: each agent, its
// switch, its keys (set or missing, never the values), held drafts waiting, and the live
// offers with their pages and checkouts. Every switch starts off. Nothing here publishes,
// creates a product or a payment link, or approves anything: drafts wait in Preview.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function agentRow(a, redraw) {
    const li = el("li", `ot-agent ot-${a.state}`);
    li.dataset.agent = a.key;
    const top = el("div", "ot-top");
    top.appendChild(el("b", "", a.name));
    top.appendChild(el("span", "ot-brain", a.brain));
    top.appendChild(el("span", `ot-state ot-state-${a.state}`,
      a.state === "manual" ? "your press" : a.state.toUpperCase()));
    li.appendChild(top);
    li.appendChild(el("p", "meta", a.job));
    if (a.on && a.auto) li.appendChild(el("p", "meta ot-auto", `Runs by itself: ${a.auto}`));
    const facts = [];
    if (a.waiting) facts.push(`${a.waiting} held in Preview`);
    if (a.keys.length) {
      facts.push(a.keys_missing.length ? `missing: ${a.keys_missing.join(", ")}`
        : "keys set");
    }
    if (a.needs.length) facts.push(`needs ${a.needs.join("; ")}`);
    if (facts.length) li.appendChild(el("p", "meta ot-facts", facts.join(" · ")));
    if (a.can_switch) {
      const b = el("button", `btn44 ot-switch${a.on ? "" : " ghost"}`,
        a.on ? "Switch off" : "Switch on");
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const r = await api(`/app/offers/leg/switch/${encodeURIComponent(a.key)}`,
            { method: "POST", body: JSON.stringify({ on: !a.on }) });
          window.toast44(`${a.name} is ${r.on ? "on" : "off"}.`);
          redraw(r.board);
        } catch (e) { window.toast44(`Couldn't switch: ${e.message}`, "err"); b.disabled = false; }
      });
      li.appendChild(b);
    }
    return li;
  }

  function offerRow(o) {
    const li = el("li", "ot-offer");
    li.appendChild(el("b", "", o.name));
    li.appendChild(el("p", "meta", `Page: ${o.page} · ${o.cta}: ${o.cta_link}`));
    li.appendChild(el("p", "meta", `Checkout: ${o.checkout}`));
    if (!o.business_found) li.appendChild(el("p", "meta", "No business with this name in Jackson yet."));
    return li;
  }

  function draw(body, d) {
    body.textContent = "";
    const k = el("div", "kpi44");
    [["on", "agents on"], ["waiting", "held drafts"], ["offers", "live offers"],
      ["checkouts", "with a checkout link"]].forEach(([key, label]) => {
      const x = el("div", "kpi"); x.dataset.kpi = key;
      x.appendChild(el("span", "v", String(d.totals[key])));
      x.appendChild(el("span", "k", label));
      k.appendChild(x);
    });
    body.appendChild(k);
    body.appendChild(el("p", "meta", d.note));
    body.appendChild(el("h4", "", "Live offers"));
    const offers = el("ul", "ot-offers");
    d.offers.forEach((o) => offers.appendChild(offerRow(o)));
    body.appendChild(offers);
    const ol = el("ol", "ot-agents");
    d.agents.forEach((a) => ol.appendChild(agentRow(a, (b) => draw(body, b))));
    body.appendChild(ol);
    const row = el("div", "pv-row");
    const go = el("button", "btn44 ot-run", `Run once now (${d.week})`);
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const r = await api("/app/offers/leg/run", { method: "POST", body: "{}" });
        window.toast44(r.message);
        draw(body, await api("/app/offers/leg"));
      } catch (e) { window.toast44(`Couldn't run: ${e.message}`, "err"); go.disabled = false; }
    });
    row.appendChild(go);
    body.appendChild(row);
  }

  window.offersTeamCard = function () {
    const c = el("section", "c44 ot250");
    c.id = "ot250";
    c.appendChild(el("h3", "", "OFFERS TEAM (ALL SWITCHED OFF UNTIL YOU SAY)"));
    const body = el("div", "ot-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    api("/app/offers/leg").then((d) => draw(body, d))
      .catch((e) => { body.textContent = `Couldn't load the Offers team: ${e.message}`; });
    return c;
  };
})();
