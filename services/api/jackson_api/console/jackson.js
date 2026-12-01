// The Jackson app (ADR-104): mobile-first tabs over the classic console. Home, Ideas, Ops,
// Spend read only real rows; "More" is the full classic console. Uses app.js helpers
// ($, api, el, li, clear, money, ago).
(function () {
  const TABS = ["home", "ideas", "ops", "spend", "more"];
  const loaders = {};

  function tabFromHash() {
    const h = (location.hash || "").replace("#", "").split("/")[0];
    return TABS.includes(h) ? h : "home";
  }

  function show(tab) {
    document.body.dataset.tab = tab;
    document.querySelectorAll("#tabs button").forEach((b) => {
      b.setAttribute("aria-current", b.dataset.tab === tab ? "page" : "false");
    });
    if (loaders[tab]) loaders[tab]();
    window.scrollTo(0, 0);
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
      const h = await api("/app/home");
      clear(box);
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
    } catch (e) { clear(box); box.appendChild(el("p", "quiet", `Couldn't load Home (${e.message}).`)); }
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
