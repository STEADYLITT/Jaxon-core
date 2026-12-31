// Jarvis's core. The outer ring is the work itself: one segment per real piece, coloured by where it stands.
window.Core = function (cv, onPick, onGroup) {
  const g = cv.getContext("2d"), T = Math.PI * 2, KINDS = ["builds", "apps", "conversations", "marketing"];
  let segs = [], mood = "idle", hit = null, sel = null, small = false, W = 0, H = 0, D = 1, t = 0, last = 0, lvl = 0, over = null, names = {};
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const arc = (r, a, b, w, c, al = 1) => { g.globalAlpha = al; g.strokeStyle = c; g.lineWidth = w; g.beginPath(); g.arc(0, 0, r, a, b); g.stroke(); g.globalAlpha = 1; };
  const COL = { idle: "#5fe3ff", listening: "#46e0a0", thinking: "#5fe3ff", speaking: "#bff3ff" };
  function set(items, label) {
    names = label; segs = []; const gap = 0.12, n = items.length || 1, each = (T - gap * 4) / n; let a = -Math.PI / 2 + gap / 2 - 0;
    for (const k of KINDS) { const mine = items.filter((i) => (i.work_group || "builds") === k), from = a; for (const i of mine) { segs.push({ i, a, b: a + each }); a += each; } segs.push({ k, n: mine.length, a: from, b: a }); a += gap; }
    paint();
  }
  function size() { const b = cv.parentElement; W = b.clientWidth; H = b.clientHeight; D = Math.min(2, window.devicePixelRatio || 1); cv.width = W * D; cv.height = H * D; cv.style.width = W + "px"; cv.style.height = H + "px"; paint(); }
  const rad = () => Math.max(20, Math.min(W * (small ? 0.48 : 0.36), H * (small ? 0.485 : 0.42)));
  function paint() {
    if (!W) return; const R = rad(), c = COL[mood], u = R / 100; g.setTransform(D, 0, 0, D, 0, 0); g.clearRect(0, 0, W, H); g.translate(W / 2, H / 2);
    const glow = g.createRadialGradient(0, 0, 0, 0, 0, R * 0.95); glow.addColorStop(0, "rgba(95,227,255,.30)"); glow.addColorStop(0.35, "rgba(40,150,190,.13)"); glow.addColorStop(1, "rgba(2,12,17,0)"); g.fillStyle = glow; g.beginPath(); g.arc(0, 0, R * 0.95, 0, T); g.fill();
    // the work
    for (const s of segs) {
      if (s.k) { if (s.n) arc(R * 0.885, s.a, s.b - 0.008, u * 0.7, "#2f7389"); continue; }
      const st = window.JSTATE[s.i.state], on = s.i.state === "building", lit = !hit || hit.has(s.i.id), me = sel === s.i.id || over === s;
      const pulse = on ? 0.72 + 0.28 * Math.sin(t * 3 + s.a * 5) : 0.86;
      arc(R * 0.945, s.a + 0.006, s.b - 0.006, u * (me ? 11 : 7.6), me ? "#fff" : st.color, lit ? pulse : 0.16);
      if (on && lit) { // something really running: light travels from its segment to the core
        const m = (s.a + s.b) / 2; for (let k = 0; k < 4; k++) { const p = (t * 0.32 + k / 4 + s.a + 4) % 1, r = R * (0.88 - 0.4 * p); g.globalAlpha = Math.sin(p * Math.PI); g.fillStyle = st.color; g.beginPath(); g.arc(Math.cos(m) * r, Math.sin(m) * r, u * 1.15, 0, T); g.fill(); }
        g.globalAlpha = 0.2; g.strokeStyle = st.color; g.lineWidth = u * 0.4; g.beginPath(); g.moveTo(Math.cos(m) * R * 0.88, Math.sin(m) * R * 0.88); g.lineTo(Math.cos(m) * R * 0.48, Math.sin(m) * R * 0.48); g.stroke(); g.globalAlpha = 1;
      }
    }
    // machinery
    g.strokeStyle = "#3b8ca4"; for (let k = 0; k < 72; k++) { const a = (k / 72) * T + t * 0.03, l = k % 6 ? 1.6 : 3.6; g.lineWidth = u * 0.45; g.beginPath(); g.moveTo(Math.cos(a) * R * 0.5, Math.sin(a) * R * 0.5); g.lineTo(Math.cos(a) * (R * 0.5 + u * l), Math.sin(a) * (R * 0.5 + u * l)); g.stroke(); }
    const sp = mood === "thinking" ? 1.6 : 0.25; arc(R * 0.46, t * sp, t * sp + 1.5, u * 1.3, c); arc(R * 0.46, t * sp + 3.1, t * sp + 4.1, u * 1.3, c, 0.6); arc(R * 0.425, -t * sp * 0.7, -t * sp * 0.7 + 2.4, u * 0.6, c, 0.5);
    for (let k = 0; k < 10; k++) { const a = (k / 10) * T, b = a + T / 10 - 0.1; g.globalAlpha = 0.62; g.fillStyle = "#0e4a5d"; g.strokeStyle = c; g.lineWidth = u * 0.6; g.beginPath(); g.arc(0, 0, R * 0.375, a, b); g.arc(0, 0, R * 0.285, b - 0.02, a + 0.02, true); g.closePath(); g.fill(); g.globalAlpha = 0.9; g.stroke(); } g.globalAlpha = 1;
    // the voice
    g.strokeStyle = c; g.lineWidth = u * 1.1; g.beginPath(); for (let k = 0; k <= 120; k++) { const a = (k / 120) * T, w = lvl * u * 5 * Math.sin(a * 6 + t * 7) * Math.sin(a * 2 - t * 3), r = R * 0.225 + w; k ? g.lineTo(Math.cos(a) * r, Math.sin(a) * r) : g.moveTo(r, 0); } g.closePath(); g.stroke();
    const e = g.createRadialGradient(0, 0, 0, 0, 0, R * (0.2 + lvl * 0.03)); e.addColorStop(0, "#fff"); e.addColorStop(0.35, c); e.addColorStop(1, "rgba(95,227,255,0)"); g.fillStyle = e; g.beginPath(); g.arc(0, 0, R * 0.24, 0, T); g.fill();
    if (small) return;
    // the four kinds, named beside their own arc
    g.textBaseline = "middle"; const fs = Math.max(13, u * 6.6);
    for (const s of segs) if (s.k && s.n) { const m = (s.a + s.b) / 2, x = Math.cos(m), y = Math.sin(m), px = x * R * 1.05, py = y * R * 1.05; g.textAlign = Math.abs(x) < 0.25 ? "center" : x > 0 ? "left" : "right"; g.font = `600 ${fs}px "Saira Semi Condensed","Segoe UI",sans-serif`; g.fillStyle = over?.k === s.k ? "#fff" : "#d3f4fd"; const yy = Math.abs(x) < 0.55 ? Math.sign(y) * (R * 0.99 + fs * 1.05) : py; g.fillText(names[s.k] || s.k, px, yy - fs * 0.45); g.font = `500 ${fs * 0.78}px Saira,"Segoe UI",sans-serif`; g.fillStyle = "#9cc3d1"; g.fillText(s.n + (s.n === 1 ? " piece" : " pieces"), px, yy + fs * 0.55); s.box = [px, yy, fs * 6, fs * 1.4, g.textAlign]; }
  }
  function at(ev) {
    const r = cv.getBoundingClientRect(), x = ev.clientX - r.left - W / 2, y = ev.clientY - r.top - H / 2, d = Math.hypot(x, y), R = rad(); if (small) return null;
    for (const s of segs) if (s.box) { const [a, b, w, h, al] = s.box, l = al === "left" ? a : al === "right" ? a - w : a - w / 2; if (x >= l && x <= l + w && Math.abs(y - b) < h) return s; }
    if (d < R * 0.87 || d > R * 1.03) return null; let a = Math.atan2(y, x); if (a < -Math.PI / 2) a += T; return segs.find((s) => s.i && a >= s.a && a < s.b) || null;
  }
  cv.addEventListener("pointermove", (e) => { over = at(e); cv.style.cursor = over ? "pointer" : "default"; cv.title = over?.i ? over.i.title : ""; });
  cv.addEventListener("pointerleave", () => (over = null));
  cv.addEventListener("click", (e) => { const s = at(e); if (s?.i) onPick(s.i); else if (s?.k) onGroup(s.k); });
  function loop(now) {
    const dt = Math.min(0.05, (now - last) / 1000 || 0); last = now; if (!document.hidden && cv.offsetParent) { t += calm ? 0 : dt; const to = mood === "speaking" ? 0.55 + 0.45 * Math.abs(Math.sin(t * 5.3) * Math.sin(t * 2.1)) : mood === "listening" ? 0.35 : mood === "thinking" ? 0.2 : 0.08; lvl += (to - lvl) * 0.12; paint(); }
    requestAnimationFrame(loop);
  }
  const ro = new ResizeObserver(size); ro.observe(cv.parentElement); size(); requestAnimationFrame(loop);
  return { set, size, mood: (m) => (mood = m), fire: (ids) => (hit = ids?.length ? new Set(ids) : null), pick: (id) => (sel = id || null), move(box, s) { ro.disconnect(); box.append(cv); small = s; ro.observe(box); size(); } };
};
