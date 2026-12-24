// ADR-161: Preview before posting. Every draft shown as it would look on its platform, with
// the length, the exact link (and whether it's a placeholder), the A/B version, the house
// rules it passed or failed, and its media with a real player. Approve / Edit text /
// Reject (and why) / Make it better. Nothing here posts, sends or pays. Uses app.js helpers.
(function () {
  const box = () => document.getElementById("pv-list");

  function mk(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function btn(text, cls) {
    const b = mk("button", `btn44 ${cls || ""}`, text);
    b.type = "button";
    return b;
  }

  async function call(path, body) {
    return api(`/app/preview/${path}`, { method: "POST", body: JSON.stringify(body || {}) });
  }

  // Audio lives behind sign-in: fetch it with the token, play it from a blob URL.
  async function audioPlayer(id) {
    const a = mk("audio", "pv-audio");
    a.controls = true;
    a.preload = "none";
    try {
      const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/artifacts/${id}`,
        { headers: { Authorization: `Bearer ${await bearer()}` } });
      if (!r.ok) throw new Error(String(r.status));
      a.src = URL.createObjectURL(await r.blob());
    } catch (e) {
      const p = mk("p", "quiet", `Couldn't load the audio (${e.message}).`);
      return p;
    }
    return a;
  }

  // A video Jackson made and keeps (ADR-261): same sign-in rule, plus a Download button.
  // The list redraws itself, so each video's box is kept and moved into the new card: a
  // video that is loading or loaded never turns back into the button.
  const stored = new Map();
  function storedVideo(id, item) {
    const kept = stored.get(id);
    if (kept) {
      if (kept.dataset.watched) item.dataset.watched = "1";
      return kept;
    }
    const w = mk("div", "pv-stored");
    stored.set(id, w);
    const load = btn("Load the video", "ghost");
    load.addEventListener("click", async () => {
      load.disabled = true; load.textContent = "Loading...";
      try {
        const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/artifacts/${encodeURIComponent(id)}`,
          { headers: { Authorization: `Bearer ${await bearer()}` } });
        if (!r.ok) throw new Error(String(r.status));
        const src = URL.createObjectURL(await r.blob());
        const v = mk("video", "pv-video");
        v.controls = true; v.playsInline = true; v.src = src;
        v.addEventListener("ended", () => {
          w.dataset.watched = "1";
          const card = w.closest("[data-preview]");
          if (card) card.dataset.watched = "1";
        });
        const d = mk("a", "btn44", "Download the video");
        d.href = src; d.download = "jackson-motion-video.mp4";
        clear(w); w.appendChild(v); w.appendChild(d);
      } catch (e) {
        load.disabled = false; load.textContent = `Couldn't load it (${e.message}). Try again`;
      }
    });
    w.appendChild(load);
    return w;
  }

  function media(x, item) {
    const wrap = mk("div", "pv-media");
    x.forEach((m) => {
      if (m.kind === "video" && m.artifact_id) {
        wrap.appendChild(storedVideo(m.artifact_id, item));
      } else if (m.kind === "video") {
        if (!m.url || !/^https:\/\//.test(m.url)) {
          wrap.appendChild(mk("p", "chip mock", "MOCK clip: nothing was made (no fal.ai key), nothing to play"));
          return;
        }
        const v = mk("video", "pv-video");
        v.controls = true; v.preload = "metadata"; v.playsInline = true; v.src = m.url;
        v.addEventListener("ended", () => { item.dataset.watched = "1"; });
        v.addEventListener("timeupdate", () => {
          if (v.duration && v.currentTime / v.duration > 0.9) item.dataset.watched = "1";
        });
        wrap.appendChild(v);
      } else if (m.kind === "audio") {
        audioPlayer(m.artifact_id).then((a) => wrap.appendChild(a));
      } else if (m.kind === "image" && m.url) {
        const i = mk("img", "pv-img"); i.src = m.url; i.alt = "attached image"; wrap.appendChild(i);
      }
    });
    return wrap;
  }

  function rulesList(rules) {
    const ul = mk("ul", "pv-rules");
    rules.forEach((r) => {
      const li = mk("li", r.ok ? "ok" : "bad", `${r.ok ? "✓" : "✗"} ${r.rule}`);
      if (!r.ok && r.why) li.appendChild(mk("span", "why", ` (${r.why})`));
      ul.appendChild(li);
    });
    return ul;
  }

  function mock(platform, text, tags) {
    const m = mk("div", `pv-mock pv-${platform.split(" ")[0].toLowerCase()}`);
    m.appendChild(mk("div", "pv-plat", platform));
    const body = mk("div", "pv-text");
    body.textContent = text + (tags && tags.length ? `\n\n${tags.map((t) => `#${t.replace(/^#/, "")}`).join(" ")}` : "");
    m.appendChild(body);
    return m;
  }

  function itemCard(x) {
    const c = mk("article", `pv-item ${x.approved ? "approved" : ""} ${x.held ? "held" : ""}`);
    c.dataset.preview = x.id;
    const head = mk("div", "pv-head");
    head.appendChild(mk("b", "", x.platform));
    head.appendChild(mk("span", "pv-biz", ` · ${x.business || "-"} · ${x.title}`));
    const st = x.held ? "HELD" : x.approved ? "Approved (not posted)" : x.improving ? "Jackson is rewriting…" : "Waiting for your look";
    head.appendChild(mk("span", `pv-state ${x.approved ? "ok" : x.held ? "bad" : "wait"}`, st));
    c.appendChild(head);
    if (x.where) c.appendChild(mk("p", "pv-where", `Goes to: ${x.where}`)); // ADR-167
    if (x.held) c.appendChild(mk("p", "pwhy", x.held));
    c.appendChild(mock(x.platform, x.text, x.hashtags));
    const facts = mk("dl", "pv-facts");
    const fact = (k, v, bad) => { facts.appendChild(mk("dt", "", k)); facts.appendChild(mk("dd", bad ? "bad" : "", v)); };
    fact("Characters", `${x.chars.toLocaleString()} of ${x.limit.toLocaleString()}`, x.over_limit);
    fact("Link", x.links.length ? x.links.map((l) => `${l.url}${l.placeholder ? " (PLACEHOLDER: can't post yet)" : ""}`).join("  ") : "none", x.links.some((l) => l.placeholder));
    fact("A/B", x.ab ? `showing ${x.ab.chosen} (${x.ab.angle || "angle"}); the other version is below` : "one version only");
    if (x.media_needed) fact("Needs", x.media_needed, !x.media.length);
    c.appendChild(facts);
    if (x.media.length) c.appendChild(media(x.media, c));
    c.appendChild(rulesList(x.rules));
    if (x.ab && x.ab.other) {
      const d = mk("details", "pv-b");
      d.appendChild(mk("summary", "", `Other version (${x.ab.other_angle || "B"})`));
      d.appendChild(mock(x.platform, x.ab.other, x.hashtags));
      const useB = btn("Approve this version instead", "ghost pv-approve-b");
      useB.addEventListener("click", () => approve(x, c, "B"));
      if (!x.held) d.appendChild(useB);
      c.appendChild(d);
    }
    if (x.proposed) {  // Jackson's rewrite: a suggestion until Steady uses it
      const p = mk("div", "pv-proposed");
      p.appendChild(mk("p", "pv-plat", `Jackson's rewrite (you asked: ${x.proposed_for || "-"})`));
      p.appendChild(mock(x.platform, x.proposed, x.hashtags));
      const use = btn("Use this version", "pv-use");
      use.addEventListener("click", async () => {
        try { const r = await call(`${x.id}/edit`, { text: x.proposed }); window.toast44(`${r.message}`); render(); }
        catch (e) { window.toast44(`Couldn't use it: ${e.message}`, "err"); }
      });
      p.appendChild(use);
      c.appendChild(p);
    }
    if (x.improve_failed) c.appendChild(mk("p", "pwhy", `Make it better: ${x.improve_failed}`));
    if (x.rejected_why) c.appendChild(mk("p", "quiet", `You said: ${x.rejected_why}`));
    if (x.stale) c.appendChild(mk("p", "pwhy", "The words changed after you approved: look again."));
    const row = mk("div", "pv-row");
    if (!x.held) {
      const ok = btn(x.approved ? "Approved" : "Approve", "pv-approve");
      ok.disabled = x.approved;
      ok.addEventListener("click", () => approve(x, c, "A"));
      const ed = btn("Edit text", "ghost pv-edit");
      ed.addEventListener("click", () => edit(x));
      const better = btn("Make it better", "ghost pv-better");
      better.addEventListener("click", () => improve(x));
      row.append(ok, ed, better);
    }
    const no = btn("Reject", "ghost pv-reject");
    no.addEventListener("click", () => reject(x));
    row.appendChild(no);
    c.appendChild(row);
    return c;
  }

  async function approve(x, card, variant) {
    const text = variant === "B" ? x.ab.other : x.text;
    if (x.has_video && card.dataset.watched !== "1") {
      const ok = await window.ask44("Did you watch the whole clip?", "Play it above first. You approve the clip and the words together.", { ok: "Yes, I watched it" });
      if (!ok) return;
      card.dataset.watched = "1";
    }
    try {
      const h = variant === "B" ? await hash(text) : x.hash;
      const r = await call(`${x.id}/approve`, { hash: h, variant, watched: card.dataset.watched === "1" });
      window.toast44(r.message);
      render();
    } catch (e) { window.toast44(`Couldn't approve: ${e.message}`, "err"); }
  }

  async function hash(text) {
    const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return Array.from(new Uint8Array(d)).map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
  }

  async function edit(x) {
    const d = document.getElementById("pv-edit") || document.body.appendChild(Object.assign(document.createElement("dialog"), { id: "pv-edit" }));
    while (d.firstChild) d.removeChild(d.firstChild);
    d.appendChild(mk("h3", "", `Edit: ${x.platform}`));
    const ta = mk("textarea", "pv-ta"); ta.value = x.text; ta.rows = 12; d.appendChild(ta);
    const n = mk("p", "quiet", ""); d.appendChild(n);
    const count = () => { n.textContent = `${ta.value.length.toLocaleString()} of ${x.limit.toLocaleString()} characters`; };
    ta.addEventListener("input", count); count();
    const row = mk("div", "ask-row");
    const cancel = btn("Cancel", "secondary"); const save = btn("Save", "ok");
    row.append(cancel, save); d.appendChild(row);
    cancel.addEventListener("click", () => d.close());
    save.addEventListener("click", async () => {
      try {
        const r = await call(`${x.id}/edit`, { text: ta.value });
        d.close(); window.toast44(r.message, r.message.startsWith("Saved, but") ? "err" : "ok"); render();
      } catch (e) { window.toast44(`Couldn't save: ${e.message}`, "err"); }
    });
    d.showModal();
    ta.focus();
  }

  async function reject(x) {
    const why = await window.ask44("Reject, and why?", "Your reason is kept and Jackson uses it for every next draft (e.g. \"too salesy\", \"sounds like a guru\", \"wrong audience\").", { ok: "Reject", input: "why (one line)" });
    if (why == null) return;
    try { const r = await call(`${x.id}/reject`, { why }); window.toast44(r.message); render(); }
    catch (e) { window.toast44(`Couldn't reject: ${e.message}`, "err"); }
  }

  async function improve(x) {
    const ins = await window.ask44("Make it better", "Tell Jackson what to change. He rewrites it under your rules; you look at it again before anything goes out.", { ok: "Rewrite it", input: "e.g. shorter, one concrete tip, less salesy" });
    if (!ins) return;
    try { const r = await call(`${x.id}/improve`, { instruction: ins }); window.toast44(r.message); render(); }
    catch (e) { window.toast44(`Couldn't ask for a rewrite: ${e.message}`, "err"); }
  }

  function msgCard(m) {
    const c = mk("article", "pv-item pv-msg");
    c.dataset.approval = m.id;
    const head = mk("div", "pv-head");
    head.appendChild(mk("b", "", m.kind === "paid media" ? "Paid video / voice (asks before paying)" : m.kind));
    if (m.amount_cents) head.appendChild(mk("span", "pv-biz", ` · ${money(m.amount_cents)}`));
    head.appendChild(mk("span", "pv-state wait", "In your approvals"));
    c.appendChild(head);
    c.appendChild(mock(m.kind === "paid media" ? "Script, storyboard and cost" : m.kind, m.text, []));
    if (m.rules.length) c.appendChild(rulesList(m.rules));
    const row = mk("div", "pv-row");
    const ok = btn(m.kind === "paid media" ? `Yes, make it${m.amount_cents ? ` (${money(m.amount_cents)})` : ""}` : "Approve", "pv-approve");
    const no = btn("Reject", "ghost pv-reject");
    const go = async (decision) => {
      if (decision === "approve" && m.kind === "paid media") {
        const sure = await window.ask44("Pay for this clip?", `${m.text.slice(0, 900)}`, { ok: "Yes, pay and make it" });
        if (!sure) return;
      }
      try {
        await api(`/approvals/${m.id}/decision`, { method: "POST", body: JSON.stringify({ decision }) });
        window.toast44(decision === "approve" ? "Approved." : "Rejected."); render();
      } catch (e) { window.toast44(`Couldn't decide: ${e.message}`, "err"); }
    };
    ok.addEventListener("click", () => go("approve"));
    no.addEventListener("click", () => go("reject"));
    row.append(ok, no);
    c.appendChild(row);
    return c;
  }

  // ADR-219: one tap approves the whole week. Drafts that need Steady one by one (email,
  // DMs, held, PLACEHOLDER links, a clip to watch, anything that fails the rules) are
  // listed with the reason and left out of the batch.
  function weekCard(list, w) {
    if (!w || (!w.ready.length && !w.exceptions.length)) return;
    const c = mk("section", "pv-week");
    c.id = "pv-week";
    c.appendChild(mk("h3", "", "THIS WEEK, IN ONE TAP"));
    c.appendChild(mk("p", "", w.message));
    if (w.ready.length) {
      const ul = mk("ul", "pv-week-ready");
      w.ready.forEach((x) => ul.appendChild(mk("li", "", `${x.channel}: ${x.title || x.text.slice(0, 60)}`)));
      c.appendChild(ul);
      const go = btn("Approve the whole week", "pv-week-go");
      go.onclick = async () => {
        go.disabled = true;
        try {
          const o = await api("/app/week/approve", { method: "POST", body: JSON.stringify({ items: w.ready.map((x) => ({ id: x.id, hash: x.hash, watched: false })) }) });
          window.toast44(o.message + (o.note ? ` ${o.note}` : ""), o.ok ? undefined : "err");
          render();
        } catch (e) { window.toast44(`Not approved: ${e.message}`, "err"); go.disabled = false; }
      };
      c.appendChild(go);
    }
    if (w.exceptions.length) {
      c.appendChild(mk("b", "", "Needs you one by one"));
      const ul = mk("ul", "pv-week-ex");
      w.exceptions.forEach((x) => ul.appendChild(mk("li", "", `${x.channel}: ${x.title || "draft"} · ${x.why}`)));
      c.appendChild(ul);
    }
    list.appendChild(c);
  }

  let gen = 0;
  async function render() {
    const list = box();
    if (!list) return;
    const mine = ++gen;  // two renders can overlap (tab open + a refresh): only the newest draws
    let d, w = null;
    try {
      [d, w] = await Promise.all([api("/app/preview"), api("/app/week").catch(() => null)]);
    } catch (e) {
      if (mine === gen) list.textContent = `Couldn't load drafts (${e.message}).`;
      return;
    }
    if (mine !== gen) return;
    while (list.firstChild) list.removeChild(list.firstChild);
    document.getElementById("pv-sum").textContent = d.line;
    const k = d.counts;
    document.getElementById("pv-counts").textContent =
      `${k.drafts} draft(s) · ${k.approved} approved · ${k.held} held · ${k.messages} email/DM/paid-media ask(s) · ${k.clips} clip(s)`;
    weekCard(list, w);
    if (!d.items.length && !d.messages.length) list.appendChild(mk("p", "quiet", "Nothing to look at right now."));
    d.items.forEach((x) => list.appendChild(itemCard(x)));
    d.messages.forEach((m) => list.appendChild(msgCard(m)));
    const cl = document.getElementById("pv-clips");
    while (cl.firstChild) cl.removeChild(cl.firstChild);
    if (!d.clips.length) cl.appendChild(mk("li", "quiet", "No videos or voice-overs exist yet."));
    d.clips.forEach((c) => cl.appendChild(mk("li", "", `${c.kind === "video" ? "Video" : "Voice-over"}: ${c.title || "-"} · ${c.approved ? "approved" : "NOT approved"}${c.mock ? " · MOCK" : ""}`)));
    const ls = document.getElementById("pv-lessons");
    while (ls.firstChild) ls.removeChild(ls.firstChild);
    d.lessons.forEach((l) => ls.appendChild(mk("li", "", l)));
    ls.hidden = !d.lessons.length;
    document.getElementById("pv-lessons-h").hidden = !d.lessons.length;
  }

  async function download() {
    try {
      const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/app/preview/export.md`,
        { headers: { Authorization: `Bearer ${await bearer()}` } });
      if (!r.ok) throw new Error(String(r.status));
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url; a.download = `draft-preview-${new Date().toISOString().slice(0, 10)}.md`;
      document.body.appendChild(a); a.click(); a.remove();
    } catch (e) { window.toast44(`Couldn't download: ${e.message}`, "err"); }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const b = document.getElementById("pv-dl");
    if (b) b.addEventListener("click", download);
  });
  window.renderPreview = render;
})();
