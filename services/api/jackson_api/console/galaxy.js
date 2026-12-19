// ADR-254: the Command board. Jackson's whole company as one Jarvis-style HUD: Jackson as the
// glowing core, his seven legs, each leg's three sub-legs and every agent webbed together by
// light, live stat panels down the sides, a command box, a "Tiers" view (Jackson on top, legs,
// sub-legs and agents in bands) and a hologram Jackson you talk to (holo.js).
// Everything drawn is a real row from GET /app/galaxy: real agents, real switches, real drafts
// waiting, real keys (names only). A light beam runs only when an agent really wrote something;
// "Replay week" replays this week's real runs and says so on screen. The spin, the sweep, the
// orbit rings and the dust are decoration, not data. Uses app.js helpers (api, clear).
(function () {
  const TAU = Math.PI * 2;
  const POLL_MS = 15000;
  const CORE = "#5ee7ff";
  const FLOW = ["research", "offers", "marketing", "sales", "delivery", "retention"];
  const STATE = { on: "ON", off: "OFF", manual: "MANUAL", n8n: "N8N", blocked: "BLOCKED" };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  // every count opens its list (Steady, Dec 18: "can't click on that")
  function tapTo(node, go, tip) {
    node.dataset.go = "1";
    node.setAttribute("role", "button");
    node.tabIndex = 0;
    if (tip) node.title = tip;
    const f = () => {
      if (typeof go === "function") return go();
      if (/^#[a-z0-9/_-]*$/i.test(go)) location.hash = go;
    };
    node.addEventListener("click", f);
    node.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); f(); } });
  }

  const $ = (id) => document.getElementById(id);
  const ago = (iso) => {
    if (!iso) return "never";
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return `${Math.floor(s / 86400)}d ago`;
  };
  const when = (iso) => new Date(iso).toLocaleString([], { weekday: "short", hour: "numeric",
    minute: "2-digit" });
  const alpha = (hex, a) => {
    const n = parseInt(hex.slice(1), 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  };
  const agentsOf = (leg) => [leg.lead, ...leg.subs.flatMap((s) => s.agents)].filter(Boolean);

  let data = null, web = null, holo = null, built = false, timer = 0, sel = null;
  const seen = new Set();

  // ---- the page -----------------------------------------------------------------------
  function panel(id, title, sub) {
    const p = el("section", "gx-pn gx-hp");
    const h = el("div", "gx-ph");
    h.appendChild(el("span", null, title));
    if (sub) h.appendChild(el("span", "gx-dim", sub));
    p.appendChild(h);
    const body = el("div", "gx-hb"); body.id = id;
    p.appendChild(body);
    return p;
  }

  function button(cls, text, onClick, id) {
    const b = el("button", cls, text); b.type = "button";
    if (id) b.id = id;
    b.addEventListener("click", onClick);
    return b;
  }

  function build(box) {
    clear(box);
    const hud = el("div", "gx");
    // top bar: brand, command box, live
    const top = el("div", "gx-top");
    const brand = el("div", "gx-brand");
    brand.appendChild(el("i", "gx-atom"));
    const bn = el("div");
    bn.appendChild(el("b", null, "JACKSON"));
    bn.appendChild(el("small", null, "Command · CEO brain"));
    brand.appendChild(bn);
    top.appendChild(brand);
    const cmd = el("form", "gx-cmd");
    cmd.appendChild(el("span", "gx-cmd-l", "INPUT · JACKSON"));
    const q = el("input"); q.id = "gx-q"; q.autocomplete = "off"; q.maxLength = 500;
    q.placeholder = "Ask about any leg, agent or key: what's marketing doing?";
    q.setAttribute("aria-label", "Ask Jackson");
    cmd.appendChild(q);
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (Rec) cmd.appendChild(button("gx-btn", "Talk", () => holo && holo.open(true), "gx-talk"));
    const go = el("button", "gx-btn hot", "Ask"); go.type = "submit"; go.id = "gx-ask";
    cmd.appendChild(go);
    cmd.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = q.value.trim();
      if (!text || !holo) return;
      q.value = "";
      holo.open(false);
      holo.ask(text);
    });
    top.appendChild(cmd);
    const live = el("div", "gx-live"); live.id = "gx-live";
    live.appendChild(el("i"));
    live.appendChild(el("span", null, "Connecting"));
    top.appendChild(live);
    hud.appendChild(top);

    const kp = el("div", "gx-kpis"); kp.id = "gx-kpis";
    hud.appendChild(kp);

    // ADR-255: "Up next": what Jackson wants to do, one line of why, GO (gocard.js)
    const up = el("section", "gx-pn gx-up");
    const uh = el("div", "gx-ph");
    uh.appendChild(el("span", null, "Up next · Jackson wants to"));
    uh.appendChild(el("span", "gx-dim", "tap GO and watch it happen"));
    up.appendChild(uh);
    const stack = el("div", "go-stack"); stack.id = "gx-go";
    up.appendChild(stack);
    hud.appendChild(up);

    const grid = el("div", "gx-grid");
    // left: the HUD stat panels
    const left = el("aside", "gx-hud");
    left.appendChild(panel("gx-h-on", "Agents on", "by leg"));
    left.appendChild(panel("gx-h-runs", "Runs", "last 7 days"));
    left.appendChild(panel("gx-h-keys", "Keys in Railway", "names only"));
    left.appendChild(panel("gx-h-wait", "Waiting on you", "drafts to approve"));
    grid.appendChild(left);

    // center: the web
    const stage = el("section", "gx-stage");
    const cv = el("canvas", "gx-cv"); cv.id = "gx-cv";
    cv.setAttribute("role", "img");
    cv.setAttribute("aria-label", "Jackson at the center, his seven legs around him, each leg's "
      + "three sub-legs, every agent and the keys they run on. The same facts are listed beside it.");
    stage.appendChild(cv);
    const tip = el("div", "gx-tip"); tip.id = "gx-tip"; stage.appendChild(tip);
    const cap = el("div", "gx-cap"); cap.id = "gx-cap"; stage.appendChild(cap);
    const legend = el("div", "gx-legend");
    [["on", "Agent on"], ["off", "Off"], ["manual", "Runs on your press or in n8n"],
      ["key", "Key set"], ["miss", "Key missing"]].forEach(([k, t]) => {
      const s = el("span"); s.appendChild(el("i", `gx-lg-${k}`)); s.appendChild(document.createTextNode(t));
      legend.appendChild(s);
    });
    stage.appendChild(legend);
    grid.appendChild(stage);

    // right: the open leg, then live activity
    const side = el("div", "gx-side");
    const lp = el("section", "gx-pn gx-leg"); lp.id = "gx-leg";
    side.appendChild(lp);
    const disp = el("section", "gx-pn gx-disp");
    const dh = el("div", "gx-ph");
    dh.appendChild(el("span", null, "Live activity"));
    dh.appendChild(el("span", "gx-dim", "what agents wrote"));
    const dq = el("span", "gx-chip"); dq.id = "gx-dq"; dh.appendChild(dq);
    disp.appendChild(dh);
    const list = el("div", "gx-tasks"); list.id = "gx-tasks";
    disp.appendChild(list);
    side.appendChild(disp);
    grid.appendChild(side);
    hud.appendChild(grid);

    // bottom control bar
    const ctl = el("div", "gx-ctl");
    const seg = el("div", "gx-seg");
    seg.setAttribute("role", "group"); seg.setAttribute("aria-label", "View");
    const bWeb = button("gx-ctlb on", "Web", () => setMode("web"), "gx-mode-web");
    const bTier = button("gx-ctlb", "Tiers", () => setMode("tiers"), "gx-mode-tiers");
    seg.append(bWeb, bTier);
    ctl.appendChild(seg);
    ctl.appendChild(button("gx-ctlb", "Replay week", () => web && web.replay(true), "gx-replay"));
    ctl.appendChild(button("gx-ctlb", "All legs", () => pick(null)));
    ctl.appendChild(button("gx-ctlb hot", "Talk to Jackson", () => holo && holo.open(!!Rec), "gx-holo-open"));
    hud.appendChild(ctl);

    const tl = el("div", "gx-tiles"); tl.id = "gx-tiles";
    hud.appendChild(tl);
    const note = el("p", "gx-note"); note.id = "gx-note";
    hud.appendChild(note);
    box.appendChild(hud);

    if (web) web.stop();
    web = makeWeb(cv, tip, cap, (p) => pick(p.leg, p.agent));
    if (holo) holo.stop();
    holo = window.gxHolo ? window.gxHolo(hud, { onFocus: focusFrom }) : null;
    built = true;
  }

  function setMode(m) {
    if (!web) return;
    web.mode(m);
    $("gx-mode-web").classList.toggle("on", m === "web");
    $("gx-mode-tiers").classList.toggle("on", m === "tiers");
  }

  // the hologram's answer says where to look: open that leg on the board
  function focusFrom(f) {
    if (!f) return;
    if (f.kind === "leg" && legOf(f.key)) pick(f.key);
    else if (f.kind === "web") pick(null);
  }

  const scrollTo_ = (id) => () => { const n = $(id); if (n) n.scrollIntoView({ behavior: "smooth", block: "center" }); };
  function kpis(t) {
    const kp = $("gx-kpis"); clear(kp);
    const to = [scrollTo_("gx-tiles"), scrollTo_("gx-tiles"), scrollTo_("gx-tiles"),
      scrollTo_("gx-h-on"), "#more/pv-h", scrollTo_("gx-h-runs"), scrollTo_("gx-h-runs")];
    const tips = ["See every leg", "See every leg's sub-legs", "See every agent",
      "See which agents are on, by leg", "Open the drafts waiting in Preview",
      "See the runs, day by day", "See the runs, day by day"];
    [[t.legs, "legs"], [t.subs, "sub-legs"], [t.agents, "agents"], [t.on, "switched on"],
      [t.waiting, "drafts waiting"], [t.fires_week, "runs this week"],
      [t.last_fire ? ago(t.last_fire) : "none yet", "last run"]].forEach(([v, l], i) => {
      const d = el("div", i === 3 && t.on ? "ok" : i === 4 && t.waiting ? "warm" : null);
      d.appendChild(el("b", null, String(v)));
      d.appendChild(el("span", null, l));
      tapTo(d, to[i], tips[i]);
      kp.appendChild(d);
    });
  }

  function hudPanels(d) {
    // agents on, by leg
    const on = $("gx-h-on"); clear(on);
    d.legs.forEach((leg) => {
      const r = el("button", "gx-bar"); r.type = "button";
      r.style.setProperty("--c", leg.color);
      const t = leg.totals;
      r.appendChild(el("i"));
      r.appendChild(el("span", null, leg.name));
      r.appendChild(el("b", null, leg.error ? "?" : `${t.on}/${t.agents}`));
      const track = el("em");
      const fill = el("u");
      fill.style.width = `${t.agents && t.on ? Math.max(3, (100 * t.on) / t.agents) : 0}%`;
      track.appendChild(fill);
      r.appendChild(track);
      r.addEventListener("click", () => pick(leg.key));
      on.appendChild(r);
    });
    // runs per day, last 7 days (local days), from every real fire this week
    const runs = $("gx-h-runs"); clear(runs);
    const days = [];
    const today = new Date(); today.setHours(0, 0, 0, 0);
    for (let i = 6; i >= 0; i -= 1) {
      const day = new Date(today); day.setDate(today.getDate() - i);
      days.push({ t: day.getTime(), n: 0, l: day.toLocaleDateString([], { weekday: "short" }).slice(0, 2) });
    }
    (d.week_at || []).forEach((iso) => {
      const t = new Date(iso); t.setHours(0, 0, 0, 0);
      const hit = days.find((x) => x.t === t.getTime());
      if (hit) hit.n += 1;
    });
    const max = Math.max(1, ...days.map((x) => x.n));
    const chart = el("div", "gx-runs");
    days.forEach((x, i) => {
      const col = el("div", i === 6 ? "now" : null);
      const bar = el("u"); bar.style.height = `${x.n ? Math.max(6, (100 * x.n) / max) : 2}%`;
      bar.title = `${x.n} run${x.n === 1 ? "" : "s"}`;
      col.appendChild(el("b", null, x.n ? String(x.n) : ""));
      col.appendChild(bar);
      col.appendChild(el("span", null, x.l));
      chart.appendChild(col);
    });
    runs.appendChild(chart);
    if (!(d.week_at || []).length) runs.appendChild(el("p", "gx-dim", "No runs yet this week. Every bar is a real draft or report."));
    // keys: names the agents use, set or missing in Railway
    const keys = $("gx-h-keys"); clear(keys);
    const used = new Map();
    d.legs.forEach((leg) => agentsOf(leg).forEach((a) => (a.keys || []).forEach((k) => {
      const miss = (a.keys_missing || []).includes(k);
      used.set(k, (used.get(k) || false) || miss);
    })));
    const missing = [...used.entries()].filter(([, m]) => m).map(([k]) => k).sort();
    const nums = el("div", "gx-keynums");
    const a = el("div", "ok"); a.appendChild(el("b", null, String(used.size - missing.length))); a.appendChild(el("span", null, "set"));
    const b = el("div", missing.length ? "bad" : null); b.appendChild(el("b", null, String(missing.length))); b.appendChild(el("span", null, "missing"));
    nums.append(a, b);
    keys.appendChild(nums);
    tapTo(a, "#more/cx-h", "Open Connections");
    tapTo(b, "#more/cx-h", "Open Connections: what each missing key is for");
    if (missing.length) {
      const ul = el("div", "gx-keylist");
      missing.forEach((k) => ul.appendChild(el("code", null, k)));  // every missing key, not 6
      keys.appendChild(ul);
    }
    // waiting on you
    const wait = $("gx-h-wait"); clear(wait);
    const legsWaiting = d.legs.filter((l) => l.totals.waiting);
    if (!legsWaiting.length) {
      const none = el("p", "gx-dim", "Nothing waiting on your yes. Open Approvals");
      tapTo(none, "#more/ap-h", "Open Approvals");
      wait.appendChild(none);
    }
    legsWaiting.forEach((leg) => {
      const r = el("button", "gx-wrow"); r.type = "button";
      r.style.setProperty("--c", leg.color);
      r.appendChild(el("i"));
      r.appendChild(el("span", null, leg.name));
      r.appendChild(el("b", null, `${leg.totals.waiting}`));
      r.addEventListener("click", () => pick(leg.key));
      wait.appendChild(r);
    });
  }

  function tiles(d) {
    const box = $("gx-tiles"); clear(box);
    d.legs.forEach((leg) => {
      const b = el("button", "gx-tile"); b.type = "button";
      b.style.setProperty("--c", leg.color);
      if (sel === leg.key) b.classList.add("on");
      b.appendChild(el("i"));
      b.appendChild(el("b", null, leg.name));
      const t = leg.totals;
      b.appendChild(el("span", null, leg.error ? "can't read"
        : `${t.on}/${t.agents} on · ${t.waiting} waiting`));
      b.appendChild(el("small", null, leg.subs.map((s) => s.name).join(" · ")));
      b.addEventListener("click", () => pick(leg.key));
      box.appendChild(b);
    });
  }

  const legOf = (k) => data && data.legs.find((l) => l.key === k);
  const agentName = (legKey, key) => {
    const leg = legOf(legKey);
    if (!leg) return key;
    const a = agentsOf(leg).find((x) => x.key === key);
    return a ? a.name : key;
  };

  function dispatch(d) {
    const list = $("gx-tasks"); clear(list);
    $("gx-dq").textContent = `${d.totals.fires_week} this week`;
    if (!d.fires.length) {
      list.appendChild(el("p", "gx-empty", "No agent has written anything in the last 7 days. "
        + "A beam lights up on the web the moment one does."));
      return;
    }
    d.fires.slice(0, 40).forEach((f) => {
      const leg = legOf(f.leg);
      const r = el("div", "gx-task");
      r.style.setProperty("--c", leg ? leg.color : "#7f9bb3");
      r.appendChild(el("i", "gx-ck", "✓"));
      r.appendChild(el("span", "gx-nm", `${agentName(f.leg, f.agent)} · ${f.what}`));
      r.appendChild(el("span", "gx-tm", ago(f.at)));
      r.appendChild(el("span", "gx-sub", `${leg ? leg.name : f.leg} · ${f.title || f.what}`));
      r.addEventListener("click", () => pick(f.leg, f.agent));
      list.appendChild(r);
    });
  }

  function agentRow(leg, a, lead) {
    const r = el("div", `gx-ag${a.on ? " on" : ""}`);
    r.dataset.agent = a.key;
    const pill = el("span", `gx-pill ${a.state}`, STATE[a.state] || a.state.toUpperCase());
    const head = el("div", "gx-agh");
    head.appendChild(pill);
    head.appendChild(el("b", null, a.name + (lead ? " · lead" : "")));
    if (a.waiting) head.appendChild(el("span", "gx-wait", `${a.waiting} waiting`));
    r.appendChild(head);
    if (a.job) r.appendChild(el("p", "gx-job", a.job));
    const facts = [];
    if (a.brain) facts.push(a.brain);
    facts.push(`last run ${ago(a.last_fired)}`);
    if (a.keys_missing.length) facts.push(`missing ${a.keys_missing.join(", ")}`);
    if (a.needs.length) facts.push(`needs ${a.needs.join("; ")}`);
    r.appendChild(el("p", "gx-facts", facts.join(" · ")));
    if (a.can_switch) {
      const b = el("button", `gx-sw${a.on ? " on" : ""}`, a.on ? "Switch off" : "Switch on");
      b.type = "button";
      b.setAttribute("aria-label", `${a.on ? "Switch off" : "Switch on"} ${a.name}`);
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const res = await api(`/app/${encodeURIComponent(leg.key)}/leg/switch/${encodeURIComponent(a.key)}`,
            { method: "POST", body: JSON.stringify({ on: !a.on }) });
          window.toast44(`${a.name} is ${res.on ? "on" : "off"}.`);
          await refresh();
        } catch (e) { window.toast44(`Couldn't switch: ${e.message}`, "err"); b.disabled = false; }
      });
      r.appendChild(b);
    }
    return r;
  }

  function legPanel(focusAgent) {
    const p = $("gx-leg"); clear(p);
    const leg = legOf(sel);
    if (!leg) {
      p.style.removeProperty("--c");
      const h = el("div", "gx-ph"); h.appendChild(el("span", null, "Jackson"));
      h.appendChild(el("span", "gx-dim", "CEO brain"));
      p.appendChild(h);
      p.appendChild(el("p", "gx-mission", data.jackson.line));
      const ul = el("div", "gx-legs");
      data.legs.forEach((l) => {
        const b = el("button", "gx-legrow"); b.type = "button";
        b.style.setProperty("--c", l.color);
        b.appendChild(el("i"));
        b.appendChild(el("b", null, l.name));
        b.appendChild(el("span", null, l.error ? "can't read" : `${l.totals.on}/${l.totals.agents} on`));
        b.addEventListener("click", () => pick(l.key));
        ul.appendChild(b);
      });
      p.appendChild(ul);
      p.appendChild(el("p", "gx-dim", "Tap a leg on the web, in the list or in the tiles to open it."));
      return;
    }
    p.style.setProperty("--c", leg.color);
    const h = el("div", "gx-ph");
    h.appendChild(el("span", null, leg.name));
    h.appendChild(el("span", "gx-dim", `${leg.totals.on}/${leg.totals.agents} on · ${leg.totals.waiting} waiting`));
    const x = el("button", "gx-x", "×"); x.type = "button"; x.setAttribute("aria-label", "Close leg");
    x.addEventListener("click", () => pick(null));
    h.appendChild(x);
    p.appendChild(h);
    p.appendChild(el("p", "gx-mission", leg.mission));
    if (leg.error) { p.appendChild(el("p", "gx-err", leg.error)); return; }
    if (leg.lead) p.appendChild(agentRow(leg, leg.lead, true));
    leg.subs.forEach((s) => {
      const blk = el("div", "gx-subblk");
      const sh = el("div", "gx-subh");
      sh.appendChild(el("b", null, s.name));
      sh.appendChild(el("span", null, `${s.agents.filter((a) => a.on).length}/${s.agents.length} on`));
      blk.appendChild(sh);
      s.agents.forEach((a) => blk.appendChild(agentRow(leg, a, false)));
      p.appendChild(blk);
    });
    if (focusAgent) {
      const r = p.querySelector(`[data-agent="${CSS.escape(focusAgent)}"]`);
      if (r) { r.classList.add("hl"); r.scrollIntoView({ block: "nearest" }); }
    }
  }

  function pick(legKey, agentKey) {
    sel = legKey || null;
    if (web) web.focus(sel);
    if (data) { legPanel(agentKey); tiles(data); }
  }

  async function refresh() {
    const live = $("gx-live");
    let d;
    try { d = await api("/app/galaxy"); } catch (e) {
      if (live) { live.className = "gx-live err"; live.lastChild.textContent = `Offline · ${e.message}`; }
      return;
    }
    const first = !data;
    data = d;
    kpis(d.totals); hudPanels(d); tiles(d); dispatch(d); legPanel();
    $("gx-note").textContent = d.note;
    live.className = "gx-live on";
    live.lastChild.textContent = `Live · ${new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;
    const fresh = d.fires.filter((f) => !seen.has(f.leg + f.agent + f.at));
    d.fires.forEach((f) => seen.add(f.leg + f.agent + f.at));
    web.update(d);
    if (first) web.replay(false);
    else fresh.reverse().forEach((f, i) => setTimeout(() => web.fire(f, true), i * 450));
  }

  // ADR-255: the GO cards read the CEO board (GET /app/ceo), every 4th poll (about a minute)
  let goTick = 0;
  async function goCards(force) {
    const box = $("gx-go");
    if (!box || !window.goCards) return;
    if (!force && goTick++ % 4) return;
    try {
      const b = await api("/app/ceo");
      window.goCards.mount(box, b, { onDone: (k) => { if (k === "go") setTimeout(() => goCards(true), 4000); } });
    } catch (e) {
      if (!box.firstChild) box.appendChild(el("p", "go-none", `Couldn't load what's next (${e.message}).`));
    }
  }

  function poll() {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (document.body.dataset.tab === "galaxy" && !document.hidden) { goCards(false); await refresh(); }
      if (document.body.dataset.tab === "galaxy") poll();
    }, POLL_MS);
  }

  async function load() {
    const box = $("tab-galaxy");
    if (!box) return;
    if (!built || !box.firstChild) build(box);
    goCards(true);
    await refresh();
    poll();
  }

  // ---- the web: a holographic disc of nodes on a 2D canvas, or the same nodes in tiers ----
  function makeWeb(cv, tip, cap, onPick) {
    const ctx = cv.getContext("2d");
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let nodes = [], edges = [], packets = [], rings = [];
    const dust = [];
    let W = 0, H = 0, dpr = 1, raf = 0, on = true, last = performance.now();
    let rot = -0.35, rotGoal = null, pitch = 1.02, zoom = 1, zoomGoal = 1;
    let mix = 0, mixGoal = 0, mode = "web";
    let focusKey = null, hover = null, idle = 0, flash = 0;
    const flowClock = {};
    let replayQ = [], replayAt = 0, replayLabel = "";
    let drag = null, moved = 0, frames = 0;
    const sprites = {};
    const scratch = {};

    function sprite(color) {
      if (sprites[color]) return sprites[color];
      const c = document.createElement("canvas"); c.width = c.height = 64;
      const g = c.getContext("2d");
      const r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
      r.addColorStop(0, alpha(color, 1)); r.addColorStop(0.2, alpha(color, 0.55));
      r.addColorStop(0.5, alpha(color, 0.12)); r.addColorStop(1, alpha(color, 0));
      g.fillStyle = r; g.fillRect(0, 0, 64, 64);
      sprites[color] = c;
      return c;
    }

    // deterministic jitter so the web keeps its shape between polls
    const hash = (s) => { let h = 2166136261; for (const ch of s) h = Math.imul(h ^ ch.charCodeAt(0), 16777619); return ((h >>> 0) % 1000) / 1000; };

    function layout(d) {
      const keep = new Map(nodes.map((n) => [n.id, n]));
      nodes = []; edges = [];
      const add = (n) => { const o = keep.get(n.id); if (o) { n.hit = o.hit; } nodes.push(n); return n; };
      const core = add({ id: "core", k: "core", x: 0, y: 0, z: 0, r: 26, c: CORE, label: "JACKSON", tu: 0.5, tv: 0.085 });
      const n7 = d.legs.length;
      const keyUse = new Map();
      const legNodes = [];
      const nSubs = d.legs.reduce((s, l) => s + l.subs.length, 0) || 1;
      const nAg = d.legs.reduce((s, l) => s + l.subs.reduce((t, x) => t + x.agents.length, 0), 0) || 1;
      let si = 0, ai = 0;
      d.legs.forEach((leg, i) => {
        const a = -Math.PI / 2 + i * TAU / n7;
        const L = add({ id: `leg:${leg.key}`, k: "leg", leg: leg.key, ang: a, c: leg.color,
          x: Math.cos(a) * 0.34, y: 0.02 * Math.sin(i * 2.1), z: Math.sin(a) * 0.34, r: 10,
          label: leg.name.toUpperCase(), data: leg, tu: (i + 0.5) / n7, tv: 0.25 });
        legNodes.push(L);
        edges.push({ a: core, b: L, c: leg.color, w: 1.6, k: "spine" });
        const useKeys = (lst) => lst.forEach((ag) => (ag.keys || []).forEach((kname) => {
          if (!keyUse.has(kname)) keyUse.set(kname, []);
          keyUse.get(kname).push({ leg: leg.key, ag, ang: a });
        }));
        if (leg.lead) {
          const LA = add({ id: `ag:${leg.key}:${leg.lead.key}`, k: "agent", leg: leg.key, c: leg.color,
            x: Math.cos(a + 0.05) * 0.43, y: 0.07, z: Math.sin(a + 0.05) * 0.43, r: 4.2,
            label: leg.lead.name, data: leg.lead, lead: true, tu: (i + 0.5) / n7, tv: 0.37 });
          edges.push({ a: L, b: LA, c: leg.color, w: 1, k: "lead" });
          useKeys([leg.lead]);
        }
        const ns = leg.subs.length;
        leg.subs.forEach((s, j) => {
          const sa = a + (j - (ns - 1) / 2) * 0.3;
          const S = add({ id: `sub:${leg.key}:${s.key}`, k: "sub", leg: leg.key, c: leg.color,
            x: Math.cos(sa) * 0.56, y: (j - 1) * 0.035, z: Math.sin(sa) * 0.56, r: 6,
            label: s.name, data: s, tu: (si + 0.5) / nSubs, tv: 0.56, alt: si % 2 });
          si += 1;
          edges.push({ a: L, b: S, c: leg.color, w: 1.2, k: "branch" });
          const na = s.agents.length;
          s.agents.forEach((ag, k) => {
            const aa = sa + (k - (na - 1) / 2) * 0.07;
            const rr = 0.73 + (k % 2) * 0.05 + hash(ag.key) * 0.02;
            const A = add({ id: `ag:${leg.key}:${ag.key}`, k: "agent", leg: leg.key, c: leg.color,
              x: Math.cos(aa) * rr, y: (hash(ag.key + "y") - 0.5) * 0.09, z: Math.sin(aa) * rr,
              r: 3.6, label: ag.name, data: ag, sub: S, tu: (ai + 0.5) / nAg, tv: 0.79 + (ai % 2) * 0.04 });
            ai += 1;
            edges.push({ a: S, b: A, c: leg.color, w: 0.9, k: "twig" });
          });
          useKeys(s.agents);
        });
      });
      // pipeline: research -> offers -> marketing -> sales -> delivery -> retention; data reads all
      const byKey = Object.fromEntries(legNodes.map((n) => [n.leg, n]));
      FLOW.slice(1).forEach((k, i) => { if (byKey[k] && byKey[FLOW[i]]) edges.push({ a: byKey[FLOW[i]], b: byKey[k], c: "#ffc85c", w: 0.8, k: "flow" }); });
      if (byKey.data) legNodes.forEach((n) => { if (n.leg !== "data") edges.push({ a: byKey.data, b: n, c: "#4d8dff", w: 0.6, k: "watch" }); });
      // keys: the shared ones are the strands that web the legs together
      const agentNode = (leg, key) => nodes.find((n) => n.id === `ag:${leg}:${key}`);
      [...keyUse.entries()].forEach(([kname, uses], i) => {
        let sx = 0, sz = 0;
        uses.forEach((u) => { sx += Math.cos(u.ang); sz += Math.sin(u.ang); });
        const ka = Math.atan2(sz, sx) + (hash(kname) - 0.5) * 0.35;
        const spread = uses.length > 1 ? 0.88 : 0.93;
        const missing = uses.some((u) => (u.ag.keys_missing || []).includes(kname));
        const K = add({ id: `key:${kname}`, k: "key", c: missing ? "#ff5c6c" : "#4cc38a",
          x: Math.cos(ka) * spread, y: (i % 2 ? 1 : -1) * (0.1 + hash(kname + "h") * 0.12),
          z: Math.sin(ka) * spread, r: 2.4, label: kname, missing, uses: uses.length,
          tu: hash(kname), tv: 0.99 });
        uses.forEach((u) => {
          const A = agentNode(u.leg, u.ag.key);
          if (A) edges.push({ a: A, b: K, c: missing ? "#ff5c6c" : "#bfefff", w: 0.7, k: "key" });
        });
      });
      if (!dust.length) {
        for (let i = 0; i < 180; i += 1) {
          const a = Math.random() * TAU, r = 0.15 + Math.random() * 1.05;
          dust.push({ x: Math.cos(a) * r, y: (Math.random() - 0.5) * 0.5, z: Math.sin(a) * r,
            s: Math.random() * 1.2 + 0.3, tw: Math.random() * TAU });
        }
      }
      return core;
    }

    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = cv.clientWidth; H = cv.clientHeight;
      if (!W || !H) return;
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (still) draw(performance.now());
    }

    function project(p, out) {
      const c = Math.cos(rot), s = Math.sin(rot);
      const x = p.x * c - p.z * s, z0 = p.x * s + p.z * c;
      const cp = Math.cos(pitch), sp = Math.sin(pitch);
      const y = p.y * cp + z0 * sp, z = z0 * cp - p.y * sp;
      const f = 2.4 / (2.4 + z);
      const S = Math.min(W * 0.62, H * 0.98) * zoom;
      out.sx = W / 2 + x * f * S; out.sy = H * 0.5 - y * f * S; out.f = f; out.z = z;
      return out;
    }

    // a node's place on screen: its spot on the disc, its spot in the tiers, or between
    function place(n) {
      project(n, scratch);
      if (mix <= 0.001) { n.sx = scratch.sx; n.sy = scratch.sy; n.f = scratch.f; n.z = scratch.z; return; }
      const pad = Math.max(24, W * 0.035);
      const tx = pad + n.tu * (W - 2 * pad), ty = n.tv * H;
      const e = mix * mix * (3 - 2 * mix);
      n.sx = scratch.sx + (tx - scratch.sx) * e;
      n.sy = scratch.sy + (ty - scratch.sy) * e;
      n.f = scratch.f + (1 - scratch.f) * e;
      n.z = scratch.z * (1 - e);
    }

    function setFocus(k) {
      focusKey = k;
      const n = k && nodes.find((x) => x.id === `leg:${k}`);
      if (n) {
        // turn the web so this leg faces you, and lean in
        let goal = -n.ang - Math.PI / 2;
        while (goal - rot > Math.PI) goal -= TAU;
        while (rot - goal > Math.PI) goal += TAU;
        rotGoal = goal; zoomGoal = 1.35;
      } else { rotGoal = null; zoomGoal = 1; }
      idle = 0;
      if (still) draw(performance.now());
    }

    function setMode(m) {
      mode = m === "tiers" ? "tiers" : "web";
      mixGoal = mode === "tiers" ? 1 : 0;
      if (still) { mix = mixGoal; draw(performance.now()); }
    }

    function pathFor(legKey, agentKey) {
      const core = nodes[0];
      const L = nodes.find((n) => n.id === `leg:${legKey}`);
      const A = nodes.find((n) => n.id === `ag:${legKey}:${agentKey}`);
      if (!L) return null;
      if (!A) return [L, core];
      return A.sub ? [A, A.sub, L, core] : [A, L, core];
    }

    function fire(f, live) {
      const p = pathFor(f.leg, f.agent);
      if (!p) return;
      const leg = nodes.find((n) => n.id === `leg:${f.leg}`);
      packets.push({ path: p, t: 0, v: live ? 0.55 : 0.75, c: leg.c, big: true });
      p[0].hit = performance.now();
      if (still) draw(performance.now());
    }

    function replay(force) {
      if (!data || !data.fires.length) {
        if (force) window.toast44("No agent has written anything in the last 7 days to replay.");
        return;
      }
      replayQ = data.fires.slice(0, 40).reverse();
      replayAt = performance.now() + 400;
    }

    // Jackson: a glowing sphere with orbit rings (decoration around a real node)
    function drawOrb(n, now) {
      const beat = still ? 0.5 : 0.5 + 0.5 * Math.sin(now / 620);
      const R = (22 + flash * 5) * (1 - mix * 0.25) * Math.min(1.25, zoom);
      ctx.globalCompositeOperation = "lighter";
      const gs = R * 7 + beat * 26 + flash * 140;
      ctx.drawImage(sprite(CORE), n.sx - gs / 2, n.sy - gs / 2, gs, gs);
      ctx.drawImage(sprite("#ffffff"), n.sx - R * 1.6, n.sy - R * 1.6, R * 3.2, R * 3.2);
      ctx.globalCompositeOperation = "source-over";
      const g = ctx.createRadialGradient(n.sx - R * 0.3, n.sy - R * 0.35, 1, n.sx, n.sy, R);
      g.addColorStop(0, "#ffffff"); g.addColorStop(0.35, "#bdf6ff"); g.addColorStop(0.75, "#2bb8e0");
      g.addColorStop(1, "rgba(10,60,90,0.9)");
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(n.sx, n.sy, R, 0, TAU); ctx.fill();
      const spin = still ? 0.6 : now / 900;
      ctx.lineWidth = 1.2;
      for (let i = 0; i < 3; i += 1) {
        const s0 = spin * (1 + i * 0.4) + i * 2;
        ctx.strokeStyle = `rgba(255,255,255,${0.55 - i * 0.12})`;
        ctx.beginPath(); ctx.arc(n.sx, n.sy, R * (0.45 + i * 0.17), s0, s0 + 2.2); ctx.stroke();
      }
      [[2.0, 0.3, 0.35, 1], [2.5, 0.26, -0.55, -0.7], [3.0, 0.2, 1.15, 0.5]].forEach(([k, sq, tilt, sp], i) => {
        const rx = R * k, ry = rx * sq;
        ctx.save(); ctx.translate(n.sx, n.sy); ctx.rotate(tilt + (still ? 0 : Math.sin(now / 5000 + i) * 0.08));
        ctx.strokeStyle = alpha(CORE, 0.42 - i * 0.1); ctx.lineWidth = i ? 1 : 1.6;
        ctx.beginPath(); ctx.ellipse(0, 0, rx, ry, 0, 0, TAU); ctx.stroke();
        const t0 = spin * sp;
        ctx.strokeStyle = alpha("#e9fdff", 0.9); ctx.lineWidth = 2;
        ctx.beginPath(); ctx.ellipse(0, 0, rx, ry, 0, t0, t0 + 0.7); ctx.stroke();
        const dx = Math.cos(t0 + 0.7) * rx, dy = Math.sin(t0 + 0.7) * ry;
        ctx.globalCompositeOperation = "lighter";
        ctx.drawImage(sprite(CORE), dx - 9, dy - 9, 18, 18);
        ctx.globalCompositeOperation = "source-over";
        ctx.restore();
      });
      ctx.fillStyle = "#dff6ff"; ctx.font = "600 12px 'JetBrains Mono', ui-monospace, monospace";
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.fillText("JACKSON", n.sx, n.sy + R * 1.7);
    }

    function drawBands() {
      const a = mix;
      if (a < 0.02) return;
      const pad = Math.max(12, W * 0.015);
      [[0.17, 0.44, "#ffc85c", "LEGS · LEADS"], [0.49, 0.64, "#4d8dff", "SUB-LEGS"],
        [0.71, 0.93, "#4dffa6", "AGENTS"]].forEach(([y0, y1, c, t]) => {
        const x = pad, y = y0 * H, w = W - 2 * pad, h = (y1 - y0) * H;
        ctx.fillStyle = alpha(c, 0.05 * a); ctx.strokeStyle = alpha(c, 0.28 * a); ctx.lineWidth = 1;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x, y, w, h, 10); else ctx.rect(x, y, w, h);
        ctx.fill(); ctx.stroke();
        ctx.fillStyle = alpha(c, 0.8 * a); ctx.font = "600 10px 'JetBrains Mono', ui-monospace, monospace";
        ctx.textAlign = "left"; ctx.textBaseline = "top";
        ctx.fillText(t, x + 10, y + 7);
      });
    }

    function draw(now) {
      frames += 1;
      const dt = Math.min(0.05, (now - last) / 1000); last = now;
      if (!W) return;
      idle += dt;
      if (!still) {
        if (rotGoal != null) rot += (rotGoal - rot) * (1 - Math.exp(-dt * 3));
        else if (idle > 2 && !drag && mode === "web") rot += dt * 0.045;
        zoom += (zoomGoal - zoom) * (1 - Math.exp(-dt * 3));
        mix += (mixGoal - mix) * (1 - Math.exp(-dt * 4));
        if (Math.abs(mix - mixGoal) < 0.002) mix = mixGoal;
      } else { if (rotGoal != null) rot = rotGoal; zoom = zoomGoal; mix = mixGoal; }
      flash = Math.max(0, flash - dt * 1.6);
      ctx.clearRect(0, 0, W, H);
      const core = nodes[0];
      if (!core) return;
      nodes.forEach(place);
      const webA = 1 - mix;

      // background: the disc's rings, dial ticks, radar sweep and dust (decoration)
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      const pt = { x: 0, y: 0, z: 0 };
      if (webA > 0.02) {
        [0.2, 0.34, 0.56, 0.75, 0.93, 1.06].forEach((rr, i) => {
          ctx.beginPath();
          for (let k = 0; k <= 120; k += 1) {
            const a = (k / 120) * TAU; pt.x = Math.cos(a) * rr; pt.z = Math.sin(a) * rr; pt.y = 0;
            project(pt, pt);
            if (k) ctx.lineTo(pt.sx, pt.sy); else ctx.moveTo(pt.sx, pt.sy);
          }
          ctx.strokeStyle = alpha(CORE, (i === 4 ? 0.16 : 0.07) * webA);
          ctx.lineWidth = 1; ctx.setLineDash(i % 2 ? [2, 6] : []); ctx.stroke();
        });
        ctx.setLineDash([]);
        for (let k = 0; k < 72; k += 1) {
          const a = (k / 72) * TAU, r2 = k % 6 ? 0.955 : 0.985;
          pt.x = Math.cos(a) * 0.93; pt.z = Math.sin(a) * 0.93; pt.y = 0; project(pt, pt);
          const x0 = pt.sx, y0 = pt.sy;
          pt.x = Math.cos(a) * r2; pt.z = Math.sin(a) * r2; project(pt, pt);
          ctx.strokeStyle = alpha(CORE, (k % 6 ? 0.12 : 0.3) * webA);
          ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(pt.sx, pt.sy); ctx.stroke();
        }
        if (!still) {
          const sw = (now / 4200) % TAU;
          for (let k = 0; k < 16; k += 1) {
            const a = sw - k * 0.03; pt.x = Math.cos(a) * 0.95; pt.z = Math.sin(a) * 0.95; pt.y = 0;
            project(pt, pt);
            ctx.strokeStyle = alpha(CORE, 0.06 * (1 - k / 16) * webA); ctx.lineWidth = 2;
            ctx.beginPath(); ctx.moveTo(core.sx, core.sy); ctx.lineTo(pt.sx, pt.sy); ctx.stroke();
          }
        }
        dust.forEach((d) => {
          project(d, d);
          const a = 0.15 + 0.25 * (still ? 0.5 : 0.5 + 0.5 * Math.sin(now / 900 + d.tw));
          ctx.fillStyle = `rgba(170,225,255,${a * Math.max(0.2, 1.2 - d.z) * webA})`;
          ctx.fillRect(d.sx, d.sy, d.s * d.f, d.s * d.f);
        });
      }
      ctx.restore();
      drawBands();
      ctx.save();
      ctx.globalCompositeOperation = "lighter";

      // edges
      const dimLeg = (n) => focusKey && n.leg && n.leg !== focusKey;
      edges.forEach((e) => {
        const fa = Math.max(0.25, Math.min(1, 1.15 - (e.a.z + e.b.z) / 2));
        let a = { spine: 0.5, branch: 0.4, twig: 0.28, lead: 0.35, flow: 0.18, watch: 0.07, key: 0.09 }[e.k] * fa;
        if (e.k === "key" && hover && (hover === e.a || hover === e.b)) a = 0.6;
        if (e.k === "key" || e.k === "flow" || e.k === "watch") a *= webA;
        if (a < 0.004) return;
        if (dimLeg(e.a) || dimLeg(e.b)) a *= 0.25;
        if (focusKey && (e.a.leg === focusKey || e.b.leg === focusKey) && e.k !== "key") a = Math.min(1, a * 1.8);
        const live = e.b.data && e.b.data.on;
        ctx.strokeStyle = alpha(e.c, live ? Math.min(1, a * 1.8) : a);
        ctx.lineWidth = e.w * (live ? 1.4 : 1);
        const tierCurve = mix > 0.5 && (e.k === "spine" || e.k === "branch" || e.k === "twig" || e.k === "lead");
        if (e.k === "flow" || e.k === "watch" || tierCurve) ctx.setLineDash([3, 5]);
        ctx.beginPath(); ctx.moveTo(e.a.sx, e.a.sy);
        if (tierCurve) {
          const my = (e.a.sy + e.b.sy) / 2;
          ctx.bezierCurveTo(e.a.sx, my, e.b.sx, my, e.b.sx, e.b.sy);
        } else if (e.k === "flow") {
          const mx = (e.a.sx + e.b.sx) / 2, my = (e.a.sy + e.b.sy) / 2;
          ctx.quadraticCurveTo(mx + (mx - core.sx) * 0.35, my + (my - core.sy) * 0.35, e.b.sx, e.b.sy);
        } else ctx.lineTo(e.b.sx, e.b.sy);
        ctx.stroke(); ctx.setLineDash([]);
      });

      // Jackson sends work down legs whose agents are switched on (their real switches)
      if (!still && data) {
        data.legs.forEach((leg) => {
          const onAgents = agentsOf(leg).filter((a) => a.on);
          if (!onAgents.length) return;
          flowClock[leg.key] = (flowClock[leg.key] || 0) + dt;
          if (flowClock[leg.key] > Math.max(0.7, 2.6 - onAgents.length * 0.3)) {
            flowClock[leg.key] = 0;
            const ag = onAgents[Math.floor(Math.random() * onAgents.length)];
            const p = pathFor(leg.key, ag.key);
            if (p && packets.length < 60) packets.push({ path: p.slice().reverse(), t: 0, v: 0.9, c: leg.color, big: false });
          }
        });
        if (replayQ.length && now >= replayAt) {
          const f = replayQ.shift();
          fire(f, false);
          replayLabel = `REPLAY · this week's real runs · ${when(f.at)} · ${agentName(f.leg, f.agent)}`;
          replayAt = now + 650;
          if (!replayQ.length) setTimeout(() => { replayLabel = ""; }, 2500);
        }
      }
      cap.textContent = replayLabel;
      cap.style.display = replayLabel ? "block" : "none";

      // packets: a lit head with a fading tail
      packets = packets.filter((p) => {
        p.t += dt * p.v * (still ? 99 : 1);
        const segs = p.path.length - 1, k = Math.min(p.t, 0.9999) * segs;
        const s = Math.floor(k), u = k - s, e = u * u * (3 - 2 * u);
        const A = p.path[s], B = p.path[s + 1];
        const x = A.sx + (B.sx - A.sx) * e, y = A.sy + (B.sy - A.sy) * e;
        const tu = Math.max(0, e - 0.35), tx = A.sx + (B.sx - A.sx) * tu, ty = A.sy + (B.sy - A.sy) * tu;
        const g = ctx.createLinearGradient(tx, ty, x, y);
        g.addColorStop(0, alpha(p.c, 0)); g.addColorStop(1, alpha(p.c, 0.95));
        ctx.strokeStyle = g; ctx.lineWidth = p.big ? 2.6 : 1.6;
        ctx.beginPath(); ctx.moveTo(tx, ty); ctx.lineTo(x, y); ctx.stroke();
        const sz = p.big ? 26 : 14;
        ctx.drawImage(sprite(p.c), x - sz / 2, y - sz / 2, sz, sz);
        ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(x, y, p.big ? 2 : 1.3, 0, TAU); ctx.fill();
        if (p.t >= 1) {
          const end = p.path[p.path.length - 1];
          end.hit = now;
          if (end === core) { flash = 1; rings.push({ t: now, c: p.c }); }
          return false;
        }
        return true;
      });
      rings = rings.filter((r) => {
        const age = (now - r.t) / 1100;
        if (age > 1) return false;
        ctx.strokeStyle = alpha(r.c, 0.8 * (1 - age)); ctx.lineWidth = 2;
        const rr = 26 + age * 100;
        ctx.beginPath(); ctx.ellipse(core.sx, core.sy, rr, rr * (mix > 0.5 ? 1 : Math.cos(pitch)) + 6, 0, 0, TAU); ctx.stroke();
        return true;
      });
      ctx.restore();

      // nodes, far to near
      const order = nodes.slice().sort((a, b) => b.z - a.z);
      const big = W > 560;
      const tiers = mix > 0.5;
      order.forEach((n) => {
        if (n.k === "core") { ctx.globalAlpha = 1; drawOrb(n, now); return; }
        let fa = Math.max(0.3, Math.min(1, 1.15 - n.z));
        if (n.k === "key") fa *= webA;
        if (fa < 0.02) return;
        const dim = dimLeg(n) ? 0.3 : 1;
        const hit = n.hit && now - n.hit < 900 ? 1 - (now - n.hit) / 900 : 0;
        const r = n.r * n.f * (n.k === "agent" && focusKey === n.leg ? 1.4 : 1);
        ctx.globalAlpha = fa * dim;
        const live = n.data && n.data.on;
        const col = n.k === "key" ? n.c
          : n.k === "agent" ? (live ? n.c : (n.data.state === "off" ? "#33506a" : "#e8a53a")) : n.c;
        if (n.k !== "key" && (n.k !== "agent" || live || hit)) {
          ctx.globalCompositeOperation = "lighter";
          const gs = (n.k === "leg" ? 60 : n.k === "sub" ? 30 : 18) * n.f * (1 + hit * 1.5);
          ctx.drawImage(sprite(n.c), n.sx - gs / 2, n.sy - gs / 2, gs, gs);
          ctx.globalCompositeOperation = "source-over";
        }
        if (hit) {
          ctx.strokeStyle = alpha(n.c, hit); ctx.lineWidth = 1.5;
          ctx.beginPath(); ctx.arc(n.sx, n.sy, r + 4 + (1 - hit) * 16, 0, TAU); ctx.stroke();
        }
        ctx.fillStyle = n.k === "leg" ? "#041020" : n.k === "sub" ? "#06182a" : col;
        ctx.strokeStyle = col; ctx.lineWidth = n.k === "leg" ? 2.2 : n.k === "sub" ? 1.6 : 1;
        ctx.beginPath(); ctx.arc(n.sx, n.sy, Math.max(1.6, r), 0, TAU); ctx.fill(); ctx.stroke();
        if (n.k === "leg") {
          ctx.fillStyle = n.c; ctx.beginPath(); ctx.arc(n.sx, n.sy, r * 0.42, 0, TAU); ctx.fill();
          if (!still) {
            const s0 = now / 1400 + n.ang;
            ctx.strokeStyle = alpha(n.c, 0.7); ctx.lineWidth = 1;
            ctx.beginPath(); ctx.arc(n.sx, n.sy, r + 5, s0, s0 + 1.6); ctx.stroke();
            ctx.beginPath(); ctx.arc(n.sx, n.sy, r + 5, s0 + Math.PI, s0 + Math.PI + 1.6); ctx.stroke();
          }
        }
        if (n.lead) {
          ctx.strokeStyle = alpha(n.c, 0.8); ctx.beginPath(); ctx.arc(n.sx, n.sy, r + 3, 0, TAU); ctx.stroke();
        }
        // labels
        const showSub = big || focusKey === n.leg;
        const showAgent = focusKey === n.leg || hover === n;
        ctx.textAlign = "center"; ctx.textBaseline = "top";
        if (n.k === "leg") {
          const t = n.data.totals;
          ctx.font = "600 12px Inter, system-ui, sans-serif"; ctx.fillStyle = "#eaf8ff";
          ctx.fillText(n.label, n.sx, n.sy + r + 7);
          ctx.font = "500 10.5px 'JetBrains Mono', ui-monospace, monospace";
          ctx.fillStyle = t.on ? n.c : "#7f9bb3";
          ctx.fillText(n.data.error ? "can't read" : `${t.on}/${t.agents} ON`, n.sx, n.sy + r + 22);
        } else if (n.k === "sub" && showSub) {
          ctx.font = "500 10.5px Inter, system-ui, sans-serif"; ctx.fillStyle = alpha(n.c, 0.95);
          ctx.fillText(n.label, n.sx, tiers && n.alt && !focusKey ? n.sy - r - 16 : n.sy + r + 4);
        } else if (n.k === "agent" && showAgent) {
          ctx.font = "10px Inter, system-ui, sans-serif"; ctx.fillStyle = "#cfe6f5";
          if (tiers && !n.lead) {
            ctx.save(); ctx.translate(n.sx + 2, n.sy + r + 4); ctx.rotate(0.6);
            ctx.textAlign = "left"; ctx.fillText(n.label, 0, 0); ctx.restore();
          } else ctx.fillText(n.label, n.sx, n.sy + r + 3);
        } else if (n.k === "key" && (hover === n || (focusKey && hover === null && zoom > 1.2 && n.missing))) {
          ctx.font = "9.5px 'JetBrains Mono', ui-monospace, monospace";
          ctx.fillStyle = n.missing ? "#ff9ba5" : "#8fe3b5";
          ctx.fillText(n.label, n.sx, n.sy + r + 3);
        }
        ctx.globalAlpha = 1;
      });
    }

    function frame(now) {
      if (!on) return;
      raf = requestAnimationFrame(frame);
      if (document.hidden || !cv.offsetParent) return;
      draw(now);
    }

    // pointer: drag to turn and tilt (web view), wheel to zoom, tap to open
    cv.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY }; moved = 0; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener("pointermove", (e) => {
      if (drag) {
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        drag = { x: e.clientX, y: e.clientY }; moved += Math.abs(dx) + Math.abs(dy);
        if (moved > 4 && mode === "web") {
          rot -= dx * 0.006; rotGoal = null;
          pitch = Math.max(0.35, Math.min(1.45, pitch + dy * 0.004));
          idle = 0; tip.style.display = "none";
          if (still) draw(performance.now());
          return;
        }
      }
      hoverAt(e);
    });
    const end = (e) => {
      if (drag && moved <= 4) {
        const n = nodeAt(e);
        if (n && n.k !== "key") onPick({ leg: n.leg || null, agent: n.k === "agent" ? n.data.key : null });
        else if (!n) onPick({ leg: null });
      }
      drag = null;
    };
    cv.addEventListener("pointerup", end);
    cv.addEventListener("pointercancel", () => { drag = null; });
    cv.addEventListener("pointerleave", () => { hover = null; tip.style.display = "none"; });
    cv.addEventListener("wheel", (e) => {
      if (mode !== "web") return;
      e.preventDefault();
      zoomGoal = Math.max(0.7, Math.min(2.4, zoomGoal * (e.deltaY > 0 ? 0.9 : 1.1)));
      idle = 0; if (still) { zoom = zoomGoal; draw(performance.now()); }
    }, { passive: false });

    function nodeAt(e) {
      const b = cv.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
      let best = null, bd = 1e9;
      nodes.forEach((n) => {
        if (n.k === "key" && mix > 0.5) return;
        const d = Math.hypot(n.sx - x, n.sy - y);
        const reach = Math.max(9, n.r * (n.f || 1) + 6);
        if (d < reach && d < bd) { best = n; bd = d; }
      });
      return best;
    }
    function hoverAt(e) {
      const n = nodeAt(e);
      hover = n;
      cv.style.cursor = n ? "pointer" : mode === "web" ? "grab" : "default";
      if (!n || n.k === "core") { tip.style.display = "none"; return; }
      let t = "";
      if (n.k === "leg") t = `${n.data.name}: ${n.data.totals.on}/${n.data.totals.agents} agents on, ${n.data.totals.waiting} waiting`;
      else if (n.k === "sub") t = `${n.data.name}: ${n.data.agents.map((a) => a.name).join(", ")}`;
      else if (n.k === "agent") t = `${n.data.name} · ${STATE[n.data.state] || n.data.state}${n.data.waiting ? ` · ${n.data.waiting} waiting` : ""} · last run ${ago(n.data.last_fired)}`;
      else t = `${n.label}: ${n.missing ? "missing in Railway" : "set"} · used by ${n.uses} agent${n.uses > 1 ? "s" : ""}`;
      tip.textContent = t;
      const b = cv.getBoundingClientRect();
      tip.style.left = `${Math.min(e.clientX - b.left + 12, b.width - 230)}px`;
      tip.style.top = `${e.clientY - b.top + 12}px`;
      tip.style.display = "block";
      if (still) draw(performance.now());
    }

    const ro = new ResizeObserver(resize);
    ro.observe(cv);
    resize();
    if (!still) raf = requestAnimationFrame(frame);
    window.__gx = { get frames() { return frames; }, get mode() { return mode; } };

    return {
      update(d) { layout(d); if (focusKey) setFocus(focusKey); resize(); if (still) draw(performance.now()); },
      focus: setFocus,
      mode: setMode,
      fire,
      replay,
      stop() { on = false; cancelAnimationFrame(raf); ro.disconnect(); },
    };
  }

  function hook() {
    if (window.app44 && window.app44.loaders) window.app44.loaders.galaxy = load;
  }
  hook();
  document.addEventListener("DOMContentLoaded", hook);
})();
