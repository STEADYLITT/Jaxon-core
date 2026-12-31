// ADR-258: Jackson is a marketing agency (Steady, Dec 18 2026: "I put the offer in and he
// markets it for me"). The first screen: an Add offer box, then each offer's pipeline as one
// line of nodes, Research -> Ads, Email, Landing page, Content (create) -> Publish -> Results.
// Every node's state comes from real rows (GET /app/marketing/offers): queued, waiting on
// you (a draft in Preview), approved, posted. Every node that made something links to it.
// Nothing here posts, sends, spends or publishes. Uses app.js helpers (api, clear).
(function () {
  const POLL_MS = 15000;
  const STATE = { queued: "QUEUED", done: "DONE", "waiting on you": "YOUR YES",
                  approved: "APPROVED", posted: "POSTED", rejected: "REJECTED" };
  let timer = null;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const safe = (u) => (typeof u === "string" && /^https:\/\/[^\s]+$/.test(u) ? u : null);
  function link(href, text) {
    const a = el("a", "mk-link", text);
    if (href && href.startsWith("#")) a.href = href;
    else if (safe(href)) { a.href = safe(href); a.target = "_blank"; a.rel = "noopener noreferrer"; }
    return a;
  }

  function form(box, redraw) {
    const f = el("form", "mk-form");
    f.appendChild(el("h2", "mk-h", "Add an offer"));
    f.appendChild(el("p", "mk-sub",
      "Put the offer in. The Marketing team researches it, then drafts the ads, the email, the landing page and the content. Every piece waits in Preview for your yes."));
    const field = (name, label, ph, type) => {
      const w = el("label", "mk-field");
      w.appendChild(el("span", null, label));
      const i = el(type === "area" ? "textarea" : "input");
      i.name = name; i.placeholder = ph;
      if (type !== "area") i.type = type || "text";
      w.appendChild(i);
      f.appendChild(w);
      return i;
    };
    const name = field("name", "Offer", "Stock trading classes");
    name.required = true; name.maxLength = 120;
    field("price", "Price", "$297").maxLength = 60;
    field("link", "Link (https://)", "https://steadytradesuniversity.com", "url").maxLength = 500;
    field("audience", "Who it's for", "New traders, 18+, US").maxLength = 300;
    field("what", "What they get", "Five graded classes, replay drills, a certificate", "area").maxLength = 600;
    const t = el("label", "mk-check");
    const cb = el("input"); cb.type = "checkbox"; cb.name = "trading";
    t.appendChild(cb);
    t.appendChild(el("span", null, "Trading or money offer (adds the risk line and the ad rules)"));
    f.appendChild(t);
    const go = el("button", "btn44 mk-go", "Market it");
    go.type = "submit";
    f.appendChild(go);
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const d = Object.fromEntries(new FormData(f).entries());
      go.disabled = true; go.textContent = "Researching and drafting now...";
      try {
        const r = await api("/app/marketing/offers", { method: "POST", body: JSON.stringify({
          name: d.name || "", price: d.price || "", link: d.link || "",
          audience: d.audience || "", what: d.what || "", trading: !!d.trading }) });
        window.toast44(r.message);
        f.reset();
        redraw(r);
      } catch (err) {
        window.toast44(`Couldn't add it: ${err.message}`, "err");
      } finally {
        go.disabled = false; go.textContent = "Market it";
      }
    });
    box.appendChild(f);
  }

  function node(n) {
    const c = el("div", `mk-node mk-${(n.state || "queued").replace(/\s+/g, "-")}`);
    c.dataset.node = n.key;
    const top = el("div", "mk-ntop");
    top.appendChild(el("b", null, n.name));
    top.appendChild(el("span", "mk-chip", STATE[n.state] || n.state));
    c.appendChild(top);
    if (n.items && n.items.length) {
      const ul = el("ul", "mk-items");
      n.items.forEach((i) => ul.appendChild(el("li", `mk-it mk-${i.state.replace(/\s+/g, "-")}`,
        `${i.title}: ${i.state}`)));
      c.appendChild(ul);
    }
    if (n.line) c.appendChild(el("p", "mk-line", n.line));
    if (n.veo) {
      const v = n.veo;
      c.appendChild(el("p", "mk-line mk-veo", `Veo video: ${v.line}. ${v.key_set
        ? "Key set." : `Needs ${v.key} in Railway before any video is made.`}`));
    }
    if (n.brief) {
      const d = el("details", "mk-brief");
      d.appendChild(el("summary", null, "Research brief"));
      d.appendChild(el("p", "mk-line", `Who: ${n.brief.who}`));
      const ul = el("ul", "mk-items");
      (n.brief.angles || []).forEach((a) => ul.appendChild(el("li", null, `${a.angle}: ${a.hook}`)));
      d.appendChild(ul);
      const saved = [...(n.brief.saved?.trends || []), ...(n.brief.saved?.competitors || [])];
      if (saved.length) {
        const s = el("ul", "mk-items");
        saved.forEach((x) => { const li = el("li"); li.appendChild(x.url ? link(x.url, x.what) : el("span", null, x.what)); s.appendChild(li); });
        d.appendChild(el("p", "mk-line", "Already saved in Jackson:"));
        d.appendChild(s);
      }
      const look = el("ul", "mk-items");
      (n.brief.look || []).forEach((x) => { const li = el("li"); li.appendChild(link(x.url, x.what)); look.appendChild(li); });
      d.appendChild(el("p", "mk-line", "Check by hand:"));
      d.appendChild(look);
      d.appendChild(el("p", "mk-note", n.brief.note));
      c.appendChild(d);
    }
    if (n.link) c.appendChild(link(n.link, n.state === "waiting on you" ? "Open the drafts" : "See it"));
    return c;
  }

  function offerCard(o, redraw) {
    const c = el("section", "mk-offer");
    const h = el("div", "mk-otop");
    h.appendChild(el("h3", null, o.name));
    const facts = [o.price, o.audience].filter(Boolean).join(" · ");
    if (facts) h.appendChild(el("span", "mk-facts", facts));
    if (o.waiting_on_you) h.appendChild(el("span", "mk-wait", `${o.waiting_on_you} waiting on you`));
    c.appendChild(h);
    const byKey = Object.fromEntries((o.nodes || []).map((n) => [n.key, n]));
    const flow = el("div", "mk-flow");
    const col = (keys, cls) => {
      const w = el("div", `mk-col ${cls || ""}`);
      keys.forEach((k) => byKey[k] && w.appendChild(node(byKey[k])));
      flow.appendChild(w);
    };
    col(["research"]);
    flow.appendChild(el("span", "mk-arrow", "→"));
    col(["ads", "email", "page", "create"], "mk-marketing");
    flow.appendChild(el("span", "mk-arrow", "→"));
    col(["publish"]);
    flow.appendChild(el("span", "mk-arrow", "→"));
    col(["results"]);
    c.appendChild(flow);
    const row = el("div", "mk-actions");
    const again = el("button", "btn44 ghost", "Run it again");
    again.addEventListener("click", async () => {
      again.disabled = true;
      try { const r = await api(`/app/marketing/offers/${encodeURIComponent(o.id)}/run`, { method: "POST" });
        window.toast44(r.copy === "queued" ? "Claude is writing the missing drafts." : r.drafted ? `${r.drafted} new drafts in Preview.` : "Research refreshed; every draft was already there."); redraw(r); }
      catch (e) { window.toast44(`Couldn't run it: ${e.message}`, "err"); }
      finally { again.disabled = false; }
    });
    row.appendChild(again);
    // ADR-262: drafts you haven't approved are set aside and Claude writes new ones
    const re = el("button", "btn44 ghost", "Write them again");
    re.addEventListener("click", async () => {
      re.disabled = true;
      try { const r = await api(`/app/marketing/offers/${encodeURIComponent(o.id)}/rewrite`, { method: "POST" });
        window.toast44(r.copy === "queued" ? "Claude is writing new drafts. They land in Preview." : `${r.drafted} new drafts in Preview.`); redraw(r); }
      catch (e) { window.toast44(`Couldn't write them again: ${e.message}`, "err"); }
      finally { re.disabled = false; }
    });
    row.appendChild(re);
    const prev = el("button", "btn44", "Open Preview");
    prev.addEventListener("click", () => { location.hash = "more/pv-h"; });
    row.appendChild(prev);
    c.appendChild(row);
    return c;
  }

  function render(box, d) {
    clear(box);
    const wrap = el("div", "mk");
    wrap.appendChild(el("h1", "mk-title", "Jackson Marketing"));
    wrap.appendChild(link("#org", "See the whole team: Jackson's org chart, every agent and its job"));  // ADR-259
    if (d.mode && d.mode.mode === "marketing") {
      document.querySelectorAll('#tabs button[data-tab="ceo"], #tabs button[data-tab="start"]')
        .forEach((b) => { b.hidden = true; });
    }
    form(wrap, (r) => render(box, r));
    if (!d.offers.length) wrap.appendChild(el("p", "mk-empty", "No offers yet. Add one above and press Market it."));
    d.offers.forEach((o) => wrap.appendChild(offerCard(o, (r) => render(box, r))));
    wrap.appendChild(el("p", "mk-note", d.note));
    box.appendChild(wrap);
  }

  async function load() {
    const box = document.getElementById("tab-market");
    if (!box) return;
    clearTimeout(timer);
    try {
      const d = await api("/app/marketing/offers");
      // don't redraw over a half-typed offer
      const typing = box.querySelector(".mk-form") && [...box.querySelectorAll(".mk-form input, .mk-form textarea")]
        .some((i) => i.value && i.type !== "checkbox");
      if (!typing) render(box, d);
    } catch (e) {
      clear(box);
      box.appendChild(el("p", "quiet", `Couldn't load Marketing (${e.message}).`));
    }
    timer = setTimeout(() => { if ((location.hash || "#market").startsWith("#market") && !document.hidden) load(); }, POLL_MS);
  }

  function hook() {
    if (window.app44 && window.app44.loaders) window.app44.loaders.market = load;
  }
  hook();
  document.addEventListener("DOMContentLoaded", hook);
})();
