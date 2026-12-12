// ADR-206: address + upload intake. Type one address (or a list), upload photos, PDFs and
// notes, paste comps; Jackson builds the property record, the report and (on a tap) the
// Deal Desk entry. Manual deal entry for deals found without Jackson. Nothing is bought or
// sent from here.
(function () {
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const money = (n) => (n == null ? "—" : "$" + Math.round(n).toLocaleString("en-US"));
  const input = (cls, ph, v, type) => { const i = document.createElement(type === "area" ? "textarea" : "input"); if (type && type !== "area") i.type = type; i.className = cls; i.placeholder = ph; i.setAttribute("aria-label", ph); if (v != null) i.value = v; return i; };
  const select = (cls, label, opts, v) => { const s = document.createElement("select"); s.className = cls; s.setAttribute("aria-label", label); opts.forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; if (k === v) o.selected = true; s.appendChild(o); }); return s; };
  async function authed(path) {
    const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}${path}`, { headers: { Authorization: `Bearer ${await bearer()}` } });
    if (!r.ok) throw new Error(await reasonOf(r));
    return r;
  }
  const b64 = (file) => new Promise((ok, no) => { const fr = new FileReader(); fr.onload = () => ok(String(fr.result).split(",")[1] || ""); fr.onerror = () => no(new Error("couldn't read the file")); fr.readAsDataURL(file); });

  window.intakeCard = function () {
    const c = el("section", "c44 re192 intake206");
    c.id = "intake206";
    c.appendChild(el("h3", "", "PROPERTY INTAKE"));
    c.appendChild(el("p", "meta", "Type an address (or a list, one per line). Jackson pulls public records where it can, uses comps you paste, and builds the record: ARV with confidence, rehab, timeline, 70% max offer, inspector checklist and what we still need. Upload photos for a room-by-room rehab ESTIMATE."));
    let board = null;
    const top = el("div", "in-add");
    const addr = input("in-addr", "Address, or several (one per line)", "", "area");
    addr.rows = 2;
    const county = el("select", "in-county"); county.setAttribute("aria-label", "County");
    const scope = el("select", "in-scope"); scope.setAttribute("aria-label", "Rehab scope");
    const go = el("button", "btn44 in-go", "Research");
    const r0 = el("div", "re-row"); [county, scope, go].forEach((x) => r0.appendChild(x));
    top.appendChild(addr); top.appendChild(r0);
    c.appendChild(top);
    const man = el("details", "in-manual");
    man.appendChild(el("summary", "", "Manual deal entry (a deal you found without Jackson)"));
    const mf = {};
    [["address", "Address"], ["asking_price", "Contract / asking price $"], ["arv", "ARV $ (optional: Jackson finds it)"], ["rehab", "Rehab $ (optional: Jackson estimates)"], ["sqft", "Sqft (optional)"], ["months", "Months (optional)"]].forEach(([k, ph]) => { mf[k] = input(`in-m-${k}`, ph, "", k === "address" ? "text" : "text"); if (k !== "address") mf[k].inputMode = "decimal"; man.appendChild(mf[k]); });
    const msrc = el("select", "in-m-source"); msrc.setAttribute("aria-label", "Where the deal came from");
    [["manual", "Entered by hand"], ["akeem", "Brought by Akeem"], ["other", "Other"]].forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; msrc.appendChild(o); });
    man.appendChild(msrc);
    const mgo = el("button", "btn44 in-m-go", "Run the numbers (Jackson finds ARV and rehab)");
    man.appendChild(mgo);
    c.appendChild(man);
    const list = el("div", "in-list");
    const detail = el("div", "in-detail");
    c.appendChild(list);
    c.appendChild(detail);

    const renderBoard = (b) => {
      board = b;
      if (!county.options.length) {
        [["", "County (optional)"], ...b.counties.map((x) => [x, x])].forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; county.appendChild(o); });
        Object.entries(b.scopes).forEach(([k, t]) => { const o = document.createElement("option"); o.value = k; o.textContent = t; if (k === "mid") o.selected = true; scope.appendChild(o); });
      }
      list.textContent = "";
      const st = el("p", "meta in-stages", b.stages.filter((s) => s.n).map((s) => `${s.label}: ${s.n}`).join(" · ") || "No properties yet.");
      list.appendChild(st);
      const ul = el("ul", "in-props");
      b.properties.forEach((p) => {
        const li = el("li", "in-prop"); li.dataset.prop = p.id;
        const btn = el("button", "in-open", p.address);
        btn.addEventListener("click", () => open(p.id));
        li.appendChild(btn);
        li.appendChild(el("span", "meta", ` ${p.stage.replace("_", " ")} · ARV ${money(p.arv)}${p.confidence ? ` (${p.confidence})` : ""} · max offer ${money(p.mao)} · ${p.need} to get${p.seller ? ` · seller ${p.seller}` : ""}${p.source === "manual" ? " · manual" : ""}`));
        ul.appendChild(li);
      });
      list.appendChild(ul);
    };
    const load = () => api("/app/re/intake").then(renderBoard).catch((e) => { list.textContent = `Couldn't load intake: ${e.message}`; });

    go.addEventListener("click", async () => {
      go.disabled = true; go.textContent = "Researching…";
      try {
        const lines = addr.value.split("\n").map((x) => x.trim()).filter(Boolean);
        const body = lines.length > 1 ? { addresses: addr.value } : { address: lines[0] || "" };
        const o = await api("/app/re/intake", { method: "POST", body: JSON.stringify({ ...body, county: county.value, scope: scope.value }) });
        addr.value = "";
        await load();
        if (o.properties.length) open(o.properties[0].id);
        window.toast44(`${o.properties.length} propert${o.properties.length === 1 ? "y" : "ies"} on file.`);
      } catch (e) { window.toast44(`Not added: ${e.message}`, "err"); }
      finally { go.disabled = false; go.textContent = "Research"; }
    });
    mgo.addEventListener("click", async () => {
      const body = { deal_source: msrc.value }; Object.entries(mf).forEach(([k, i]) => { if (i.value.trim()) body[k] = i.value.trim(); });
      // ADR-227: the address typed in the top box counts; ARV and rehab are Jackson's job
      if (!body.address) { const top1 = addr.value.split("\n").map((x) => x.trim()).filter(Boolean)[0]; if (top1) body.address = top1; }
      if (!body.address) { window.toast44("Type the address (street is enough: Jackson finds the town and county).", "err"); return; }
      try { const o = await api("/app/re/intake/manual", { method: "POST", body: JSON.stringify(body) }); Object.values(mf).forEach((i) => { i.value = ""; }); addr.value = ""; await load(); open(o.property.id); window.toast44(o.deal ? `Added to the Deal Desk.${o.gate ? ` ${o.gate.status}: ${o.gate.words}` : ""}` : `Added: ${o.property.address}. Jackson is finding comps for the ARV and estimating the rehab.`); } catch (e) { window.toast44(`Not added: ${e.message}`, "err"); }
    });

    async function open(id) {
      detail.textContent = "Loading…";
      try { renderDetail(await api(`/app/re/intake/${id}`)); detail.scrollIntoView({ block: "nearest" }); } catch (e) { detail.textContent = `Couldn't open it: ${e.message}`; }
    }
    const save = async (id, body, msg) => { try { renderDetail(await api(`/app/re/intake/${id}`, { method: "PUT", body: JSON.stringify(body) })); load(); if (msg) window.toast44(msg); } catch (e) { window.toast44(`Not saved: ${e.message}`, "err"); } };

    function renderDetail(v) {
      detail.textContent = "";
      detail.dataset.prop = v.id;
      const a = v.analysis;
      const h = el("div", "in-head");
      h.appendChild(el("h4", "", v.address));
      h.appendChild(el("p", "meta", `${v.source_label}${v.seller ? ` · seller ${v.seller.name}` : ""} · county ${v.county || "not set"}`));
      const stage = select("in-stage", "Pipeline stage", (board ? board.stages : []).map((s) => [s.key, s.label]), v.stage);
      stage.addEventListener("change", () => save(v.id, { stage: stage.value }, "Stage saved."));
      h.appendChild(stage);
      detail.appendChild(h);
      // numbers
      const g = el("ul", "in-nums");
      const num = (k, label, val, sub) => { const li = el("li", ""); li.dataset.k = k; li.appendChild(el("span", "v", val)); li.appendChild(el("span", "k", label)); if (sub) li.appendChild(el("span", "n", sub)); g.appendChild(li); };
      num("arv", "ARV", a.arv ? `${money(a.arv.low)}–${money(a.arv.high)}` : "—", a.arv ? `middle ${money(a.arv.base)} · confidence ${a.arv.confidence}` : "needs 3 comps or your number");
      num("rehab", "Rehab (ESTIMATE)", a.rehab ? `${money(a.rehab.low)}–${money(a.rehab.high)}` : "—", a.rehab ? a.rehab.from : "add sqft or photos");
      num("months", "Timeline", `${a.months.low}–${a.months.high} mo`, "for this scope (assumption)");
      num("mao", "Max offer (70% rule)", a.mao_70 ? money(a.mao_70.base) : "—", a.mao_70 ? `${money(a.mao_70.low)}–${money(a.mao_70.high)}` : "");
      if (a.deal && !a.deal.error) num("profit", "At asking price", money(a.deal.profit), a.deal.verdict);
      detail.appendChild(g);
      // ADR-213: the protected return gate, before anything goes to the Deal Desk
      const gw = a.deal && !a.deal.error && a.deal.waterfall && a.deal.waterfall.gate;
      if (gw) {
        const gb = el("div", `in-gate ${gw.passed ? "pass" : "block"}`);
        gb.appendChild(el("b", "in-gate-status", gw.status));
        gb.appendChild(el("p", "meta", gw.words));
        gb.appendChild(el("p", "meta", `${gw.max_fee_words} Worst case: sale ${money(gw.worst_sale_price)}, rehab ${gw.inputs_used.overrun_pct}% over, ${gw.inputs_used.days} days of holding: net ${money(gw.worst_net)}.`));
        detail.appendChild(gb);
      }
      if (a.deal && a.deal.flags && a.deal.flags.length) { const fl = el("ul", "in-flags"); a.deal.flags.forEach((f) => fl.appendChild(el("li", "meta", f))); detail.appendChild(fl); }
      // facts
      const fx = el("details", "in-facts"); fx.open = !v.facts || !v.facts.sqft;
      fx.appendChild(el("summary", "", "Facts (type what you know; public-record ones are marked)"));
      const fi = {};
      Object.entries({ ...(board ? board.facts : {}), ...(board ? board.text_facts : {}) }).forEach(([k, label]) => {
        const w = el("label", "in-fact"); w.appendChild(el("span", "meta", label + (v.facts_src && v.facts_src[k] && v.facts_src[k] !== "typed by you" ? ` (${v.facts_src[k]})` : "")));
        fi[k] = input(`in-f-${k}`, label, v.facts && v.facts[k] != null ? v.facts[k] : ""); w.appendChild(fi[k]); fx.appendChild(w);
      });
      const fsave = el("button", "btn44 ghost in-f-save", "Save facts");
      fsave.addEventListener("click", () => { const b = {}; Object.entries(fi).forEach(([k, i]) => { const cur = v.facts && v.facts[k] != null ? String(v.facts[k]) : ""; if (i.value.trim() !== cur) b[k] = i.value.trim(); }); save(v.id, b, "Saved and re-run."); });
      fx.appendChild(fsave);
      detail.appendChild(fx);
      // comps
      const cp = el("details", "in-comps"); cp.open = true;
      cp.appendChild(el("summary", "", `Comps (${a.comps.length}) · ${a.comp_mode}`));
      if (a.comp_mode === "MOCK") cp.appendChild(el("p", "meta in-mock", "MOCK: no live comp source for this county, so comps are manual. Jackson never makes one up."));
      const cl = el("ul", "in-clist");
      a.comps.forEach((x) => { const li = el("li", "meta", `${x.address} · ${money(x.sale_price)} · ${x.sale_date}${x.sqft ? ` · ${x.sqft} sqft` : ""} · ${x.source}`); if (x.added === "pasted by you") { const rm = el("button", "btn44 ghost in-c-rm", "Remove"); rm.addEventListener("click", () => save(v.id, { drop_comp: x.id })); li.appendChild(rm); } cl.appendChild(li); });
      cp.appendChild(cl);
      const ct = input("in-c-text", "Paste comps: address, sale price, sale date, sqft, source (MLS # or link), one per line or CSV", "", "area");
      const cadd = el("button", "btn44 ghost in-c-add", "Add comps");
      cadd.addEventListener("click", () => save(v.id, { comps_text: ct.value }, "Comps added."));
      cp.appendChild(ct); cp.appendChild(cadd);
      detail.appendChild(cp);
      // files
      const fl = el("details", "in-files"); fl.open = true;
      fl.appendChild(el("summary", "", `Photos and papers (${v.files.length})`));
      const up = input("in-up", "Upload", "", "file"); up.multiple = true; up.accept = "image/jpeg,image/png,image/webp,image/gif,application/pdf,text/plain,text/csv";
      fl.appendChild(up);
      up.addEventListener("change", async () => {
        let n = 0;
        for (const f of up.files) {
          try { await api(`/app/re/intake/${v.id}/files`, { method: "POST", body: JSON.stringify({ name: f.name, media_type: f.type, data: await b64(f) }) }); n += 1; } catch (e) { window.toast44(`${f.name}: ${e.message}`, "err"); }
        }
        if (n) { window.toast44(`${n} file(s) uploaded.`); open(v.id); }
      });
      const thumbs = el("div", "in-thumbs");
      v.files.forEach((f) => {
        const t = el("div", "in-file"); t.dataset.kind = f.kind;
        if (f.kind === "photo") { const img = el("img", ""); img.alt = f.name; t.appendChild(img); authed(`/app/re/intake/${v.id}/files/${f.id}`).then((r) => r.blob()).then((b) => { img.src = URL.createObjectURL(b); }).catch(() => {}); }
        else { const b = el("button", "btn44 ghost", f.name); b.addEventListener("click", async () => { try { const r = await authed(`/app/re/intake/${v.id}/files/${f.id}`); const u = URL.createObjectURL(await r.blob()); const l = document.createElement("a"); l.href = u; l.download = f.name; l.click(); } catch (e) { window.toast44(e.message, "err"); } }); t.appendChild(b); }
        t.appendChild(el("span", "meta", f.name));
        thumbs.appendChild(t);
      });
      fl.appendChild(thumbs);
      const nt = input("in-note", "Add a note", "", "area");
      const nb = el("button", "btn44 ghost in-note-add", "Add note");
      nb.addEventListener("click", () => save(v.id, { note: nt.value }, "Note saved."));
      fl.appendChild(nt); fl.appendChild(nb);
      (v.notes || []).forEach((n) => fl.appendChild(el("p", "meta", `${n.at.slice(0, 10)}: ${n.text}`)));
      detail.appendChild(fl);
      // photo scope
      const ps = el("div", "in-scope");
      ps.appendChild(el("h5", "", "Rehab scope from photos"));
      const sc = a.photo_scope;
      if (sc) {
        ps.appendChild(el("p", `meta in-sc-label${sc.mode === "MOCK" ? " in-mock" : ""}`, `${sc.mode === "MOCK" ? "MOCK · " : ""}${sc.label} · ${sc.summary}`));
        (sc.rooms || []).forEach((rm) => { const d = el("details", "in-room"); d.appendChild(el("summary", "", `${rm.room}: ${money(rm.low)}–${money(rm.high)}`)); rm.items.forEach((i) => d.appendChild(el("p", "meta", `${i.work}: ${money(i.low)}–${money(i.high)}`))); ps.appendChild(d); });
        if (sc.total) ps.appendChild(el("p", "in-sc-total", `Total ${money(sc.total.low)}–${money(sc.total.high)} (ESTIMATE FROM PHOTOS ONLY)`));
      }
      const sb = el("button", "btn44 ghost in-sc-go", sc ? "Draft it again from the photos" : "Draft the scope from the photos");
      sb.disabled = !v.files.some((f) => f.kind === "photo");
      sb.addEventListener("click", async () => { try { const o = await api(`/app/re/intake/${v.id}/scope`, { method: "POST", body: "{}" }); window.toast44(o.how); setTimeout(() => open(v.id), 15000); } catch (e) { window.toast44(`Not started: ${e.message}`, "err"); } });
      ps.appendChild(sb);
      detail.appendChild(ps);
      // checklists
      const ck = el("details", "in-check");
      ck.appendChild(el("summary", "", `Inspector checklist (${a.inspect.length}) · What we still need (${a.need.length})`));
      const ul1 = el("ul", "in-inspect"); a.inspect.forEach((x) => ul1.appendChild(el("li", "meta", x))); ck.appendChild(ul1);
      ck.appendChild(el("h5", "", "What we still need"));
      const ul2 = el("ul", "in-need"); a.need.forEach((x) => ul2.appendChild(el("li", "meta", x))); ck.appendChild(ul2);
      detail.appendChild(ck);
      // actions
      const act = el("div", "re-row in-act");
      const rep = el("button", "btn44 ghost in-report", "One-page report");
      rep.addEventListener("click", async () => { try { const r = await authed(`/app/re/intake/${v.id}/report.md`); const u = URL.createObjectURL(await r.blob()); const l = document.createElement("a"); l.href = u; l.download = `property-${v.id}.md`; l.click(); } catch (e) { window.toast44(e.message, "err"); } });
      const dd = el("button", "btn44 in-deal", v.deal_id ? "Update the Deal Desk entry" : "Send to the Deal Desk (investor memo)");
      dd.addEventListener("click", async () => { try { const o = await api(`/app/re/intake/${v.id}/deal`, { method: "POST", body: "{}" }); renderDetail(o.property); load(); window.toast44(o.gate && o.gate.status === "BLOCKED" ? `On the Deal Desk, BLOCKED: ${o.gate.words}` : "On the Deal Desk: open it there for the investor memo."); } catch (e) { window.toast44(`Not sent: ${e.message}`, "err"); } });
      const seller = select("in-seller", "Seller", [["", "No seller yet"], ...(board ? board.sellers.map((s) => [s.id, `${s.name} (${s.properties.length})`]) : [])], v.seller_id || "");
      seller.addEventListener("change", () => save(v.id, { seller_id: seller.value }, "Seller saved."));
      const sname = input("in-s-name", "New seller name", "");
      const sadd = el("button", "btn44 ghost in-s-add", "Add seller");
      sadd.addEventListener("click", async () => { try { const s = await api("/app/re/intake/sellers", { method: "POST", body: JSON.stringify({ name: sname.value }) }); await load(); save(v.id, { seller_id: s.id }, "Seller added: group their other properties under them."); } catch (e) { window.toast44(`Not added: ${e.message}`, "err"); } });
      [rep, dd, seller, sname, sadd].forEach((x) => act.appendChild(x));
      detail.appendChild(act);
      const rl = el("ul", "re-rules"); (board ? board.rules : []).forEach((t) => rl.appendChild(el("li", "meta", t))); detail.appendChild(rl);
    }
    load();
    return c;
  };
})();
