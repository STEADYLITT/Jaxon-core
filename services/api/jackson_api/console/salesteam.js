// ADR-248: the Sales team (the Sales leg) on Home. A simple board: each agent, its switch,
// its keys (set or missing, never the values), drafts waiting and the pipeline from the CRM.
// Every switch starts off. Nothing here emails, calls, texts or charges: drafts wait in Preview.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  const LABEL = { on: "ON", off: "OFF", manual: "your press", n8n: "n8n workflow",
    blocked: "can't run yet" };

  function agentRow(a, redraw) {
    const li = el("li", `st-agent st-${a.state}`);
    li.dataset.agent = a.key;
    const top = el("div", "st-top");
    top.appendChild(el("b", "", a.name));
    top.appendChild(el("span", "st-brain", a.brain));
    top.appendChild(el("span", `st-state st-state-${a.state}`, LABEL[a.state] || a.state));
    li.appendChild(top);
    li.appendChild(el("p", "meta", a.job));
    if (a.on && a.auto) li.appendChild(el("p", "meta st-auto", `Runs by itself: ${a.auto}`));
    const facts = [];
    if (a.waiting) facts.push(`${a.waiting} waiting in Preview`);
    if (a.extra) facts.push(a.extra);
    if (a.keys.length) {
      facts.push(a.keys_missing.length ? `missing: ${a.keys_missing.join(", ")}`
        : "keys set");
    }
    if (a.needs.length) facts.push(`needs ${a.needs.join("; ")}`);
    if (facts.length) li.appendChild(el("p", "meta st-facts", facts.join(" · ")));
    if (a.can_switch) {
      const b = el("button", `btn44 st-switch${a.on ? "" : " ghost"}`,
        a.on ? "Switch off" : "Switch on");
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const r = await api(`/app/sales/leg/switch/${encodeURIComponent(a.key)}`,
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
    [["on", "agents on"], ["waiting", "drafts waiting"], ["booked", "calls booked"],
      ["won", "won"]].forEach(([key, label]) => {
      const x = el("div", "kpi"); x.dataset.kpi = key;
      x.appendChild(el("span", "v", String(d.totals[key])));
      x.appendChild(el("span", "k", label));
      k.appendChild(x);
    });
    body.appendChild(k);
    body.appendChild(el("p", "meta", d.note));
    const s = d.stages || {};
    body.appendChild(el("p", "meta st-pipe", `Pipeline (CRM): ${s.new || 0} new · ${s.replied || 0} replied · `
      + `${s.meeting || 0} booked · ${s.proposal || 0} proposals · ${s.won || 0} won · ${s.lost || 0} lost`));
    if (d.say.length) {
      body.appendChild(el("h4", "", "Sales Manager says"));
      const ul = el("ul", "st-say");
      d.say.forEach((line) => ul.appendChild(el("li", "", line)));
      body.appendChild(ul);
    }
    const ol = el("ol", "st-agents");
    d.agents.forEach((a) => ol.appendChild(agentRow(a, (b) => draw(body, b))));
    body.appendChild(ol);
    const row = el("div", "pv-row");
    const go = el("button", "btn44 st-run", "Run once now (drafts only)");
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const r = await api("/app/sales/leg/run", { method: "POST", body: "{}" });
        window.toast44(r.message);
        draw(body, r.board);
      } catch (e) { window.toast44(`Couldn't run: ${e.message}`, "err"); go.disabled = false; }
    });
    row.appendChild(go);
    body.appendChild(row);
  }

  window.salesTeamCard = function () {
    const c = el("section", "c44 st248");
    c.id = "st248";
    c.appendChild(el("h3", "", "SALES TEAM (ALL SWITCHED OFF UNTIL YOU SAY)"));
    const body = el("div", "st-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    api("/app/sales/leg").then((d) => draw(body, d))
      .catch((e) => { body.textContent = `Couldn't load the Sales team: ${e.message}`; });
    return c;
  };
})();
