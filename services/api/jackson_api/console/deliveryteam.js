// ADR-251: the Delivery team (the Delivery leg) on Home. A simple board: each agent, its
// switch, its keys (set or missing, never the values), the paid orders with their welcome
// and access state, flags, tickets that need you, and drafts waiting in Preview.
// Every switch starts off. Nothing here sends, grants access or charges: drafts wait in Preview.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function agentRow(a, redraw) {
    const li = el("li", `dt-agent dt-${a.state}`);
    li.dataset.agent = a.key;
    const top = el("div", "dt-top");
    top.appendChild(el("b", "", a.name));
    top.appendChild(el("span", "dt-brain", a.brain));
    top.appendChild(el("span", `dt-state dt-state-${a.state}`,
      a.state === "manual" ? "your press" : a.state.toUpperCase()));
    li.appendChild(top);
    li.appendChild(el("p", "meta", a.job));
    if (a.on && a.auto) li.appendChild(el("p", "meta dt-auto", `Runs by itself: ${a.auto}`));
    const facts = [];
    if (a.waiting) facts.push(`${a.waiting} waiting in Preview`);
    if (a.keys.length) {
      facts.push(a.keys_missing.length ? `missing: ${a.keys_missing.join(", ")}` : "keys set");
    }
    if (a.needs.length) facts.push(`needs ${a.needs.join("; ")}`);
    if (facts.length) li.appendChild(el("p", "meta dt-facts", facts.join(" · ")));
    if (a.can_switch) {
      const b = el("button", `btn44 dt-switch${a.on ? "" : " ghost"}`,
        a.on ? "Switch off" : "Switch on");
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const r = await api(`/app/delivery/leg/switch/${encodeURIComponent(a.key)}`,
            { method: "POST", body: JSON.stringify({ on: !a.on }) });
          window.toast44(`${a.name} is ${r.on ? "on" : "off"}.`);
          redraw(r.board);
        } catch (e) { window.toast44(`Couldn't switch: ${e.message}`, "err"); b.disabled = false; }
      });
      li.appendChild(b);
    }
    return li;
  }

  function draw(body, d) {
    body.textContent = "";
    const k = el("div", "kpi44");
    [["on", "agents on"], ["orders", `paid orders (${d.days} days)`], ["onboarded", "onboarded"],
      ["flagged", "flagged"], ["waiting", "drafts waiting"], ["for_you", "tickets for you"]]
      .forEach(([key, label]) => {
        const x = el("div", "kpi"); x.dataset.kpi = key;
        x.appendChild(el("span", "v", String(d.totals[key])));
        x.appendChild(el("span", "k", label));
        k.appendChild(x);
      });
    body.appendChild(k);
    body.appendChild(el("p", "meta", d.note));
    if (d.flags.length) {
      body.appendChild(el("h4", "", `Not onboarded after ${d.stall_minutes} minutes`));
      const ul = el("ul", "dt-flags");
      d.flags.forEach((f) => ul.appendChild(el("li", "", f)));
      body.appendChild(ul);
    }
    if (d.for_you.length) {
      body.appendChild(el("h4", "", "Tickets for you"));
      const ul = el("ul", "dt-yours");
      d.for_you.forEach((t) => ul.appendChild(el("li", "", `${t.subject} (${t.why})`)));
      body.appendChild(ul);
    }
    if (d.orders.length) {
      const det = el("details", "dt-orders");
      det.appendChild(el("summary", "", `Latest paid orders (${d.orders.length})`));
      const ul = el("ul", "");
      d.orders.forEach((o) => {
        const who = o.buyer ? `${o.buyer}, ` : "";
        ul.appendChild(el("li", o.onboarded ? "dt-ok" : "dt-open",
          `${who}${o.product || "Whop product"}, ${o.money}: ${o.welcome_why}; ${o.access_why}`));
      });
      det.appendChild(ul);
      body.appendChild(det);
    } else {
      body.appendChild(el("p", "meta", "No paid Whop orders in the last 30 days."));
    }
    const ol = el("ol", "dt-agents");
    d.agents.forEach((a) => ol.appendChild(agentRow(a, (b) => draw(body, b))));
    body.appendChild(ol);
    const row = el("div", "pv-row");
    const go = el("button", "btn44 dt-run", "Run once now");
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const r = await api("/app/delivery/leg/run", { method: "POST", body: "{}" });
        window.toast44(r.message);
        draw(body, await api("/app/delivery/leg"));
      } catch (e) { window.toast44(`Couldn't run: ${e.message}`, "err"); go.disabled = false; }
    });
    row.appendChild(go);
    body.appendChild(row);
  }

  window.deliveryTeamCard = function () {
    const c = el("section", "c44 dt251");
    c.id = "dt251";
    c.appendChild(el("h3", "", "DELIVERY TEAM (ALL SWITCHED OFF UNTIL YOU SAY)"));
    const body = el("div", "dt-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    api("/app/delivery/leg").then((d) => draw(body, d))
      .catch((e) => { body.textContent = `Couldn't load the Delivery team: ${e.message}`; });
    return c;
  };
})();
