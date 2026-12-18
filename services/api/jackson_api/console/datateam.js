// ADR-253: the Data team (the Data leg) on Home. A simple board: the money from real rows,
// the funnel, today's alarms, the last morning report, and each agent with its switch and
// its keys (set or missing, never the values). Every switch starts off. Data only reads
// Jackson's own rows: an alarm is an alert in Jackson, nobody is texted or emailed.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function usd(c) {
    return `$${((c || 0) / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function agentRow(a, redraw) {
    const li = el("li", `dt-agent dt-${a.state}`);
    li.dataset.agent = a.key;
    const top = el("div", "dt-top");
    top.appendChild(el("b", "", a.name));
    top.appendChild(el("span", "dt-brain", a.brain));
    top.appendChild(el("span", `dt-state dt-state-${a.state}`,
      a.state === "manual" ? "can't switch on" : a.state.toUpperCase()));
    li.appendChild(top);
    li.appendChild(el("p", "meta", a.job));
    if (a.on && a.auto) li.appendChild(el("p", "meta dt-auto", `Runs by itself: ${a.auto}`));
    const facts = [];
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
          const r = await api(`/app/data/leg/switch/${encodeURIComponent(a.key)}`,
            { method: "POST", body: JSON.stringify({ on: !a.on }) });
          window.toast44(`${a.name} is ${r.on ? "on" : "off"}.`);
          redraw(r.board);
        } catch (e) { window.toast44(`Couldn't switch: ${e.message}`, "err"); b.disabled = false; }
      });
      li.appendChild(b);
    }
    return li;
  }

  function kpi(box, key, value, label) {
    const x = el("div", "kpi"); x.dataset.kpi = key;
    x.appendChild(el("span", "v", value));
    x.appendChild(el("span", "k", label));
    box.appendChild(x);
  }

  function draw(body, d) {
    body.textContent = "";
    const m = d.money;
    const k = el("div", "kpi44");
    if (m.has_data) {
      kpi(k, "today", usd(m.today_cents), `in, last 24 h (${m.today_sales} sales)`);
      kpi(k, "week", usd(m.week_cents), `in, last 7 days (${m.week_sales} sales)`);
    } else {
      kpi(k, "today", "no data yet", "money in (no sale recorded)");
    }
    kpi(k, "ads", m.ads_has_data ? usd(m.ad_spend_to_date_cents) : "no data yet",
      "ad spend to date, as reported");
    kpi(k, "on", String(d.totals.on), "agents on");
    body.appendChild(k);
    if (m.has_data && m.week_refunds_cents) {
      body.appendChild(el("p", "meta", `Refunds in the last 7 days: ${usd(m.week_refunds_cents)} (already taken off).`));
    }
    if (m.ad_spend_since_report_cents != null) {
      body.appendChild(el("p", "meta", `Ad spend since the last report: ${usd(m.ad_spend_since_report_cents)}.`));
    }
    if (m.by_business.length) {
      body.appendChild(el("p", "meta dt-biz", "Last 7 days by business: "
        + m.by_business.map((b) => `${b.business} ${usd(b.sales_cents)} (${b.sales})`).join(" · ")));
    }
    const f = d.funnel;
    body.appendChild(el("p", "meta dt-funnel", f.has_data
      ? `Funnel, last 7 days: ${f.sent_7d} emails sent by Jackson · ${f.replies_7d} cold-email replies · ${f.booked_7d} booked a call · CRM now ${f.at_meeting_now} at meeting, ${f.won_now} won.`
      : "Funnel: no data yet."));
    body.appendChild(el("p", "meta", `Not seen: ${f.not_seen.join("; ")}.`));
    if (d.alarms.length) {
      body.appendChild(el("h4", "", "Alarms (last 24 hours)"));
      const ul = el("ul", "dt-alarms");
      d.alarms.forEach((a) => ul.appendChild(el("li", `dt-alarm-${a.alarm}`, a.message)));
      body.appendChild(ul);
    }
    if (d.report) {
      const det = el("details", "dt-report");
      det.appendChild(el("summary", "", `Morning report, ${d.report.day}`));
      det.appendChild(el("pre", "dt-report-text", d.report.text));
      body.appendChild(det);
    } else {
      body.appendChild(el("p", "meta", "No morning report saved yet."));
    }
    body.appendChild(el("p", "meta", d.note));
    const ol = el("ol", "dt-agents");
    d.agents.forEach((a) => ol.appendChild(agentRow(a, (b) => draw(body, b))));
    body.appendChild(ol);
    const row = el("div", "pv-row");
    const go = el("button", "btn44 dt-run", "Run the numbers now");
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const r = await api("/app/data/leg/run", { method: "POST", body: "{}" });
        window.toast44(r.message);
        draw(body, r.board);
      } catch (e) { window.toast44(`Couldn't run: ${e.message}`, "err"); go.disabled = false; }
    });
    row.appendChild(go);
    body.appendChild(row);
  }

  window.dataTeamCard = function () {
    const c = el("section", "c44 dt253");
    c.id = "dt253";
    c.appendChild(el("h3", "", "DATA TEAM (ALL SWITCHED OFF UNTIL YOU SAY)"));
    const body = el("div", "dt-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    api("/app/data/leg").then((d) => draw(body, d))
      .catch((e) => { body.textContent = `Couldn't load the Data team: ${e.message}`; });
    return c;
  };
})();
