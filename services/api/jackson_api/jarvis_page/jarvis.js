// Jarvis's board (ADR-262). Everything shown comes from Jackson's API; every value goes in
// with textContent. Speech and typing take the same door: POST /jarvis/say.
"use strict";

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
window.JSTATE = {
  building: { word: "Being built", color: "#5fe3ff" },
  waiting: { word: "Waiting on you", color: "#ffb640" },
  finished: { word: "Finished", color: "#46e0a0" },
  not_started: { word: "Not started", color: "#c0a8ff" },
  saved: { word: "Saved, not started", color: "#c0a8ff" },
  started: { word: "Working on it", color: "#5fe3ff" },
  done: { word: "Finished", color: "#46e0a0" },
  stopped: { word: "Stopped", color: "#ff8a7a" },
};
const auth = { token: "", tenant: "", clerk: null };
let board = { groups: [], work: [], asks: [] }, page = null, view = { k: "home" }, trail = [];
const HINT = $("hint") ? $("hint").textContent : 'Try "good morning" or "open marketing".';
let lane = null, reading = null, clock = 0;  // the launch line: its boxes, and the okay that would count
let film = false, busy = false, core = null, voice = null, world = null, flat = "";  // flat: why it isn't 3D

// ---- the API -------------------------------------------------------------------------------
const bearer = async () => (auth.clerk && auth.clerk.session ? auth.clerk.session.getToken() : auth.token);
async function call(path, body, raw, at = "jarvis") {
  const r = await fetch(`/tenants/${encodeURIComponent(auth.tenant)}/${at}${path}`, {
    method: body ? "POST" : "GET", body: body ? JSON.stringify(body) : undefined,
    headers: { Authorization: `Bearer ${await bearer()}`, "Content-Type": "application/json" } });
  if (!r.ok) {
    let why = `error ${r.status}`;
    try { const d = (await r.json()).detail; why = typeof d === "string" ? d : d.message || why; } catch (_) { /* no words */ }
    const e = new Error(r.status === 401 ? "You're signed out. Reload the page." : why); e.status = r.status; throw e;
  }
  return raw ? r.blob() : r.json();
}

// ---- drawing -------------------------------------------------------------------------------
const ago = (iso) => {
  if (!iso) return "";
  const m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 36 ? `${h} hr ago` : `${Math.round(h / 24)} days ago`;
};
const groupBy = (key) => board.groups.find((g) => g.key === key);
const here = () => (["group", "launch"].includes(view.k) ? view.key : view.k === "item" ? view.from : null);

function bar([d, n]) {
  const b = el("div", "bar"); b.setAttribute("role", "img"); b.setAttribute("aria-label", `${d} of ${n} steps done`);
  for (let i = 0; i < Math.min(n, 40); i += 1) b.append(el("i", i < Math.round((d / n) * Math.min(n, 40)) ? "d" : ""));
  return b;
}
function card(w) {
  const li = el("li"), b = el("button", "w"), s = el("span", "", window.JSTATE[w.state].word);
  b.style.setProperty("--s", window.JSTATE[w.state].color);
  if (w.last_at) s.append(el("em", "", `, ${ago(w.last_at)}`));
  b.append(el("b", "", w.title), s);
  if (w.steps) b.append(bar(w.steps));
  b.onclick = () => go({ k: "item", id: w.id }); li.append(b); return li;
}
function askCard(a, buttons) {
  const li = el("li"), d = el("div", "w ask"); d.style.setProperty("--s", window.JSTATE[a.state].color);
  d.append(el("b", "", a.text), el("span", "", a.words));
  if (buttons && a.state === "saved") {
    const acts = el("div", "acts");
    for (const [label, action] of [["Start it", "start"], ["Done already", "done"], ["Drop it", "drop"]]) {
      const x = el("button", "b sm", label);
      x.onclick = async () => { x.disabled = true; try { tell((await call(`/asks/${a.id}`, { action })).answer); } catch (e) { tell(e.message); } refresh(); };
      acts.append(x);
    }
    d.append(acts);
  }
  li.append(d); return li;
}
const list = (items, none) => { if (!items.length) return el("p", "none", none); const u = el("ul"); u.append(...items); return u; };

function draw() {
  core.set(board.work, Object.fromEntries(board.groups.map((g) => [g.key, g.name])));
  const mk = (label, key, waiting) => {
    const b = el("button", "g"), i = el("i", waiting ? "" : "ok", waiting ? String(waiting) : "");
    if (waiting) i.setAttribute("aria-label", `${waiting} waiting on you`);
    b.append(el("b", "", label), i);
    if (key ? here() === key : view.k === "home") b.setAttribute("aria-current", "true");
    b.onclick = () => (key ? go({ k: "group", key }) : home()); return b;
  };
  const of = (kind) => board.groups.filter((g) => g.kind === kind).map((g) => mk(g.name, g.key, g.waiting));
  $("groups").replaceChildren(mk("Everything", null, 0), el("h2", "", "By kind"), ...of("work"), el("h2", "", "By company"), ...of("company"));
  $("stamp").textContent = board.work_checked_at ? `Work list updated ${ago(board.work_checked_at)}` : "No work list yet";
  for (const k of ["home", "group", "item", "launch", "agents", "browsers"]) $(k).hidden = view.k !== k;
  $("back").hidden = view.k === "home"; $("lists").hidden = view.k !== "home"; $("chat").hidden = view.k === "home"; const wide = ["launch", "agents", "browsers"].includes(view.k); $("side").hidden = wide; $("app").classList.toggle("wide", wide);
  $("hint").textContent = view.k === "launch" ? 'Say "okay", "hold the ads" or "read it back".' : view.k === "agents" ? 'Say "go back" when you\'re done.' : view.k === "browsers" ? 'Say "go", "go without recording" or "stop the browsers".' : HINT;
  $("film").textContent = film ? "Filming: names hidden" : "Names showing"; $("film").setAttribute("aria-pressed", film);
  $("name").textContent = ["group", "launch"].includes(view.k) ? groupBy(view.key)?.name || "" : view.k === "agents" ? "Jackson's agents" : view.k === "browsers" ? "Jackson's browsers" : "";
  $("webb").hidden = view.k !== "home"; for (const k of ["bgo", "bsetb"]) $(k).hidden = view.k !== "browsers";
  $("outb").hidden = !(view.k === "launch" || (view.k === "group" && groupBy(view.key)?.kind === "company"));
  $("outb").textContent = view.k === "launch" ? "Read it out" : "What's going out";
  core.move(view.k === "home" ? $("big") : view.k === "launch" ? $("mini") : $("small"), view.k !== "home"); core.pick(view.k === "item" ? view.id : null);
  scene(); if (view.k === "home") lists(); else if (view.k !== "launch") log();
  if (view.k === "launch") boxes();
  if (view.k === "agents") desks();
  if (view.k === "browsers") web4();
  if (view.k === "group") group();
  if (view.k === "item") item();
}
function lists() {
  const h = (t, n, c) => { const x = el("h2", "", t); x.append(el("span", c, String(n))); return x; };
  const need = board.work.filter((w) => w.state === "waiting"), run = board.work.filter((w) => w.state === "building");
  const saved = board.asks.filter((a) => a.state === "saved"), live = board.asks.filter((a) => a.state === "started" || a.state === "waiting");
  $("lists").replaceChildren(
    h("Waiting on you", need.length, "am"), list(need.slice(0, 4).map(card), "Nothing is waiting on you."),
    h("Being built", run.length + live.length, "cy"), list([...live.slice(0, 2).map((a) => askCard(a)), ...run.slice(0, 3).map(card)], "Nothing is moving."),
    h("Saved, not started", saved.length, "li"), list(saved.slice(0, 3).map((a) => askCard(a, true)), "Tell Jarvis what you want done and it lands here."));
}
function group() {
  const box = $("group"), cols = el("div", "cols");
  if (!page) { box.replaceChildren(el("p", "none", "Opening")); return; }
  const color = { finished: "#46e0a0", building: "#ffb640", not_started: "#c0a8ff" };
  const none = { finished: "Nothing finished here yet.", building: "Nothing is being built here.", not_started: "Nothing saved here. Say what you want and I'll put it in." };
  for (const c of page.columns) {
    const sec = el("section"), h = el("h3", "", c.name); sec.style.setProperty("--c", color[c.key]);
    const mine = page.asks.filter((a) => (c.key === "not_started" ? a.state === "saved" : c.key === "finished" ? a.state === "done" : ["started", "waiting", "stopped"].includes(a.state)));
    h.append(el("span", "", String(c.items.length + mine.length)));
    sec.append(h, list([...mine.map((a) => askCard(a, true)), ...c.items.map(card)], none[c.key])); cols.append(sec);
  }
  box.replaceChildren(el("div"), cols);
}
function item() {
  const w = board.work.find((x) => x.id === view.id), box = $("item");
  if (!w) { box.replaceChildren(el("p", "none", "That one isn't on the board any more.")); return; }
  const st = window.JSTATE[w.state], top = el("div"), d = el("div", "in"), dl = el("dl");
  top.style.setProperty("--s", st.color); d.style.setProperty("--s", st.color);
  top.append(el("h2", "", w.title), el("p", "st", st.word + (w.last_at ? `, last activity ${ago(w.last_at)}` : "")));
  if (w.steps) d.append(bar(w.steps), el("p", "note", `${w.steps[0]} of ${w.steps[1]} steps done, read ${ago(w.checked_at)}.`));
  const row = (t, x, c) => { if (x) dl.append(el("dt", "", t), el("dd", c, x)); };
  if (w.hidden) row("Details", "Hidden while filming. Say \"show names\" to see them.");
  else {
    row("What it is", w.about); row("Company", groupBy(w.company_group)?.name); row("Needs from you", w.needs, "am");
    if (!w.steps && w.state !== "finished") row("Progress", "How far along isn't recorded.");
    row("Read from", `${w.source}, ${ago(w.checked_at)}`);
  }
  d.append(dl);
  if (w.link) { const a = el("a", "b", "Open it"); a.href = w.link; a.target = "_blank"; a.rel = "noopener"; d.append(a); }
  box.replaceChildren(top, d);
}
function log() {
  const g = groupBy(here()); $("chatname").textContent = `${g?.name || "Jarvis"} chat`;
  const turns = page ? page.messages : [];
  $("log").replaceChildren(...(turns.length ? turns.slice(-16).map((m) => el("p", m.who === "me" ? "me" : "", m.text))
    : [el("p", "", `This is where we talk about ${g?.name || "this"}. Ask me anything, or tell me what you want done.`)]));
  $("log").scrollTop = 1e6;
}

// ---- Jackson's agents, each at a screen -------------------------------------------------------
let team = null;
function desk(a) {
  const missing = a.keys_missing.length, d = el("div", `desk ${missing ? "miss" : a.on ? "on" : ""}`);
  const doing = missing ? "Waiting for a key" : !a.on ? "Switched off" : a.waiting ? `${a.waiting} ${a.waiting === 1 ? "draft waits" : "drafts wait"} on you`
    : a.last_fired ? `Last wrote ${ago(a.last_fired)}` : "On, nothing written yet";
  d.append(el("b", "", a.name), el("em", "", doing), el("p", "", a.job));
  const have = a.keys.filter((k) => !a.keys_missing.includes(k));
  if (have.length) d.append(el("p", "k", `Hooked up: ${have.join(", ")}`));
  if (missing) d.append(el("p", "k no", `Missing: ${a.keys_missing.join(", ")}`));
  return d;
}
async function desks() {
  if (!team) {
    $("agents").replaceChildren(el("p", "none", "Looking in on the agents"));
    try { team = await call("/galaxy", null, false, "app"); } catch (e) { $("agents").replaceChildren(el("p", "none", e.message)); return; }
    if (view.k !== "agents") return;
  }
  const box = el("div", "dep");
  for (const leg of team.legs) {
    const all = [["Lead", leg.lead ? [leg.lead] : []], ...leg.subs.map((s) => [s.name, s.agents])];
    for (const [name, list_] of all) {
      if (!list_.length) continue;
      const h = el("h4", "", team.legs.length > 1 ? `${leg.name}, ${name}` : name), g = el("div", "ag"); g.append(...list_.map(desk)); box.append(h, g);
    }
  }
  $("agents").replaceChildren(box);
}

// ---- four browsers on his own computer (ADR-265) -------------------------------------------------
let web = null, setting = false;
const WEB = { empty: "Nothing set", ready: "Ready", starting: "Opening", opening: "Opening", working: "Browsing", done: "Finished", covered: "Covered", stopped: "Stopped", closed: "Closed" };
function tile(w) {
  const d = el("div", `web ${w.state}`), on = web.on && !["empty", "closed"].includes(w.state);
  d.append(el("b", "", w.name || `Window ${w.n}`), el("em", "", WEB[w.state] || w.state));
  d.append(el("p", "", on ? w.doing || "Starting up" : w.state === "empty" ? "Give it a page to open in Set up." : w.own ? "Runs its own saved steps." : w.goal || `Reads ${w.url.replace(/^https:\/\//, "").replace(/\/$/, "")}`));
  if (on && w.site) d.append(el("p", "k", w.site));
  return d;
}
function web4() {
  if (!web) { $("desks4").replaceChildren(el("p", "none", "Looking at your computer")); return; }
  const c = web.computer;
  $("bgo").textContent = web.on ? "Stop" : "Go"; $("bgo").classList.toggle("on", !web.on);
  $("bsetb").disabled = web.on; $("bsetb").setAttribute("aria-expanded", setting); $("bsetb").textContent = setting ? "Close set up" : "Set up";
  $("bnote").textContent = web.note || (web.recording ? "All screens are recording." : !c.linked ? "No computer is linked yet." : c.online ? `${film ? "Your computer" : c.name} is on and linked.` : "Your computer isn't answering.");
  $("bnote").classList.toggle("rec", web.recording); $("bnote").classList.toggle("bad", !!web.note);
  if (!$("ba").textContent) $("ba").textContent = web.on ? "Four browsers, two on each monitor." : c.online ? "Say go when you're ready." : c.linked ? "Turn your computer on and open the helper." : "Link your computer first, in Set up.";
  const deskOf = (name, a, b) => { const s = el("section"), g = el("div", "pair"); g.append(...web.windows.slice(a, b).map(tile)); s.append(g, el("h3", "", name)); return s; };
  $("desks4").hidden = setting; $("bset").hidden = !setting;
  $("desks4").replaceChildren(deskOf("Left monitor", 0, 2), deskOf("Right monitor", 2, 4));
}
function field(label, value, id, big) {
  const l = el("label", "", label), i = el(big ? "textarea" : "input"); l.htmlFor = i.id = id; i.value = value || ""; if (big) i.rows = 3; return [l, i];
}
function setUp() {
  const f = $("bset"), c = web.computer, one = el("fieldset"), two = el("fieldset"), wins = el("div", "wins");
  one.append(el("legend", "", "Your computer"));
  if (c.linked) one.append(el("p", "", `${film ? "A computer" : c.name} is linked${c.online ? " and on" : ", but not answering"}. It has ${c.screens.length} ${c.screens.length === 1 ? "screen" : "screens"}. Recording is ${c.can_record ? "set up" : "not set up"}.`));
  const link = el("button", "b sm", c.linked ? "Unlink it" : "Get a link code"), code = el("p", "code"); link.type = "button";
  link.onclick = async () => {
    try {
      if (c.linked) { web = await call("/browsers/unlink", {}); tell(web.answer); setUp(); web4(); return; }
      const r = await call("/browsers/link", {});
      code.textContent = `jackson-helper pair ${r.code} --url ${location.origin}`; link.textContent = "Get a new one"; tell(`Run that line on your computer in the next ${r.minutes} minutes.`);
    } catch (e) { tell(e.message); }
  };
  one.append(link, code);
  two.append(el("legend", "", "Safe on camera"), ...field("Only these sites ever open, one on each line", web.sites.join("\n"), "bsites", true));
  const rec = el("input"), rl = el("label", "tick"); rec.type = "checkbox"; rec.id = "brec"; rec.checked = web.record; rl.append(rec, " Record all three screens when I say go"); two.append(rl);
  if (c.screens.length > 1) {
    const l = el("label", "", "Which screen is the TV"), s = el("select"); l.htmlFor = s.id = "btv";
    s.append(...[["-1", `Work it out${c.tv === null ? "" : ` (screen ${c.tv + 1})`}`], ...c.screens.map((x, i) => [String(i), `Screen ${i + 1}, ${x.w} by ${x.h}`])].map(([v, t]) => { const o = el("option", "", t); o.value = v; return o; }));
    s.value = String(web.tv ?? -1); two.append(l, s);
  }
  for (const w of web.windows) {
    const box = el("fieldset"); box.append(el("legend", "", `Window ${w.n}, ${w.n < 3 ? "left" : "right"} monitor`));
    if (w.own) box.append(el("p", "", "This one runs its own saved steps. An address here replaces them."));
    box.append(...field("Name", w.name, `bn${w.n}`), ...field("Page to open", w.url, `bu${w.n}`), ...field("What to look at. Empty: just reads the page, free", w.goal, `bg${w.n}`));
    if (w.url) {
      const s = el("button", "b sm", web.signing_in === w.n ? "Done signing in" : "Sign in there yourself"); s.type = "button";
      s.onclick = async () => { try { web = await call("/browsers/signin", { n: w.n, url: web.signing_in === w.n ? "" : w.url }); tell(web.answer); setUp(); web4(); } catch (e) { tell(e.message); } };
      box.append(s);
    }
    wins.append(box);
  }
  const top = el("div", "wins"); top.append(one, two); f.replaceChildren(top, wins, el("button", "b on", "Save these"));
}
async function saveWeb(e) {
  e.preventDefault();
  const body = { sites: $("bsites").value.split(/[\n,]+/).filter((s) => s.trim()), record: $("brec").checked, windows: web.windows.map((w) => ({ n: w.n, name: $(`bn${w.n}`).value, url: $(`bu${w.n}`).value, goal: $(`bg${w.n}`).value })) };
  if ($("btv")) body.tv = Number($("btv").value);
  try { web = await call("/browsers", body); setting = false; tell(web.answer); web4(); } catch (x) { tell(x.message); }
}
function filming() { if (!film) { setFilm(true); draw(); } }
async function goStop() {
  $("bgo").disabled = true;
  try { const was = web.on; web = await call("/browsers/move", { action: was ? "stop" : "go" }); if (web.ok && !was && web.records) filming(); tell(web.answer); voice.say(web.answer); draw(); }
  catch (e) { tell(e.message); } finally { $("bgo").disabled = false; }
}

// ---- the launch line (ADR-263) ---------------------------------------------------------------
const LOOK = { ready: "Ready", held: "On hold", blocked: "Needs something", going: "Going out now", empty: "Nothing lined up", out: "Out", stopped: "Didn't go", waiting: "Waiting on your yes" };
function boxes() {
  if (!lane) { $("line").replaceChildren(el("p", "none", "Looking at what's lined up")); return; }
  const off = lane.boxes.filter((b) => b.state === "off").map((b) => b.name), on = lane.boxes.filter((b) => b.state !== "off");
  $("offs").textContent = off.length ? `Not connected: ${off.join(", ")}.` : "";
  $("line").style.setProperty("--n", Math.min(6, Math.max(3, on.length)));
  $("line").replaceChildren(...on.map((b) => {
    const d = el("div", `lb ${b.state}`), acts = el("div", "acts");
    const put = (label, fn) => { const x = el("button", "b sm", label); x.onclick = fn; acts.append(x); };
    d.append(el("h4", "", b.name), el("em", "", LOOK[b.state]), el("p", "", b.line));
    if (b.state === "held") put("Let it go", () => launch("/hold", { box: b.key, on: false }));
    else if (b.state === "ready" || b.running) put("Hold it", () => launch("/hold", { box: b.key, on: true }));
    if (b.key === "email" && ["empty", "blocked"].includes(b.state)) put("Pick a campaign", pick);
    if (acts.children.length) d.append(acts);
    return d;
  }));
}
async function pick() {
  try {
    const { campaigns } = await call(`/launch/${encodeURIComponent(view.key)}/emails`);
    tell(campaigns.length ? "Which one goes in the email box? Picking it sends nothing." : "Every campaign there is already running or finished.");
    if (campaigns.length) $("line").replaceChildren(...campaigns.slice(0, 12).map((c, i) => {
      const b = el("button", "lb ready"); b.append(el("h4", "", film ? `Campaign ${i + 1}` : c.name), el("em", "", c.status === "paused" ? "Paused" : "Draft"));
      b.onclick = () => launch("/emails", { campaign_id: c.id }); return b;
    }));
  } catch (e) { tell(e.message); }
}
function show(d) {
  lane = { boxes: d.boxes, went: d.went }; draw();
}
// Every move on the line answers out loud; a reading then waits for the okay.
async function launch(path, body) {
  if (view.k !== "launch") return null;
  const key = view.key; stopClock();
  try {
    const d = await call(`/launch/${encodeURIComponent(key)}${path}`, { film, ...body });
    if (view.k !== "launch" || view.key !== key || d.kind === "other") return d;
    if (d.kind === "reading" || "reading" in d) reading = d.reading;
    else if (d.kind !== "waiting") reading = null;
    show(d);
    if (d.answer) { tell(d.answer); await voice.say(d.answer); if (reading) startClock(); }
    return d;
  } catch (e) { reading = null; tell(e.message); voice.say(e.message); return null; }
}
function startClock() {
  const until = Date.now() + reading.after_s * 1000, mine = reading.id; stopClock();
  $("clock").hidden = false; $("clock").lastElementChild.textContent = reading.needs_phrase ? "Say okay and your phrase" : "Say okay";
  clock = setInterval(() => {
    const left = (until - Date.now()) / (reading ? reading.after_s * 1000 : 1);
    if (left <= 0 || !reading || reading.id !== mine) { stopClock(); if (reading && reading.id === mine) { reading = null; tell("Time's up, so nothing went out. Say read it back when you're ready."); } return; }
    $("clock").firstElementChild.style.transform = `scaleX(${left})`;
  }, 100);
}
function stopClock() { clearInterval(clock); $("clock").hidden = true; }

// ---- his world (ADR-266) -----------------------------------------------------------------------
const keep = (k, v) => { try { if (v === undefined) return localStorage.getItem(k) || ""; localStorage.setItem(k, v); } catch (_) { /* this visit only */ } return ""; };
const mood = (m) => { core.mood(m); world?.mood(m); };
let settled = null;  // what to do once the opening has landed
function scene() {
  const at = view.k === "home"; document.body.classList.toggle("home", at);
  if (!world) return;
  world.board(board); world.rest(!at); world.easy(!!web?.on); $("sky").hidden = !at;
}
function card3() {  // is there a real graphics card? Asked before the 3D code is even fetched
  const g = document.createElement("canvas").getContext("webgl2", { failIfMajorPerformanceCaveat: true }); if (!g) return false;
  const d = g.getExtension("WEBGL_debug_renderer_info"), n = d ? g.getParameter(d.UNMASKED_RENDERER_WEBGL) : ""; g.getExtension("WEBGL_lose_context")?.loseContext();
  return !/swiftshader|llvmpipe|softpipe|basic render|software/i.test(n);
}
async function build(play) {
  const look = keep("jarvis.look"), calm = matchMedia("(prefers-reduced-motion: reduce)").matches, sky = $("sky");
  $("look").value = look === "simple" || (calm && !look) ? "simple" : "full";
  if ($("look").value === "simple" || innerWidth <= 1000) { flat = calm && !look ? "Simple, because this computer asks for less motion" : "Simple"; return; }
  if (look !== "force" && !card3()) { plain("this computer has no graphics card for it"); return; }
  if (play) document.body.classList.add("world", "waking");
  try {
    const [{ make }] = await Promise.all([import("/jarvis/world.js"), ...[500, 600, 700].map((w) => document.fonts.load(`${w} 20px 'Saira Semi Condensed'`))]);
    sky.hidden = false;
    world = make(sky, { force: look === "force", clock: look === "force" && !!keep("jarvis.clock"), onPick: (id) => go({ k: "item", id }), onGroup: (key) => go({ k: "group", key }), onSettle: landed, onFail: (why) => plain(why) });
    if (keep("jarvis.clock")) window.jarvisWorld = world;
    new ResizeObserver(() => { const b = $("big").getBoundingClientRect(); if (b.width) world?.hole({ x: b.left, y: b.top, w: b.width, h: b.height }); }).observe($("big"));
    document.body.classList.add("world"); if (play) wake(); else world.skip();
  } catch (e) { plain("it wouldn't start here"); }
}
function plain(why) { flat = `Simple, because ${why}`; world = null; const old = $("sky"), c = old.cloneNode(); c.hidden = true; old.replaceWith(c); document.body.classList.remove("world"); landed(); if (core) { draw(); look3(); } }
function wake() {
  if (!world) return; const h = new Date().getHours(), hi = $("hello");
  keep("jarvis.woke", String(Date.now())); document.body.classList.add("waking"); hi.hidden = false; hi.classList.remove("on");
  hi.firstElementChild.textContent = h < 5 ? "Good evening." : h < 12 ? "Good morning." : h < 18 ? "Good afternoon." : "Good evening.";
  world.rest(false); world.wake(); clearTimeout(wake.t); wake.t = setTimeout(() => hi.classList.add("on"), 4700);
}
function landed() { document.body.classList.remove("waking"); clearTimeout(wake.t); $("hello").classList.remove("on"); $("hello").hidden = true; const f = settled; settled = null; f?.(); }
const skip = () => { if (!world?.waking) return false; world.skip(); landed(); return true; };
const awake = () => new Promise((ok) => { if (world?.waking) settled = ok; else ok(); });
const away = () => Date.now() - Number(keep("jarvis.woke") || 0);
function look3() { const r = $("rows"); r.querySelectorAll(".l3").forEach((x) => x.remove()); r.append(el("dt", "l3", "Look"), el("dd", "l3", world ? `Full 3D${world.stats.fps ? `, ${world.stats.fps} pictures a second` : ""}` : flat || "Simple")); }

// ---- moving around --------------------------------------------------------------------------
async function refresh() {
  try {
    if (view.k === "launch") {
      const at = view.key, d = await call(`/launch/${encodeURIComponent(at)}?film=${film}`);
      if (view.k === "launch" && view.key === at) show(d);
      return;
    }
    if (view.k === "browsers") {
      const w = await call("/browsers"); if (view.k !== "browsers") return;
      const first = !web; web = w; if (setting && first) setUp(); web4(); return;
    }
    const key = here(), [b, p] = await Promise.all([call(`/board?film=${film}`), key ? call(`/groups/${encodeURIComponent(key)}?film=${film}`) : null]);
    board = b; if (key === here()) page = p;
    draw();
  } catch (e) { tell(e.message); }
}
function go(v) { trail.push(view); if (trail.length > 20) trail.shift(); if (v.k === "item") v.from = here() || board.work.find((w) => w.id === v.id)?.work_group; if ((v.key || v.from) !== here() || v.k === "launch" || view.k === "launch") page = null; if (v.k === "browsers") { web = null; setting = false; $("ba").textContent = ""; } view = v; off(); draw(); if (v.k === "launch") launch("/read", {}); else if (!page) refresh(); }
function off() { lane = null; reading = null; stopClock(); if (view.k === "launch") $("la").textContent = ""; }
function back() { view = trail.pop() || { k: "home" }; if (view.k === "launch") view = { k: "group", key: view.key }; page = null; off(); refresh(); }
function home() { trail = []; view = { k: "home" }; page = null; off(); refresh(); }
function setFilm(on) { film = on; try { localStorage.setItem("jarvis.film", on ? "1" : ""); } catch (_) { /* this visit only */ } }
const tell = (t) => { if (t) $(view.k === "launch" ? "la" : view.k === "browsers" ? "ba" : "a").textContent = t; };

const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");

// ---- talking --------------------------------------------------------------------------------
async function say(text) {
  if (busy) return;
  skip(); busy = true; mood("thinking");
  if (view.k === "launch") {  // your phrase may be in it: shown nowhere, kept nowhere
    const d = await launch("/heard", { text, reading: reading && reading.id });
    if (!d || d.kind !== "other") { busy = false; mood(voice.on ? "listening" : "idle"); return; }
  }
  $("q").textContent = film ? "" : text;
  if (["group", "item"].includes(view.k)) { $("log").append(el("p", "me", film ? "..." : text)); $("log").scrollTop = 1e6; }
  try {
    const r = await call("/say", { text, group: here(), film, client_id: newId() });
    const m = r.move || {};
    if (m.kind === "hush") voice.hush();
    else if (m.kind === "sleep") voice.stop();
    else if (m.kind === "back") back();
    else if (m.kind === "open") { if (view.k !== "home" || !world?.to("group", m.key)) go({ k: "group", key: m.key }); }
    else if (m.kind === "wake") { if (view.k !== "home") home(); if (world) { wake(); await awake(); } }
    else if (m.kind === "rundown" && world && view.k === "home" && away() > 6e5) { wake(); await awake(); }
    else if (m.kind === "agents") { team = null; go({ k: "agents" }); }
    else if (["browsers", "go", "halt"].includes(m.kind)) { if (m.film) filming(); if (view.k !== "browsers") go({ k: "browsers" }); }
    else if (m.kind === "launch" && m.key) go({ k: "launch", key: m.key });
    else if (m.kind === "film") setFilm(m.on);
    if (r.answer) { tell(r.answer); voice.say(r.answer); }
    if (!["back", "open", "hush"].includes(m.kind) && view.k !== "launch") await refresh();
  } catch (e) { tell(e.message); voice.say(e.message); } finally { busy = false; if (!$("a").textContent) mood("idle"); }
}

// ---- starting -------------------------------------------------------------------------------
async function settings() {
  let v = { mode: "MOCK", line: "Voice: free" };
  try { v = await call("/voice"); } catch (_) { /* free voice still works */ }
  const sel = $("voice");
  if (v.mode === "LIVE") { const o = el("option", "", "ElevenLabs voice, uses your credits"); o.value = "premium"; sel.append(o); }
  try { if (v.mode === "LIVE" && localStorage.getItem("jarvis.voice") === "premium") sel.value = "premium"; } catch (_) { /* fine */ }
  voice.usePremium(sel.value === "premium");
  sel.onchange = () => { voice.usePremium(sel.value === "premium"); try { localStorage.setItem("jarvis.voice", sel.value); } catch (_) { /* this visit only */ } };
  try { spendLine(await call("/spend")); } catch (_) { /* shown as is */ }
  $("rows").replaceChildren(el("dt", "", "Voice"), el("dd", "", v.line), el("dt", "", "Mic"), el("dd", "", voice.can ? "Your browser listens, free" : "This browser can't listen. Use Chrome.")); look3();
}
const usd = (c) => (c / 100).toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: c % 100 ? 2 : 0 });
function spendLine(s) {
  $("spendnow").textContent = !s.day_cents || !s.phrase_set ? "Off. Set both limits and a phrase, and ads can start by voice."
    : `Up to ${usd(s.day_cents)} a day and ${usd(s.total_cents)} in all.${s.locked_for ? ` Locked for ${s.locked_for}.` : ""}`;
}
async function saveSpend(e) {
  e.preventDefault();
  const cents = (id) => { const v = $(id).value.replace(/[$,\s]/g, ""); return v === "" ? null : Math.round(Number(v) * 100); };
  const body = { day_cents: cents("sday"), total_cents: cents("stot"), phrase: $("snew").value.trim() || null, old_phrase: $("sold").value.trim() || null };
  if ([body.day_cents, body.total_cents].some((n) => n !== null && !Number.isFinite(n))) { $("spendsaid").textContent = "Use plain dollar amounts, like 40."; return; }
  try { const s = await call("/spend", body); spendLine(s); $("spendsaid").textContent = s.answer; $("sold").value = $("snew").value = ""; }
  catch (x) { $("spendsaid").textContent = x.message; }
}
async function bring(e) {  // a work list as text: { source, items, names }. The API checks every line
  e.preventDefault(); const said = $("bringsaid"); let d;
  try { d = JSON.parse($("worklist").value); } catch (_) { said.textContent = "That isn't a work list. Paste the whole thing."; return; }
  try {
    if (d.names) await call("/names", { names: d.names });
    const r = await call("/work", { source: d.source, items: d.items }); $("worklist").value = "";
    said.textContent = `Added ${r.added}, updated ${r.updated}.`; refresh();
  } catch (x) { said.textContent = x.message; }
}
async function open() {
  $("signin").hidden = true; $("app").hidden = false;
  try { film = !!localStorage.getItem("jarvis.film"); } catch (_) { /* names show */ }
  core = window.Core($("cv"), (w) => go({ k: "item", id: w.id }), (key) => go({ k: "group", key }));
  voice = window.JarvisVoice({ onHeard: say, fetchAudio: (text) => call("/speak", { text }, true), onLevel: (v) => world?.level(v),
    onState: (s, why) => { mood(s); $("mic").classList.toggle("on", s === "listening"); $("mic").lastElementChild.textContent = voice && voice.on ? "Listening" : "Start talking"; if (why) $("hint").textContent = why; } });
  $("mic").onclick = () => voice.toggle();
  $("f").onsubmit = (e) => { e.preventDefault(); const t = $("say").value.trim(); if (t) { $("say").value = ""; say(t); } };
  $("back").onclick = back; $("film").onclick = () => { setFilm(!film); refresh(); };
  $("outb").onclick = () => (view.k === "launch" ? launch("/read", {}) : go({ k: "launch", key: view.key }));
  $("spend").onsubmit = saveSpend; $("bring").onsubmit = bring; $("bset").onsubmit = saveWeb; $("bgo").onclick = () => web && goStop();
  $("webb").onclick = () => go({ k: "browsers" }); $("bsetb").onclick = () => { if (!web) return; setting = !setting; if (setting) setUp(); web4(); };
  $("look").onchange = () => { keep("jarvis.look", $("look").value); location.reload(); };
  $("opening").value = keep("jarvis.opening") || "away"; $("opening").onchange = () => keep("jarvis.opening", $("opening").value);
  addEventListener("keydown", (e) => { if (!["Shift", "Control", "Alt", "Meta"].includes(e.key) && skip()) e.preventDefault(); });
  addEventListener("click", (e) => { if (!skip()) world?.press(e); });
  const opening = $("opening").value; await build(opening === "always" || (opening === "away" && away() > 3 * 36e5));
  $("srcb").onclick = () => { look3(); $("src").hidden = !$("src").hidden; $("srcb").setAttribute("aria-expanded", !$("src").hidden); };
  $("srcx").onclick = () => { $("src").hidden = true; };
  await refresh(); settings(); setInterval(() => { if (!document.hidden && !busy && !["launch", "browsers"].includes(view.k)) refresh(); }, 20000);
  setInterval(() => { if (!document.hidden && !busy && view.k === "browsers") refresh(); }, 2000);
  setInterval(() => { if (!document.hidden && !busy && !reading && view.k === "launch" && lane && lane.went.some((w) => w.state === "going")) refresh(); }, 3000);
  // Already allowed the mic here before? Then nothing needs a press.
  try { if ((await navigator.permissions.query({ name: "microphone" })).state === "granted") voice.start(); } catch (_) { /* press it */ }
}
const script = (src, attrs = {}) => new Promise((ok, no) => {
  const s = document.createElement("script"); s.src = src; s.async = true; s.crossOrigin = "anonymous";
  for (const [k, v] of Object.entries(attrs)) s.setAttribute(k, v);
  s.onload = ok; s.onerror = () => no(new Error("the sign-in page didn't load")); document.head.append(s);
});
async function signIn(key) {
  const host = atob(key.split("_")[2]).slice(0, -1);  // Clerk's quickstart: the host is in the key
  await script(`https://${host}/npm/@clerk/ui@1/dist/ui.browser.js`);
  await script(`https://${host}/npm/@clerk/clerk-js@6/dist/clerk.browser.js`, { "data-clerk-publishable-key": key });
  await window.Clerk.load({ ui: { ClerkUI: window.__internal_ClerkUICtor }, signInForceRedirectUrl: "/jarvis", signUpForceRedirectUrl: "/jarvis", afterSignOutUrl: "/jarvis" });
  auth.clerk = window.Clerk;
  if (!auth.clerk.isSignedIn) {
    auth.clerk.mountSignIn($("clerk"), { forceRedirectUrl: "/jarvis" });
    auth.clerk.addListener(({ session }) => { if (session) location.reload(); });
    return;
  }
  const r = await fetch("/me", { headers: { Authorization: `Bearer ${await bearer()}` } });
  if (!r.ok) throw new Error(`sign-in check failed (${r.status})`);
  const mine = (await r.json()).memberships.find((m) => m.role === "owner");
  if (!mine) throw new Error("Jarvis only opens for the owner of this workspace");
  auth.tenant = mine.tenant_id; await open();
}
document.addEventListener("DOMContentLoaded", async () => {
  try {
    const cfg = await (await fetch("/console/config.json")).json();
    if (cfg.clerk_publishable_key) { await signIn(cfg.clerk_publishable_key); return; }
    $("manual").hidden = false;
    $("manual").onsubmit = (e) => { e.preventDefault(); auth.token = $("token").value.trim(); auth.tenant = $("tenant").value.trim(); open(); };
  } catch (e) { $("oops").textContent = `Jarvis couldn't open: ${e.message}.`; }
});
