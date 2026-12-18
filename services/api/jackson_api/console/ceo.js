// Jackson's Jarvis board (ADR-240, Steady's Dec 16 ask): one screen, built like his "Left
// Screen" (a live brain map with the gold JAXON core, agents around it, jobs dispatching)
// and his "Steady OS — Command" page (reactor with Ask and Talk, today's mission, a
// scoreboard, money lanes, an activity log). Every number is a real row from /app/ceo:
// nothing is mocked, and nothing starts by itself (Run it is Steady's tap). textContent
// only; links only to https or in-app hashes. Uses app.js helpers ($, api, el, clear).
(function () {
  const usd = (n) => (n == null ? "?" : "$" + Math.round(n).toLocaleString("en-US"));
  const PANELS = [["today", "Today"], ["lanes", "Money lanes"], ["agents", "Agents"],
    ["brain", "Brain"], ["all", "Everything"]];
  const COLORS = ["#5b9cf5", "#4cc38a", "#c58af9", "#f08c5a", "#5ee7ff", "#e5534b",
    "#e8b44a", "#7fd1ae", "#f5a3c7", "#a3b8f5", "#d6c26b", "#8fd8ff"];
  let timer = null, B = null, map = null, voiceOn = false, voiceLive = false;
  // each scoreboard number opens the list it counts
  const SCORE_TO = { sales: "#more/pay-h", posts: "#more/pv-h", emails: "#more/ap-h",
    calls: "#re", booked: "#re", leads: "#re", deals: "#re" };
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
  let panel = sessionStorage.getItem("jv.panel") || "today";

  const ago = (iso) => {
    if (!iso) return "";
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 90) return Math.round(s) + "s ago";
    if (s < 5400) return Math.round(s / 60) + "m ago";
    if (s < 129600) return Math.round(s / 3600) + "h ago";
    return Math.round(s / 86400) + "d ago";
  };
  const safeLink = (a, href) => {
    if (/^https:\/\//.test(href)) { a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; }
    else if (/^#[a-z0-9/_-]*$/i.test(href)) a.href = href;
    return a;
  };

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

  // ---- top bar: name, live KPIs, a pulsing Live dot ----------------------------------------
  function topbar(b) {
    const bar = el("div", "jv-top");
    const nm = el("div", "jv-name");
    nm.appendChild(el("span", "jv-atom"));
    nm.appendChild(el("b", null, "JAXON"));
    nm.appendChild(el("span", "jv-dim", "· CEO"));
    bar.appendChild(nm);
    const w = b.agents.reduce((a, x) => a + x.working, 0);
    const done = b.agents.reduce((a, x) => a + x.done, 0);
    const k = el("div", "jv-kpis");
    const toPanel = (p) => () => { panel = p; sessionStorage.setItem("jv.panel", p); render(B); };
    [[w, "working", toPanel("agents"), "See what each agent is doing"],
      [done, "done 24h", toPanel("agents"), "See what each agent did"],
      [b.waiting_on_yes, "waiting on you", "#more/ap-h", "Open Approvals"],
      [b.active_launches, "launches live", "#ops", "Open the live launches"]].forEach(([v, l, go, tip]) => {
      const x = el("span", "jv-kpi");
      x.appendChild(el("b", null, String(v)));
      x.appendChild(el("span", null, l));
      tapTo(x, go, tip);
      k.appendChild(x);
    });
    bar.appendChild(k);
    const live = el("span", "jv-live" + (w ? " on" : ""));
    live.appendChild(el("i"));
    live.appendChild(el("span", null, (w ? "Live" : "Idle") + " · " +
      new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })));
    bar.appendChild(live);
    return bar;
  }

  // ---- the brain map: JAXON core, agents in a ring, memory nodes, real pulses -------------
  function brainMap(b) {
    const box = el("section", "jv-panel jv-map");
    const head = el("div", "jv-h");
    head.appendChild(el("span", null, "Brain map"));
    const n = b.agents.length + Object.keys(b.brain.by_kind || {}).length + 1;
    head.appendChild(el("span", "jv-dim", `${n} nodes · ${b.agents.length} agents with jobs in 24h`));
    box.appendChild(head);
    const fig = el("div", "jv-fig");
    const cv = el("canvas");
    cv.setAttribute("role", "img");
    cv.setAttribute("aria-label", "Jackson at the center, his agents around him, and what he remembers");
    fig.appendChild(cv);
    const tip = el("div", "jv-tip");
    fig.appendChild(tip);
    box.appendChild(fig);
    const info = el("div", "jv-pick");
    info.appendChild(el("span", "jv-dim", b.agents.length ? "Tap an agent to see what it's doing."
      : "No agent has had a job in the last 24 hours. Pulses start when real jobs run."));
    box.appendChild(info);
    if (map) map.stop();
    map = drawMap(cv, tip, info, b);
    return box;
  }

  function drawMap(cv, tip, info, b) {
    const ctx = cv.getContext("2d");
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let nodes = [], packets = [], raf = 0, t0 = performance.now(), on = true;
    const mem = Object.entries(b.brain.by_kind || {}).sort((x, y) => y[1] - x[1]).slice(0, 8);
    function layout() {
      const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
      cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const cx = W / 2, cy = H / 2, R = Math.min(W, H) * 0.36;
      nodes = [{ k: "core", x: cx, y: cy, r: Math.max(20, R * 0.2), c: "#e8b44a" }];
      b.agents.forEach((a, i) => {
        const ang = -Math.PI / 2 + i * 2 * Math.PI / Math.max(1, b.agents.length);
        nodes.push({ k: "agent", a, x: cx + R * Math.cos(ang), y: cy + R * Math.sin(ang),
          r: W < 520 ? 9 : 12, c: COLORS[i % COLORS.length], ang });
      });
      mem.forEach(([kind, count], i) => {
        const ang = -Math.PI / 2 + (i + 0.5) * 2 * Math.PI / Math.max(1, mem.length);
        const rr = R * 0.55;
        nodes.push({ k: "mem", kind, count, x: cx + rr * Math.cos(ang), y: cy + rr * Math.sin(ang),
          r: 3 + Math.min(5, Math.log2(1 + count)), c: "#8a90a0" });
      });
    }
    function spawn() {
      // a packet only for an agent with a real job running or done in the last 24 hours
      nodes.filter((n) => n.k === "agent" && (n.a.working || n.a.done)).forEach((n) => {
        if (packets.length < 40 && Math.random() < (n.a.working ? 0.05 : 0.008)) {
          packets.push({ from: nodes[0], to: n, p: 0, c: n.c, back: false });
        }
      });
    }
    function frame(now) {
      if (!on) return;
      const W = cv.clientWidth, H = cv.clientHeight;
      ctx.clearRect(0, 0, W, H);
      const core = nodes[0];
      nodes.forEach((n) => {
        if (n.k === "core") return;
        ctx.strokeStyle = n.k === "agent" ? "rgba(232,180,74,.22)" : "rgba(138,144,160,.18)";
        ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(core.x, core.y); ctx.lineTo(n.x, n.y); ctx.stroke();
      });
      if (!still) spawn();
      packets = packets.filter((p) => p.p <= 1);
      packets.forEach((p) => {
        p.p += still ? 1 : 0.012;
        const x = p.from.x + (p.to.x - p.from.x) * p.p, y = p.from.y + (p.to.y - p.from.y) * p.p;
        ctx.fillStyle = p.c; ctx.shadowColor = p.c; ctx.shadowBlur = 10;
        ctx.beginPath(); ctx.arc(x, y, 2.6, 0, 7); ctx.fill(); ctx.shadowBlur = 0;
        if (p.p > 1) p.to.hit = now;
      });
      const beat = still ? 0 : Math.sin((now - t0) / 420) * 0.5 + 0.5;
      nodes.forEach((n) => {
        if (n.k === "core") {
          const g = ctx.createRadialGradient(n.x - n.r * .3, n.y - n.r * .3, 1, n.x, n.y, n.r * 1.25);
          g.addColorStop(0, "#fff3cf"); g.addColorStop(0.45, "#e8b44a"); g.addColorStop(1, "#5a3d0a");
          ctx.shadowColor = "#e8b44a"; ctx.shadowBlur = 24 + beat * 18;
          ctx.fillStyle = g; ctx.beginPath(); ctx.arc(n.x, n.y, n.r * (1 + beat * 0.04), 0, 7); ctx.fill();
          ctx.shadowBlur = 0;
          ctx.strokeStyle = "rgba(232,180,74,.5)"; ctx.lineWidth = 1.5; ctx.beginPath();
          ctx.arc(n.x, n.y, n.r * 1.55, (now - t0) / 1600, (now - t0) / 1600 + 4.2); ctx.stroke();
          ctx.fillStyle = "#2a1b03"; ctx.font = "700 10px 'JetBrains Mono', monospace";
          ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("JAXON", n.x, n.y);
          return;
        }
        const hit = n.hit && now - n.hit < 700 ? 1 - (now - n.hit) / 700 : 0;
        if (hit) {
          ctx.strokeStyle = n.c; ctx.globalAlpha = hit; ctx.beginPath();
          ctx.arc(n.x, n.y, n.r + 10 * (1 - hit), 0, 7); ctx.stroke(); ctx.globalAlpha = 1;
        }
        ctx.fillStyle = n.k === "agent" ? "#111214" : n.c;
        ctx.strokeStyle = n.c; ctx.lineWidth = n.k === "agent" && n.a.working ? 3 : 1.5;
        if (n.k === "agent" && n.a.working) { ctx.shadowColor = n.c; ctx.shadowBlur = 8 + beat * 10; }
        ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, 7); ctx.fill(); ctx.stroke(); ctx.shadowBlur = 0;
        if (n.k === "agent" && cv.clientWidth >= 360) {
          ctx.fillStyle = "#c9ccd3"; ctx.font = "11px Inter, sans-serif"; ctx.textAlign = "center";
          const below = n.y >= core.y;
          ctx.fillText(n.a.name.slice(0, 18), n.x, n.y + (below ? n.r + 13 : -n.r - 8));
        }
      });
      raf = still ? 0 : requestAnimationFrame(frame);
    }
    function pick(ev) {
      const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
      return nodes.find((n) => n.k !== "core" && Math.hypot(n.x - x, n.y - y) < n.r + 8);
    }
    cv.addEventListener("click", (ev) => {
      const n = pick(ev);
      clear(info);
      if (!n) { info.appendChild(el("span", "jv-dim", "Tap an agent to see what it's doing.")); return; }
      if (n.k === "mem") {
        info.appendChild(el("b", null, `${n.count} ${n.kind.replace(/_/g, " ")} memories`));
        return;
      }
      const a = n.a;
      const dot = el("i", "jv-dot"); dot.style.background = n.c; info.appendChild(dot);
      info.appendChild(el("b", null, a.name + (a.chief ? " · " + a.chief : "")));
      info.appendChild(el("span", "jv-dim", ` working ${a.working} · done ${a.done} · waiting ${a.waiting} · failed ${a.failed} · last ${ago(a.last)}`));
    });
    cv.addEventListener("mousemove", (ev) => {
      const n = pick(ev);
      if (!n) { tip.style.display = "none"; return; }
      tip.textContent = n.k === "agent" ? `${n.a.name}: ${n.a.working} working, ${n.a.done} done`
        : `${n.count} ${n.kind.replace(/_/g, " ")}`;
      const r = cv.getBoundingClientRect();
      tip.style.left = Math.min(ev.clientX - r.left + 10, r.width - 200) + "px";
      tip.style.top = (ev.clientY - r.top + 10) + "px";
      tip.style.display = "block";
    });
    const ro = new ResizeObserver(() => { layout(); if (still) frame(performance.now()); });
    ro.observe(cv);
    layout();
    raf = requestAnimationFrame(frame);
    return { stop() { on = false; cancelAnimationFrame(raf); ro.disconnect(); } };
  }

  // ---- Ask / Talk: Jarvis answers from real rows; voice only if he switched it on -------------
  function askBox() {
    const box = el("section", "jv-panel jv-ask");
    const row = el("div", "jv-askrow");
    const q = el("input");
    q.placeholder = "Ask Jackson: what's waiting on me?";
    q.setAttribute("aria-label", "Ask Jackson");
    row.appendChild(q);
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const talk = el("button", "jv-btn", "Talk");
    talk.type = "button";
    if (!Rec) talk.hidden = true;
    row.appendChild(talk);
    const go = el("button", "jv-btn gold", "Ask");
    go.type = "button";
    row.appendChild(go);
    box.appendChild(row);
    const ans = el("div", "jv-ans jv-dim", "I answer only from Jackson's real data. If it isn't recorded, I'll say so.");
    box.appendChild(ans);
    const vrow = el("label", "jv-voice");
    const vbox = el("input"); vbox.type = "checkbox"; vbox.checked = voiceOn;
    vrow.appendChild(vbox);
    vrow.appendChild(el("span", null, " Speak answers (ElevenLabs, a few cents each)"));
    vrow.hidden = !voiceLive;
    vbox.onchange = () => { voiceOn = vbox.checked; };
    box.appendChild(vrow);
    async function ask(text) {
      text = (text || "").trim();
      if (!text) return;
      ans.className = "jv-ans"; ans.textContent = "Thinking…";
      try {
        const r = await api("/jarvis/ask", { method: "POST", body: JSON.stringify({ text }) });
        clear(ans);
        ans.appendChild(el("p", null, r.answer));
        if (r.items && r.items.length) {
          const ul = el("ul", "jv-list");
          r.items.slice(0, 6).forEach((i) => ul.appendChild(el("li", null, i)));
          ans.appendChild(ul);
        }
        if (voiceOn) speak(r.answer);
      } catch (e) { ans.textContent = "I couldn't answer that just now (" + e.message + ")."; }
    }
    go.onclick = () => { ask(q.value); q.value = ""; };
    q.onkeydown = (e) => { if (e.key === "Enter") { ask(q.value); q.value = ""; } };
    if (Rec) {
      let rec = null;
      talk.onclick = () => {
        if (rec) { rec.stop(); return; }
        rec = new Rec(); rec.lang = "en-US"; rec.interimResults = true;
        talk.textContent = "Stop"; talk.classList.add("on");
        rec.onresult = (e) => { q.value = Array.from(e.results).map((x) => x[0].transcript).join(" "); };
        rec.onend = () => { talk.textContent = "Talk"; talk.classList.remove("on"); rec = null; ask(q.value); q.value = ""; };
        rec.onerror = () => { talk.textContent = "Talk"; talk.classList.remove("on"); rec = null; };
        rec.start();
      };
    }
    return box;
  }

  async function speak(text) {
    try {
      const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/jarvis/speak`, {
        method: "POST", body: JSON.stringify({ text }),
        headers: { Authorization: `Bearer ${await bearer()}`, "Content-Type": "application/json" } });
      if (!r.ok) return;
      const url = URL.createObjectURL(await r.blob());
      const a = new Audio(url); a.onended = () => URL.revokeObjectURL(url); a.play();
    } catch (_) { /* voice is optional */ }
  }

  // ---- ADR-255: "Up next": what Jackson wants to do, why, GO (gocard.js) ----------------------
  function upNext(b) {
    const c = el("section", "jv-panel jv-up");
    const h = el("div", "jv-h");
    h.appendChild(el("span", null, "Up next"));
    const all = safeLink(el("a", "jv-dim", "Open the Command board"), "#galaxy");
    h.appendChild(all);
    c.appendChild(h);
    const stack = el("div", "go-stack");
    if (window.goCards) window.goCards.mount(stack, b, { onDone: (k) => { if (k === "go") setTimeout(load, 4000); } });
    else c.appendChild(topCard(b));
    c.appendChild(stack);
    return c;
  }

  // ---- "Hey Steady": the one thing the board leads with, behind his tap ---------------------
  function topCard(b) {
    const c = el("section", "jv-panel jv-hey");
    const t = b.top;
    c.appendChild(el("div", "jv-h", "Hey Steady"));
    if (!t) {
      c.appendChild(el("p", null, "Nothing to pitch yet. The daily scan saves ideas here."));
      return c;
    }
    if (t.kind === "launch") {
      c.appendChild(el("h3", null, t.title));
      const dl = el("dl", "jv-dl");
      const row = (k, v) => { if (!v) return; dl.appendChild(el("dt", null, k)); dl.appendChild(el("dd", null, v)); };
      row("Caps", t.caps.words);
      row("Does", t.does.join(" → "));
      row("Every day", t.every_day.join("; "));
      row("Contacts", t.contacts);
      row("Posts", t.posts);
      row("Money", t.money);
      row("Stops if", t.stop_rule);
      c.appendChild(dl);
      if (t.thin) c.appendChild(el("p", "jv-warn", "Thin plan: it starts with research only."));
      const acts = el("div", "jv-acts");
      const run = el("button", "jv-btn gold", "Run it");
      run.type = "button";
      run.onclick = async () => {
        run.disabled = true; run.textContent = "Starting…";
        try { await api(`/app/ceo/kits/${t.id}/run`, { method: "POST" }); load(); }
        catch (e) { run.disabled = false; run.textContent = "Run it"; c.appendChild(el("p", "jv-warn", e.message)); }
      };
      acts.appendChild(run);
      acts.appendChild(safeLink(el("a", "jv-btn", "Not now"), "#ceo"));
      c.appendChild(acts);
      return c;
    }
    c.appendChild(el("h3", null, t.kind === "deal" ? t.address : t.title));
    c.appendChild(el("p", "jv-say", t.say));
    if (t.why) c.appendChild(el("p", "jv-dim", t.why));
    const acts = el("div", "jv-acts");
    if (t.kind === "idea") {
      acts.appendChild(safeLink(el("a", "jv-btn gold", "See plan"), "#ideas/" + t.id));
      const skip = el("button", "jv-btn", "Skip");
      skip.type = "button";
      skip.onclick = async () => {
        if (!confirm("Skip this idea? It leaves the board.")) return;
        try {
          await api(`/opportunities/${t.id}/status`, { method: "POST",
            body: JSON.stringify({ status: "rejected", note: "skipped on the CEO board" }) });
          load();
        } catch (e) { c.appendChild(el("p", "jv-warn", e.message)); }
      };
      acts.appendChild(skip);
    } else {
      acts.appendChild(safeLink(el("a", "jv-btn gold", "Open in Real estate"), "#re"));
    }
    c.appendChild(acts);
    return c;
  }

  // ---- Today: mission (your moves / Jackson's moves) and the scoreboard ---------------------
  function mission(b) {
    const c = el("section", "jv-panel");
    c.appendChild(el("div", "jv-h", "Today's mission · " + b.date));
    const cols = el("div", "jv-cols");
    [["Your moves", b.mission.yours, "Nothing needs you right now."],
      ["Jackson's moves", b.mission.jackson, "No jobs running right now."]].forEach(([h, list, none]) => {
      const col = el("div");
      col.appendChild(el("h4", null, h));
      if (!list.length) col.appendChild(el("p", "jv-dim", none));
      list.forEach((m) => {
        const r = el(m.link ? "a" : "div", "jv-move");
        if (m.link) safeLink(r, m.link);
        r.appendChild(el("b", null, m.title));
        if (m.why) r.appendChild(el("small", null, m.why));
        col.appendChild(r);
      });
      cols.appendChild(col);
    });
    c.appendChild(cols);
    return c;
  }

  function scoreboard(b) {
    const g = el("section", "jv-score");
    b.score.forEach((s) => {
      const k = el("div", "jv-panel jv-tile");
      k.title = "From " + s.from;
      const go = SCORE_TO[s.key];
      if (go) tapTo(k, go, "From " + s.from + ". Tap to open the list.");
      k.appendChild(el("span", "jv-dim", s.label));
      k.appendChild(el("b", null, s.money ? usd(s.value) : String(s.value)));
      if (s.sub) k.appendChild(el("small", null, s.sub));
      g.appendChild(k);
    });
    return g;
  }

  // ---- Money lanes: sellers first, then the course and other offers, as lit pipes ----------
  function lanes(b) {
    const wrap = el("div", "jv-stack");
    b.lanes.forEach((ln) => {
      const c = el("section", "jv-panel");
      const h = el("div", "jv-h");
      h.appendChild(el("span", null, ln.name));
      if (ln.revenue_30d != null) h.appendChild(el("span", "jv-dim", usd(ln.revenue_30d) + " in 30 days"));
      c.appendChild(h);
      const pipe = el("div", "jv-pipe");
      ln.stages.forEach((s) => {
        const st = el("div", "jv-stage" + (s.value > 0 ? " lit" : ""));
        st.appendChild(el("b", null, String(s.value)));
        st.appendChild(el("span", null, s.label));
        pipe.appendChild(st);
      });
      c.appendChild(pipe);
      if (ln.next) c.appendChild(el("p", null, ln.next));
      if (ln.how) c.appendChild(el("p", "jv-dim", ln.how));
      if (ln.link) c.appendChild(safeLink(el("a", "jv-btn", "Open"), ln.link));
      wrap.appendChild(c);
    });
    b.launches.forEach((l) => {
      const c = el("section", "jv-panel");
      const h = el("div", "jv-h");
      h.appendChild(el("span", null, "Launch: " + l.title));
      h.appendChild(el("span", "jv-dim", l.running ? "running" : l.can_run ? "ready: tap Run it" : "setup"));
      c.appendChild(h);
      c.appendChild(el("p", null, l.caps.words));
      if (l.waiting_on.length) c.appendChild(el("p", "jv-dim", "Waiting on: " + l.waiting_on.join("; ")));
      c.appendChild(el("p", "jv-dim", l.money));
      wrap.appendChild(c);
    });
    return wrap;
  }

  // ---- Agents: dispatch list (real jobs) and the activity log -------------------------------
  function dispatch(b) {
    const c = el("section", "jv-panel");
    c.appendChild(el("div", "jv-h", "Dispatch"));
    if (!b.dispatch.length) c.appendChild(el("p", "jv-dim", "No jobs in the last 48 hours."));
    b.dispatch.forEach((d) => {
      const r = el("div", "jv-job " + d.status);
      r.appendChild(el("i", "jv-st"));
      const m = el("div");
      m.appendChild(el("b", null, d.title));
      m.appendChild(el("small", null, `${d.agent} · ${d.id} · ${d.status.replace("_", " ")}`));
      r.appendChild(m);
      r.appendChild(el("span", "jv-dim", d.secs != null ? d.secs + "s" : ago(d.at)));
      c.appendChild(r);
    });
    return c;
  }

  function agentList(b) {
    const c = el("section", "jv-panel");
    c.appendChild(el("div", "jv-h", "Agents (last 24 hours)"));
    if (!b.agents.length) c.appendChild(el("p", "jv-dim", "No agent has had a job in the last 24 hours."));
    b.agents.forEach((a, i) => {
      const r = el("div", "jv-job" + (a.working ? " running" : ""));
      const dot = el("i", "jv-dot"); dot.style.background = COLORS[i % COLORS.length];
      r.appendChild(dot);
      const m = el("div");
      m.appendChild(el("b", null, a.name + (a.chief ? " · " + a.chief : "")));
      m.appendChild(el("small", null, `working ${a.working} · done ${a.done} · waiting ${a.waiting} · failed ${a.failed}`));
      r.appendChild(m);
      r.appendChild(el("span", "jv-dim", ago(a.last)));
      c.appendChild(r);
    });
    return c;
  }

  function activity(b) {
    const c = el("section", "jv-panel");
    c.appendChild(el("div", "jv-h", "Activity log"));
    if (!b.log.length) c.appendChild(el("p", "jv-dim", "Nothing recorded in the last 3 days."));
    const ul = el("div", "jv-log");
    b.log.forEach((e) => {
      const r = el("div");
      r.appendChild(el("time", null, ago(e.at)));
      r.appendChild(el("b", null, e.who));
      r.appendChild(el("span", null, e.what));
      ul.appendChild(r);
    });
    c.appendChild(ul);
    return c;
  }

  // ---- Brain: what Jackson remembers, and the keys every lane runs on -----------------------
  function brainPanel(b) {
    const c = el("section", "jv-panel");
    const h = el("div", "jv-h");
    h.appendChild(el("span", null, "Memory"));
    const bn = el("span", "jv-dim", b.brain.total + " things remembered");
    tapTo(bn, "#brain", "Open everything Jackson remembers");
    h.appendChild(bn);
    c.appendChild(h);
    const chips = el("div", "jv-chips");
    Object.entries(b.brain.by_kind || {}).forEach(([k, n]) => chips.appendChild(el("span", "jv-chip", `${k.replace(/_/g, " ")} ${n}`)));
    c.appendChild(chips);
    if (b.brain.latest.length) {
      const ul = el("ul", "jv-list");
      b.brain.latest.forEach((m) => ul.appendChild(el("li", null, `${m.kind.replace(/_/g, " ")}: ${m.text}`)));
      c.appendChild(ul);
    }
    c.appendChild(el("p", "jv-dim", b.brain.how));
    return c;
  }

  function keysPanel(b) {
    const k = b.keys;
    const c = el("section", "jv-panel");
    const h = el("div", "jv-h");
    h.appendChild(el("span", null, "Connected"));
    const kn = el("span", "jv-dim", `${k.connected.length} ready · ${k.missing.length} missing`);
    tapTo(kn, "#more/cx-h", "Open Connections");
    h.appendChild(kn);
    c.appendChild(h);
    const chips = el("div", "jv-chips");
    k.connected.forEach((n) => chips.appendChild(el("span", "jv-chip ok", n)));
    c.appendChild(chips);
    if (k.missing.length) {
      c.appendChild(el("h4", null, "Missing"));
      k.missing.forEach((m) => {
        const r = el("div", "jv-move");
        r.appendChild(el("b", null, m.label));
        r.appendChild(el("small", null, m.does + (m.typed ? " (type it once)" : ` (Railway: ${m.name})`)));
        c.appendChild(r);
      });
    }
    c.appendChild(el("p", "jv-dim", k.note));
    return c;
  }

  function everything(b) {
    const wrap = el("div", "jv-stack jv-old");
    wrap.appendChild(pitches(b));
    b.businesses.forEach((w) => wrap.appendChild(business(w)));
    wrap.appendChild(needs(b));
    wrap.appendChild(hands(b));
    return wrap;
  }

  function panelBody(b) {
    const body = el("div", "jv-body");
    if (panel === "today") {
      body.appendChild(scoreboard(b));
      const g = el("div", "jv-grid2");
      g.appendChild(mission(b));
      g.appendChild(activity(b));
      body.appendChild(g);
    } else if (panel === "lanes") body.appendChild(lanes(b));
    else if (panel === "agents") {
      const g = el("div", "jv-grid2");
      g.appendChild(agentList(b));
      g.appendChild(activity(b));
      body.appendChild(g);
    } else if (panel === "brain") {
      const g = el("div", "jv-grid2");
      g.appendChild(brainPanel(b));
      g.appendChild(keysPanel(b));
      body.appendChild(g);
    } else body.appendChild(everything(b));
    return body;
  }

  function render(b) {
    const box = $("tab-ceo");
    clear(box);
    const root = el("div", "jv");
    root.appendChild(topbar(b));
    const hero = el("div", "jv-hero");
    const left = el("div", "jv-stack");
    left.appendChild(upNext(b));  // ADR-255: GO cards in place of the brain map and the long plan
    left.appendChild(askBox());
    hero.appendChild(left);
    const right = el("div", "jv-stack");
    right.appendChild(dispatch(b));
    hero.appendChild(right);
    root.appendChild(hero);
    const nav = el("nav", "jv-tabs");
    nav.setAttribute("aria-label", "Board sections");
    PANELS.forEach(([k, label]) => {
      const t = el("button", null, label);
      t.type = "button";
      t.dataset.panel = k;
      t.setAttribute("aria-pressed", String(k === panel));
      t.onclick = () => { panel = k; sessionStorage.setItem("jv.panel", k); render(B); };
      nav.appendChild(t);
    });
    root.appendChild(nav);
    root.appendChild(panelBody(b));
    root.appendChild(el("p", "jv-dim jv-rule", b.rule));
    box.appendChild(root);
  }

  async function load() {
    const box = $("tab-ceo");
    if (!box.firstChild) box.appendChild(el("p", "quiet c44", "Loading the board…"));
    try {
      const [b, v] = await Promise.all([api("/app/ceo"), api("/jarvis/voice").catch(() => null)]);
      voiceLive = !!(v && v.mode === "LIVE");
      B = b;
      const ae = document.activeElement;
      const typing = ae && ae.closest && ae.closest(".jv-ask") && ae.value;
      const going = document.querySelector("#tab-ceo .go.going");  // ADR-255: a GO in progress
      if (!typing && !going) render(b);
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
