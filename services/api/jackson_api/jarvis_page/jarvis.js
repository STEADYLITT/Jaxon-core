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
let film = false, busy = false, core = null, voice = null;

// ---- the API -------------------------------------------------------------------------------
const bearer = async () => (auth.clerk && auth.clerk.session ? auth.clerk.session.getToken() : auth.token);
async function call(path, body, raw) {
  const r = await fetch(`/tenants/${encodeURIComponent(auth.tenant)}/jarvis${path}`, {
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
const here = () => (view.k === "group" ? view.key : view.k === "item" ? view.from : null);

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
  for (const k of ["home", "group", "item"]) $(k).hidden = view.k !== k;
  $("back").hidden = view.k === "home"; $("lists").hidden = view.k !== "home"; $("chat").hidden = view.k === "home";
  $("film").textContent = film ? "Filming: names hidden" : "Names showing"; $("film").setAttribute("aria-pressed", film);
  $("name").textContent = view.k === "group" ? groupBy(view.key)?.name || "" : "";
  core.move(view.k === "home" ? $("big") : $("small"), view.k !== "home"); core.pick(view.k === "item" ? view.id : null);
  if (view.k === "home") lists(); else log();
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

// ---- moving around --------------------------------------------------------------------------
async function refresh() {
  try {
    const key = here(), [b, p] = await Promise.all([call(`/board?film=${film}`), key ? call(`/groups/${encodeURIComponent(key)}?film=${film}`) : null]);
    board = b; if (key === here()) page = p;
    draw();
  } catch (e) { tell(e.message); }
}
function go(v) { trail.push(view); if (trail.length > 20) trail.shift(); if (v.k === "item") v.from = here() || board.work.find((w) => w.id === v.id)?.work_group; if ((v.key || v.from) !== here()) page = null; view = v; draw(); if (!page) refresh(); }
function back() { view = trail.pop() || { k: "home" }; page = null; refresh(); }
function home() { trail = []; view = { k: "home" }; page = null; refresh(); }
function setFilm(on) { film = on; try { localStorage.setItem("jarvis.film", on ? "1" : ""); } catch (_) { /* this visit only */ } }
const tell = (t) => { if (t) $("a").textContent = t; };

const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");

// ---- talking --------------------------------------------------------------------------------
async function say(text) {
  if (busy) return;
  busy = true; $("q").textContent = film ? "" : text; core.mood("thinking");
  if (view.k !== "home") { $("log").append(el("p", "me", film ? "..." : text)); $("log").scrollTop = 1e6; }
  try {
    const r = await call("/say", { text, group: here(), film, client_id: newId() });
    const m = r.move || {};
    if (m.kind === "hush") voice.hush();
    else if (m.kind === "sleep") voice.stop();
    else if (m.kind === "back") back();
    else if (m.kind === "open") go({ k: "group", key: m.key });
    else if (m.kind === "film") setFilm(m.on);
    if (r.answer) { tell(r.answer); voice.say(r.answer); }
    if (!["back", "open", "hush"].includes(m.kind)) await refresh();
  } catch (e) { tell(e.message); voice.say(e.message); } finally { busy = false; if (!$("a").textContent) core.mood("idle"); }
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
  $("rows").replaceChildren(el("dt", "", "Voice"), el("dd", "", v.line), el("dt", "", "Mic"), el("dd", "", voice.can ? "Your browser listens, free" : "This browser can't listen. Use Chrome."));
}
async function open() {
  $("signin").hidden = true; $("app").hidden = false;
  try { film = !!localStorage.getItem("jarvis.film"); } catch (_) { /* names show */ }
  core = window.Core($("cv"), (w) => go({ k: "item", id: w.id }), (key) => go({ k: "group", key }));
  voice = window.JarvisVoice({ onHeard: say, fetchAudio: (text) => call("/speak", { text }, true),
    onState: (s, why) => { core.mood(s); $("mic").classList.toggle("on", s === "listening"); $("mic").lastElementChild.textContent = voice && voice.on ? "Listening" : "Start talking"; if (why) $("hint").textContent = why; } });
  $("mic").onclick = () => voice.toggle();
  $("f").onsubmit = (e) => { e.preventDefault(); const t = $("say").value.trim(); if (t) { $("say").value = ""; say(t); } };
  $("back").onclick = back; $("film").onclick = () => { setFilm(!film); refresh(); };
  $("srcb").onclick = () => { $("src").hidden = !$("src").hidden; $("srcb").setAttribute("aria-expanded", !$("src").hidden); };
  $("srcx").onclick = () => { $("src").hidden = true; };
  await refresh(); settings(); setInterval(() => { if (!document.hidden && !busy) refresh(); }, 20000);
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
