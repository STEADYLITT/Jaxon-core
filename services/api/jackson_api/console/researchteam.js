// ADR-249: the Research team (the Research leg) on Home. A simple board: each agent, its
// switch, its keys (set or missing, never the values), the weekly trend pull's switch and
// the latest top-three ideas report. Every switch starts off. Nothing here launches,
// posts, sends, scrapes or spends: the report is read-only.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function switchButton(a, redraw) {
    const b = el("button", `btn44 rt-switch${a.on ? "" : " ghost"}`,
      a.on ? "Switch off" : "Switch on");
    b.addEventListener("click", async () => {
      b.disabled = true;
      try {
        const r = await api(`/app/research/leg/switch/${encodeURIComponent(a.key)}`,
          { method: "POST", body: JSON.stringify({ on: !a.on }) });
        window.toast44(`${a.name} is ${r.on ? "on" : "off"}.`);
        redraw(r.board);
      } catch (e) { window.toast44(`Couldn't switch: ${e.message}`, "err"); b.disabled = false; }
    });
    return b;
  }

  function row(a, redraw) {
    const li = el("li", `rt-agent rt-${a.state}`);
    li.dataset.agent = a.key;
    const top = el("div", "rt-top");
    top.appendChild(el("b", "", a.name));
    if (a.brain) top.appendChild(el("span", "rt-brain", a.brain));
    top.appendChild(el("span", `rt-state rt-state-${a.state}`,
      a.state === "manual" ? "your press" : a.state.toUpperCase()));
    li.appendChild(top);
    li.appendChild(el("p", "meta", a.job));
    if (a.on && a.auto) li.appendChild(el("p", "meta rt-auto", `Runs by itself: ${a.auto}`));
    const facts = [];
    if (a.keys.length) {
      facts.push(a.keys_missing.length ? `missing: ${a.keys_missing.join(", ")}` : "keys set");
    }
    if (a.needs.length) facts.push(`needs ${a.needs.join("; ")}`);
    if (facts.length) li.appendChild(el("p", "meta rt-facts", facts.join(" · ")));
    if (a.can_switch) li.appendChild(switchButton(a, redraw));
    return li;
  }

  function report(body, rep) {
    body.appendChild(el("h4", "", rep ? `Top ideas for Jackson (${rep.week})`
      : "No report yet"));
    if (!rep) {
      body.appendChild(el("p", "meta", "Press Run research once now to score the ideas "
        + "already saved and see the top three."));
      return;
    }
    if (!rep.top.length) body.appendChild(el("p", "meta", "No open ideas in that window."));
    const ol = el("ol", "rt-top3");
    rep.top.forEach((t) => {
      const li = el("li", "", `${t.title}: ${t.score}/100`);
      if (t.fits && t.fits.length) li.appendChild(el("span", "meta", ` · fits ${t.fits.join(", ")}`));
      if (t.missing && t.missing.length) {
        li.appendChild(el("span", "meta", ` · missing ${t.missing.join(", ")}`));
      }
      ol.appendChild(li);
    });
    body.appendChild(ol);
    const more = el("details", "rt-report");
    more.appendChild(el("summary", "", "Read the whole report"));
    more.appendChild(el("pre", "rt-text", rep.text));
    body.appendChild(more);
  }

  function draw(body, d) {
    body.textContent = "";
    const k = el("div", "kpi44");
    [["on", "agents on"], ["pulls_on", "pulls on"], ["top", "top ideas"]].forEach(([key, label]) => {
      const x = el("div", "kpi"); x.dataset.kpi = key;
      x.appendChild(el("span", "v", String(d.totals[key])));
      x.appendChild(el("span", "k", label));
      k.appendChild(x);
    });
    body.appendChild(k);
    body.appendChild(el("p", "meta", d.note));
    const redraw = (b) => draw(body, b);
    const ol = el("ol", "rt-agents");
    d.agents.forEach((a) => ol.appendChild(row(a, redraw)));
    d.pulls.forEach((p) => ol.appendChild(row({ ...p, brain: "Apify", auto: null }, redraw)));
    body.appendChild(ol);
    report(body, d.report);
    const line = el("div", "pv-row");
    const go = el("button", "btn44 rt-run", "Run research once now");
    go.addEventListener("click", async () => {
      go.disabled = true;
      try {
        const r = await api("/app/research/leg/run", { method: "POST", body: "{}" });
        window.toast44(r.message);
        draw(body, await api("/app/research/leg"));
      } catch (e) { window.toast44(`Couldn't run: ${e.message}`, "err"); go.disabled = false; }
    });
    line.appendChild(go);
    body.appendChild(line);
  }

  window.researchTeamCard = function () {
    const c = el("section", "c44 rt249");
    c.id = "rt249";
    c.appendChild(el("h3", "", "RESEARCH TEAM (ALL SWITCHED OFF UNTIL YOU SAY)"));
    const body = el("div", "rt-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    api("/app/research/leg").then((d) => draw(body, d))
      .catch((e) => { body.textContent = `Couldn't load the Research team: ${e.message}`; });
    return c;
  };
})();
