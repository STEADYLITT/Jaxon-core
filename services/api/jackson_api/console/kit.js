// ADR-175: the Steady Ventures sales kit on Home. Drafts only: ad test plans per offer.
// Nothing here launches an ad, posts, sends or charges anyone.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  async function download(path, name, type) {
    try {
      const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}${path}`,
        { headers: { Authorization: `Bearer ${await bearer()}` } });
      if (!r.ok) throw new Error(String(r.status));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([await r.text()], { type }));
      a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      window.toast44("Downloaded. It's a draft; nothing is published.");
    } catch (e) { window.toast44(`Couldn't download: ${e.message}`, "err"); }
  }

  function testsSection(t, reload) {
    const s = el("div", "kt-tests");
    s.appendChild(el("h4", "", "Ad tests per offer (Wojo-style)"));
    s.appendChild(el("p", "meta", `${t.note} Rule: ${t.plans[0].test.kill}`));
    const k = el("div", "kpi44");
    [["drafts_in_preview", "creatives in Preview"], ["launched", "tests launched"],
      ["spent_usd", "spent ($)"]].forEach(([key, label]) => {
      const x = el("div", "kpi"); x.dataset.kpi = key;
      x.appendChild(el("span", "v", String(t.counts[key])));
      x.appendChild(el("span", "k", label));
      k.appendChild(x);
    });
    s.appendChild(k);
    const ol = el("ol", "kt-offers");
    t.plans.forEach((p) => {
      const li = el("li", "");
      li.dataset.offer = p.key;
      li.appendChild(el("b", "", p.offer + (p.pilot ? " (test first)" : "")));
      li.appendChild(el("p", "meta", `${p.creatives.length} creatives · $${p.test.budget_usd} test, paused · ${p.price}`));
      ol.appendChild(li);
    });
    s.appendChild(ol);
    const row = el("div", "pv-row");
    const prep = el("button", "btn44 kt-prepare", "Put round 1 in Preview");
    prep.addEventListener("click", async () => {
      try {
        const r = await api("/app/marketing/tests/prepare", { method: "POST", body: "{}" });
        window.toast44(r.drafts_added ? `${r.drafts_added} held drafts in Preview.` : "Already in Preview.");
        reload();
      } catch (e) { window.toast44(`Couldn't prepare: ${e.message}`, "err"); }
    });
    row.appendChild(prep);
    const dl = el("button", "btn44 ghost kt-tests-dl", "Download the test plans");
    dl.addEventListener("click", () => download("/app/marketing/tests.md",
      "steady-ventures-ad-tests-DRAFT.md", "text/markdown"));
    row.appendChild(dl);
    // ADR-181: cold-email sequences for custom builds and the sales coach (you load them)
    const em = el("button", "btn44 ghost kt-emails-prepare", "Cold emails to Preview");
    em.addEventListener("click", async () => {
      try {
        const r = await api("/app/marketing/emails/prepare", { method: "POST", body: "{}" });
        window.toast44(r.drafts_added ? `${r.drafts_added} email drafts in Preview. Load them into Instantly yourself.` : "Already in Preview.");
      } catch (e) { window.toast44(`Couldn't prepare: ${e.message}`, "err"); }
    });
    row.appendChild(em);
    // ADR-183: organic post drafts for custom builds and the sales coach
    const po = el("button", "btn44 ghost kt-posts-prepare", "Posts to Preview");
    po.addEventListener("click", async () => {
      try {
        const r = await api("/app/marketing/posts/prepare", { method: "POST", body: "{}" });
        window.toast44(r.drafts_added ? `${r.drafts_added} post drafts in Preview.` : "Already in Preview.");
      } catch (e) { window.toast44(`Couldn't prepare: ${e.message}`, "err"); }
    });
    row.appendChild(po);
    s.appendChild(row);
    return s;
  }

  // ADR-176: the custom-build scope and proposal ([PRICE] stays for Steady)
  function proposalSection() {
    const s = el("div", "kt-proposal");
    s.appendChild(el("h4", "", "Custom build: consult and proposal"));
    s.appendChild(el("p", "meta", "A draft you fill in and send yourself. Every amount says [PRICE] until you write it."));
    const who = document.createElement("input");
    who.className = "kt-client"; who.placeholder = "Client name (optional)"; who.maxLength = 120;
    who.setAttribute("aria-label", "Client name");
    const what = document.createElement("input");
    what.className = "kt-project"; what.placeholder = "Project (optional)"; what.maxLength = 120;
    what.setAttribute("aria-label", "Project");
    s.appendChild(who); s.appendChild(what);
    const row = el("div", "pv-row");
    const dl = el("button", "btn44 ghost kt-proposal-dl", "Download the proposal");
    dl.addEventListener("click", () => {
      const q = new URLSearchParams();
      if (who.value.trim()) q.set("client", who.value.trim());
      if (what.value.trim()) q.set("project", what.value.trim());
      const qs = q.toString();
      download(`/app/marketing/proposal.md${qs ? `?${qs}` : ""}`, "custom-build-proposal-DRAFT.md", "text/markdown");
    });
    row.appendChild(dl);
    // ADR-178: the consult sheet and the follow-up emails (drafts you send yourself)
    const sheet = el("button", "btn44 ghost kt-consult-dl", "Download the consult sheet");
    sheet.addEventListener("click", () => download("/app/marketing/consult.md",
      "steady-ventures-consult-sheet.md", "text/markdown"));
    row.appendChild(sheet);
    const fu = el("button", "btn44 ghost kt-consult-prepare", "Follow-up emails to Preview");
    fu.addEventListener("click", async () => {
      try {
        const r = await api("/app/marketing/consult/prepare", { method: "POST", body: "{}" });
        window.toast44(r.drafts_added ? `${r.drafts_added} email drafts in Preview. You send them yourself.` : "Already in Preview.");
      } catch (e) { window.toast44(`Couldn't prepare: ${e.message}`, "err"); }
    });
    row.appendChild(fu);
    // ADR-182: objection answers for custom builds and the sales coach
    const ob = el("button", "btn44 ghost kt-objections-dl", "Download objection answers");
    ob.addEventListener("click", () => download("/app/marketing/objections.md",
      "steady-ventures-objections.md", "text/markdown"));
    row.appendChild(ob);
    s.appendChild(row);
    return s;
  }

  // ADR-177: four Base44 demos, each labelled DEMO. Steady fills them in; nothing invented.
  function field(cls, ph, val, max) {
    const i = document.createElement("input");
    i.type = "text"; i.className = cls; i.placeholder = ph; i.value = val || ""; i.maxLength = max;
    i.setAttribute("aria-label", ph);
    return i;
  }

  function portfolioSection(p) {
    const s = el("div", "kt-portfolio");
    s.appendChild(el("h4", "", "Portfolio: four demos"));
    const filled = p.slots.filter((x) => x.filled).length;
    const count = el("p", "meta kt-demo-count", `${filled} of ${p.slots.length} demos filled in. Every card says DEMO: "${p.demo_line}"`);
    s.appendChild(count);
    const ol = el("ol", "kt-demos");
    p.slots.forEach((d) => {
      const li = el("li", d.filled ? "filled" : "");
      li.dataset.slot = String(d.slot);
      const name = field("kt-demo-name", `Demo ${d.slot} name`, d.name, 80);
      const url = field("kt-demo-url", "https:// link to the demo", d.url, 300);
      const what = field("kt-demo-what", "What it shows (one line, no results)", d.what, 200);
      li.appendChild(name); li.appendChild(url); li.appendChild(what);
      const save = el("button", "btn44 ghost kt-demo-save", "Save");
      save.addEventListener("click", async () => {
        try {
          const r = await api(`/app/marketing/portfolio/${d.slot}`, { method: "PUT",
            body: JSON.stringify({ name: name.value, url: url.value, what: what.value }) });
          li.classList.add("filled");
          count.textContent = `${r.slots.filter((x) => x.filled).length} of ${r.slots.length} demos filled in. Every card says DEMO: "${p.demo_line}"`;
          window.toast44(`Demo ${d.slot} saved.`);
        } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
      });
      li.appendChild(save);
      ol.appendChild(li);
    });
    s.appendChild(ol);
    const row = el("div", "pv-row");
    const dl = el("button", "btn44 ghost kt-portfolio-dl", "Download the demos page");
    dl.addEventListener("click", () => download("/app/marketing/portfolio.html",
      "steady-ventures-demos-DRAFT.html", "text/html"));
    row.appendChild(dl);
    s.appendChild(row);
    return s;
  }

  // ADR-184: paste the booking link once; every Steady Ventures draft gets it
  function bookingSection(b) {
    const s = el("div", "kt-booking");
    s.appendChild(el("h4", "", "Your booking link"));
    const line = (x) => x.link
      ? `Saved. ${x.waiting} draft(s) still wait for it.`
      : `Not pasted yet: ${x.waiting} draft(s) wait for it.`;
    const meta = el("p", "meta kt-booking-state", `${line(b)} ${b.note}`);
    s.appendChild(meta);
    const i = field("kt-booking-url", "https:// your booking page", b.link, 300);
    s.appendChild(i);
    const row = el("div", "pv-row");
    const save = el("button", "btn44 kt-booking-save", "Save and fill the drafts");
    save.addEventListener("click", async () => {
      try {
        const r = await api("/app/marketing/booking", { method: "PUT",
          body: JSON.stringify({ url: i.value }) });
        meta.textContent = `${line({ link: r.link, waiting: r.waiting })} ${b.note}`;
        window.toast44(`Saved. ${r.filled} draft(s) now carry your link; each needs your yes in Preview.`);
      } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
    });
    row.appendChild(save);
    s.appendChild(row);
    // ADR-185: the mailing address every sales email must show, typed once
    const aline = (x) => x.address
      ? `Address saved. ${x.address_waiting} email draft(s) still wait for it.`
      : `No mailing address yet: ${x.address_waiting} email draft(s) need one (the law asks for it in every sales email).`;
    const ameta = el("p", "meta kt-address-state", aline(b));
    s.appendChild(ameta);
    const a = field("kt-address", "Mailing address (street or PO box, city, ZIP)", b.address, 200);
    s.appendChild(a);
    const arow = el("div", "pv-row");
    const asave = el("button", "btn44 ghost kt-address-save", "Save the address");
    asave.addEventListener("click", async () => {
      try {
        const r = await api("/app/marketing/address", { method: "PUT",
          body: JSON.stringify({ address: a.value }) });
        ameta.textContent = aline({ address: r.address, address_waiting: r.waiting });
        window.toast44(`Saved. ${r.filled} draft(s) now show your address; each needs your yes in Preview.`);
      } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); }
    });
    arow.appendChild(asave);
    s.appendChild(arow);
    return s;
  }

  window.kitCard = function (reload) {
    const c = el("section", "c44 kt175");
    c.id = "kt175";
    c.appendChild(el("h3", "", "STEADY VENTURES SALES KIT (DRAFTS)"));
    const body = el("div", "kt-body");
    body.appendChild(el("p", "meta", "Loading…"));
    c.appendChild(body);
    Promise.all([api("/app/marketing/tests"), api("/app/marketing/booking")]).then(([t, b]) => {
      body.textContent = "";
      body.appendChild(bookingSection(b));
      body.appendChild(testsSection(t, reload));
      body.appendChild(proposalSection());
      return api("/app/marketing/portfolio").then((p) => body.appendChild(portfolioSection(p)));
    }).catch((e) => { body.textContent = `Couldn't load the kit: ${e.message}`; });
    return c;
  };
})();
