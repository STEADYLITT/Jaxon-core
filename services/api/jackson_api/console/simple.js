// ADR-223: the simple Home. One screen, three big buttons, plain words, no typing.
// Find deals, today's best deals, send to the investor, and what runs on its own.
// Everything else lives behind "More". Uses app.js helpers ($, api, el, clear).
(function () {
  const usd = (n) => (n == null ? null : "$" + Math.round(n).toLocaleString("en-US"));

  function section(title, id) {
    const c = el("section", "c44 s44-card");
    if (id) c.id = id;
    if (title) c.appendChild(el("h2", "s44-h", title));
    return c;
  }

  function top(b) {
    const c = el("section", "c44 s44-top");
    const pill = el("p", `s44-pill ${b.running ? "on" : "off"}`,
      b.running ? "Jackson is running" : "Jackson is stopped");
    pill.id = "s44-status";
    c.appendChild(pill);
    c.appendChild(el("p", "s44-head", b.headline));
    const find = el("button", "btn44 big s44-find", "Find deals");
    find.id = "s44-find";
    find.type = "button";
    find.disabled = !b.running;
    find.addEventListener("click", async () => {
      find.disabled = true;
      find.textContent = "Reading the sheriff sale lists...";
      try {
        const r = await api("/app/simple/find", { method: "POST", body: "{}" });
        window.toast44(r.found ? r.found.line : "Done.");
        render(r);
      } catch (e) {
        window.toast44(`Didn't run: ${e.message}`, "err");
        find.disabled = false;
        find.textContent = "Find deals";
      }
    });
    c.appendChild(find);
    c.appendChild(el("p", "s44-note", "Reads the public sheriff sale lists and scores every " +
      "lead. Nothing is sent, called, mailed or bought."));
    return c;
  }

  function dealCard(d, i) {
    const li = el("li", "s44-deal");
    li.dataset.lead = d.id;
    const head = el("div", "s44-row");
    head.appendChild(el("span", "s44-rank", String(i + 1)));
    head.appendChild(el("b", "s44-addr", d.address));
    head.appendChild(el("span", `s44-score ${d.score >= 50 ? "hot" : ""}`, String(d.score)));
    li.appendChild(head);
    const bits = [d.county ? `${d.county} County` : null, d.sale_in,
      d.judgment ? `owes ${usd(d.judgment)} on the judgment` : null,
      d.profit != null ? `about ${usd(d.profit)} profit on your numbers` : null].filter(Boolean);
    if (bits.length) li.appendChild(el("p", "s44-meta", bits.join(" · ")));
    if (d.why && d.why.length) li.appendChild(el("p", "s44-why", d.why.join(", ")));
    if (d.needs_numbers) li.appendChild(el("p", "s44-need", "No price, ARV or rehab yet, so the " +
      "score is from the list only."));
    const row = el("div", "s44-btns");
    const work = el("button", "btn44", d.prop_id ? "Open its record" : "Work it up");
    work.type = "button";
    work.addEventListener("click", async () => {
      work.disabled = true;
      try {
        await api(`/app/re/hub/leads/${d.id}/record`, { method: "POST", body: "{}" });
        window.toast44("Property record open. Add the numbers there.");
        location.hash = "home/intake206";
      } catch (e) {
        window.toast44(`Not opened: ${e.message}`, "err");
        work.disabled = false;
      }
    });
    row.appendChild(work);
    if (d.handbill) {
      const a = el("a", "btn44 ghost", "County handbill");
      a.href = d.handbill; a.target = "_blank"; a.rel = "noopener noreferrer";
      row.appendChild(a);
    }
    li.appendChild(row);
    return li;
  }

  function best(b) {
    const c = section(`Today's best deals${b.counts.leads ? ` (${b.counts.leads} on the list)` : ""}`,
      "s44-best");
    if (!b.best.length) {
      c.appendChild(el("p", "s44-empty", "No deals yet. Press Find deals."));
      return c;
    }
    const ol = el("ol", "s44-list");
    b.best.forEach((d, i) => ol.appendChild(dealCard(d, i)));
    c.appendChild(ol);
    const all = el("a", "s44-link", "See every lead");
    all.href = "#home/rehub192";
    c.appendChild(all);
    return c;
  }

  function investor(b) {
    const inv = b.investor;
    const c = section(`Send to investor${inv.ready.length ? ` (${inv.ready.length} ready)` : ""}`,
      "s44-send");
    if (!inv.connected) c.appendChild(el("p", "s44-warn", inv.note));
    if (!inv.ready.length) {
      c.appendChild(el("p", "s44-empty", "No deal is ready to send yet."));
      const nx = inv.not_yet[0];
      if (nx) c.appendChild(el("p", "s44-meta", `Closest: ${nx.address}. To send it: ${nx.needs.join("; ")}.`));
    }
    const ul = el("ul", "s44-list");
    inv.ready.forEach((d) => {
      const li = el("li", "s44-deal");
      const head = el("div", "s44-row");
      head.appendChild(el("b", "s44-addr", d.address));
      li.appendChild(head);
      if (d.profit != null) li.appendChild(el("p", "s44-meta", `About ${usd(d.profit)} profit on your numbers`));
      const send = el("button", "btn44", "Send to her portal");
      send.type = "button";
      send.addEventListener("click", async () => {
        const ok = await window.ask44(`Send ${d.address} to the investor?`,
          inv.connected ? "She sees it in her portal right away. You can take it back on the Deal Desk."
            : "Her portal isn't linked yet, so it waits here and shows once the link is set.",
          { ok: "Send it" });
        if (!ok) return;
        send.disabled = true;
        try {
          await api(`/app/flip/deals/${d.id}/portal`, { method: "PUT", body: JSON.stringify({ share: true }) });
          window.toast44(inv.connected ? "Sent to her portal." : "Marked to send. It shows once her portal is linked.");
          load();
        } catch (e) {
          window.toast44(`Not sent: ${e.message}`, "err");
          send.disabled = false;
        }
      });
      const row = el("div", "s44-btns");
      row.appendChild(send);
      li.appendChild(row);
      ul.appendChild(li);
    });
    if (inv.ready.length) c.appendChild(ul);
    if (inv.sent.length) c.appendChild(el("p", "s44-meta", `Already in her portal: ${inv.sent.map((x) => x.address).join(", ")}`));
    return c;
  }

  function jobs(b) {
    const c = section("Running on its own", "s44-jobs");
    const ul = el("ul", "s44-jobs");
    b.jobs.forEach((j) => {
      const li = el("li", `s44-job ${j.on ? "on" : "off"} ${j.ok === false ? "bad" : ""}`);
      li.dataset.job = j.key;
      const head = el("div", "s44-row");
      head.appendChild(el("span", "s44-dot"));
      head.appendChild(el("b", "", j.name));
      head.appendChild(el("span", "s44-state", j.on ? "On" : "Off"));
      li.appendChild(head);
      li.appendChild(el("p", "s44-meta", j.what));
      const when = [j.last ? `Last: ${j.last}` : null, j.result].filter(Boolean).join(". ");
      if (when) li.appendChild(el("p", "s44-meta", when));
      if (j.next) li.appendChild(el("p", "s44-meta", `Next: ${j.next}`));
      if (j.paste_only && j.paste_only.length) {
        li.appendChild(el("p", "s44-meta", `Paste-only counties: ${j.paste_only.join(", ")}`));
      }
      if (j.key === "find" && b.running) {
        const t = el("button", "btn44 ghost s44-auto", b.auto_find ? "Turn off daily finding" : "Turn on daily finding");
        t.type = "button";
        t.addEventListener("click", async () => {
          t.disabled = true;
          try {
            render(await api("/app/simple/auto", { method: "PUT", body: JSON.stringify({ on: !b.auto_find }) }));
          } catch (e) { window.toast44(`Not changed: ${e.message}`, "err"); t.disabled = false; }
        });
        li.appendChild(t);
      }
      ul.appendChild(li);
    });
    c.appendChild(ul);
    return c;
  }

  function render(b) {
    const box = $("tab-start");
    if (!box) return;
    clear(box);
    box.appendChild(top(b));
    box.appendChild(best(b));
    box.appendChild(investor(b));
    box.appendChild(jobs(b));
    const more = el("a", "btn44 ghost big s44-more", "Everything else");
    more.href = "#more";
    box.appendChild(more);
    box.appendChild(el("p", "s44-rule", b.rule));
  }

  async function load() {
    const box = $("tab-start");
    if (!box) return;
    if (!box.firstChild) box.appendChild(el("p", "s44-empty", "Loading..."));
    try {
      render(await api("/app/simple"));
    } catch (e) {
      clear(box);
      box.appendChild(el("p", "s44-empty", `Couldn't load (${e.message}).`));
      const more = el("a", "btn44 ghost big", "Everything else");
      more.href = "#more";
      box.appendChild(more);
    }
  }

  // jackson.js calls loaders.start when the simple Home opens
  function hook() {
    if (window.app44) window.app44.loaders.start = load;
  }
  hook();
  document.addEventListener("DOMContentLoaded", hook);
})();
