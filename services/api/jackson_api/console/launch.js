// ADR-215: Idea to Launch on Home. "Give Jackson an idea" or "find me an idea"; Jackson
// answers with a Launch Plan and a Needs List. Steady does each row and taps Done; Jackson
// checks it (read-only). When every required row is Verified, one approval card. Keys are
// never typed or shown here: each row names the Railway variable and says set / not set.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const usd = (r) => (!r ? "not estimated" : r[0] === r[1] ? `$${r[0]}` : `$${r[0]} to $${r[1]}`);
  const link = (href, text) => { const a = el("a", "", text || href); a.href = href; a.target = "_blank"; a.rel = "noopener"; return a; };
  const list = (cls, items) => { const u = el("ul", cls); items.forEach((t) => u.appendChild(el("li", "", t))); return u; };
  const section = (title) => { const d = el("details", "lk-sec"); d.appendChild(el("summary", "", title)); return d; };

  function renderPlan(box, k) {
    const p = k.plan;
    box.appendChild(el("h4", "lk-title", k.title));
    if (p.note) box.appendChild(el("p", "meta", p.note));
    const top = el("div", "lk-kpis");
    [["Cost a month (ESTIMATE)", usd(p.cost.monthly_usd)],
      ["Per video (ESTIMATE)", p.cost.per_unit ? usd(p.cost.per_unit.per_video_usd) : "—"],
      ["Required steps Verified", `${k.progress.verified} of ${k.progress.required}`]].forEach(([l, v]) => {
      const t = el("div", "kpi44"); t.appendChild(el("b", "", v)); t.appendChild(el("span", "", l)); top.appendChild(t);
    });
    box.appendChild(top);
    box.appendChild(el("p", "meta", p.cost.basis));
    const plan = section("Launch Plan: what Jackson builds and runs");
    plan.open = true;
    plan.appendChild(el("b", "", "He builds")); plan.appendChild(list("", p.builds));
    plan.appendChild(el("b", "", "He runs")); plan.appendChild(list("", p.runs));
    plan.appendChild(el("b", "", "The daily loop")); plan.appendChild(list("lk-loop", p.daily_loop));
    plan.appendChild(el("b", "", "Kill rule")); plan.appendChild(el("p", "lk-kill", p.kill_rule.words));
    box.appendChild(plan);
    const risk = section("Risks and platform rules");
    risk.appendChild(list("", p.risks));
    if (p.platform_rules && p.platform_rules.length) {
      const u = el("ul", "lk-rules");
      p.platform_rules.forEach((r) => { const li = el("li", "", `${r.rule} `); li.appendChild(link(r.source, "source")); u.appendChild(li); });
      risk.appendChild(u);
    }
    box.appendChild(risk);
    if (p.niches) {
      const n = section("Niches Jackson compared (with evidence)");
      p.niches.forEach((x) => {
        const d = el("div", "lk-niche" + (x.picked ? " picked" : ""));
        d.appendChild(el("b", "", (x.picked ? "Picked: " : "") + x.name));
        d.appendChild(el("p", "meta", x.why));
        const u = el("ul", "");
        [...x.demand, ...x.money].forEach(([t, url]) => { const li = el("li", "", `${t} `); li.appendChild(link(url, "source")); u.appendChild(li); });
        d.appendChild(u); n.appendChild(d);
      });
      box.appendChild(n);
    }
    if (p.character) {
      const c = section(`Character bible: ${p.character.name}`);
      c.appendChild(el("p", "", p.character.what));
      c.appendChild(el("p", "meta", `Look: ${p.character.look}`));
      c.appendChild(el("p", "meta", `Voice: ${p.character.voice}`));
      c.appendChild(el("p", "meta", `Every video: ${p.character.says_about_itself}`));
      c.appendChild(el("b", "", "Never")); c.appendChild(list("", p.character.never));
      c.appendChild(el("p", "meta", p.character.name_note));
      box.appendChild(c);
    }
    if (p.pillars) {
      const c = section("Content pillars and the 30-day calendar");
      c.appendChild(list("", p.pillars.map((x) => `${x.name} (${x.share}): ${x.what}`)));
      c.appendChild(list("lk-cal", p.calendar.map((d) => `Day ${d.day}: ${d.pillar}: ${d.topic}${d.promo ? " (promo, disclosed)" : ""}`)));
      box.appendChild(c);
    }
    if (p.products) {
      const c = section("Products to test (margin math is an ESTIMATE)");
      p.products.forEach((x) => {
        const m = x.math;
        const d = el("div", "lk-prod");
        d.appendChild(el("b", "", `${x.rank}. ${x.name}`));
        d.appendChild(el("p", "meta", `${x.where}. About $${m.per_sale_usd} a sale${m.price != null ? ` (price $${m.price}, cost $${m.cost}; ${m.fees})` : ` (on a $${m.example_price} item at ${Math.round(m.rate * 1000) / 10}%)`}. ${x.why}`));
        x.sources.forEach((s) => d.appendChild(link(s, "source ")));
        c.appendChild(d);
      });
      (p.later || []).forEach((x) => c.appendChild(el("p", "meta", `Later: ${x.name}. ${x.gate}`)));
      box.appendChild(c);
    }
    if (p.scripts) {
      const c = section("Video scripts (AI-made, disclosed)");
      p.scripts.forEach((s) => { const d = el("div", "lk-script"); d.appendChild(el("b", "", s.title)); d.appendChild(el("p", "", s.body)); d.appendChild(el("p", "meta", s.hashtags.map((h) => `#${h}`).join(" "))); c.appendChild(d); });
      box.appendChild(c);
    }
    if (p.pipeline) {
      const c = section("Video pipeline and cost per step");
      c.appendChild(list("", p.pipeline.map((x) => `${x.step}: ${x.provider}. ${x.cost}`)));
      box.appendChild(c);
    }
  }

  function renderNeeds(box, k, act) {
    box.appendChild(el("h4", "lk-needs-h", "NEEDS LIST: what you do (Jackson checks each one)"));
    box.appendChild(el("p", "meta", `You create every account and paste every key yourself, into Railway. Never type a key or password here or in chat. Needs cost a month (ESTIMATE): ${usd(k.needs_monthly_usd)}.`));
    k.needs.forEach((r, i) => {
      const row = el("div", `lk-need st-${r.status}`);
      row.dataset.key = r.key;
      const head = el("div", "lk-need-h");
      head.appendChild(el("b", "", `${i + 1}. ${r.title}`));
      head.appendChild(el("span", `pill lk-st`, r.status_label));
      head.appendChild(el("span", "pill", r.required ? "Required" : "Optional"));
      row.appendChild(head);
      row.appendChild(el("p", "meta", `${r.why} Provider: ${r.provider}. Plan: ${r.plan || "—"}. Cost a month (ESTIMATE): ${usd(r.monthly_usd)}.`));
      if (r.url) { const p = el("p", "meta"); p.appendChild(link(r.url)); row.appendChild(p); }
      const steps = el("ol", "lk-steps");
      r.steps.forEach((s) => steps.appendChild(el("li", "", s)));
      row.appendChild(steps);
      row.appendChild(el("p", "meta lk-goes", `Where it goes: ${r.goes_to}`));
      if (r.railway.length) row.appendChild(el("p", "meta lk-vars", r.railway.map((v) => `${v.name}: ${v.set ? "set" : "not set"}`).join(" · ")));
      let val = null;
      if (r.value_label) {
        val = document.createElement("input");
        val.className = "lk-val"; val.placeholder = r.value_label; val.setAttribute("aria-label", r.value_label);
        val.autocomplete = "off"; if (r.value) val.value = r.value;
        row.appendChild(val);
      }
      if (r.last_check) row.appendChild(el("p", `lk-check ${r.last_check.ok ? "ok" : "bad"}`, `${r.last_check.ok ? "Verified" : "Not yet"}: ${r.last_check.message}`));
      const btns = el("div", "re-row");
      if (k.status !== "running") {
        if (r.status !== "verified") {
          const done = el("button", "btn44 lk-done", r.status === "not_started" ? "Done" : "Check again");
          done.onclick = () => act(r.status === "not_started" || val ? `needs/${r.key}/done` : `needs/${r.key}/recheck`, r.status === "not_started" || val ? { value: val ? val.value : null } : null, done);
          btns.appendChild(done);
        }
        if (r.status !== "not_started") { const u = el("button", "btn44 ghost lk-undo", "Undo"); u.onclick = () => act(`needs/${r.key}/undo`, null, u); btns.appendChild(u); }
      }
      row.appendChild(btns);
      box.appendChild(row);
    });
  }

  function renderApproval(box, k, act) {
    if (k.status === "running") {
      const c = el("div", "lk-run");
      c.appendChild(el("b", "", "Running. Every post still waits for your Preview tap."));
      const r = k.report;
      if (r) c.appendChild(el("p", "meta", `Day ${r.days_running}. Spent $${r.spend_usd.toFixed(2)} (left $${r.budget_left_usd.toFixed(2)}). Sales ${r.sales}, revenue $${r.revenue_usd.toFixed(2)}. Posts waiting for Preview ${r.posts.waiting_preview}, published ${r.posts.published}. ${r.note}`));
      box.appendChild(c);
      return;
    }
    const a = k.approval;
    if (!a) {
      box.appendChild(el("p", "meta lk-wait", `The approval card shows when every required row is Verified (${k.progress.verified} of ${k.progress.required}). Optional rows can stay open.`));
      return;
    }
    const c = el("div", "lk-approve");
    c.appendChild(el("h4", "", "APPROVE ONCE TO START"));
    c.appendChild(el("b", "", "Scope")); c.appendChild(list("", a.scope));
    c.appendChild(el("p", "", `Goes live first: ${a.first_live}`));
    c.appendChild(el("p", "meta", a.posting));
    c.appendChild(el("p", "meta", `Kill rule: ${a.kill_rule}`));
    if (a.optional_open.length) c.appendChild(el("p", "meta", `Still open (optional): ${a.optional_open.join(", ")}`));
    const d = document.createElement("input"); d.className = "lk-daily"; d.inputMode = "decimal"; d.value = a.daily_cap_usd; d.setAttribute("aria-label", "Daily spend cap in dollars");
    const m = document.createElement("input"); m.className = "lk-monthly"; m.inputMode = "decimal"; m.value = a.monthly_cap_usd; m.setAttribute("aria-label", "Monthly spend cap in dollars");
    const caps = el("div", "re-row");
    caps.appendChild(el("span", "meta", "Daily cap $")); caps.appendChild(d);
    caps.appendChild(el("span", "meta", "Monthly cap $")); caps.appendChild(m);
    c.appendChild(caps);
    const go = el("button", "btn44 lk-go", "Approve and start");
    go.onclick = () => act("approve", { daily_cap_usd: Number(d.value), monthly_cap_usd: Number(m.value) }, go);
    c.appendChild(go);
    box.appendChild(c);
  }

  window.launchCard = function (kits) {
    const c = el("section", "c44 lk215");
    c.id = "lk215";
    c.appendChild(el("h3", "", "IDEAS: GIVE JACKSON AN IDEA"));
    c.appendChild(el("p", "meta", "Type an idea and Jackson answers with a Launch Plan and a Needs List: every login to create, key to get and thing to buy, step by step. Or let him find one."));
    const idea = document.createElement("textarea");
    idea.className = "lk-idea"; idea.rows = 2; idea.placeholder = "Jackson, here's an idea…"; idea.setAttribute("aria-label", "Your idea");
    c.appendChild(idea);
    const row = el("div", "re-row");
    const build = el("button", "btn44 lk-build", "Build it");
    const find = el("button", "btn44 ghost lk-find", "Jackson, find me an idea");
    row.appendChild(build); row.appendChild(find);
    c.appendChild(row);
    const ideas = el("div", "lk-ideas");
    const kl = el("div", "lk-list");
    const page = el("div", "lk-page");
    c.appendChild(ideas); c.appendChild(kl); c.appendChild(page);

    const show = (k) => {
      page.textContent = "";
      renderPlan(page, k);
      const act = async (path, body, btn) => {
        if (btn) btn.disabled = true;
        try {
          const o = await api(`/app/kits/${k.id}/${path}`, { method: "POST", body: JSON.stringify(body || {}) });
          show(o); listKits();
          if (path === "approve") window.toast44("Approved. Jackson starts; every post waits for your Preview tap.");
          else if (path.endsWith("/done") || path.endsWith("/recheck")) {
            const r = o.needs.find((x) => path.includes(`/${x.key}/`));
            window.toast44(r && r.status === "verified" ? "Verified." : `Not yet: ${r && r.last_check ? r.last_check.message : "check failed"}`, r && r.status === "verified" ? undefined : "err");
          }
        } catch (e) { window.toast44(`Not done: ${e.message}`, "err"); if (btn) btn.disabled = false; }
      };
      renderNeeds(page, k, act);
      renderApproval(page, k, act);
    };
    const open = async (id) => { try { show(await api(`/app/kits/${id}`)); page.scrollIntoView({ block: "nearest" }); } catch (e) { page.textContent = `Couldn't open it: ${e.message}`; } };
    const drawKits = (ks) => {
      kl.textContent = "";
      if (!ks.length) { kl.appendChild(el("p", "meta", "No launch plans yet.")); return; }
      ks.forEach((k) => {
        const b = el("button", "lk-kit", `${k.title} · ${k.status === "running" ? "running" : k.status === "ready" ? "ready to approve" : `${k.verified} of ${k.required} verified`}`);
        b.dataset.id = k.id; b.onclick = () => open(k.id); kl.appendChild(b);
      });
    };
    const listKits = async () => { try { drawKits((await api("/app/kits")).kits); } catch (e) { kl.textContent = `Couldn't load plans: ${e.message}`; } };
    build.onclick = async () => {
      build.disabled = true;
      try { const k = await api("/app/kits", { method: "POST", body: JSON.stringify({ idea: idea.value }) }); idea.value = ""; show(k); listKits(); window.toast44("Jackson's plan and Needs List are below."); } catch (e) { window.toast44(`Not built: ${e.message}`, "err"); }
      build.disabled = false;
    };
    find.onclick = async () => {
      find.disabled = true;
      ideas.textContent = "";
      try {
        await api("/ideas/scan", { method: "POST", body: JSON.stringify({ idempotency_key: `home-${Date.now()}` }) });
        ideas.appendChild(el("p", "meta", "Jackson is looking (sourced ideas only). Ideas he already found are below; new ones appear in a few minutes."));
      } catch (e) { ideas.appendChild(el("p", "meta", `Couldn't start a scan: ${e.message}`)); }
      try {
        const got = await api("/app/ideas");
        (got.pending || []).slice(0, 5).forEach((i) => {
          const r = el("div", "re-row lk-idea-row");
          r.appendChild(el("span", "", `${i.title} (${i.line})`));
          const b = el("button", "btn44 ghost", "Plan it");
          b.onclick = async () => { try { const k = await api(`/app/kits/from-idea/${i.id}`, { method: "POST", body: "{}" }); show(k); listKits(); } catch (e) { window.toast44(`Not planned: ${e.message}`, "err"); } };
          r.appendChild(b); ideas.appendChild(r);
        });
        if (!(got.pending || []).length) ideas.appendChild(el("p", "meta", "No sourced ideas waiting yet."));
      } catch (e) { ideas.appendChild(el("p", "meta", `Couldn't load ideas: ${e.message}`)); }
      find.disabled = false;
    };
    drawKits(kits || []);
    return c;
  };
})();
