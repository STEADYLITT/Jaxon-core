// ADR-255: GO cards. Steady's rule (Dec 18): "I need to know what it wants to do, why, and
// then I hit go, and it says okay, sending emails now, posting this now, making this now ...
// then when done, a link to whatever it did." So every proposal is one short card: what
// Jackson wants to do, one line of why, the dollar amount when it can spend, and GO / Skip.
// GO on a launch is his Run it tap (POST /app/ceo/kits/{id}/run, owner only, caps already set
// when he approved it); the card then follows the real job (GET /jobs/{run_id}) and ends on a
// link to what it did. Cards for ideas and deals open the plan or deal (no action runs from
// them). Skip hides a card on this device until tomorrow; it changes nothing on the server.
// Every word on a card comes from GET /app/ceo. Uses app.js helpers (api).
(function () {
  const POLL_MS = 3000, MAX_MS = 10 * 60 * 1000;
  const SKIP_KEY = "go255.skip";

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const usd = (v) => `$${Number(v).toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
  const short = (s, n = 110) => {
    const t = String(s || "").replace(/\s+/g, " ").trim();
    const m = t.match(/^.*?[.!?](?=\s|$)/);
    const first = m ? m[0] : t;
    const pick = first.length >= 20 ? first : t;
    return pick.length > n ? pick.slice(0, n - 1).trimEnd() + "…" : pick;
  };
  const stepName = (s) => String(s || "").replace(/\s*\((pending|waiting human|done|running|queued|failed)\)\s*$/i, "");
  const today = () => new Date().toISOString().slice(0, 10);

  function skipped() {
    try {
      const m = JSON.parse(localStorage.getItem(SKIP_KEY) || "{}");
      const d = today();
      Object.keys(m).forEach((k) => { if (m[k] !== d) delete m[k]; });
      return m;
    } catch (_) { return {}; }
  }
  function skip(id) {
    const m = skipped(); m[id] = today();
    try { localStorage.setItem(SKIP_KEY, JSON.stringify(m)); } catch (_) { /* private mode */ }
  }

  // ---- what the board proposes, as cards ---------------------------------------------
  function from(b) {
    if (!b) return [];
    const out = [];
    (b.launches || []).filter((l) => l.can_run && !l.running).forEach((l) => {
      const daily = l.caps && l.caps.daily_usd, monthly = l.caps && l.caps.monthly_usd;
      const first = (l.does || []).map(stepName).find(Boolean);
      const sells = /^Sells: /.test(l.money || "");
      out.push({
        id: "launch:" + l.id, kind: "launch",
        want: "Start: " + l.title,
        why: sells ? short(l.money) : first ? "First step: " + short(first, 90) : short(l.money),
        cost: daily != null ? `Spends up to ${usd(daily)} a day, ${usd(monthly)} a month` : null,
        safe: "Emails, DMs and posts still wait for your yes",
        thin: !!l.thin,
        full: [["Caps", l.caps && l.caps.words], ["Steps", (l.does || []).join(" → ")],
          ["Every day", (l.every_day || []).join("; ")], ["Contacts", l.contacts],
          ["Posts", l.posts], ["Money", l.money], ["Stops if", l.stop_rule]],
        doing: "Starting it now",
        run: async () => {
          const r = await api(`/app/ceo/kits/${l.id}/run`, { method: "POST" });
          return r ? { job: r.job, launch_id: r.launch_id || l.launch_id } : null;
        },
        done: { label: "Open the plan", href: l.launch_id ? "#ops/launch/" + l.launch_id : "#ops" },
      });
    });
    const idea = (b.pitches || []).find((p) => p.verdict === "BEST" || p.verdict === "GOOD");
    if (idea) {
      out.push({
        id: "idea:" + idea.id, kind: "idea",
        want: "Plan this: " + idea.title,
        why: short(idea.say || idea.why),
        open: { label: "See plan", href: "#ideas/" + idea.id },
      });
    }
    const deal = (b.deals || [])[0];
    if (deal) {
      out.push({
        id: "deal:" + (deal.id || deal.address), kind: "deal",
        want: "Work up: " + deal.address,
        why: short(deal.say || deal.why),
        open: { label: "Open deal", href: "#re" },
      });
    }
    const hidden = skipped();
    return out.filter((c) => !hidden[c.id]);
  }

  // ---- one card --------------------------------------------------------------------
  function card(c, onDone) {
    const box = el("article", "go");
    box.dataset.kind = c.kind;
    box.dataset.id = c.id;
    box.appendChild(el("div", "go-k", "Jackson wants to"));
    box.appendChild(el("h3", "go-w", c.want));
    if (c.why) box.appendChild(el("p", "go-y", c.why));
    const chips = el("div", "go-chips");
    if (c.cost) chips.appendChild(el("span", "go-chip money", c.cost));
    if (c.safe) chips.appendChild(el("span", "go-chip", c.safe));
    if (c.thin) chips.appendChild(el("span", "go-chip warn", "Starts with research only"));
    if (chips.firstChild) box.appendChild(chips);
    if (c.full) {
      const more = el("details", "go-more");
      more.appendChild(el("summary", null, "Full plan"));
      const dl = el("dl");
      c.full.forEach(([k, v]) => {
        if (!v) return;
        dl.appendChild(el("dt", null, k));
        dl.appendChild(el("dd", null, v));
      });
      more.appendChild(dl);
      box.appendChild(more);
    }
    const acts = el("div", "go-acts");
    const live = el("p", "go-live");
    live.setAttribute("role", "status");
    live.setAttribute("aria-live", "polite");
    if (c.run) {
      const go = el("button", "go-btn go-go", "GO");
      go.type = "button";
      go.setAttribute("aria-label", "GO: " + c.want);
      go.addEventListener("click", () => start(c, box, acts, live, onDone));
      acts.appendChild(go);
    } else if (c.open) {
      const a = el("a", "go-btn go-go", c.open.label);
      if (/^#[a-z0-9/_-]*$/i.test(c.open.href)) a.href = c.open.href;
      acts.appendChild(a);
    }
    const sk = el("button", "go-btn", "Skip");
    sk.type = "button";
    sk.title = "Hide this card on this device until tomorrow";
    sk.addEventListener("click", () => { skip(c.id); box.remove(); if (onDone) onDone("skip"); });
    acts.appendChild(sk);
    box.appendChild(acts);
    box.appendChild(live);
    return box;
  }

  function say(live, text, cls) {
    live.className = "go-live " + (cls || "");
    live.textContent = "";
    if (cls === "run") live.appendChild(el("i", "go-spin"));
    live.appendChild(document.createTextNode(text));
  }

  function linkTo(live, label, href) {
    const a = el("a", "go-link", label);
    if (/^#[a-z0-9/_-]*$/i.test(href)) a.href = href;
    live.appendChild(document.createTextNode(" "));
    live.appendChild(a);
  }

  // the plan's real steps, live: what is done, what it is doing, what waits on Steady
  const MARK = { done: "\u2713", skipped: "\u2713", working: "\u25B6", "waiting on you": "\u23F8",
    failed: "\u2715", queued: "\u25CB" };
  async function steps(box, lid) {
    if (!lid) return null;
    let p;
    try { p = await api(`/app/launches/${lid}/pipeline`); } catch (_) { return null; }
    if (!p) return null;
    let ol = box.querySelector(".go-steps");
    if (!ol) { ol = el("ol", "go-steps"); box.appendChild(ol); }
    while (ol.firstChild) ol.removeChild(ol.firstChild);
    const rows = [];
    (p.departments || []).forEach((d) => (d.steps || []).forEach((s) => rows.push(s)));
    rows.sort((a, b) => a.seq - b.seq);
    rows.slice(0, 10).forEach((s) => {
      const li = el("li", "go-st st-" + String(s.state).replace(/\s+/g, "-"));
      li.appendChild(el("b", null, (MARK[s.state] || "\u25CB") + " "));
      li.appendChild(document.createTextNode(s.title));
      if (s.state === "waiting on you" && s.ask) li.appendChild(el("small", null, "Your part: " + s.ask));
      if (s.state === "failed" && s.error) li.appendChild(el("small", null, "Stopped: " + s.error));
      ol.appendChild(li);
    });
    if (rows.length > 10) ol.appendChild(el("li", "go-st", `+${rows.length - 10} more in the plan`));
    return rows;
  }
  const hasDrafts = (rows) => (rows || []).some((s) => s.state === "done" && /post|content|email|newsletter|dm|ad_/i.test(s.kind || ""));

  async function start(c, box, acts, live, onDone) {
    acts.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    box.classList.add("going");
    say(live, c.doing + "…", "run");
    let job, lid = null;
    try {
      const r = await c.run();
      job = r && r.job; lid = (r && r.launch_id) || (job && job.launch_id) || null;
    } catch (e) {
      say(live, "Didn't start: " + e.message, "bad");
      acts.querySelectorAll("button").forEach((b) => { b.disabled = false; });
      box.classList.remove("going");
      return;
    }
    const plan = lid ? "#ops/launch/" + lid : c.done.href;
    if (!job || !job.run_id) {
      say(live, "Started.", "ok"); linkTo(live, c.done.label, plan);
      steps(box, lid);
      if (onDone) onDone("go");
      return;
    }
    const t0 = Date.now();
    const show = (j, rows) => {
      lid = lid || j.launch_id || null;
      const where = lid ? "#ops/launch/" + lid : plan;
      if (j.state === "done" && j.needs_you) {
        say(live, "Waiting on you: " + j.needs_you, "warn"); linkTo(live, "Open the plan", where);
        return true;
      }
      if (j.state === "done") {
        say(live, "Done: " + cap(j.reason), "ok"); linkTo(live, "See what it made", where);
        if (hasDrafts(rows)) linkTo(live, "Drafts waiting in Preview", "#more/pv-h");
        return true;
      }
      if (j.state === "failed") { say(live, "Stopped: " + j.reason, "bad"); linkTo(live, "Open the plan", where); return true; }
      if (j.state === "waiting") { say(live, "Needs your yes on one step.", "warn"); linkTo(live, "Open Approvals", "#more/ap-h"); return true; }
      say(live, j.state === "running" ? cap(j.reason) : "Queued: it starts in a moment", "run");
      return false;
    };
    let rows = await steps(box, lid);
    if (show(job, rows)) { if (onDone) onDone("go"); return; }
    const tick = async () => {
      let j = null;
      try { j = await api(`/jobs/${job.run_id}`); } catch (_) { /* keep the last line */ }
      if (j) lid = lid || j.launch_id || null;
      rows = (await steps(box, lid)) || rows;
      if (j && show(j, rows)) { if (onDone) onDone("go"); return; }
      if (Date.now() - t0 > MAX_MS) {
        say(live, "Still going. It keeps running without this page.", "run");
        linkTo(live, "Open the plan", lid ? "#ops/launch/" + lid : plan);
        return;
      }
      setTimeout(tick, POLL_MS);
    };
    setTimeout(tick, POLL_MS);
  }
  const cap = (s) => { const t = String(s || "Working"); return t.charAt(0).toUpperCase() + t.slice(1); };

  // ---- a stack of cards ------------------------------------------------------------
  function mount(box, b, opts = {}) {
    const keep = box.querySelector(".go.going");  // never redraw a card that is running
    if (keep) return;
    while (box.firstChild) box.removeChild(box.firstChild);
    const cards = from(b).slice(0, opts.max || 3);
    if (!cards.length) {
      box.appendChild(el("p", "go-none", opts.none || "Nothing waiting on your GO right now."));
      return;
    }
    cards.forEach((c) => box.appendChild(card(c, opts.onDone)));
  }

  window.goCards = { from, mount };
})();
