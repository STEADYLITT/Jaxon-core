// ADR-247: the Marketing team (the Marketing leg) on Home. A simple board: each agent, its
// switch, its keys (set or missing, never the values), drafts waiting and posts out.
// Every switch starts off. Nothing here posts, sends or spends: drafts wait in Preview.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function agentRow(a, redraw) {
    const li = el("li", `mt-agent mt-${a.state}`);
    li.dataset.agent = a.key;
    const top = el("div", "mt-top");
    top.appendChild(el("b", "", a.name));
    top.appendChild(el("span", "mt-brain", a.brain));
    const state = el("span", `mt-state mt-state-${a.state}`,
      a.state === "manual" ? "your press" : a.state.toUpperCase());
    top.appendChild(state);
    li.appendChild(top);
    li.appendChild(el("p", "meta", a.job));
    if (a.on && a.auto) li.appendChild(el("p", "meta mt-auto", `Runs by itself: ${a.auto}`));
    const facts = [];
    if (a.waiting) facts.push(`${a.waiting} waiting in Preview`);
    if (a.keys.length) {
      facts.push(a.keys_missing.length ? `missing: ${a.keys_missing.join(", ")}`
        : "keys set");
    }
    if (a.needs.length) facts.push(`needs ${a.needs.join("; ")}`);
    if (facts.length) li.appendChild(el("p", "meta mt-facts", facts.join(" · ")));
    if (a.can_switch) {
      const b = el("button", `btn44 mt-switch${a.on ? "" : " ghost"}`,
        a.on ? "Switch off" : "Switch on");
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const r = await api(`/app/marketing/leg/switch/${encodeURIComponent(a.key)}`,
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
    [["on", "agents on"], ["waiting", "drafts waiting"], ["approved", "approved"],
      ["posted", "posted"]].forEach(([key, label]) => {
      const x = el("div", "kpi"); x.dataset.kpi = key;
      x.appendChild(el("span", "v", String(d.totals[key])));
      x.appendChild(el("span", "k", label));
      k.appendChild(x);
    });
    body.appendChild(k);
    body.appendChild(el("p", "meta", d.note));
    body.appendChild(el("p", "meta", `Selling: ${d.offers.map((o) => o.name).join(", ")}.`));
    const ol = el("ol", "mt-agents");
    d.agents.forEach((a) => ol.appendChild(agentRow(a, (b) => draw(body, b))));
    body.appendChild(ol);
    if (d.optimizer.length) {
      body.appendChild(el("h4", "", "Ad Optimizer says"));
      const ul = el("ul", "mt-opt");
      d.optimizer.forEach((s) => ul.appendChild(el("li", `mt-say-${s.say}`, s.line)));
      body.appendChild(ul);
    }
    const row = el("div", "pv-row");
    const go = el("button", "btn44 mt-draft", `Draft a sample week (${d.week})`);
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const r = await api("/app/marketing/leg/draft-week", { method: "POST", body: "{}" });
        window.toast44(r.message);
        draw(body, await api("/app/marketing/leg"));
      } catch (e) { window.toast44(`Couldn't draft: ${e.message}`, "err"); go.disabled = false; }
    });
    row.appendChild(go);
    body.appendChild(row);
  }

  window.marketingTeamCard = function () {
    const c = el("section", "c44 mt247");
    c.id = "mt247";
    c.appendChild(el("h3", "", "MARKETING TEAM (ALL SWITCHED OFF UNTIL YOU SAY)"));
    const body = el("div", "mt-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    api("/app/marketing/leg").then((d) => draw(body, d))
      .catch((e) => { body.textContent = `Couldn't load the Marketing team: ${e.message}`; });
    return c;
  };
})();
