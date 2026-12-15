// ADR-240: Jackson's CEO board. Ranked pitches with a verdict, each business as a live
// workflow (Idea -> Hands -> Approved -> Running -> Results), one list of what Jackson still
// needs from Steady, and every hand LIVE / MOCK / ERROR. Read-only: it refreshes every 30
// seconds while open. Uses app.js helpers ($, api, el, clear).
(function () {
  const usd = (n) => (n == null ? "?" : "$" + Math.round(n).toLocaleString("en-US"));
  let timer = null;

  function card(title) {
    const c = el("section", "c44");
    if (title) c.appendChild(el("h2", "s44-h", title));
    return c;
  }

  function tag(word) {
    return el("span", "ceo-tag " + String(word).split(" ")[0], word);
  }

  function kpis(b) {
    const row = el("div", "ceo-kpis");
    const live = b.hands.filter((h) => h.mode === "LIVE").length;
    [[b.waiting_on_yes, "waiting on your yes"], [b.active_launches, "launches running"],
      [`${live}/${b.hands.length}`, "hands live"],
      [b.daily_scan.on ? "On" : "Off", "daily idea scan"]].forEach(([v, l]) => {
      const k = el("div", "c44 ceo-kpi");
      k.appendChild(el("b", null, String(v)));
      k.appendChild(el("span", "ceo-why", l));
      row.appendChild(k);
    });
    return row;
  }

  function pitches(b) {
    const c = card("Jackson's pitches");
    if (!b.deals.length && !b.pitches.length) {
      c.appendChild(el("p", "quiet", "No ideas yet. The daily scan saves them here."));
      return c;
    }
    b.deals.forEach((d) => {
      const p = el("div", "ceo-pitch");
      p.appendChild(tag("BUY"));
      p.appendChild(el("b", null, d.address));
      p.appendChild(el("p", "ceo-say", d.say));
      const bits = [d.max_offer != null && `max offer ${usd(d.max_offer)}`,
        d.est_profit != null && `profit ${usd(d.est_profit)}`, d.sale_in].filter(Boolean);
      if (bits.length) p.appendChild(el("p", "ceo-why", bits.join(" · ")));
      c.appendChild(p);
    });
    b.pitches.forEach((x) => {
      const p = el("div", "ceo-pitch");
      p.appendChild(tag(x.verdict));
      p.appendChild(el("b", null, x.title));
      p.appendChild(el("p", "ceo-say", x.say));
      p.appendChild(el("p", "ceo-why", x.why));
      c.appendChild(p);
    });
    const go = el("a", "btn44 ghost", "Open Ideas to approve one");
    go.href = "#ideas";
    c.appendChild(go);
    return c;
  }

  function business(w) {
    const c = card(w.title);
    const flow = el("div", "ceo-flow");
    w.stages.forEach((s) => {
      const st = el("div", "ceo-stage " + s.state);
      st.appendChild(el("b", null, s.label));
      st.appendChild(el("span", null, s.detail));
      flow.appendChild(st);
    });
    c.appendChild(flow);
    if (w.agents.length) {
      c.appendChild(el("p", "ceo-why", "Agents on it this week: " + w.agents.map(
        (a) => `${a.name}${a.chief ? " (" + a.chief + ")" : ""} ${a.tasks}`).join(" · ")));
    }
    if (w.jobs.length) {
      const ul = el("ul", "ceo-list");
      w.jobs.forEach((j) => ul.appendChild(el("li", null, `${j.label}: ${j.title} (${j.reason})`)));
      c.appendChild(ul);
    }
    if (w.posts.length) {
      const ul = el("ul", "ceo-list");
      w.posts.forEach((p) => ul.appendChild(el("li", null,
        `${p.channel}: ${p.title || "post"} (post id ${p.post_id || "?"})`)));
      c.appendChild(el("p", "ceo-why", "Live posts"));
      c.appendChild(ul);
    }
    w.links.forEach((l) => {
      if (!/^https:\/\//.test(l.url)) return;
      const a = el("a", "ceo-why", `${l.title}: ${l.url}`);
      a.href = l.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      c.appendChild(a);
    });
    return c;
  }

  function needs(b) {
    const c = card("What I need from you");
    if (!b.needs.length) {
      c.appendChild(el("p", "quiet", "Nothing. Every launch has its hands."));
      return c;
    }
    c.appendChild(el("p", "ceo-why", `${b.needs.length} thing(s), once each. Rows marked "I check this" turn green by themselves once the key is in Railway (every ${b.sweep.every_min} min).`));
    b.needs.forEach((n) => {
      const d = el("details", "ceo-pitch");
      const s = el("summary");
      if (n.jackson_checks_it) s.appendChild(tag("I check this"));
      s.appendChild(el("b", null, n.title));
      s.appendChild(el("span", "ceo-why", " for " + n.for.map((f) => f.title).join(", ")));
      d.appendChild(s);
      if (n.why) d.appendChild(el("p", "ceo-say", n.why));
      if (n.railway.length) {
        d.appendChild(el("p", "ceo-why", "Railway: " + n.railway.map(
          (r) => `${r.name} ${r.set ? "(set)" : "(missing)"}`).join(", ")));
      }
      if (n.steps.length) {
        const ol = el("ol", "ceo-list");
        n.steps.forEach((t) => ol.appendChild(el("li", null, t)));
        d.appendChild(ol);
      }
      if (n.last_check) d.appendChild(el("p", "ceo-why", "Last check: " + n.last_check));
      c.appendChild(d);
    });
    return c;
  }

  function hands(b) {
    const c = card("Hands");
    const g = el("div", "ceo-hands");
    b.hands.forEach((h) => {
      const x = el("div", "ceo-hand");
      x.appendChild(tag(h.mode));
      x.appendChild(el("b", null, h.name));
      if (h.mode !== "LIVE" && h.without) x.appendChild(el("div", "ceo-why", h.without));
      if (h.missing.length) x.appendChild(el("div", "ceo-why", "Needs " + h.missing.join(", ")));
      g.appendChild(x);
    });
    c.appendChild(g);
    return c;
  }

  async function load() {
    const box = $("tab-ceo");
    if (!box.firstChild) box.appendChild(el("p", "quiet c44", "Loading the board…"));
    try {
      const b = await api("/app/ceo");
      clear(box);
      box.appendChild(kpis(b));
      box.appendChild(pitches(b));
      if (b.businesses.length) {
        box.appendChild(el("h2", "c44-h", "Businesses running"));
        b.businesses.forEach((w) => box.appendChild(business(w)));
      }
      box.appendChild(needs(b));
      box.appendChild(hands(b));
      box.appendChild(el("p", "quiet c44", b.rule));
    } catch (e) {
      clear(box);
      box.appendChild(el("p", "quiet c44", `Couldn't load the board (${e.message}).`));
    }
    clearTimeout(timer);
    timer = setTimeout(() => { if (document.body.dataset.tab === "ceo") load(); }, 30000);
  }

  function hook() {
    if (window.app44 && window.app44.loaders) window.app44.loaders.ceo = load;
    else setTimeout(hook, 50);
  }
  hook();
})();
