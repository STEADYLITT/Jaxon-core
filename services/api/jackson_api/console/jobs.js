// ADR-217: every approval shows its job. Any API answer that carries a `job` (Queued,
// Running, Done, Failed + the plain reason) gets a status chip that follows the real job
// until it finishes. No approval ends in silence. Values are set with textContent only.
(function () {
  const POLL_MS = 3000, MAX_MS = 5 * 60 * 1000, KEEP_MS = 10000;
  const live = new Map();
  function box() {
    let b = document.getElementById("jobs217");
    if (!b) { b = document.createElement("div"); b.id = "jobs217"; b.setAttribute("role", "status"); b.setAttribute("aria-live", "polite"); document.body.appendChild(b); }
    return b;
  }
  function draw(chip, j) {
    chip.className = `job st-${j.state}`;
    chip.textContent = "";
    const b = document.createElement("b"); b.textContent = j.label; chip.appendChild(b);
    chip.appendChild(document.createTextNode(`${j.title ? j.title.replace(/^Approved: /, "") + " · " : ""}${j.reason}`));
  }
  window.jobChip44 = function (job) {
    if (!job || !job.run_id) return;
    let rec = live.get(job.run_id);
    if (!rec) { const chip = document.createElement("div"); chip.dataset.run = job.run_id; box().appendChild(chip); rec = { chip, t0: Date.now() }; live.set(job.run_id, rec); }
    draw(rec.chip, job);
    if (rec.timer) return;
    const tick = async () => {
      let j = null;
      try { j = await window.api(`/jobs/${job.run_id}`, { quiet: true }); } catch (_) { /* keep the last state */ }
      if (j) draw(rec.chip, j);
      const end = j && (j.state === "done" || j.state === "failed");
      if (end || Date.now() - rec.t0 > MAX_MS) {
        clearInterval(rec.timer);
        setTimeout(() => { rec.chip.remove(); live.delete(job.run_id); }, end && j.state === "failed" ? KEEP_MS * 3 : KEEP_MS);
      }
    };
    rec.timer = setInterval(tick, POLL_MS);
  };
})();
