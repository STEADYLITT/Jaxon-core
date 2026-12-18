// ADR-252: the Retention team (the Retention leg) on Home. A simple board: each agent, its
// switch, its keys (set or missing, never the values), drafts waiting, who was handed to
// Sales and, when the Churn Watcher is on, the churn list. Every switch starts off.
// Nothing here sends, posts or charges: emails are drafts Steady sends himself.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function agentRow(a, redraw) {
    const li = el("li", `rt-agent rt-${a.state}`);
    li.dataset.agent = a.key;
    const top = el("div", "rt-top");
    top.appendChild(el("b", "", a.name));
    top.appendChild(el("span", "rt-brain", a.brain));
    top.appendChild(el("span", `rt-state rt-state-${a.state}`,
      a.state === "manual" ? "can't switch on" : a.state.toUpperCase()));
    li.appendChild(top);
    li.appendChild(el("p", "meta", a.job));
    if (a.on && a.auto) li.appendChild(el("p", "meta rt-auto", `Runs by itself: ${a.auto}`));
    const facts = [];
    if (a.waiting) facts.push(`${a.waiting} waiting in Preview`);
    if (a.keys.length) {
      facts.push(a.keys_missing.length ? `missing: ${a.keys_missing.join(", ")}`
        : "keys set");
    }
    if (a.needs.length) facts.push(`needs ${a.needs.join("; ")}`);
    if (facts.length) li.appendChild(el("p", "meta rt-facts", facts.join(" · ")));
    if (a.can_switch) {
      const b = el("button", `btn44 rt-switch${a.on ? "" : " ghost"}`,
        a.on ? "Switch off" : "Switch on");
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const r = await api(`/app/retention/leg/switch/${encodeURIComponent(a.key)}`,
            { method: "POST", body: JSON.stringify({ on: !a.on }) });
          window.toast44(`${a.name} is ${r.on ? "on" : "off"}.`);
          redraw(r.board);
        } catch (e) { window.toast44(`Couldn't switch: ${e.message}`, "err"); b.disabled = false; }
      });
      li.appendChild(b);
    }
    return li;
  }

  function list(body, title, rows) {
    if (!rows.length) return;
    body.appendChild(el("h4", "", title));
    const ul = el("ul", "rt-list");
    rows.forEach((t) => ul.appendChild(el("li", "", t)));
    body.appendChild(ul);
  }

  function draw(body, d) {
    body.textContent = "";
    const k = el("div", "kpi44");
    [["on", "agents on"], ["waiting", "drafts waiting"], ["approved", "approved"],
      ["handed", "handed to Sales"]].forEach(([key, label]) => {
      const x = el("div", "kpi"); x.dataset.kpi = key;
      x.appendChild(el("span", "v", String(d.totals[key])));
      x.appendChild(el("span", "k", label));
      k.appendChild(x);
    });
    body.appendChild(k);
    body.appendChild(el("p", "meta", d.note));
    const ol = el("ol", "rt-agents");
    d.agents.forEach((a) => ol.appendChild(agentRow(a, (b) => draw(body, b))));
    body.appendChild(ol);
    if (d.churn) {
      const c = d.churn;
      body.appendChild(el("p", "meta",
        `Churn: ${c.failed.length} failed payments, ${c.cancelled.length} cancels in 30 days, ` +
        `${c.refunds_7d.count} refunds this week, ${c.refund_requests_open} refund requests open.`));
      list(body, "Failed payments", c.failed.map((x) => x.line));
      list(body, "Cancelled", c.cancelled.map((x) => x.line));
    }
    list(body, "On Sales' list (upsell ready)",
      d.sales_list.map((x) => `${x.name}: ${x.offer || "next offer"} (${x.stage})`));
    const row = el("div", "pv-row");
    const go = el("button", "btn44 rt-run", "Run once now");
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const r = await api("/app/retention/leg/run-once", { method: "POST", body: "{}" });
        window.toast44(r.message);
        draw(body, r.board);
      } catch (e) { window.toast44(`Couldn't run: ${e.message}`, "err"); go.disabled = false; }
    });
    row.appendChild(go);
    body.appendChild(row);
  }

  window.retentionTeamCard = function () {
    const c = el("section", "c44 rt252");
    c.id = "rt252";
    c.appendChild(el("h3", "", "RETENTION TEAM (ALL SWITCHED OFF UNTIL YOU SAY)"));
    const body = el("div", "rt-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    api("/app/retention/leg").then((d) => draw(body, d))
      .catch((e) => { body.textContent = `Couldn't load the Retention team: ${e.message}`; });
    return c;
  };
})();
