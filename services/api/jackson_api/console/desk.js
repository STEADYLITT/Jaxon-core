// ADR-224: the real estate desk. Its own tab, and the only screen a real estate login sees.
// Type an address (or tap a deal Jackson found) and get what they want, the rehab, the comps,
// the ARV, the max offer and the profit in one card. The owner also hands out real estate
// logins here: a one-time link he gives the person himself. Uses app.js helpers
// ($, api, el, clear, state).
(function () {
  const usd = (n) => (n == null ? "?" : "$" + Math.round(n).toLocaleString("en-US"));
  const range = (r) => (!r ? null : r.low === r.high ? usd(r.base)
    : `${usd(r.base)} (${usd(r.low)} to ${usd(r.high)})`);

  function role() {
    const ms = (state.me && state.me.memberships) || [];
    const m = ms.find((x) => String(x.tenant_id).toLowerCase() === String(state.tenant).toLowerCase());
    return m ? m.role : null;
  }

  function card(title, id) {
    const c = el("section", "c44 d44-card");
    if (id) c.id = id;
    if (title) c.appendChild(el("h2", "s44-h", title));
    return c;
  }

  function input(id, label, opts = {}) {
    const w = el("label", "d44-field");
    w.appendChild(el("span", "d44-lab", label));
    const i = el("input", "d44-in");
    i.id = id;
    i.type = opts.type || "text";
    if (opts.mode) i.inputMode = opts.mode;
    if (opts.ph) i.placeholder = opts.ph;
    i.autocomplete = "off";
    w.appendChild(i);
    return w;
  }

  function checkForm() {
    const c = card(null, "d44-check");
    c.appendChild(el("h2", "s44-h", "Check any house"));
    const f = el("form", "d44-form");
    f.appendChild(input("d44-addr", "Address", { ph: "123 Main St, Carlisle, PA 17013" }));
    const more = el("details", "d44-more");
    more.appendChild(el("summary", null, "Add what you know (optional)"));
    const g = el("div", "d44-grid");
    g.appendChild(input("d44-ask", "What they want ($)", { mode: "decimal" }));
    g.appendChild(input("d44-sqft", "Living area (sqft)", { mode: "numeric" }));
    g.appendChild(input("d44-arv", "ARV ($)", { mode: "decimal" }));
    g.appendChild(input("d44-rehab", "Rehab ($)", { mode: "decimal" }));
    more.appendChild(g);
    const sc = el("label", "d44-field");
    sc.appendChild(el("span", "d44-lab", "How much work"));
    const sel = el("select", "d44-in");
    sel.id = "d44-scope";
    [["cosmetic", "Light (paint, floors)"], ["mid", "Medium (kitchen, baths)"],
      ["heavy", "Heavy (gut, systems)"]].forEach(([v, t]) => {
      const o = el("option", null, t); o.value = v; if (v === "mid") o.selected = true;
      sel.appendChild(o);
    });
    sc.appendChild(sel);
    more.appendChild(sc);
    f.appendChild(more);
    const go = el("button", "btn44 big", "Check this house");
    go.id = "d44-go";
    go.type = "submit";
    f.appendChild(go);
    f.addEventListener("submit", (e) => { e.preventDefault(); run(); });
    c.appendChild(f);
    const out = el("div", "d44-result");
    out.id = "d44-result";
    out.setAttribute("aria-live", "polite");
    c.appendChild(out);
    return c;
  }

  async function run(address) {
    if (address) $("d44-addr").value = address;
    const body = { address: $("d44-addr").value.trim(), scope: $("d44-scope").value };
    [["asking_price", "d44-ask"], ["sqft", "d44-sqft"], ["arv", "d44-arv"],
      ["rehab", "d44-rehab"]].forEach(([k, id]) => {
      const v = $(id).value.replace(/[$,\s]/g, "");
      if (v) body[k] = v;
    });
    const out = $("d44-result");
    if (body.address.length < 5) { window.toast44("Type the street address first.", "err"); return; }
    const go = $("d44-go");
    go.disabled = true; go.textContent = "Checking...";
    try {
      const r = await api("/app/re/desk/check", { method: "POST", body: JSON.stringify(body) });
      showResult(out, r);
      $("d44-check").scrollIntoView({ block: "start" });
    } catch (e) {
      clear(out);
      out.appendChild(el("p", "s44-need", `Couldn't check it: ${e.message}`));
    } finally {
      go.disabled = false; go.textContent = "Check this house";
    }
  }

  function big(label, value, src) {
    const b = el("div", "d44-num");
    b.appendChild(el("span", "d44-lab", label));
    b.appendChild(el("b", null, value || "?"));
    if (src) b.appendChild(el("small", null, src));
    return b;
  }

  function showResult(out, r) {
    clear(out);
    out.appendChild(el("p", "d44-addr", r.address));
    if (r.call) {  // ADR-228: the one line first
      out.appendChild(el("p", `d44-verdict v-${r.call.call.toLowerCase()}`, r.call.line));
    }
    out.appendChild(el("p", `d44-head ${r.profit && r.profit.base > 0 ? "good" : ""}`,
      r.headline));
    const g = el("div", "d44-nums");
    g.appendChild(big("What they want", r.asking ? usd(r.asking.amount) : null,
      r.asking ? r.asking.source : "not known yet"));
    g.appendChild(big("Rehab", range(r.rehab), r.rehab ? r.rehab.source : "not known yet"));
    g.appendChild(big("ARV", range(r.arv), r.arv ? r.arv.source : "not known yet"));
    g.appendChild(big("Max offer (70%)", r.max_offer != null ? usd(r.max_offer) : null,
      "70% of ARV minus rehab"));
    g.appendChild(big("Profit", r.profit ? range(r.profit) : null,
      r.verdict || (r.call && r.call.call !== "MAYBE" ? `${r.call.call} (${r.call.confidence || "?"} confidence)` : "needs the ARV and rehab")));
    out.appendChild(g);
    if (r.lien) out.appendChild(el("p", "s44-note d44-lien", r.lien.line));  // ADR-227
    if (r.missing && r.missing.length) {
      const m = el("ul", "d44-missing");
      r.missing.forEach((t) => m.appendChild(el("li", null, t)));
      out.appendChild(m);
    }
    if (r.comps && r.comps.length) {
      const d = el("details", "d44-comps");
      d.appendChild(el("summary", null, `${r.comps.length} nearby sales`));
      const ul = el("ul", null);
      r.comps.forEach((c) => {
        const li = el("li", null, `${c.address}: ${usd(c.sale_price)} on ${c.sale_date}` +
          (c.sqft ? `, ${c.sqft.toLocaleString("en-US")} sqft ($${c.per_sqft}/sqft)` : ""));
        ul.appendChild(li);
      });
      d.appendChild(ul);
      out.appendChild(d);
    }
    if (r.lead) {
      const l = r.lead;
      out.appendChild(el("p", "s44-meta", ["In your leads", l.county && `${l.county} County`,
        l.sale_in, `score ${l.score}`].filter(Boolean).join(" · ")));
      if (l.handbill) {
        const a = el("a", "btn44 ghost", "County handbill");
        a.href = l.handbill; a.target = "_blank"; a.rel = "noopener noreferrer";
        out.appendChild(a);
      }
    }
    out.appendChild(el("p", "s44-note", r.label));
  }

  function bestCard(b) {
    const c = card("Best deals right now", "d44-best");
    const n = b.counts;
    c.appendChild(el("p", "s44-meta", `${n.leads} live lead(s) · ${n.new_today} new today · ` +
      `${n.sales_this_week} sale(s) this week`));
    if (!b.best.length) {
      c.appendChild(el("p", "s44-need", "No leads yet. The sheriff sale lists are read every " +
        "morning at 7."));
      return c;
    }
    const ol = el("ol", "s44-list");
    b.best.forEach((d, i) => {
      const li = el("li", "s44-deal");
      const head = el("div", "s44-row");
      head.appendChild(el("span", "s44-rank", String(i + 1)));
      head.appendChild(el("b", "s44-addr", niceAddr(d.address)));
      head.appendChild(el("span", `s44-score ${d.score >= 50 ? "hot" : ""}`, `score ${d.score}`));
      li.appendChild(head);
      const bits = [d.county ? `${d.county} County` : null, d.sale_in,
        d.judgment ? `owes ${usd(d.judgment)} (lien, not a price)` : null,
        d.profit != null ? `about ${usd(d.profit)} profit` : null].filter(Boolean);
      if (bits.length) li.appendChild(el("p", "s44-meta", bits.join(" · ")));
      if (d.line) li.appendChild(el("p", `s44-verdict v-${(d.call || "maybe").toLowerCase()}`, d.line));
      const go = el("button", "btn44", "See the numbers");
      go.type = "button";
      go.addEventListener("click", () => run(d.address));
      li.appendChild(go);
      if (d.id && role() !== "realestate") {  // ADR-236: the profit check and the research on its own page
        const full = el("a", "btn44 ghost", "Profit check and research");
        full.href = `#re/deal/${encodeURIComponent(d.id)}`;
        li.appendChild(full);
      }
      ol.appendChild(li);
    });
    c.appendChild(ol);
    c.appendChild(el("p", "s44-note", b.comps_source.note));
    const rc = b.comps_source.rentcast || {};
    if (rc.mode === "ready") {  // ADR-227: what RentCast says, and a one-lookup test
      const line = el("p", "s44-note d44-rc", rc.line);
      const t = el("button", "btn44 ghost d44-rctest", "Test RentCast (uses 1 lookup)");
      t.type = "button";
      t.addEventListener("click", async () => {
        t.disabled = true;
        try { const o = await api("/app/re/desk/rentcast-test", { method: "POST", body: "{}" }); line.textContent = o.line; window.toast44(o.line, o.ok ? undefined : "err"); }
        catch (e) { window.toast44(`Test didn't run: ${e.message}`, "err"); }
        finally { t.disabled = false; }
      });
      c.appendChild(line); c.appendChild(t);
    }
    return c;
  }

  async function teamCard() {
    const c = card("Give someone a real estate login", "d44-team");
    c.appendChild(el("p", "s44-note", "They see only this real estate screen and the " +
      "pipeline: not your other businesses, money, settings or anything that contacts people."));
    const f = el("form", "d44-form");
    f.appendChild(input("d44-tname", "Their name"));
    f.appendChild(input("d44-temail", "Their email (optional, just for your list)",
      { type: "email" }));
    const mk = el("button", "btn44", "Make their login link");
    mk.type = "submit";
    f.appendChild(mk);
    const linkOut = el("div", "d44-link");
    linkOut.id = "d44-link";
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      mk.disabled = true;
      try {
        const r = await api("/team/invites", { method: "POST", body: JSON.stringify({
          name: $("d44-tname").value, email: $("d44-temail").value, area: "realestate" }) });
        clear(linkOut);
        const url = `${location.origin}/console#join=${r.join}`;
        linkOut.appendChild(el("p", "s44-meta", `Send this to ${r.name} yourself. It works ` +
          "once, for 7 days. They sign in, and they're in."));
        const box = el("input", "d44-in");
        box.readOnly = true; box.value = url; box.id = "d44-linkbox";
        linkOut.appendChild(box);
        const cp = el("button", "btn44 ghost", "Copy link");
        cp.type = "button";
        cp.addEventListener("click", async () => {
          try { await navigator.clipboard.writeText(url); window.toast44("Link copied."); }
          catch (_) { box.select(); window.toast44("Select the link and copy it."); }
        });
        linkOut.appendChild(cp);
        $("d44-tname").value = ""; $("d44-temail").value = "";
        listTeam(c);
      } catch (err) {
        window.toast44(`No link made: ${err.message}`, "err");
      } finally { mk.disabled = false; }
    });
    c.appendChild(f);
    c.appendChild(linkOut);
    const list = el("div", "d44-people");
    list.id = "d44-people";
    c.appendChild(list);
    listTeam(c);
    return c;
  }

  async function listTeam() {
    const box = $("d44-people");
    if (!box) return;
    let t;
    try { t = await api("/team"); } catch (_) { return; }
    clear(box);
    const people = t.members.filter((m) => m.area);
    if (people.length || t.links.length) box.appendChild(el("h3", "s44-h", "Who has a login"));
    const ul = el("ul", "d44-plist");
    people.forEach((m) => {
      const li = el("li", null, `${m.name} · ${m.area}`);
      const rm = el("button", "btn44 ghost", "Remove");
      rm.type = "button";
      rm.addEventListener("click", async () => {
        if (!(await window.ask44("Remove this login?", `${m.name} won't be able to sign in ` +
          "to the real estate screen anymore.", { ok: "Remove" }))) return;
        try { await fetchDel(`/team/members/${m.id}`); listTeam(); }
        catch (e) { window.toast44(`Not removed: ${e.message}`, "err"); }
      });
      li.appendChild(rm);
      ul.appendChild(li);
    });
    t.links.forEach((l) => {
      const li = el("li", null, `${l.name} · link not used yet`);
      const cx = el("button", "btn44 ghost", "Cancel link");
      cx.type = "button";
      cx.addEventListener("click", async () => {
        try { await fetchDel(`/team/invites/${l.id}`); listTeam(); }
        catch (e) { window.toast44(`Not cancelled: ${e.message}`, "err"); }
      });
      li.appendChild(cx);
      ul.appendChild(li);
    });
    box.appendChild(ul);
  }

  async function fetchDel(path) {
    const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}${path}`, {
      method: "DELETE", headers: { Authorization: `Bearer ${await bearer()}` } });
    if (!r.ok) throw new Error(`${r.status}`);
  }

  async function load() {
    const root = $("tab-re");
    if (!root) return;
    let b;
    try { b = await api("/app/re/desk"); } catch (e) {
      clear(root);
      root.appendChild(el("p", "s44-need", `Couldn't load real estate: ${e.message}`));
      return;
    }
    const keep = $("d44-addr") ? $("d44-check") : null;  // keep what was typed
    clear(root);
    const parts = (location.hash || "").replace("#", "").split("/");
    const owner = role() === "owner";
    if (window.rePages44) {  // ADR-236: separate pages, Deals first
      await window.rePages44.render(root, parts, {
        owner, limited: role() === "realestate", board: b, checkForm: () => keep || checkForm(), bestCard, teamCard });
      return;
    }
    root.appendChild(keep || checkForm());
    root.appendChild(bestCard(b));
    if (owner) root.appendChild(await teamCard());
  }

  // A real estate login: this screen only (the server refuses everything else anyway).
  window.reOnly44 = function () {
    document.body.classList.add("re-only");
    $("signin").hidden = true;
    $("dash").hidden = false;
    if (!/^#re(\/|$)/.test(location.hash)) history.replaceState(null, "", "#re");
    window.app44.show("re");
  };

  function hook() {
    if (window.app44 && window.app44.loaders) window.app44.loaders.re = load;
    else setTimeout(hook, 50);
  }
  hook();
})();
