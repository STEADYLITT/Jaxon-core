// The Jackson app (ADR-104): mobile-first tabs over the classic console. ADR-223: the app
// opened on the simple Home ("start", simple.js); ADR-240 opens on the CEO board ("ceo"); the old Home ("home", now "Everything"),
// Ideas, Ops and Spend open from More. "More" is also the full classic console. Uses app.js helpers
// ($, api, el, li, clear, money, ago).
(function () {
  const TABS = ["market", "org", "start", "ceo", "galaxy", "re", "home", "ideas", "ops", "spend", "brain", "more"];  // ADR-254: "galaxy"  // ADR-244: "brain"  // ADR-224: "re"; ADR-240: "ceo"
  const loaders = {};

  function tabFromHash() {
    const h = (location.hash || "").replace("#", "").split("/")[0];
    return TABS.includes(h) ? h : "market";  // ADR-258: Marketing is the first screen (was "galaxy", ADR-255)
  }

  function show(tab) {
    document.body.dataset.tab = tab;
    document.querySelectorAll("#tabs button").forEach((b) => {
      // ADR-223: the bar has Home and More; the old Home, Ideas, Ops and Spend sit under More
      const here = b.dataset.tab === tab || (b.dataset.tab === "market" && tab === "org")  // ADR-259
        || (b.dataset.tab === "more" && !["market", "org", "start", "re", "ceo", "galaxy"].includes(tab));
      b.setAttribute("aria-current", here ? "page" : "false");
    });
    const p = loaders[tab] ? loaders[tab]() : null;
    if (tab === "more" && window.renderFirstSale) window.renderFirstSale();  // ADR-142: fresh
    if (tab === "more" && window.renderProposals) window.renderProposals();  // ADR-145
    if (tab === "more" && window.renderPreview) window.renderPreview();  // ADR-161
    window.scrollTo(0, 0);  // ADR-156: More with no anchor opens on the first-sale page
    // ADR-140: "#home/posts44" or "#more/cx-h" opens the tab and scrolls to that section
    const anchor = (location.hash.replace("#", "").split("/")[1] || "");
    if (anchor && /^[a-z0-9-]+$/.test(anchor) && (tab === "home" || tab === "more")) {
      // sections above it can still grow as their rows load (slow phones take seconds), so keep
      // pulling it to the top until it has held still for a moment, for up to 4 seconds
      let last = null, still = 0, tries = 0;
      const go = () => {
        const t = document.getElementById(anchor);
        if (t) {
          t.scrollIntoView({ block: "start" });
          const y = Math.round(t.getBoundingClientRect().top);
          still = y === last ? still + 1 : 0; last = y;
        }
        if (still < 3 && ++tries < 20) setTimeout(go, 200);
      };
      Promise.resolve(p).then(() => setTimeout(go, 80));
    }
  }

  // ADR-140: the ONE next thing for Steady, in plain words, with where to do it
  const NEXT_KIND = { steady: "DO THIS NEXT", jackson: "NOTHING FOR YOU YET", wait: "NOTHING TO DO" };
  // ADR-155: how sales reach Jackson while the Whop webhook isn't set, with the last check
  function minsAgo(iso) {
    const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    return m < 1 ? "just now" : m < 120 ? `${m} min ago` : `${Math.round(m / 60)} h ago`;
  }
  function salesCheckLine(sc) {
    if (!sc || sc.mode === "webhook") return null;
    let t = sc.words;
    if (sc.mode === "poll") {
      t += sc.last_at ? ` Last checked ${minsAgo(sc.last_at)}${sc.last_ok === false ? " (it failed: " + (sc.last_error || "see Ops") + ")" : ""}.`
        : " First check is queued.";
    }
    return el("p", `nx-sc sc-${sc.mode}`, t);
  }
  window.salesCheckLine = salesCheckLine;
  function nextBox(n, sc) {
    const c = el("div", `next44 who-${n.who}`);
    c.id = "next44"; c.dataset.key = n.key;
    c.appendChild(el("p", "nx-k", `${NEXT_KIND[n.who] || "NEXT"}${n.total ? ` · ${n.done} of ${n.total} steps done` : ""}`));
    c.appendChild(el("p", "nx-t", n.text));
    const scl = salesCheckLine(sc);
    if (scl) c.appendChild(scl);
    const row = el("div", "nx-go");
    if (n.where) {
      const a = el("a", "btn44", `Go: ${n.where.label}`);
      a.href = `#${n.where.tab}/${n.where.anchor}`;
      row.appendChild(a);
    }
    if (n.total) {  // ADR-142: every step, done or not
      const all = el("a", "btn44 ghost nx-all", "Every step");
      all.href = "#more/ready44";
      row.appendChild(all);
    }
    if (n.link) {
      const l = el("a", "btn44 ghost", "Open it");
      l.href = n.link; l.target = "_blank"; l.rel = "noopener";
      row.appendChild(l);
    }
    if (row.childNodes.length) c.appendChild(row);
    return c;
  }

  function card(cls, title) {
    const c = el("section", `c44 ${cls || ""}`);
    if (title) c.appendChild(el("h3", "c44-h", title));
    return c;
  }

  // --- Home ---------------------------------------------------------------------------
  loaders.home = async function () {
    const box = $("tab-home");
    try {
      let tz = "";
      try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { tz = ""; }
      const h = await api(`/app/home${tz ? `?tz=${encodeURIComponent(tz)}` : ""}`);
      clear(box);
      // ADR-210: City views only when Steady turns them on (nothing is deleted)
      document.body.dataset.city = h.views && h.views.city ? "on" : "off";
      // ADR-210: Real Estate is the default Home; the other businesses follow
      const re = el("section", "c44 re-home");
      re.id = "re210";
      re.appendChild(el("h2", "home-sec", "REAL ESTATE"));
      re.appendChild(el("p", "meta", "Find deals, run the numbers, fund them, track every dollar. Nothing is sent, bought or charged without your yes."));
      box.appendChild(re);
      if (window.intakeCard) box.appendChild(window.intakeCard());  // ADR-206: property intake
      if (window.reBriefCard) box.appendChild(window.reBriefCard());  // ADR-196: RE brief
      if (window.rePipeCard) box.appendChild(window.rePipeCard());  // ADR-197: RE pipeline
      if (window.reOutcomesCard) box.appendChild(window.reOutcomesCard());  // ADR-204: RE outcomes
      if (window.flipCard) box.appendChild(window.flipCard());  // ADR-186: Steady's priority
      if (window.reHubCard) box.appendChild(window.reHubCard());  // ADR-192: Lead Source Hub
      if (window.reTeamCard) box.appendChild(window.reTeamCard());  // ADR-205: RE team + make it real
      const other = el("section", "c44 other-home");
      other.id = "other210";
      other.appendChild(el("h2", "home-sec", "OTHER BUSINESSES"));
      box.appendChild(other);
      // ADR-156: on a phone the ONE next step leads the other businesses
      const phone = window.matchMedia && window.matchMedia("(max-width: 640px)").matches;
      if (phone && h.next) {
        const top = el("section", "c44 next-top");
        top.id = "next-top";
        top.appendChild(nextBox(h.next, h.sales_check));
        box.appendChild(top);
      }
      if (h.overnight) box.appendChild(overnightCard(h.overnight));  // ADR-149
      if (h.safe) box.appendChild(safeCard(h.safe));  // ADR-154
      box.appendChild(realityCard(phone ? null : h.next, h.sales_check));  // ADR-140
      if (window.launchCard) box.appendChild(window.launchCard(h.kits));  // ADR-215: Idea to Launch (after the one next step, ADR-156)
      if (h.pilot && window.pilotCard) box.appendChild(window.pilotCard(h.pilot, () => loaders.home()));  // ADR-164
      if (h.pivot) box.appendChild(pivotCard(h.pivot));  // ADR-158
      if (h.preview) box.appendChild(previewCard(h.preview));  // ADR-161
      if (h.marketing) box.appendChild(weekCard(h.marketing.week));  // ADR-162
      if (h.marketing) box.appendChild(teamCard(h.marketing.team));
      if (h.pilot && window.kitCard) box.appendChild(window.kitCard(() => loaders.home()));  // ADR-175
      if (h.marketing && window.marketingTeamCard) box.appendChild(window.marketingTeamCard());  // ADR-247
      if (window.offersTeamCard) box.appendChild(window.offersTeamCard());  // ADR-250
      if (h.marketing && window.deliveryTeamCard) box.appendChild(window.deliveryTeamCard());  // ADR-251
      if (window.retentionTeamCard) box.appendChild(window.retentionTeamCard());  // ADR-252
      if (window.dataTeamCard) box.appendChild(window.dataTeamCard());  // ADR-253
      if (h.say) box.appendChild(sayCard(h.say));  // ADR-157
      if (h.pick) box.appendChild(topPickCard(h.pick));  // ADR-146
      if (h.marketing && window.salesTeamCard) box.appendChild(window.salesTeamCard());  // ADR-248
      if (window.researchTeamCard) box.appendChild(window.researchTeamCard());  // ADR-249
      const m = card("msg", "Jackson");
      m.appendChild(el("p", "msg-found", h.message.found));
      m.appendChild(el("p", "msg-rec", h.message.recommend));
      if (h.message.mock.length) {
        m.appendChild(el("p", "chip mock", `MOCK until ${h.message.mock.join(", ")} ${h.message.mock.length > 1 ? "are" : "is"} set`));
      }
      if (h.message.top_idea_id) {
        const b = el("button", "btn44", "Open the idea");
        b.addEventListener("click", () => { location.hash = `ideas/${h.message.top_idea_id}`; });
        m.appendChild(b);
      }
      box.appendChild(m);
      listenForSales();
      const k = el("div", "kpi44");
      h.kpis.forEach((x) => {
        const t = el("div", `kpi ${x.key}`); t.dataset.kpi = x.key;
        t.appendChild(el("span", "v", x.value == null ? "—" : x.unit === "cents" ? money(x.value)
          : Number(x.value).toLocaleString()));
        t.appendChild(el("span", "k", x.label));
        if (x.note) t.appendChild(el("span", "n", x.note));
        if (x.key === "yes" && x.value) t.classList.add("hot");
        k.appendChild(t);
      });
      box.appendChild(k);
      box.appendChild(postsCard(h.posts));
      const a = card("act", "Recent activity");
      const ol = el("ol", "act44");
      if (!h.activity.length) ol.appendChild(el("li", "quiet", "No work yet."));
      h.activity.forEach((x) => {
        const row = el("li", `st-${x.status}`);
        row.appendChild(el("span", "dot", ""));
        const body = el("div", "");
        body.appendChild(el("b", "", x.agent));
        body.appendChild(el("span", "t", ` ${x.title}`));
        body.appendChild(el("div", "o", `${x.outcome}${x.cost_usd ? ` · $${x.cost_usd.toFixed(4)}` : ""}`));
        row.appendChild(body);
        row.appendChild(el("time", "", ago(x.at)));
        ol.appendChild(row);
      });
      a.appendChild(ol);
      box.appendChild(a);
      // ADR-210: the City stays, behind this switch
      const v = card("views210", "Views"); v.id = "views210";
      const lab = document.createElement("label"); lab.className = "views-city";
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = document.body.dataset.city === "on";
      lab.appendChild(cb); lab.appendChild(document.createTextNode(" Show City views (the 3D City and its links)"));
      cb.addEventListener("change", async () => {
        try {
          const r = await api("/app/views", { method: "PUT", body: JSON.stringify({ city: cb.checked }) });
          document.body.dataset.city = r.city ? "on" : "off";
          window.toast44(r.city ? "City views on." : "City views hidden. Nothing was deleted.");
        } catch (e) { cb.checked = !cb.checked; window.toast44(`Couldn't change: ${e.message}`, "err"); }
      });
      v.appendChild(lab);
      box.appendChild(v);
    } catch (e) { clear(box); box.appendChild(el("p", "quiet", `Couldn't load Home (${e.message}).`)); }
  };

  // --- Live sales (ADR-128): a real Whop sale shows on Home within seconds -------------------
  let salesListening = false;
  async function listenForSales() {
    if (salesListening) return;
    salesListening = true;
    let after = null;  // the stream says where it starts; reconnects resume from there
    for (;;) {
      try {
        const qs = after === null ? "from_now=true" : `after=${after}`;
        const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/city/stream?${qs}&timeout=${Math.min(state.eventsTimeout || 25, 55)}`,
          { headers: { Authorization: `Bearer ${await bearer()}` } });
        if (!r.ok || !r.body) throw new Error(String(r.status));
        const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let i;
          while ((i = buf.indexOf("\n\n")) >= 0) {
            const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
            const id = /^id: (\d+)/m.exec(chunk); const data = /^data: (.*)$/m.exec(chunk);
            if (id) after = Number(id[1]);
            if (!data) continue;
            const ev = JSON.parse(data[1]);
            if (ev.type === "sale.rehearsal") {  // ADR-152: a TEST sale, never counted
              const p = ev.payload || {};
              window.toast44(`TEST sale: $${(Number(p.amount_cents || 0) / 100).toFixed(2)}. Rehearsal only: not real money, not counted.`);
              document.body.dataset.lastRehearsal = String(ev.id);
            }
            if (ev.type === "revenue.recorded" || ev.type === "member.joined") {
              const p = ev.payload || {};
              window.toast44(ev.type === "revenue.recorded"
                ? `New sale: $${(Number(p.amount_cents || 0) / 100).toFixed(2)} (${p.source || "verified"})`
                : "New member joined (Whop)");
              document.body.dataset.lastSale = String(ev.id);
              if (document.body.dataset.tab === "home" && loaders.home) loaders.home();
            }
          }
        }
      } catch (_) { /* reconnect below */ }
      await new Promise((res) => { setTimeout(res, 2000); });
    }
  }

  // --- REALITY TEST (ADR-126): both tracks, real numbers only --------------------------------
  const dollars = (c) => `$${(Number(c || 0) / 100).toFixed(2)}`;
  function trackBox(t, label, kind) {
    const b = el("div", "rt-track"); b.dataset.track = kind;
    b.appendChild(el("h4", "", `${label}: ${t.name}`));
    const nums = el("div", "rt-nums");
    [["Steps", `${t.done}/${t.steps.length}`], ["Posted", t.posted], ["Leads", t.leads],
      ["Real sales", t.sales], ["Real $ in", dollars(t.cents_in)], ["Real $ out", dollars(t.cents_out)]]
      .forEach(([k, v]) => {
        const n = el("div", "rt-n"); n.dataset.num = k;
        n.append(el("b", "", String(v)), el("span", "", k)); nums.appendChild(n);
      });
    b.appendChild(nums);
    if (t.out_note) b.appendChild(el("p", "meta rt-out", t.out_note));
    const ol = el("ol", "rt-steps");
    t.steps.forEach((s) => {
      const li2 = el("li", s.done ? "done" : "todo"); li2.dataset.step = s.key;
      li2.appendChild(el("span", "", `${s.done ? "✓" : "○"} ${s.label}`));
      if (s.note) {
        if (/^https:\/\//.test(s.note)) {
          const a = el("a", "rt-link", s.note); a.href = s.note; a.target = "_blank"; a.rel = "noopener";
          li2.appendChild(a);
        } else li2.appendChild(el("small", s.mock ? "mock" : "", ` ${s.mock ? "MOCK " : ""}${s.note}`));
      }
      ol.appendChild(li2);
    });
    b.appendChild(ol);
    if (t.note) b.appendChild(el("p", "meta", t.note));
    return b;
  }
  function realityCard(next, sc) {
    const c = card("reality44", "REALITY TEST");
    c.id = "reality44";
    if (next) c.appendChild(nextBox(next, sc));
    c.appendChild(el("p", "meta", "Can Jackson find it, build it and sell it, with real money in? " +
      "Nothing goes public, is posted or charges anyone until you press Approve or Post."));
    const body = el("div", "rt-body"); c.appendChild(body);
    api("/app/reality").then((r) => {
      if (!r.track_a && !r.track_b) {
        body.appendChild(el("p", "quiet", "Not started yet."));
        const go = el("button", "btn44", "Start the reality test");
        go.id = "rt-start";
        go.addEventListener("click", async () => {
          try { const s = await api("/app/reality/start", { method: "POST" });
            window.toast44(s.queued.join(" · ") || "Already running."); loaders.home(); }
          catch (e) { window.toast44(`Couldn't start: ${e.message}`, "err"); }
        });
        body.appendChild(go);
        return;
      }
      if (r.track_a) {
        const a = trackBox(r.track_a, "Track A", "a");
        const ck = el("div", "rt-recheck");
        ck.appendChild(el("span", "meta", r.track_a.checkout_link
          ? `Checkout: ${r.track_a.checkout_source || "Whop"}.` : "No real checkout link yet."));
        const re = el("button", "btn44 ghost", "Re-check Whop"); re.id = "rt-recheck";
        re.addEventListener("click", async () => {
          re.disabled = true; re.textContent = "Checking Whop…";
          try {
            const o = await api("/app/reality/checkout/refresh", { method: "POST" });
            window.toast44(o.url ? `Whop checkout found: ${o.url} (${o.drafts_updated} draft(s) updated).`
              : o.note, o.url ? "ok" : "err");
            loaders.home();
          } catch (e) { window.toast44(`Couldn't check Whop: ${e.message}`, "err"); re.disabled = false; re.textContent = "Re-check Whop"; }
        });
        ck.appendChild(re); a.appendChild(ck);
        if (!r.track_a.checkout_link) {
          const f = el("div", "rt-checkout");
          f.appendChild(el("p", "", "Jackson couldn't read STU's checkout from Whop (reason above). " +
            "Until there is a real link, every post shows a marked PLACEHOLDER and can't be posted."));
          const inp = document.createElement("input");
          inp.type = "url"; inp.placeholder = "https://… your real checkout link"; inp.id = "rt-checkout-url";
          const save = el("button", "btn44", "Set checkout link");
          save.addEventListener("click", async () => {
            try {
              const out = await api("/app/reality/checkout", { method: "POST", body: JSON.stringify({
                business_id: r.track_a.business_id, url: inp.value.trim() }) });
              window.toast44(`Checkout link set: ${out.drafts_updated} draft(s) updated.`);
              loaders.home();
            } catch (e) { window.toast44(`Couldn't set it: ${e.message}`, "err"); }
          });
          f.append(inp, save);
          a.appendChild(f);
        }
        body.appendChild(a);
      }
      if (r.track_b) {
        const t = r.track_b;
        const b = trackBox(t, "Track B", "b");
        b.appendChild(el("p", "rt-clock", `Day ${t.day} of ${t.days} · ${dollars(t.cents_out)} of ` +
          `${dollars(t.cap_cents)} cap · goal: ${t.goal}`));
        if (t.stop_now) b.appendChild(el("p", "rt-stop", `STOP RULE MET: ${t.stop_rule}`));
        if (t.plan) {
          const d = el("details", "rt-plan"); d.appendChild(el("summary", "", "The one-page plan"));
          d.appendChild(el("pre", "", t.plan)); b.appendChild(d);
        }
        body.appendChild(b);
      }
    }).catch((e) => body.appendChild(el("p", "quiet", `Couldn't load the reality test (${e.message}).`)));
    return c;
  }

  // ADR-158: day 8 of a Track B test with no real sale: one pivot to pick (or keep going)
  const PIVOT_DONE = { price: "New price", hook: "New hook", idea: "New idea", keep: "Keep going" };
  function pivotCard(p) {
    const c = card("pivot58", "Track B: pivot?");
    c.id = "pivot58";
    c.appendChild(el("p", "pv-head", `${p.name}: day ${p.day} of ${p.days}, no real sale yet, ` +
      `$${(p.cents_out / 100).toFixed(2)} of $${(p.cap_cents / 100).toFixed(0)} used.`));
    c.appendChild(el("p", "meta pv-rule", p.rule));
    if (p.decided) {
      const r = p.decided.result || {};
      const d = el("div", "pv-done");
      d.appendChild(el("b", "", `You picked: ${PIVOT_DONE[p.decided.choice] || p.decided.choice}. `));
      const bits = [];
      if (r.drafts_changed != null) bits.push(`${r.drafts_changed} draft(s) changed: they need your Post again`);
      if (r.for_you) bits.push(`For you: ${r.for_you}`);
      d.appendChild(el("span", "", bits.join(". ") || "Nothing else changed."));
      c.appendChild(d);
      return c;
    }
    if (p.stopped) { c.appendChild(el("p", "quiet", "This test was stopped by the stop rule.")); return c; }
    const ul = el("div", "pv-opts");
    p.options.forEach((o) => {
      const it = el("div", "pv-opt"); it.dataset.key = o.key;
      it.appendChild(el("b", "", o.title));
      it.appendChild(el("p", "", o.why));
      it.appendChild(el("p", "meta", o.does));
      const b = el("button", o.key === "keep" ? "btn44 ghost" : "btn44", o.key === "keep" ? "Keep going" : "Pick this");
      b.addEventListener("click", async () => {
        const ok = await window.ask44(`${o.title}?`, `${o.does}\n\nNothing is posted, sent or charged.`, { ok: "Pick it" });
        if (!ok) return;
        b.disabled = true;
        try {
          await api("/app/pivot/decide", { method: "POST", body: JSON.stringify({ business_id: p.business_id, choice: o.key }) });
          window.toast44(`${PIVOT_DONE[o.key]}: done. Nothing was posted or sent.`);
          loaders.home();
        } catch (e) { b.disabled = false; window.toast44(`Couldn't apply it: ${e.message}`, "err"); }
      });
      it.appendChild(b);
      ul.appendChild(it);
    });
    c.appendChild(ul);
    return c;
  }

  // ADR-157: STU's weekly set (3 posts, 2 DMs, 1 email, A and B) and what to say today
  const SAY_STATE = { waiting: "Waiting for your yes", approved_A: "A approved (you send it)",
    approved_B: "B approved (you send it)", rejected: "Rejected",
    in_review: "Draft: ready to Post", draft: "Draft (needs a fix)", approved: "Approved, NOT posted",
    published: "Posted", scheduled: "Scheduled", rejected: "Rejected", gone: "Removed" };
  function sayCard(s) {
    const c = card("say57", "What to say today");
    c.id = "say57";
    const set = s.set;
    const fresh = el("button", "btn44 ghost", set ? "Write a fresh set now" : "Write this week's set now");
    fresh.id = "say-fresh";
    fresh.addEventListener("click", async () => {
      fresh.disabled = true;
      try { const r = await api("/app/say/start", { method: "POST", body: "{}" });
        window.toast44(`${r.queued}. It shows here when it's written.`); }
      catch (e) { window.toast44(`Couldn't queue it: ${e.message}`, "err"); fresh.disabled = false; }
    });
    if (!set) {
      c.appendChild(el("p", "quiet", "STU's posts, DMs and email for this week aren't written yet" +
        (s.next_at ? ` (queued for ${new Date(s.next_at).toLocaleString()}).` : ".")));
      c.appendChild(fresh);
      return c;
    }
    c.dataset.week = set.week;
    c.appendChild(el("p", "say-head", `This week (${set.week}): 3 posts, 2 DMs, 1 email for Steady Trades University, ` +
      `each with version A and B. ${set.waiting ? `${set.waiting} waiting for your yes.` : "Nothing waiting for your yes."}`));
    if (set.mock) c.appendChild(el("p", "chip mock", "MOCK until ANTHROPIC_API_KEY is set: these are placeholders, not real drafts"));
    if (!set.link_real) c.appendChild(el("p", "say-ph", "No real checkout link yet: every draft carries the marked PLACEHOLDER and posts can't go out. Set it in the Reality Test card."));
    const t = set.today_post;
    const tp = el("div", "say-today");
    if (t) {
      tp.dataset.post = t.id;
      tp.appendChild(el("b", "", t.today ? "Today's post: " : `Next post (${t.day}): `));
      tp.appendChild(el("span", "", t.hook || "(see the draft)"));
      tp.appendChild(el("p", "meta", `A: ${t.angle || "first angle"} · B: ${t.angle_b || "none"} · ${SAY_STATE[t.status] || t.status}`));
      const a = el("a", "say-go", "Open it in Posts (Use B, Post now)"); a.href = "#home/posts44";
      tp.appendChild(a);
    } else tp.appendChild(el("p", "quiet", "All 3 posts' days have passed: write a fresh set."));
    c.appendChild(tp);
    const ul = el("ul", "say-msgs");
    set.messages.forEach((m) => {
      const it = el("li", `say-${m.status}`);
      it.dataset.key = m.key;
      const to = m.to;
      it.appendChild(el("b", "", `${m.kind === "dm" ? `DM ${m.n}` : "Email"} to ${to.who}${to.count ? ` (${to.count} real)` : ""}: `));
      it.appendChild(el("span", "say-st", SAY_STATE[m.status] || m.status));
      it.appendChild(el("p", "meta", to.why + (to.names && to.names.length ? `. Names: ${to.names.join(", ")}` : "")));
      if (to.send_from) it.appendChild(el("p", "meta", `Sent from: ${to.send_from}.`));
      ["a", "b"].forEach((side) => {
        const v = m[side];
        if (!v) return;
        const d = el("details", `say-v say-${side}`);
        const ok = (v.checks || []).filter((k) => k.ok).length;
        d.appendChild(el("summary", "", `Version ${side.toUpperCase()} (${v.angle}) · ${ok} of ${(v.checks || []).length} checks pass`));
        if (v.subject) d.appendChild(el("p", "say-subj", `Subject: ${v.subject}`));
        d.appendChild(el("pre", "ab-text", v.text));
        const cl = el("ul", "ab-checks");
        (v.checks || []).forEach((k) => cl.appendChild(el("li", k.ok ? "ok" : "no", `${k.ok ? "✓" : "✗"} ${k.words}`)));
        d.appendChild(cl);
        it.appendChild(d);
      });
      const row = el("div", "say-act");
      const go = async (choice, btn) => {
        btn.disabled = true;
        try {
          const r = await api("/app/say/decide", { method: "POST", body: JSON.stringify({
            run_id: set.run_id, key: m.key, choice }) });
          if (choice === "reject") window.toast44("Rejected. Nothing was sent.");
          else {
            let copied = false;
            try { await navigator.clipboard.writeText((r.subject ? `Subject: ${r.subject}\n\n` : "") + r.text); copied = true; } catch (_) { copied = false; }
            window.toast44(`Version ${choice} approved. Nothing was sent: you send it${copied ? " (copied)" : ""}.`);
          }
          loaders.home();
        } catch (e) { btn.disabled = false; window.toast44(`Couldn't save: ${e.message}`, "err"); }
      };
      const ya = el("button", "btn44 say-ya", "Approve A");
      ya.addEventListener("click", () => go("A", ya));
      row.appendChild(ya);
      if (m.b) { const yb = el("button", "btn44 say-yb", "Approve B"); yb.addEventListener("click", () => go("B", yb)); row.appendChild(yb); }
      const no = el("button", "btn44 ghost say-no", "Reject");
      no.addEventListener("click", () => go("reject", no));
      row.appendChild(no);
      it.appendChild(row);
      ul.appendChild(it);
    });
    c.appendChild(ul);
    const row = el("div", "nx-go");
    row.append(fresh);
    c.appendChild(row);
    c.appendChild(el("p", "meta", "Approving a DM or the email approves those words only: nothing is sent from here. You send the version you picked, and Jackson counts what comes back."));
    return c;
  }

  // --- Posts: what really went out vs only drafted (ADR-125) ------------------------------
  const STATE44 = { posted: "Posted", mock_posted: "MOCK (not really posted)",
    approved_not_posted: "Approved, NOT posted", in_review: "Draft", draft: "Draft",
    scheduled: "Scheduled", failed: "Failed", rejected: "Rejected" };
  // ADR-146: Jackson's top pick today (Track B scoring), with every line's coverage
  function host(u) { try { return new URL(u).hostname; } catch (_) { return u; } }
  // ADR-149: the nightly self-report: what Jackson did, what it spent, the one thing for you
  function reviewCard() {  // ADR-153: the weekly review: tried, sold, stopped
    const c = card("review53", "This week: tried, sold, stop");
    c.id = "review53";
    api("/app/review").then((r) => {
      c.appendChild(el("p", "rv-head", r.headline));
      if (r.tried.length) {
        const ul = el("ul", "rv-tried");
        r.tried.forEach((t) => {
          const it = el("li", `rv-${t.verdict.key}`);
          it.dataset.verdict = t.verdict.key;
          it.appendChild(el("b", "", `${t.name} `));
          it.appendChild(el("span", "meta", `(${t.kind}) `));
          it.appendChild(el("span", "", `Since the test started: ${t.posted} posted, ${t.sales} real sale(s), ` +
            `$${(t.cents_in / 100).toFixed(2)} in, $${(t.cents_out / 100).toFixed(2)} out. `));
          it.appendChild(el("span", "rv-verdict", t.verdict.words));
          ul.appendChild(it);
        });
        c.appendChild(ul);
      }
      const s = r.sold;
      c.appendChild(el("p", "rv-sold", s.sales
        ? `Sold this week: ${s.items.map((i) => `${i.name} ${i.sales} ($${(i.cents / 100).toFixed(2)})`).join(", ")}`
        : "Sold this week: nothing yet (only verified Whop/Shopify/Stripe sales count; TEST sales never do)."));
      if (r.todo.length) {
        c.appendChild(el("h4", "", "For you"));
        const ul = el("ul", "rv-todo");
        r.todo.forEach((x) => ul.appendChild(el("li", "", x)));
        c.appendChild(ul);
      }
    }).catch((e) => c.appendChild(el("p", "quiet", `Couldn't load the review (${e.message}).`)));
    return c;
  }

  function safeCard(s) {  // ADR-154: safe to leave running?
    const c = card("safe54", "Safe to leave running?");
    c.id = "safe54";
    c.dataset.safe = s.safe ? "yes" : "no";
    c.appendChild(el("p", `sf-head ${s.safe ? "ok" : "no"}`, `${s.safe ? "✓" : "✗"} ${s.headline}`));
    const ul = el("ul", "sf-checks");
    s.checks.forEach((x) => {
      const it = el("li", x.ok ? (x.warn ? "warn" : "ok") : "no");
      it.dataset.check = x.key;
      it.appendChild(el("span", "", `${x.ok ? (x.warn ? "!" : "✓") : "✗"} ${x.words}`));
      if (x.fix) it.appendChild(el("span", "sf-fix", ` Fix: ${x.fix}`));
      ul.appendChild(it);
    });
    c.appendChild(ul);
    c.appendChild(el("p", "meta", s.railway_backups));
    return c;
  }

  function overnightCard(r) {
    const c = card("night49", "Overnight");
    c.id = "night49";
    const t = (iso) => new Date(iso).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
    c.appendChild(el("p", "ng-when", `${t(r.from)} → ${t(r.to)}`));
    c.appendChild(el("p", "ng-head", r.headline));
    if (r.lines.length) {
      const ul = el("ul", "ng-lines");
      r.lines.forEach((x) => ul.appendChild(el("li", /^MOCK/.test(x) ? "mock" : "", x)));
      c.appendChild(ul);
    }
    c.appendChild(el("p", "ng-spent", `Spent: ${r.spent.words}`));
    const one = el("div", "ng-one");
    one.dataset.source = r.one_thing.source;
    one.appendChild(el("b", "", "The one thing for you: "));
    one.appendChild(el("span", "", r.one_thing.text));
    const w = r.one_thing.where;
    if (w && w.tab) {
      const a = el("a", "ng-go", `Go: ${w.label}`);
      a.href = `#${w.tab}/${w.anchor}`;
      one.appendChild(el("br"));
      one.appendChild(a);
    }
    c.appendChild(one);
    return c;
  }

  function topPickCard(t) {
    const c = card("pick46", "Jackson's top pick today");
    c.id = "pick46";
    const p = t.pick;
    if (!p) {
      c.appendChild(el("p", "quiet", "No sourced idea to pick yet. The daily scan picks one when it finds a source (no source, no idea)."));
      return c;
    }
    c.dataset.idea = p.id;
    if (!t.fresh) c.appendChild(el("p", "chip stale", `From an older scan (${(t.as_of || "").slice(0, 10)}): today's scan has no new sourced idea yet`));
    c.appendChild(el("p", "pk-t", p.title));
    c.appendChild(el("p", "pk-m", `${p.line_name}${p.price_usd ? ` · sells at $${p.price_usd}` : ""} · odds ${Math.round(p.probability * 100)}%`));
    if (p.test.offer) c.appendChild(el("p", "pk-offer", `The offer: ${p.test.offer}`));
    const why = el("ul", "pk-why");
    p.why.slice(0, 3).forEach((w) => why.appendChild(el("li", "", w)));
    c.appendChild(why);
    if (p.blockers.length) c.appendChild(el("p", "pk-block", `Before it can start: ${p.blockers.join("; ")}`));
    c.appendChild(el("p", "pk-test", `The test: ${p.test.goal}, under $${p.test.cap_usd}, no ad spend.${p.test.first_steps.length ? ` First: ${p.test.first_steps.join("; ")}.` : ""}`));
    const src = el("p", "pk-src", "Sources: ");
    p.sources.slice(0, 3).forEach((s, i) => {
      const a = el("a", "", host(s.url));
      a.href = s.url; a.target = "_blank"; a.rel = "noopener nofollow";
      if (i) src.appendChild(document.createTextNode(", "));
      src.appendChild(a);
    });
    c.appendChild(src);
    const row = el("div", "nx-go");
    const open = el("button", "btn44", "Open the idea");
    open.addEventListener("click", () => { location.hash = `ideas/${p.id}`; });
    row.appendChild(open);
    c.appendChild(row);
    const d = el("details", "pk-lines");
    d.appendChild(el("summary", "", `Every line today: ${t.covered} of ${t.lines} have a sourced idea`));
    const ul = el("ul", "pk-ll");
    t.by_line.forEach((b) => {
      const li = el("li", b.ideas_today ? "has" : "none");
      li.dataset.line = b.line;
      li.appendChild(el("b", "", b.name));
      li.appendChild(el("span", "", b.ideas_today ? ` ${b.ideas_today} idea(s)${b.best ? ` · best: ${b.best.title}` : ""}${b.note ? ` · ${b.note}` : ""}` : ` ${b.note}`));
      ul.appendChild(li);
    });
    d.appendChild(ul);
    c.appendChild(d);
    return c;
  }

  // ADR-147: this draft's A/B: its angle, the quality checks, the other version, one tap
  function abBox(x) {
    const b = el("div", "ab47"); b.dataset.chosen = x.ab.chosen;
    b.appendChild(el("p", "ab-now", `Version ${x.ab.chosen} (${x.ab.angle || "first angle"}) is the one that would post.`));
    if (x.ab.checks.length) {
      const ul = el("ul", "ab-checks");
      x.ab.checks.forEach((k) => ul.appendChild(el("li", k.ok ? "ok" : "no", `${k.ok ? "✓" : "✗"} ${k.words}`)));
      b.appendChild(ul);
    }
    const mine = el("details", "ab-mine");
    mine.appendChild(el("summary", "", `See version ${x.ab.chosen}`));
    mine.appendChild(el("pre", "ab-text", x.body || ""));
    b.appendChild(mine);
    const d = el("details", "ab-other");
    const other = x.ab.chosen === "A" ? "B" : "A";
    d.appendChild(el("summary", "", `See version ${other} (${x.ab.other_angle || "another angle"})`));
    d.appendChild(el("pre", "ab-text", x.ab.other));
    const use = el("button", "btn44 ghost ab-use", `Use ${other}`);
    use.addEventListener("click", async () => {
      use.disabled = true;
      try {
        await api(`/content/${x.id}/use-variant`, { method: "POST", body: "{}" });
        window.toast44(`Version ${other} is in. It needs your Post again (any change does).`);
        loaders.home();
      } catch (e) { use.disabled = false; window.toast44(`Couldn't swap: ${e.message}`, "err"); }
    });
    d.appendChild(use);
    b.appendChild(d);
    return b;
  }

  // ADR-162: Marketing mode on Home
  function weekCard(w) {
    const c = card("wk162", w.title);
    c.id = "wk162";
    c.appendChild(el("p", "meta", `Focus: ${w.focus}. Order: ${w.order.join(" → ")}.`));
    const ul = el("ul", "wk-list");
    w.items.forEach((x) => {
      const li2 = el("li", `wk-${x.who}`);
      li2.appendChild(el("b", "", x.who === "you" ? "You: " : "Jackson: "));
      li2.appendChild(document.createTextNode(x.what));
      ul.appendChild(li2);
    });
    c.appendChild(ul);
    const open = el("button", "btn44 ghost", "See the plans in Ideas");
    open.addEventListener("click", () => { location.hash = "ideas"; });
    c.appendChild(open);
    return c;
  }

  function sprintCard(s) {
    const c = card("sp162", `${s.business}: ${s.days}-day plan`);
    c.id = "sp162";
    c.appendChild(el("p", "sp-line", s.line));
    const k = el("div", "kpi44");
    [["booked_calls", "booked calls"], ["paid_projects", "paid projects"], ["posts_out", "posts out"],
      ["drafts_waiting", "drafts waiting"]].forEach(([key, label]) => {
      const t = el("div", "kpi"); t.dataset.kpi = key;
      t.appendChild(el("span", "v", String(s.numbers[key])));
      t.appendChild(el("span", "k", label));
      k.appendChild(t);
    });
    c.appendChild(k);
    c.appendChild(el("p", "meta", `Success: ${s.metric}.`));
    c.appendChild(el("p", "meta", `Stop rule: ${s.stop}`));
    const row = el("div", "pv-row");
    if (!s.started) {
      const go = el("button", "btn44 sp-start", "Start the 14 days");
      go.addEventListener("click", async () => {
        if (!(await window.ask44("Start the 14-day plan?", "Day 1 is today. Jackson drafts; nothing is posted, sent or paid without your yes.", { ok: "Start" }))) return;
        try { await api("/app/marketing/sprint", { method: "POST", body: "{}" }); window.toast44("Started: day 1."); loaders.home(); }
        catch (e) { window.toast44(`Couldn't start: ${e.message}`, "err"); }
      });
      row.appendChild(go);
    }
    const booked = el("button", "btn44 ghost sp-booked", "I got a booked call");
    booked.addEventListener("click", async () => {
      const who = await window.ask44("Log a booked consult", "Who booked? (business name; stays private)", { ok: "Log it", input: "business name" });
      if (!who) return;
      try { await api("/app/marketing/booked", { method: "POST", body: JSON.stringify({ who }) }); window.toast44("Logged."); loaders.home(); }
      catch (e) { window.toast44(`Couldn't log: ${e.message}`, "err"); }
    });
    row.appendChild(booked);
    const site = el("button", "btn44 ghost sp-site", "Download the offer page (draft)");
    site.addEventListener("click", async () => {
      try {
        const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/app/marketing/site.html`,
          { headers: { Authorization: `Bearer ${await bearer()}` } });
        if (!r.ok) throw new Error(String(r.status));
        const url = URL.createObjectURL(new Blob([await r.text()], { type: "text/html" }));
        const a = document.createElement("a");
        a.href = url; a.download = "steady-ventures-offer-DRAFT.html";
        document.body.appendChild(a); a.click(); a.remove();
        window.toast44("Downloaded: open the file to see the draft page. It isn't published anywhere.");
      } catch (e) { window.toast44(`Couldn't open it: ${e.message}`, "err"); }
    });
    row.appendChild(site);
    c.appendChild(row);
    return c;
  }

  function teamCard(t) {
    const c = card("tm162", "Switch on Steady Sales Team");
    c.id = "tm162";
    if (t.deferred) {  // ADR-164: reps wait for the pilot's first paid deal
      c.classList.add("deferred");
      c.appendChild(el("p", "tm-deferred", `Later. ${t.deferred_why}`));
    }
    c.appendChild(el("p", "meta", t.note));
    const k = el("div", "kpi44");
    Object.entries(t.numbers).forEach(([key, v]) => {
      const x = el("div", "kpi"); x.dataset.kpi = key;
      x.appendChild(el("span", "v", String(v)));
      x.appendChild(el("span", "k", key.replace(/_/g, " ")));
      k.appendChild(x);
    });
    c.appendChild(k);
    const count = el("p", "meta tm-count", `${t.done} of ${t.total} done.`);
    const ol = el("ol", "tm-steps");
    t.steps.forEach((s) => {
      const li2 = el("li", s.done ? "done" : "");
      const box = document.createElement("input");
      box.type = "checkbox"; box.checked = s.done; box.dataset.step = s.key;
      box.setAttribute("aria-label", s.step);
      box.addEventListener("change", async () => {
        try {
          const r = await api(`/app/marketing/team/${s.key}`, { method: "POST", body: JSON.stringify({ done: box.checked }) });
          li2.classList.toggle("done", box.checked);
          count.textContent = `${r.done} of ${r.total} done.`;
        }
        catch (e) { box.checked = !box.checked; window.toast44(`Couldn't save: ${e.message}`, "err"); }
      });
      li2.appendChild(box);
      li2.appendChild(document.createTextNode(` ${s.step}`));
      ol.appendChild(li2);
    });
    c.appendChild(ol);
    c.appendChild(count);
    return c;
  }

  // ADR-161: the way to see every draft before anything goes out
  function previewCard(v) {
    const c = card("pv44", "Preview before posting");
    c.id = "pv44";
    c.appendChild(el("p", "pv-line", v.line));
    const b = el("button", "btn44", v.waiting ? `Look at ${v.waiting} draft(s)` : "Open Preview");
    b.addEventListener("click", () => { location.hash = "more/pv-h"; });
    c.appendChild(b);
    return c;
  }

  function postsCard(p) {
    const c = card("posts44", "Posts");
    c.id = "posts44";
    c.appendChild(el("p", "posts-line", p.line));
    if (!p.upload_post_connected) {
      c.appendChild(el("p", "chip mock", "MOCK until UPLOADPOST_API_KEY and UPLOADPOST_USER are set: Post won't really go out"));
    }
    const grid = el("div", "posts-grid");
    if (!p.channels.length) grid.appendChild(el("p", "quiet", "No posts or drafts yet."));
    p.channels.forEach((x) => {
      const t = el("div", "pch"); t.dataset.channel = x.channel;
      t.appendChild(el("b", "", x.channel));
      t.appendChild(el("span", "posted", `${x.posted} posted`));
      const waiting = x.approved_not_posted + x.drafts;
      t.appendChild(el("span", waiting ? "waiting" : "quiet", `${waiting} not posted`));
      if (x.scheduled) t.appendChild(el("span", "", `${x.scheduled} scheduled`));
      if (x.failed) t.appendChild(el("span", "bad", `${x.failed} failed`));
      if (x.mock_posted) t.appendChild(el("span", "quiet", `${x.mock_posted} MOCK`));
      x.links.forEach((l) => {
        const a = el("a", "plink", l.title || l.url); a.href = l.url; a.target = "_blank"; a.rel = "noopener";
        t.appendChild(a);
      });
      grid.appendChild(t);
    });
    c.appendChild(grid);
    const list = el("ul", "posts-list");
    c.appendChild(list);
    api("/app/posts").then((d) => {
      d.items.filter((x) => x.can_post || x.state === "failed").slice(0, 20).forEach((x) => {
        const row = el("li", `post-${x.state}`); row.dataset.post = x.id;
        row.appendChild(el("span", `pstate ${x.state}`, STATE44[x.state] || x.state));
        row.appendChild(el("span", "ptitle", ` ${x.channel} · ${x.title || "(untitled)"}`));
        if (x.error) row.appendChild(el("div", "pwhy", `Why: ${x.error}`));
        if (x.blocked) row.appendChild(el("div", "pwhy", x.blocked));
        if (x.ab) row.appendChild(abBox(x));  // ADR-147
        if (x.can_post && !x.blocked && !x.previewed) {  // ADR-161: look first
          const look = el("button", "btn44 post-look", "Look first (Preview)");
          look.addEventListener("click", () => { location.hash = "more/pv-h"; });
          row.appendChild(look);
        }
        if (x.can_post && !x.blocked && x.previewed) {
          const now = el("button", "btn44 post-now", "Post now");
          const later = el("button", "btn44 ghost post-later", "Schedule");
          const go = async (when) => {
            const ok = await window.ask44(when ? "Schedule this post?" : "Post this now?",
              `${x.channel}: ${x.title}\n\n${x.body}\n\n` +
              "Last look: these exact words go out. This is your posting approval. " +
              (d.upload_post_connected ? "It goes out through Upload-Post." :
                "MOCK: Upload-Post isn't connected, so nothing really goes out."),
              { ok: when ? "Schedule" : "Post now" });
            if (!ok) return;
            now.disabled = later.disabled = true; now.textContent = when ? "Scheduling…" : "Posting…";
            try {
              await api(`/content/${x.id}/post`, { method: "POST",
                body: JSON.stringify(when ? { when } : {}) });
              window.toast44(when ? `Scheduled for ${new Date(when).toLocaleString()}.`
                : d.upload_post_connected ? "Posting: it shows as Posted with its link once it's out."
                  : "MOCK post queued: nothing really goes out until Upload-Post is connected.");
              loaders.home();
            } catch (e) {
              now.disabled = later.disabled = false; now.textContent = "Post now";
              window.toast44(`Couldn't post: ${e.message}`, "err");
            }
          };
          now.addEventListener("click", () => go(null));
          later.addEventListener("click", async () => {
            const v = await window.ask44("Schedule for when?", "Date and time, e.g. 2026-12-05 09:30",
              { ok: "Next", input: "YYYY-MM-DD HH:MM" });
            if (!v) return;
            const t = new Date(v.replace(" ", "T"));
            if (Number.isNaN(t.getTime())) { window.toast44(`"${v}" isn't a date and time.`, "err"); return; }
            go(t.toISOString());
          });
          row.append(now, later);
        }
        list.appendChild(row);
      });
    }).catch((e) => list.appendChild(el("li", "quiet", `Couldn't load posts (${e.message}).`)));
    return c;
  }

  // --- Ideas (ADR-105) -------------------------------------------------------------------
  const BUCKETS = [["pending", "Pending"], ["executing", "Executing"], ["completed", "Completed"],
    ["rejected", "Rejected"]];
  let bucketNow = "pending";
  const usd = (n) => `$${Number(n).toLocaleString()}`;
  const rangeText = (r) => r ? `${usd(r.low_usd)} to ${usd(r.high_usd)} / month` : "no estimate yet";

  loaders.ideas = async function () {
    const id = (location.hash.split("/")[1] || "").trim();
    return id ? ideaDetail(id) : ideaList();
  };

  function pickCard() {
    const c = card("pick44", "Reality test: Jackson's top 3");
    c.id = "pick44";
    api("/app/reality").then((r) => {
      const rk = r.ranking;
      if (!rk.top3.length) { c.appendChild(el("p", "quiet", "No sourced ideas to pick from yet.")); return; }
      c.appendChild(el("p", "meta", `${rk.considered} sourced idea(s) considered. ${rk.how}`));
      rk.top3.forEach((x, i) => {
        const row = el("div", `pick-row${i === 0 ? " picked" : ""}`); row.dataset.pick = x.id;
        row.appendChild(el("h4", "", `${i === 0 ? "PICK · " : `#${i + 1} · `}${x.title}`));
        row.appendChild(el("p", "meta", `${x.line} · ${x.price_usd ? `$${x.price_usd}` : "no price"} · fit ${x.fit}`));
        const ul = el("ul", "why"); x.why.forEach((w) => ul.appendChild(el("li", "", w))); row.appendChild(ul);
        if (x.blockers.length) {
          const ub = el("ul", "blockers"); x.blockers.forEach((w) => ub.appendChild(el("li", "", w))); row.appendChild(ub);
        }
        const open = el("button", "btn44 ghost", "Open the idea");
        open.addEventListener("click", () => { location.hash = `ideas/${x.id}`; });
        row.appendChild(open);
        c.appendChild(row);
      });
      if (r.track_b && r.track_b.opportunity_id !== rk.top3[0].id) {
        c.appendChild(el("p", "meta", `Track B is already running with "${r.track_b.name}" ` +
          "(picked earlier); the ranking above is today's."));
      }
    }).catch((e) => c.appendChild(el("p", "quiet", `Couldn't rank (${e.message}).`)));
    return c;
  }

  async function ideaList() {
    const box = $("tab-ideas");
    try {
      const r = await api("/app/ideas");
      clear(box);
      const chips = el("div", "chips44");
      BUCKETS.forEach(([k, label]) => {
        const b = el("button", `chip44${k === bucketNow ? " on" : ""}`, `${label} ${r.counts[k]}`);
        b.dataset.bucket = k;
        b.addEventListener("click", () => { bucketNow = k; ideaList(); });
        chips.appendChild(b);
      });
      box.appendChild(chips);
      if (bucketNow === "pending") box.appendChild(reviewCard());  // ADR-153
      if (bucketNow === "pending") box.appendChild(pickCard());
      const rows = r[bucketNow];
      if (!rows.length) box.appendChild(el("p", "quiet c44", `No ${bucketNow} ideas.`));
      rows.forEach((i) => {
        const c = card("idea44");
        c.dataset.idea = i.id;
        c.appendChild(el("h4", "", i.title));
        c.appendChild(el("p", "meta", `${i.line} · ${i.probability == null ? "no estimate yet (no data)"
          : `${Math.round(i.probability * 100)}% (model estimate)`} · ${i.sources} source(s)`));
        const est = el("p", "est", `ESTIMATE ${rangeText(i.range)}`);
        c.appendChild(est);
        if (i.launch) c.appendChild(el("p", "meta", `Launch: ${i.launch.status}`));
        c.addEventListener("click", () => { location.hash = `ideas/${i.id}`; });
        box.appendChild(c);
      });
    } catch (e) { clear(box); box.appendChild(el("p", "quiet", `Couldn't load ideas (${e.message}).`)); }
  }

  // ADR-162: a marketing plan, section by section (proposal; nothing runs until Execute)
  function planCard(m) {
    const c = card("plan162", "The marketing plan");
    c.id = "plan162";
    const sec = (title, items, fmt) => {
      if (!items || !items.length) return;
      c.appendChild(el("h4", "", title));
      const ul = el("ul", "plan-list");
      items.forEach((x) => ul.appendChild(el("li", "", fmt ? fmt(x) : x)));
      c.appendChild(ul);
    };
    c.appendChild(el("p", "", `Goal: ${m.goal}`));
    c.appendChild(el("p", "meta", `Audience: ${m.audience}`));
    sec("Offers (prices are ESTIMATES for you to confirm)", m.offers, (o) => `${o.name}: ${o.price}. ${o.what}`);
    sec("Offer ladder", m.ladder);
    c.appendChild(el("h4", "", "Funnel")); c.appendChild(el("p", "", m.funnel));
    sec("Channels", m.channels);
    sec("Weekly content calendar", m.calendar);
    sec("10 hooks", m.hooks);
    sec("3 funnels", m.funnels, (f) => `${f.name}: ${f.steps}`);
    sec("Ad tests (no spend without your yes)", m.ads, (a) => `${a.name}: ${a.budget}. ${a.concept} Measure: ${a.metric}.`);
    sec("Lead magnets", m.lead_magnets);
    sec("Outreach drafts (you send them; Jackson never does)", m.outreach, (o) => `${o.name}: "${o.subject}"`);
    sec("Partners and referrals", m.partners);
    sec("How to scale", m.scale);
    sec("Rules", m.compliance);
    if (m.sprint) c.appendChild(el("p", "meta", `${m.sprint.days}-day plan. Success: ${m.sprint.metric}. Stop rule: ${m.sprint.stop}`));
    c.appendChild(el("p", "chip est", `Cost to execute: $${m.cost.usd} (${m.cost.what})`));
    return c;
  }

  async function ideaDetail(id) {
    const box = $("tab-ideas");
    try {
      const d = await api(`/app/ideas/${id}`);
      clear(box);
      const back = el("button", "btn44 ghost", "← All ideas");
      back.addEventListener("click", () => { location.hash = "ideas"; });
      box.appendChild(back);
      const a = card("idea-detail", "Jackson's analysis");
      a.appendChild(el("h2", "idea-title", d.title));
      if (d.thesis) a.appendChild(el("p", "", d.thesis));
      a.appendChild(el("p", "meta", d.probability == null ? `No estimate yet: ${d.probability_reason || "no data"}`
        : `${Math.round(d.probability * 100)}% chance in 90 days ` +
        `(model estimate)${d.probability_reason ? `: ${d.probability_reason}` : ""}`));
      const ev = el("ul", "ev44");
      (d.evidence || []).forEach((x) => {
        const li2 = el("li", "");
        const link = el("a", "", x.fact || x.url); link.href = x.url; link.target = "_blank"; link.rel = "noopener noreferrer";
        li2.appendChild(link); ev.appendChild(li2);
      });
      a.appendChild(el("h4", "", "Sources"));
      a.appendChild(ev);
      box.appendChild(a);
      if (d.marketing) box.appendChild(planCard(d.marketing));  // ADR-162
      const p = card("profit", "Estimated profit");
      p.appendChild(el("p", "chip est", "ESTIMATE"));
      p.appendChild(el("p", "big44", rangeText(d.range)));
      if (d.range) {
        p.appendChild(el("p", "meta", d.range.method));
        [["Assumptions", d.range.assumptions], ["Sourced inputs", d.range.sourced]].forEach(([t, xs]) => {
          if (!xs.length) return;
          p.appendChild(el("h4", "", t));
          const ul = el("ul", ""); xs.forEach((x) => ul.appendChild(el("li", "", x))); p.appendChild(ul);
        });
      }
      box.appendChild(p);
      const c = card("cost", "Cost to execute");
      c.appendChild(el("p", "big44", d.cost.plan_budget_usd != null
        ? `${usd(d.cost.plan_budget_usd)} cap${d.cost.days ? ` over ${d.cost.days} days` : ""}` : "no budget in the plan ($0 cap)"));
      if (d.cost.label) c.appendChild(el("p", "chip est", d.cost.label));
      c.appendChild(el("p", "meta", d.cost.note));
      box.appendChild(c);
      const r = card("risks", "Risks");
      const ul = el("ul", ""); d.risks.forEach((x) => ul.appendChild(el("li", "", x))); r.appendChild(ul);
      box.appendChild(r);
      if ((d.covers || []).length) {  // shown before EXECUTE, not only in the dialog
        const cv = card("covers44", "EXECUTE also approves");
        const ul2 = el("ul", ""); d.covers.forEach((x) => ul2.appendChild(el("li", "", x))); cv.appendChild(ul2);
        box.appendChild(cv);
      }
      const auto = [];
      if ((d.auto_post_channels || []).length) {  // ADR-125: opt-in per channel, default OFF
        const ap = card("autopost44", "Post without asking again?");
        ap.appendChild(el("p", "meta", "Off: every post is written and waits as a draft for your Post press. " +
          "Tick a channel only if Jackson may post there inside this Launch without asking."));
        d.auto_post_channels.forEach((chn) => {
          const lab = el("label", "ap-row");
          const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = false;
          cb.dataset.channel = chn; cb.className = "auto-post";
          lab.append(cb, ` ${chn}: post without asking`);
          ap.appendChild(lab); auto.push(cb);
        });
        box.appendChild(ap);
      }
      const dp = card("depts", "Departments");
      d.steps.forEach((s) => {
        const row = el("div", "step44");
        row.appendChild(el("b", "", s.department));
        row.appendChild(el("span", "", ` ${s.title}`));
        row.appendChild(el("span", `badge44 ${s.state.toLowerCase().replace(/\s+/g, "-")}`, s.state));
        dp.appendChild(row);
      });
      if (!d.steps.length) dp.appendChild(el("p", "quiet", "No step plan yet: run a new scan."));
      box.appendChild(dp);
      const act = el("div", "act-bar");
      const msg = el("p", "meta", "");
      if (d.launch && d.launch.status !== "proposed") {
        const go = el("button", "btn44 big", `Open the pipeline (${d.launch.status})`);
        go.addEventListener("click", () => { location.hash = `ops/launch/${d.launch.id}`; });
        act.appendChild(go);
      } else if (d.executable && d.bucket !== "rejected") {
        const ex = el("button", "btn44 big", "EXECUTE");
        ex.id = "idea-execute";
        ex.addEventListener("click", async () => {
          const cap = d.cost.plan_budget_usd != null ? usd(d.cost.plan_budget_usd) : "$0";
          const ticked = auto.filter((x) => x.checked).map((x) => x.dataset.channel);
          const allCovers = [...(d.covers || []),
            ...ticked.map((x) => `posts to ${x} without asking again (you ticked it)`)];
          const covers = allCovers.length
            ? `\n\nThis approval also covers:\n- ${allCovers.join("\n- ")}` : "";
          const untick = (d.auto_post_channels || []).filter((x) => !ticked.includes(x));
          const sure = await window.ask44(`Execute "${d.title}"?`, `This is your one Launch ` +
            `approval: Jackson runs its ${d.steps.length} step(s) inside a ${cap} cap.${covers}\n\n` +
            "Anything outside this (other channels, going live, spending beyond the cap) still " +
            "asks you." + (untick.length ? `\n\nPosts to ${untick.join(", ")} wait as drafts ` +
              "until you press Post." : ""), { ok: "Execute" });
          if (!sure) return;
          ex.disabled = true; ex.textContent = "Executing…"; msg.textContent = "Starting…";
          try {
            const r2 = await api(`/app/ideas/${id}/execute`, { method: "POST",
              body: JSON.stringify({ auto_post: ticked }) });
            window.toast44("Executing: the pipeline is open in Ops.");
            location.hash = `ops/launch/${r2.id}`;
          } catch (e) {
            ex.disabled = false; ex.textContent = "EXECUTE";
            msg.textContent = `Couldn't execute (${e.message}).`;
            window.toast44(`Couldn't execute: ${e.message}`, "err");
          }
        });
        act.appendChild(ex);
      }
      if (d.bucket === "pending") {
        const rj = el("button", "btn44 ghost", "Reject");
        rj.id = "idea-reject";
        rj.addEventListener("click", async () => {
          if (!(await window.ask44(`Reject "${d.title}"?`, "It moves to Rejected; nothing runs.",
            { ok: "Reject" }))) return;
          try {
            await api(`/opportunities/${id}/status`, { method: "POST",
              body: JSON.stringify({ status: "rejected", note: "rejected in the Jackson app" }) });
            window.toast44("Rejected.");
            location.hash = "ideas";
          } catch (e) {
            msg.textContent = `Couldn't reject (${e.message}).`;
            window.toast44(`Couldn't reject: ${e.message}`, "err");
          }
        });
        act.appendChild(rj);
      }
      act.appendChild(msg);
      box.appendChild(act);
    } catch (e) { clear(box); box.appendChild(el("p", "quiet", `Couldn't load the idea (${e.message}).`)); }
  }

  // --- The pipeline after EXECUTE (ADR-106) --------------------------------------------
  const STATE_CLS = { queued: "q", working: "w", "waiting on you": "y", failed: "f", done: "d",
    skipped: "d" };
  let pipeTimer = null;

  async function pipelineView(lid) {
    const box = $("tab-ops");
    try {
      const p = await api(`/app/launches/${lid}/pipeline`);
      clear(box);
      const back = el("button", "btn44 ghost", "← Ops");
      back.addEventListener("click", () => { location.hash = "ops"; });
      box.appendChild(back);
      const head = card("pipe-head");
      head.appendChild(el("h2", "idea-title", p.title.replace(/^Venture: /, "")));
      head.appendChild(el("p", "meta", `${p.status} · ${p.done} of ${p.total} steps done · cap ` +
        `${money(p.budget_cents)}${p.approved_at ? ` · started ${ago(p.approved_at)}` : ""}`));
      const bar = el("div", "bar44"); const fill = el("span", "", "");
      fill.style.width = `${p.progress}%`; bar.appendChild(fill); head.appendChild(bar);
      if (p.live) {
        const lv = el("div", "live44");
        lv.appendChild(el("b", "", "LIVE"));
        if (p.live.url) { const a = el("a", "", p.live.url); a.href = p.live.url; a.target = "_blank"; a.rel = "noopener noreferrer"; lv.appendChild(a); }
        lv.appendChild(el("span", "", p.live.sales_cents != null ? ` · sales ${money(p.live.sales_cents)}` : ` · ${p.live.sales_note}`));
        head.appendChild(lv);
      }
      box.appendChild(head);
      p.waiting_on_you.forEach((s) => {
        const y = card("you44", "Waiting on you");
        y.appendChild(el("p", "big44", s.title));
        y.appendChild(el("p", "", s.ask || "Open the Launch to do this step."));
        box.appendChild(y);
      });
      p.departments.forEach((d) => {
        const c = card(`dept44 st-${STATE_CLS[d.state] || "q"}`, d.name);
        c.dataset.dept = d.name;
        const b2 = el("div", "bar44 small"); const f2 = el("span", "", "");
        f2.style.width = `${d.progress}%`; b2.appendChild(f2); c.appendChild(b2);
        c.appendChild(el("p", "meta", `${d.state} · ${d.done}/${d.total} done`));
        d.steps.forEach((s) => {
          const r = el("div", `pstep st-${STATE_CLS[s.state] || "q"}`);
          r.dataset.step = s.id;
          r.appendChild(el("span", "dot", ""));
          const body = el("div", "");
          body.appendChild(el("b", "", s.title));
          body.appendChild(el("div", "meta", `${s.state} · ${s.who}` +
            (s.started_at ? ` · started ${ago(s.started_at)}` : "") +
            (s.eta.text ? ` · ETA ${s.eta.text}` : "")));
          if (s.ask) body.appendChild(el("div", "ask44", `WAITING ON YOU: ${s.ask}`));
          if (s.error) body.appendChild(el("div", "err44", s.error));
          r.appendChild(body);
          if (s.retry) {
            const rb = el("button", "btn44 ghost", "Retry");
            rb.addEventListener("click", async () => {
              rb.disabled = true;
              try { await api(`/app/launches/${lid}/steps/${s.id}/retry`, { method: "POST" }); pipelineView(lid); }
              catch (e) { rb.disabled = false; rb.textContent = `Couldn't (${e.message})`; }
            });
            r.appendChild(rb);
          }
          c.appendChild(r);
        });
        box.appendChild(c);
      });
    } catch (e) { clear(box); box.appendChild(el("p", "quiet", `Couldn't load the pipeline (${e.message}).`)); }
    clearTimeout(pipeTimer);
    pipeTimer = setTimeout(() => { if (location.hash === `#ops/launch/${lid}` && !document.hidden) pipelineView(lid); }, 8000);
  }

  // --- Ops list (ADR-107) ---------------------------------------------------------------
  let opsFilter = "all";
  let opsQuery = "";
  loaders.opsList = async function (runId) {
    const box = $("tab-ops");
    try {
      const r = await api(`/app/ops?${runId ? `run=${runId}&` : ""}${opsFilter !== "all" && !runId ? `status=${opsFilter}&` : ""}q=${encodeURIComponent(runId ? "" : opsQuery)}`);
      clear(box);
      if (runId) {
        const back = el("button", "btn44 ghost", "← All of Ops");
        back.addEventListener("click", () => { location.hash = "ops"; });
        box.appendChild(back);
      }
      const chips = el("div", "chips44");
      [["all", "All"], ["working", "Working"], ["waiting", "Waiting on you"], ["done", "Done"],
        ["failed", "Failed"]].forEach(([k, label]) => {
        const b = el("button", `chip44${k === opsFilter ? " on" : ""}`, `${label} ${r.counts[k] ?? 0}`);
        b.dataset.filter = k;
        b.addEventListener("click", () => { opsFilter = k; loaders.opsList(); });
        chips.appendChild(b);
      });
      box.appendChild(chips);
      const search = el("input", "search44", "");
      search.type = "search"; search.placeholder = "Search commands"; search.value = opsQuery;
      search.addEventListener("change", () => { opsQuery = search.value; loaders.opsList(); });
      box.appendChild(search);
      if (!r.rows.length) box.appendChild(el("p", "quiet c44", "Nothing here."));
      r.rows.forEach((x) => {
        const c = card(`op44 st-${x.status}`);
        c.dataset.run = x.id;
        const top = el("div", "op-top");
        top.appendChild(el("span", `badge44 s-${x.status}`, x.status.replace("_", " ")));
        top.appendChild(el("time", "", ago(x.created_at)));
        c.appendChild(top);
        c.appendChild(el("p", "op-obj", x.objective));
        if (x.why && x.why.length) c.appendChild(el("p", "op-why", "Why: " + x.why.join(" › ")));
        if (x.playbook) c.appendChild(el("p", "op-playbook", "Playbook saved: this worked and you approved it, so Jackson reuses it next time"));
        c.appendChild(el("p", "meta", `${x.type} · ${x.done}/${x.tasks} tasks done` +
          (x.failed ? ` · ${x.failed} failed` : "") +
          (x.agents.length ? ` · ${x.agents.join(", ")}` : "") +
          (x.started_at ? ` · started ${ago(x.started_at)}` : "") +
          (x.finished_at ? ` · finished ${ago(x.finished_at)}` : "")));
        if (x.built.length) {
          const ul = el("ul", "built44"); x.built.forEach((b) => ul.appendChild(el("li", "", b))); c.appendChild(ul);
        }
        if (x.error) c.appendChild(el("p", "err44", x.error));
        box.appendChild(c);
      });
    } catch (e) { clear(box); box.appendChild(el("p", "quiet", `Couldn't load Ops (${e.message}).`)); }
  };

  // --- Spend (ADR-108) ------------------------------------------------------------------
  let spendPeriod = "month";
  let spendGroup = "task";
  const usd4 = (n) => (n > 0 && n < 0.01 ? `$${n.toFixed(4)}` : `$${Number(n).toFixed(2)}`);
  loaders.spend = async function () {
    const box = $("tab-spend");
    try {
      const s = await api(`/app/spend?period=${spendPeriod}&group=${spendGroup}`);
      clear(box);
      const top = card("spend-top", "AI spend");
      const k = el("div", "kpis44");
      const kpi = (label, v, cls = "") => {
        const d = el("div", `kpi44 ${cls}`); d.appendChild(el("b", "", v)); d.appendChild(el("span", "", label)); k.appendChild(d);
      };
      kpi("today", usd4(s.ai.today_usd));
      kpi("this month", usd4(s.ai.month_usd));
      kpi("cap left", s.ai.remaining_usd != null ? usd4(s.ai.remaining_usd) : "no cap set",
        s.ai.guard_on ? "hot" : "");
      kpi("projected month (ESTIMATE)", usd4(s.projected.month_usd), s.projected.over_budget ? "hot" : "est");
      top.appendChild(k);
      if (s.ai.budget_usd) {
        const bar = el("div", "bar44"); const f = el("span", "", "");
        f.style.width = `${Math.min(100, Math.round((s.ai.pct || 0) * 100))}%`; bar.appendChild(f); top.appendChild(bar);
        top.appendChild(el("p", "meta", `${Math.round((s.ai.pct || 0) * 100)}% of the $${s.ai.budget_usd} monthly AI cap` +
          (s.ai.guard_on ? " · non-essential agents are paused" : "")));
      }
      const as = el("ul", "assume44");
      s.projected.assumptions.forEach((a) => as.appendChild(el("li", "", `ESTIMATE assumption: ${a}`)));
      top.appendChild(as);
      box.appendChild(top);
      const chips = el("div", "chips44");
      [["day", "Today"], ["month", "This month"]].forEach(([p, label]) => {
        const b = el("button", `chip44${p === spendPeriod ? " on" : ""}`, label);
        b.dataset.period = p;
        b.addEventListener("click", () => { spendPeriod = p; loaders.spend(); });
        chips.appendChild(b);
      });
      box.appendChild(chips);
      const g = el("div", "chips44");
      s.groups.forEach((x) => {
        const b = el("button", `chip44${x === spendGroup ? " on" : ""}`, `By ${x}`);
        b.dataset.group = x;
        b.addEventListener("click", () => { spendGroup = x; loaders.spend(); });
        g.appendChild(b);
      });
      box.appendChild(g);
      const list = card("spend-lines", `${spendPeriod === "day" ? "Today" : "This month"}: ${usd4(s.total_usd)}`);
      if (!s.lines.length) list.appendChild(el("p", "quiet", "Nothing spent in this period."));
      s.lines.forEach((ln) => {
        const row = el("details", "sline");
        const sm = el("summary", "");
        sm.appendChild(el("span", "", ln.name));
        if (ln.mock) sm.appendChild(el("span", "chip est", "MOCK"));
        sm.appendChild(el("b", "", usd4(ln.usd)));
        row.appendChild(sm);
        row.appendChild(el("p", "meta", `${ln.calls} charge(s)`));
        ln.runs.forEach((r) => {
          const a = el("a", "srun", `${usd4(r.usd)} · ${r.objective || r.id.slice(0, 8)}`);
          a.href = `#ops/run/${r.id}`;
          a.dataset.run = r.id;
          row.appendChild(a);
        });
        if (ln.more_runs) row.appendChild(el("p", "meta", `+ ${ln.more_runs} more run(s)`));
        list.appendChild(row);
      });
      box.appendChild(list);
      box.appendChild(el("p", "quiet c44", s.mock_note));
    } catch (e) { clear(box); box.appendChild(el("p", "quiet", `Couldn't load Spend (${e.message}).`)); }
  };

  loaders.ops = async function () {
    const parts = location.hash.replace("#", "").split("/");
    if (parts[1] === "launch" && parts[2]) return pipelineView(parts[2]);
    if (parts[1] === "run" && parts[2] && loaders.opsList) return loaders.opsList(parts[2]);
    if (loaders.opsList) return loaders.opsList();
    const box = $("tab-ops"); clear(box); box.appendChild(card("", "Ops"));
  };

  window.app44 = { show, loaders, card, tabFromHash };
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => {
      location.hash = b.dataset.tab;
    }));
    window.addEventListener("hashchange", () => show(tabFromHash()));
  });
  // app.js calls this once the dashboard has loaded (signed in)
  window.app44Ready = () => show(tabFromHash());
})();
