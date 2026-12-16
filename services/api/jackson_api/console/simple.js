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
    head.appendChild(el("b", "s44-addr", niceAddr(d.address)));
    head.appendChild(el("span", `s44-score ${d.score >= 50 ? "hot" : ""}`, `score ${d.score}`));
    if (d.deal_score != null && d.call !== "MAYBE") head.appendChild(el("span", "s44-score s44-grade", `deal ${d.grade} ${d.deal_score}`));
    li.appendChild(head);
    const bits = [d.county ? `${d.county} County` : null, d.sale_in,
      d.judgment ? `owes ${usd(d.judgment)} on the judgment (lien, not a price)` : null].filter(Boolean);
    if (bits.length) li.appendChild(el("p", "s44-meta", bits.join(" · ")));
    if (d.why && d.why.length) li.appendChild(el("p", "s44-why", d.why.join(", ")));
    if (d.line) li.appendChild(el("p", `s44-verdict v-${(d.call || "maybe").toLowerCase()}`, d.line));
    const row = el("div", "s44-btns");
    const box = el("div", "s44-workbox");
    // Work it up opens the numbers right here on the card: what's missing, two boxes, and
    // Check it, which answers BUY, PASS or what's still missing on the spot. (It used to
    // open a record on another screen and look like nothing happened.)
    const work = el("button", "btn44", "Work it up");
    work.type = "button";
    work.addEventListener("click", () => {
      leadsOpen = true;
      work.disabled = true;
      workPanel(d, box, () => { work.disabled = false; });
    });
    row.appendChild(work);
    if (d.handbill) {
      const a = el("a", "btn44 ghost", "County handbill");
      a.href = d.handbill; a.target = "_blank"; a.rel = "noopener noreferrer";
      row.appendChild(a);
    }
    li.appendChild(row);
    li.appendChild(box);
    return li;
  }

  const num = (v) => String(v || "").replace(/[$,\s]/g, "");
  // Once he works a lead up, keep the lead list open on the re-render: a Check it that makes
  // a BUY must not fold away the other leads he is working through.
  let leadsOpen = false;

  function workPanel(d, box, onClose) {
    clear(box);
    box.classList.add("s44-work");
    box.appendChild(el("b", "", "What Jackson needs to call this one"));
    const ul = el("ul", "s44-list s44-need-list");
    (d.missing && d.missing.length ? d.missing : ["Nothing: press Check it."]).forEach((m) => ul.appendChild(el("li", "", m)));
    box.appendChild(ul);
    const field = (cls, label, v) => {
      const i = document.createElement("input");
      i.type = "text"; i.inputMode = "decimal"; i.className = cls;
      i.placeholder = label; i.setAttribute("aria-label", label);
      if (v != null) i.value = Math.round(v).toLocaleString("en-US");
      return i;
    };
    const arv = field("s44-in-arv", "ARV $ (from your comps)", d.arv);
    const sq = field("s44-in-sqft", "Size in sqft (Jackson estimates the rehab)", d.sqft);
    const reh = field("s44-in-rehab", "Or your rehab $ (optional)", null);
    [arv, sq, reh].forEach((x) => box.appendChild(x));
    const r2 = el("div", "s44-btns");
    const go = el("button", "btn44 s44-check", "Check it");
    go.type = "button";
    const out = el("p", "s44-verdict s44-check-out");
    go.addEventListener("click", async () => {
      const body = {};
      if (num(arv.value)) body.arv = num(arv.value);
      if (num(reh.value)) body.rehab = num(reh.value);
      if (num(sq.value)) body.sqft = num(sq.value);
      if (!Object.keys(body).length) { window.toast44("Type the ARV and the size (or a rehab number) first.", "err"); return; }
      go.disabled = true; go.textContent = "Checking...";
      try {
        await api(`/app/re/hub/leads/${encodeURIComponent(d.id)}`, { method: "PUT", body: JSON.stringify(body) });
        const b = await api("/app/simple");
        const now = (b.best || []).concat(b.deals || []).find((x) => x.id === d.id);
        const line = now ? now.line : "Saved.";
        window.toast44(line.split(" - ")[0] + (now && now.call === "BUY" ? ": it's in Today's best deals with Send to investor." : ""));
        render(b);
        const here = document.querySelector(`#s44-best [data-lead="${CSS.escape(d.id)}"], #s44-best [data-key="lead:${CSS.escape(d.id)}"]`);
        if (here) {
          here.scrollIntoView({ block: "center" });
          if (now && now.call !== "BUY") here.appendChild(el("p", `s44-verdict s44-check-out v-${now.call.toLowerCase()}`, now.line));
        }
      } catch (e) {
        out.textContent = `Not checked: ${e.message}`;
        go.disabled = false; go.textContent = "Check it";
      }
    });
    const rec = el("button", "btn44 ghost", d.prop_id ? "Open its full record" : "Open a full record");
    rec.type = "button";
    rec.addEventListener("click", async () => {
      rec.disabled = true;
      try {
        await api(`/app/re/hub/leads/${encodeURIComponent(d.id)}/record`, { method: "POST", body: "{}" });
        window.toast44("Its property record is in Property intake: upload comps (PropStream, Propwire, MLS) or photos there.");
        location.hash = "home/intake206";
      } catch (e) { window.toast44(`Not opened: ${e.message}`, "err"); rec.disabled = false; }
    });
    const no = el("button", "btn44 ghost", "Close");
    no.type = "button";
    no.addEventListener("click", () => { clear(box); box.classList.remove("s44-work"); onClose(); });
    [go, rec, no].forEach((x) => r2.appendChild(x));
    box.appendChild(r2);
    box.appendChild(out);
    arv.focus();
  }

  // What the blocker says on the Home: why no lead becomes a BUY, and the exact fix
  function blockerBox(k) {
    const c = el("div", "s44-blocker");
    c.id = "s44-blocker";
    c.appendChild(el("b", "", k.title));
    c.appendChild(el("p", "s44-warn", k.line + (k.since ? ` (last seen ${k.since})` : "")));
    const ol = el("ol", "s44-list");
    k.fix.forEach((t) => ol.appendChild(el("li", "", t)));
    c.appendChild(ol);
    c.appendChild(el("p", "s44-meta", k.meanwhile));
    if (k.test) {
      const t = el("button", "btn44 ghost s44-rc-test", "Test RentCast (uses 1 lookup)");
      t.type = "button";
      t.addEventListener("click", async () => {
        t.disabled = true; t.textContent = "Asking RentCast...";
        try {
          const o = await api("/app/re/desk/rentcast-test", { method: "POST", body: "{}" });
          window.toast44(o.line, o.ok ? "" : "err");
          render(await api("/app/simple"));
        } catch (e) { window.toast44(`Not tested: ${e.message}`, "err"); t.disabled = false; t.textContent = "Test RentCast (uses 1 lookup)"; }
      });
      c.appendChild(t);
    }
    return c;
  }

  // After Approve and send: what Jackson did, in order, and the next tap
  function doneBox(o) {
    const c = el("section", "c44 s44-card s44-done");
    c.id = "s44-done";
    c.appendChild(el("h2", "s44-h", `Done: ${niceAddr(o.address)}`));
    const ol = el("ol", "s44-list");
    o.done.forEach((t) => ol.appendChild(el("li", "", t)));
    c.appendChild(ol);
    if (o.lead_id) {
      const bl = el("button", "btn44", "Draft buyer emails");
      bl.type = "button";
      bl.addEventListener("click", async () => {
        bl.disabled = true;
        try {
          const r = await api(`/app/re/wholesale/deal/${encodeURIComponent(o.lead_id)}/blast`, { method: "POST", body: "{}" });
          const n = r.drafted.filter((x) => x.new).length;
          window.toast44(n ? `${n} buyer email draft(s) in Preview. Nothing is sent.` : r.drafted.length ? "Already drafted." : "No buyer fits yet. Add buyers in Wholesale.");
        } catch (e) { window.toast44(`No drafts: ${e.message}`, "err"); }
        bl.disabled = false;
      });
      c.appendChild(bl);
    }
    return c;
  }

  // ADR-228: one BUY verdict per card, its profit, and Send to investor (Preview first)
  function buyCard(d, i) {
    const li = el("li", "s44-deal s44-buy");
    li.dataset.key = d.key;
    const head = el("div", "s44-row");
    head.appendChild(el("span", "s44-rank", String(i + 1)));
    head.appendChild(el("b", "s44-addr", niceAddr(d.address)));
    if (d.profit != null) head.appendChild(el("span", "s44-score hot", `+${usd(d.profit)}`));
    if (d.deal_score != null) head.appendChild(el("span", "s44-score s44-grade", `${d.grade} ${d.deal_score}`));
    li.appendChild(head);
    li.appendChild(el("p", "s44-verdict v-buy", d.line));
    if (d.offers && d.offers.best_line) li.appendChild(el("p", "s44-meta s44-exit", d.offers.best_line));
    const bits = [d.county ? `${d.county} County` : null, d.sale_in].filter(Boolean);
    if (bits.length) li.appendChild(el("p", "s44-meta", bits.join(" · ")));
    (d.risks || []).forEach((r) => li.appendChild(el("p", "s44-need", r)));
    const row = el("div", "s44-btns");
    const send = el("button", "btn44", "Send to investor");
    send.type = "button";
    const box = el("div", "s44-preview");
    send.addEventListener("click", async () => {
      send.disabled = true;
      try {
        const p = await api(`/app/simple/deals/${encodeURIComponent(d.key)}/preview`);
        clear(box);
        box.appendChild(el("b", "", "Preview: what the investor sees"));
        const ul = el("ul", "s44-list");
        p.investor_sees.forEach((t) => ul.appendChild(el("li", "", t)));
        box.appendChild(ul);
        p.risks.forEach((t) => box.appendChild(el("p", "s44-need", t)));
        box.appendChild(el("p", "s44-meta", p.after));
        box.appendChild(el("p", "s44-note", p.label));
        const go = el("button", "btn44 s44-approve", "Approve and send");
        go.type = "button";
        go.disabled = !p.can_send;
        go.addEventListener("click", async () => {
          go.disabled = true;
          try {
            const o = await api(`/app/simple/deals/${encodeURIComponent(d.key)}/send`, { method: "POST", body: "{}" });
            window.toast44(o.connected ? "Sent to her portal." : "On the Deal Desk and marked for her portal. It shows once her portal is linked.");
            render(o.board);
            const tb = $("tab-start");
            if (tb && o.done) { const dn = doneBox(o); tb.insertBefore(dn, tb.children[1] || null); dn.scrollIntoView({ block: "start" }); }
          } catch (e) { window.toast44(`Not sent: ${e.message}`, "err"); go.disabled = false; }
        });
        const no = el("button", "btn44 ghost", "Cancel");
        no.type = "button";
        no.addEventListener("click", () => { clear(box); send.disabled = false; });
        const r2 = el("div", "s44-btns");
        r2.appendChild(go); r2.appendChild(no);
        box.appendChild(r2);
        if (!p.can_send) box.appendChild(el("p", "s44-warn", p.why_not));
      } catch (e) { window.toast44(`No preview: ${e.message}`, "err"); send.disabled = false; }
    });
    row.appendChild(send);
    // ADR-235: one email draft per fitting buyer, into Preview; nothing is sent
    if (d.kind === "lead" && d.id) {
      const bl = el("button", "btn44 ghost", "Draft buyer emails");
      bl.type = "button";
      bl.addEventListener("click", async () => {
        bl.disabled = true;
        try {
          const o = await api(`/app/re/wholesale/deal/${encodeURIComponent(d.id)}/blast`, { method: "POST", body: "{}" });
          const n = o.drafted.filter((x) => x.new).length;
          window.toast44(n ? `${n} buyer email draft(s) in Preview${o.internal_only ? " (internal only: no licensee yet)" : ""}.`
            : o.drafted.length ? "Already drafted." : "No buyer fits yet. Add buyers in Wholesale.");
        } catch (e) { window.toast44(`No drafts: ${e.message}`, "err"); }
        bl.disabled = false;
      });
      row.appendChild(bl);
    }
    if (d.handbill) {
      const a = el("a", "btn44 ghost", "County handbill");
      a.href = d.handbill; a.target = "_blank"; a.rel = "noopener noreferrer";
      row.appendChild(a);
    }
    li.appendChild(row);
    li.appendChild(box);
    li.appendChild(dealSheet(d));
    return li;
  }

  // ADR-234: the one-screen deal card, folded: offers by strategy, comps, score, next steps
  function dealSheet(d) {
    const det = el("details", "s44-sheet");
    det.appendChild(el("summary", "", "Deal card: offers, comps, score, next steps"));
    if (d.offers) {
      det.appendChild(el("b", "", "Most to pay, by how you'd make money"));
      const ul = el("ul", "s44-list s44-offers");
      d.offers.rows.forEach((r) => {
        const m = r.most == null ? "doesn't work" : usd(r.most);
        const ok = r.works == null ? "" : r.works ? " ✓ works at the price" : " ✗ under the price";
        const li = el("li", r.key === d.offers.best ? "best" : "", `${r.label}: ${m}${ok}`);
        li.appendChild(el("span", "s44-need", ` (${r.how})`));
        ul.appendChild(li);
      });
      det.appendChild(ul);
      det.appendChild(el("p", "s44-note", d.offers.label));
    }
    if ((d.card_comps || []).length) {
      det.appendChild(el("b", "", "Comps"));
      const ul = el("ul", "s44-list s44-comps");
      d.card_comps.forEach((c) => {
        const bits = [c.address, usd(c.price), c.date, c.sqft ? `${c.sqft.toLocaleString("en-US")} sqft` : null,
          c.per_sqft ? `${usd(c.per_sqft)}/sqft` : null, c.miles != null ? `${c.miles} mi` : null, c.kind,
          c.outlier ? "looks out of line" : null].filter(Boolean);
        ul.appendChild(el("li", c.outlier ? "s44-out" : "", bits.join(" · ")));
      });
      det.appendChild(ul);
    }
    if (d.deal_score != null) {
      const parts = Object.entries(d.score_parts || {}).map(([k, v]) => `${k} ${v}`).join(", ");
      det.appendChild(el("p", "s44-meta", `Deal score ${d.deal_score} (${d.grade}): ${parts}`));
    }
    if ((d.next_steps || []).length) {
      det.appendChild(el("b", "", "Next steps"));
      const ol = el("ol", "s44-list");
      d.next_steps.forEach((t) => ol.appendChild(el("li", "", t)));
      det.appendChild(ol);
    }
    return det;
  }

  function best(b) {
    const v = b.verdicts || { buy: 0, maybe: 0, pass: 0, top_missing: [] };
    const c = section(`Today's best deals${v.buy ? ` (${v.buy} BUY)` : ""}`, "s44-best");
    const nd = b.new_deals;
    if (nd && (nd.new || []).length) c.appendChild(el("p", "s44-meta s44-exit", `New since the last run: ${nd.line}`));
    const fu = b.followups;
    if (fu && (fu.due || fu.warm)) {
      const p = el("p", "s44-meta s44-exit", `Seller follow-ups: ${fu.due} touch(es) due, ${fu.warm} warm callback(s).`);
      const go = el("button", "btn44 ghost", "Draft due follow-ups");
      go.type = "button";
      go.addEventListener("click", async () => {
        go.disabled = true;
        try {
          const o = await api("/app/re/followups/draft", { method: "POST", body: "{}" });
          window.toast44(`${o.drafted.length} follow-up draft(s) in Preview.`);
        } catch (e) { window.toast44(`No drafts: ${e.message}`, "err"); }
        go.disabled = false;
      });
      p.appendChild(go);
      c.appendChild(p);
    }
    if (b.blocker) c.appendChild(blockerBox(b.blocker));
    c.appendChild(el("p", "s44-meta", `${v.buy + v.maybe + v.pass} checked: ${v.buy} BUY, ${v.maybe} MAYBE, ${v.pass} PASS.`));
    if ((b.deals || []).length) {
      const ol = el("ol", "s44-list");
      b.deals.forEach((d, i) => ol.appendChild(buyCard(d, i)));
      c.appendChild(ol);
    } else {
      c.appendChild(el("p", "s44-empty", b.counts.leads ? "No BUY yet." : "No deals yet. Press Find deals."));
    }
    if (v.top_missing && v.top_missing.length) {
      c.appendChild(el("p", "s44-meta", "What the MAYBEs are missing:"));
      const ul = el("ul", "s44-list s44-missing");
      v.top_missing.forEach(([what, n]) => ul.appendChild(el("li", "", `${n} deal(s) — ${what}`)));
      c.appendChild(ul);
    }
    if (b.best.length) {
      const d2 = el("details", "s44-watch");
      d2.open = leadsOpen || !(b.deals || []).length;  // no BUY yet: the leads are the news
      d2.appendChild(el("summary", "", "Leads by score"));
      const ol = el("ol", "s44-list");
      b.best.forEach((d, i) => ol.appendChild(dealCard(d, i)));
      d2.appendChild(ol);
      c.appendChild(d2);
    }
    const all = el("a", "s44-link", "See every lead");
    all.href = "#home/rehub192";
    c.appendChild(all);
    if (b.verdict_rule) c.appendChild(el("p", "s44-note", b.verdict_rule));
    return c;
  }

  function investor(b) {
    const inv = b.investor;
    const c = section(`Send to investor${inv.ready.length ? ` (${inv.ready.length} ready)` : ""}`,
      "s44-send");
    if (!inv.connected) c.appendChild(el("p", "s44-warn", inv.note));
    if (!inv.ready.length) {
      c.appendChild(el("p", "s44-empty", (b.deals || []).length ? "Nothing sent yet. Press Send to investor on a BUY above: you see a preview first, and nothing goes until you approve it." : "No deal is ready to send yet."));
      const nx = inv.not_yet[0];
      if (nx) c.appendChild(el("p", "s44-meta", `Closest: ${niceAddr(nx.address)}. To send it: ${nx.needs.join("; ")}.`));
    }
    const ul = el("ul", "s44-list");
    inv.ready.forEach((d) => {
      const li = el("li", "s44-deal");
      const head = el("div", "s44-row");
      head.appendChild(el("b", "s44-addr", niceAddr(d.address)));
      li.appendChild(head);
      if (d.profit != null) li.appendChild(el("p", "s44-meta", `About ${usd(d.profit)} profit on your numbers`));
      const send = el("button", "btn44", "Send to her portal");
      send.type = "button";
      send.addEventListener("click", async () => {
        const ok = await window.ask44(`Send ${niceAddr(d.address)} to the investor?`,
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
    if (inv.sent.length) c.appendChild(el("p", "s44-meta", `Already in her portal: ${inv.sent.map((x) => niceAddr(x.address)).join(", ")}`));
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
