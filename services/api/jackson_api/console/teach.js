// ADR-245: Teach Jackson your history. Sends each picked export file to the owner-only
// import endpoint: Check is a dry run (nothing written), Store writes it. Text only
// (textContent), and the file goes as the raw request body, never through anything else.
(function () {
  const el = (id) => document.getElementById(id);
  let checked = null; // the FileList that was checked; Store only sends what was checked

  async function send(file, dry) {
    const url = `/tenants/${encodeURIComponent(state.tenant)}/memory/import` +
      `?dry_run=${dry ? "true" : "false"}&name=${encodeURIComponent(file.name.slice(-200))}`;
    const r = await fetch(url, { method: "POST", body: file,
      headers: { Authorization: `Bearer ${await bearer()}`,
        "Content-Type": "application/octet-stream" } });
    if (!r.ok) throw new Error(await reasonOf(r));
    return r.json();
  }

  function line(text, warn) {
    const li = document.createElement("li");
    li.textContent = text;
    if (warn) li.className = "warn";
    el("th-list").appendChild(li);
  }

  function skippedText(s) {
    if (!s) return "";
    const parts = Object.entries(s).map(([k, n]) => `${n} ${k}`);
    return parts.length ? ` Skipped: ${parts.join("; ")}.` : "";
  }

  async function run(dry) {
    const files = dry ? Array.from(el("th-files").files || []) : checked;
    el("th-list").textContent = "";
    if (!files || !files.length) { el("th-sum").textContent = "Pick a file first."; return; }
    el("th-check").disabled = true; el("th-store").disabled = true;
    el("th-sum").textContent = dry ? "Checking…" : "Storing…";
    let total = 0, priv = 0, stored = 0, same = 0, bad = 0;
    for (const f of files) {
      try {
        const out = await send(f, dry);
        total += out.would_store || 0; priv += out.private_owner_only || 0;
        stored += out.stored || 0; same += out.already_there || 0;
        line(dry
          ? `${f.name}: ${out.would_store} notes (${out.private_owner_only} private).` +
            skippedText(out.skipped)
          : `${f.name}: ${out.stored} stored, ${out.already_there} already there.`);
      } catch (e) {
        bad += 1; line(`${f.name}: ${e.message}`, true);
      }
    }
    if (dry) {
      checked = bad ? null : files;
      el("th-sum").textContent = bad
        ? "Fix the file(s) marked above, then check again."
        : `Jackson would learn ${total} notes (${priv} private to you). Nothing saved yet.`;
      el("th-store").disabled = !!bad;
    } else {
      checked = null;
      el("th-sum").textContent = `Stored ${stored} new notes in Jackson` +
        (same ? ` (${same} were already there).` : ".") + (bad ? " Some files failed, see above." : "");
    }
    el("th-check").disabled = false;
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (!el("th-check")) return;
    el("th-files").addEventListener("change", () => { checked = null; el("th-store").disabled = true; });
    el("th-check").addEventListener("click", () => run(true).catch((e) => {
      el("th-sum").textContent = `Couldn't check: ${e.message}`; el("th-check").disabled = false;
    }));
    el("th-store").addEventListener("click", () => run(false).catch((e) => {
      el("th-sum").textContent = `Couldn't store: ${e.message}`; el("th-check").disabled = false;
    }));
  });
})();
