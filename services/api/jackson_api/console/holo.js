// ADR-254: talk to Jackson. A holographic Jackson stands up over the Command board, listens
// (browser speech recognition, free), answers from POST /jarvis/ask (read-only; Claude + real rows, ADR-256)
// and speaks the answer while his mouth and voice ring move with it.
// Voice: the browser's own built-in voice by default ($0). ElevenLabs is offered only when
// GET /jarvis/voice says it is already set up in Railway, and stays off until Steady ticks it.
// Jackson only reads and suggests here: a proposed command is shown, never sent.
// The figure is drawn from simple shapes (an original design), not taken from any image.
(function () {
  const TAU = Math.PI * 2;
  const CYAN = "#5ee7ff";
  const BYE = /\b(bye|goodbye|stop listening|that'?s all|that is all|never ?mind)\b/i;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  window.gxHolo = function (host, opts) {
    const onFocus = (opts && opts.onFocus) || (() => {});
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let open = false, loop = false, rec = null, mode = "idle", amp = 0, ampGoal = 0;
    let raf = 0, alive = true, speakTimer = 0, audio = null, actx = null, analyser = null;
    let voiceChecked = false, eleven = false, busy = false, token = 0;
    const turns = []; // ADR-256: the last few turns, so Jackson can follow the conversation

    // ---- DOM ------------------------------------------------------------------------
    const wrap = el("div", "gx-holo");
    wrap.hidden = true;
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-label", "Talk to Jackson");
    const inner = el("div", "gx-holo-in");
    const fig = el("div", "gx-holo-fig");
    const cv = el("canvas", "gx-holo-cv");
    cv.setAttribute("aria-hidden", "true");
    fig.appendChild(cv);
    const stateLine = el("div", "gx-holo-state", "Ready");
    stateLine.setAttribute("aria-live", "polite");
    fig.appendChild(stateLine);
    inner.appendChild(fig);

    const talk = el("div", "gx-holo-talk");
    const head = el("div", "gx-ph");
    head.appendChild(el("span", null, "JACKSON · LIVE"));
    head.appendChild(el("span", "gx-dim", "answers from your real data"));
    const x = el("button", "gx-x", "×"); x.type = "button"; x.setAttribute("aria-label", "Close");
    x.addEventListener("click", () => close());
    head.appendChild(x);
    talk.appendChild(head);
    const log = el("div", "gx-holo-log");
    log.setAttribute("aria-live", "polite");
    log.appendChild(el("p", "gx-dim", "Ask about any leg, agent or key. Try: \"what's marketing doing?\", "
      + "\"which keys are missing?\", \"what's waiting on me?\""));
    talk.appendChild(log);
    const row = el("form", "gx-holo-row");
    const input = el("input");
    input.id = "gx-holo-q"; input.autocomplete = "off"; input.maxLength = 500;
    input.placeholder = "Type or tap Talk";
    input.setAttribute("aria-label", "Message to Jackson");
    row.appendChild(input);
    let micBtn = null;
    if (Rec) {
      micBtn = el("button", "gx-btn", "Talk"); micBtn.type = "button"; micBtn.id = "gx-holo-mic";
      micBtn.addEventListener("click", () => (mode === "listening" ? stopListening(true) : startLoop()));
      row.appendChild(micBtn);
    }
    const send = el("button", "gx-btn hot", "Send"); send.type = "submit"; send.id = "gx-holo-send";
    row.appendChild(send);
    row.addEventListener("submit", (e) => {
      e.preventDefault();
      const t = input.value.trim();
      if (!t) return;
      input.value = "";
      ask(t);
    });
    talk.appendChild(row);
    const voiceLine = el("div", "gx-holo-voice");
    voiceLine.appendChild(el("span", null, "Voice: your browser's built-in voice (free)."));
    talk.appendChild(voiceLine);
    inner.appendChild(talk);
    wrap.appendChild(inner);
    wrap.addEventListener("click", (e) => { if (e.target === wrap) close(); });
    document.addEventListener("keydown", (e) => { if (open && e.key === "Escape") close(); });
    (document.body || host).appendChild(wrap);

    function setMode(m, text) {
      mode = m;
      wrap.dataset.mode = m;
      stateLine.textContent = text || { idle: "Ready", listening: "Listening", thinking: "Thinking",
        speaking: "Speaking" }[m];
      if (micBtn) micBtn.textContent = m === "listening" ? "Stop" : "Talk";
    }

    async function checkVoice() {
      if (voiceChecked) return;
      voiceChecked = true;
      let v = null;
      try { v = await api("/jarvis/voice"); } catch (e) { return; }
      if (!v || v.mode !== "LIVE") return;
      const lab = el("label", "gx-holo-eleven");
      const box = el("input"); box.type = "checkbox"; box.id = "gx-holo-eleven";
      box.addEventListener("change", () => { eleven = box.checked; });
      lab.appendChild(box);
      lab.appendChild(document.createTextNode(" Use the ElevenLabs voice (uses your ElevenLabs "
        + "credits on every reply)"));
      voiceLine.appendChild(lab);
    }

    function bubble(who, text, items) {
      const b = el("div", who === "me" ? "gx-hq" : "gx-ha");
      b.appendChild(el("b", null, who === "me" ? "You" : "Jackson"));
      b.appendChild(el("p", null, text));
      if (items && items.length) {
        const ul = el("ul");
        items.slice(0, 12).forEach((it) => ul.appendChild(el("li", null,
          typeof it === "string" ? it : (it.title || it.label || it.name || ""))));
        b.appendChild(ul);
      }
      const hint = log.querySelector("p.gx-dim");
      if (hint) hint.remove();
      log.appendChild(b);
      while (log.children.length > 8) log.removeChild(log.firstChild);
      log.scrollTop = log.scrollHeight;
      return b;
    }

    // ---- asking ---------------------------------------------------------------------
    async function ask(text) {
      if (!open) show();
      if (BYE.test(text)) {
        loop = false;
        bubble("me", text);
        bubble("jackson", "Okay. Tap Talk when you need me.");
        say("Okay. Tap Talk when you need me.");
        return;
      }
      if (busy) return;
      busy = true;
      stopSpeaking();
      bubble("me", text);
      setMode("thinking");
      let r;
      try {
        r = await api("/jarvis/ask", { method: "POST",
          body: JSON.stringify({ text, history: turns.slice(-6) }) });
      } catch (e) {
        busy = false;
        bubble("jackson", `I couldn't reach my data just now (${e.message}).`);
        setMode("idle", "Offline");
        loop = false;
        return;
      }
      busy = false;
      turns.push({ who: "me", text: text.slice(0, 1000) });
      if (r.answer) turns.push({ who: "jackson", text: String(r.answer).slice(0, 1000) });
      while (turns.length > 12) turns.shift();
      const b = bubble("jackson", r.answer || "I don't have an answer for that.", r.items || []);
      if (r.propose) {
        b.appendChild(el("p", "gx-dim", r.propose.action === "scan"
          ? "I can run that scan from the CEO tab. Paid searches in it still wait for your yes."
          : "You can send this as a command from the CEO tab. It goes through approvals."));
      }
      try { onFocus(r.focus); } catch (e) { /* the board ignores what it can't show */ }
      say(r.answer || "");
    }

    // ---- speaking -------------------------------------------------------------------
    function stopSpeaking() {
      token += 1;
      clearTimeout(speakTimer);
      try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) { /* none */ }
      if (audio) { try { audio.pause(); } catch (e) { /* none */ } audio = null; }
      analyser = null;
      ampGoal = 0;
    }

    function done(my) {
      if (my !== token) return;
      clearTimeout(speakTimer);
      analyser = null; ampGoal = 0;
      if (!open) return;
      setMode("idle");
      if (loop && Rec) setTimeout(() => { if (open && loop && mode === "idle") listen(); }, 350);
    }

    function pickVoice() {
      const vs = speechSynthesis.getVoices();
      const en = vs.filter((v) => /^en(-|_|$)/i.test(v.lang));
      return en.find((v) => /(Guy|Davis|Andrew|Christopher|Mark|David|Daniel|Alex|UK English Male)/i.test(v.name))
        || en.find((v) => /en-US/i.test(v.lang)) || en[0] || null;
    }

    async function say(text) {
      stopSpeaking();
      const my = token;
      if (!text) { done(my); return; }
      setMode("speaking");
      // safety net: some browsers never say when they're done
      speakTimer = setTimeout(() => done(my), Math.max(2500, text.length * 85));
      if (eleven) {
        try {
          const r = await fetch(`/tenants/${encodeURIComponent(state.tenant)}/jarvis/speak`, {
            method: "POST",
            headers: { Authorization: `Bearer ${await bearer()}`, "Content-Type": "application/json" },
            body: JSON.stringify({ text: text.slice(0, 320) }),
          });
          if (!r.ok) throw new Error(String(r.status));
          if (my !== token) return;
          audio = new Audio(URL.createObjectURL(await r.blob()));
          try {
            actx = actx || new (window.AudioContext || window.webkitAudioContext)();
            const src = actx.createMediaElementSource(audio);
            analyser = actx.createAnalyser(); analyser.fftSize = 256;
            src.connect(analyser); analyser.connect(actx.destination);
          } catch (e) { analyser = null; }
          audio.addEventListener("ended", () => done(my));
          clearTimeout(speakTimer);
          speakTimer = setTimeout(() => done(my), 30000);
          await audio.play();
          return;
        } catch (e) {
          if (my !== token) return;
          window.toast44 && window.toast44("ElevenLabs voice didn't play, using the browser voice.", "err");
        }
      }
      if (window.speechSynthesis && window.SpeechSynthesisUtterance) {
        try {
          const u = new SpeechSynthesisUtterance(text);
          const v = pickVoice();
          if (v) u.voice = v;
          u.rate = 1.02; u.pitch = 0.9;
          u.onboundary = () => { amp = Math.min(1, amp + 0.5); };
          u.onend = () => done(my);
          u.onerror = () => done(my);
          speechSynthesis.speak(u);
          return;
        } catch (e) { /* fall through to a silent mouth */ }
      }
      clearTimeout(speakTimer);
      speakTimer = setTimeout(() => done(my), Math.max(1500, text.length * 55));
    }

    // ---- listening ------------------------------------------------------------------
    function startLoop() {
      loop = true;
      stopSpeaking();
      listen();
    }

    function stopListening(user) {
      if (user) loop = false;
      if (rec) { try { rec.abort(); } catch (e) { /* none */ } rec = null; }
      if (mode === "listening") setMode("idle");
    }

    function listen() {
      if (!Rec || !open) return;
      if (rec) { try { rec.abort(); } catch (e) { /* none */ } }
      let heard = "";
      const r = new Rec();
      rec = r;
      r.lang = "en-US"; r.interimResults = true; r.continuous = false;
      r.onresult = (e) => {
        let interim = "";
        for (let i = e.resultIndex; i < e.results.length; i += 1) {
          if (e.results[i].isFinal) heard += e.results[i][0].transcript;
          else interim += e.results[i][0].transcript;
        }
        stateLine.textContent = `Listening · ${(heard + interim).trim()}`;
      };
      r.onerror = (e) => {
        if (e.error === "not-allowed" || e.error === "service-not-allowed") {
          loop = false;
          bubble("jackson", "Your browser blocked the microphone. You can type to me instead.");
        }
      };
      r.onend = () => {
        if (rec !== r) return;
        rec = null;
        const t = heard.trim();
        if (t) { ask(t); return; }
        if (mode === "listening") {
          loop = false;
          setMode("idle", "Didn't catch that. Tap Talk.");
        }
      };
      setMode("listening");
      try { r.start(); } catch (e) { loop = false; setMode("idle", "The microphone didn't start. Type instead."); }
    }

    // ---- the hologram -----------------------------------------------------------------
    // An original holographic bust built from contour rings and points.
    const rings = [];   // arrays of 3D points, drawn as lines
    const dots = [];    // loose points
    (function shape() {
      // head: an ellipsoid with a narrower jaw
      for (let i = 1; i < 22; i += 1) {
        const lat = -Math.PI / 2 + (i / 22) * Math.PI;
        const y = Math.sin(lat) * 0.62;
        let r = Math.cos(lat);
        if (lat < 0) r *= 1 - 0.3 * Math.pow(-Math.sin(lat), 1.6);
        const ring = [];
        for (let k = 0; k <= 48; k += 1) {
          const a = (k / 48) * TAU;
          ring.push({ x: Math.cos(a) * r * 0.46, y: 0.58 + y, z: Math.sin(a) * r * 0.5 });
        }
        rings.push({ pts: ring, w: 1 });
      }
      // neck
      for (let i = 0; i < 4; i += 1) {
        const ring = [];
        for (let k = 0; k <= 32; k += 1) {
          const a = (k / 32) * TAU;
          ring.push({ x: Math.cos(a) * 0.19, y: -0.12 + i * 0.07, z: Math.sin(a) * 0.2 });
        }
        rings.push({ pts: ring, w: 0.7 });
      }
      // shoulders and chest: superellipse sections widening downwards
      for (let i = 0; i < 8; i += 1) {
        const t = i / 7, y = -0.18 - t * 0.62;
        const rx = 0.3 + Math.pow(Math.min(1, t * 2.2), 0.6) * 0.72, rz = 0.24 + t * 0.12;
        const ring = [];
        for (let k = 0; k <= 56; k += 1) {
          const a = (k / 56) * TAU, c = Math.cos(a), s = Math.sin(a);
          ring.push({ x: Math.sign(c) * Math.pow(Math.abs(c), 0.6) * rx, y,
            z: Math.sign(s) * Math.pow(Math.abs(s), 0.8) * rz });
        }
        rings.push({ pts: ring, w: 0.8 });
      }
      for (let i = 0; i < 520; i += 1) {
        const a = Math.random() * TAU, lat = (Math.random() - 0.5) * Math.PI;
        const r = Math.cos(lat) * (lat < 0 ? 1 - 0.3 * Math.pow(-Math.sin(lat), 1.6) : 1);
        dots.push({ x: Math.cos(a) * r * 0.47, y: 0.58 + Math.sin(lat) * 0.63, z: Math.sin(a) * r * 0.51,
          tw: Math.random() * TAU });
      }
    })();

    const ctx = cv.getContext("2d");
    let W = 0, H = 0, last = performance.now();
    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = cv.clientWidth; H = cv.clientHeight;
      if (!W || !H) return;
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    const ro = new ResizeObserver(() => { resize(); if (still) draw(performance.now()); });
    ro.observe(cv);

    let yaw = 0;
    function proj(p, S, cx, cy, out) {
      const c = Math.cos(yaw), s = Math.sin(yaw);
      const x = p.x * c + p.z * s, z = -p.x * s + p.z * c;
      const f = 3 / (3 - z * 0.6);
      out.x = cx + x * S * f; out.y = cy - p.y * S * f; out.z = z;
      return out;
    }

    function draw(now) {
      const dt = Math.min(0.05, (now - last) / 1000); last = now;
      if (!W) return;
      // mouth: from the real audio when ElevenLabs plays, else a talking rhythm
      if (analyser) {
        const buf = new Uint8Array(analyser.frequencyBinCount);
        analyser.getByteFrequencyData(buf);
        let sum = 0; for (let i = 2; i < 40; i += 1) sum += buf[i];
        ampGoal = Math.min(1, sum / (38 * 150));
      } else if (mode === "speaking") {
        ampGoal = 0.3 + 0.35 * Math.abs(Math.sin(now / 95)) * (0.6 + 0.4 * Math.sin(now / 310));
      } else ampGoal = 0;
      amp += (ampGoal - amp) * (1 - Math.exp(-dt * 18));
      yaw = still ? 0.25 : Math.sin(now / 2500) * 0.45 + (mode === "listening" ? 0.08 * Math.sin(now / 400) : 0);

      ctx.clearRect(0, 0, W, H);
      const S = Math.min(W * 0.42, H * 0.36);
      const cx = W / 2, cy = H * 0.52;
      const flick = still ? 1 : 0.88 + 0.12 * Math.sin(now / 37) * Math.sin(now / 113);
      const col = (a) => `rgba(94,231,255,${a * flick})`;
      ctx.globalCompositeOperation = "lighter";

      // projector base and its light cone
      const by = cy + S * 1.0;
      const cone = ctx.createLinearGradient(0, by, 0, cy - S * 0.4);
      cone.addColorStop(0, col(0.22)); cone.addColorStop(1, col(0));
      ctx.fillStyle = cone;
      ctx.beginPath(); ctx.moveTo(cx - S * 0.5, by); ctx.lineTo(cx - S * 1.2, cy - S * 0.4);
      ctx.lineTo(cx + S * 1.2, cy - S * 0.4); ctx.lineTo(cx + S * 0.5, by); ctx.fill();
      for (let i = 0; i < 3; i += 1) {
        ctx.strokeStyle = col(0.5 - i * 0.13); ctx.lineWidth = i ? 1 : 2;
        ctx.beginPath(); ctx.ellipse(cx, by + i * 6, S * (0.55 + i * 0.18), S * (0.08 + i * 0.03), 0, 0, TAU); ctx.stroke();
      }
      // voice ring: grows with the voice while he talks, slow pulse while he listens
      const vr = mode === "speaking" ? amp : mode === "listening" ? 0.25 + 0.15 * Math.sin(now / 250) : 0;
      if (vr > 0.01) {
        ctx.strokeStyle = col(0.35 + vr * 0.5); ctx.lineWidth = 2;
        const n = 64;
        ctx.beginPath();
        for (let k = 0; k <= n; k += 1) {
          const a = (k / n) * TAU;
          const rr = S * (0.72 + vr * 0.12 * (0.5 + 0.5 * Math.sin(a * 6 + now / 120)));
          const px = cx + Math.cos(a) * rr, py = by + Math.sin(a) * rr * 0.16;
          if (k) ctx.lineTo(px, py); else ctx.moveTo(px, py);
        }
        ctx.stroke();
      }

      // body and head contours, front brighter than back
      const P = { x: 0, y: 0, z: 0 };
      const scan = still ? 0.2 : ((now / 2600) % 1) * 2.2 - 0.9;
      rings.forEach((rg) => {
        for (let k = 1; k < rg.pts.length; k += 1) {
          const a = rg.pts[k - 1], b = rg.pts[k];
          proj(a, S, cx, cy, P); const ax = P.x, ay = P.y, az = P.z;
          proj(b, S, cx, cy, P);
          const front = (az + P.z) / 2;
          let al = front > 0 ? 0.42 : 0.1;
          if (Math.abs(a.y - scan) < 0.05) al += 0.4;
          ctx.strokeStyle = col(al * rg.w); ctx.lineWidth = front > 0 ? 1.1 : 0.7;
          ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(P.x, P.y); ctx.stroke();
        }
      });
      dots.forEach((d) => {
        proj(d, S, cx, cy, P);
        if (P.z < -0.1) return;
        const a = 0.25 + 0.35 * (still ? 0.5 : 0.5 + 0.5 * Math.sin(now / 500 + d.tw));
        ctx.fillStyle = col(a); ctx.fillRect(P.x, P.y, 1.4, 1.4);
      });

      // face: eyes, brow, nose, mouth (mouth opens with the voice)
      const fz = 0.5;
      const face = (fx, fy) => proj({ x: fx, y: fy, z: fz * Math.sqrt(Math.max(0, 1 - (fx / 0.46) ** 2 - ((fy - 0.58) / 0.62) ** 2)) }, S, cx, cy, { x: 0, y: 0, z: 0 });
      const blink = still || (now % 4200) > 140 ? 1 : 0.15;
      [-0.16, 0.16].forEach((ex) => {
        const e = face(ex, 0.66);
        const g = ctx.createRadialGradient(e.x, e.y, 0, e.x, e.y, S * 0.11);
        g.addColorStop(0, "rgba(255,255,255,0.95)"); g.addColorStop(0.25, col(0.8)); g.addColorStop(1, col(0));
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.ellipse(e.x, e.y, S * 0.11, S * 0.11 * blink, 0, 0, TAU); ctx.fill();
        ctx.strokeStyle = col(0.6); ctx.lineWidth = 1.2;
        const b0 = face(ex - 0.08, 0.76), b1 = face(ex + 0.08, 0.77);
        ctx.beginPath(); ctx.moveTo(b0.x, b0.y); ctx.lineTo(b1.x, b1.y); ctx.stroke();
      });
      ctx.strokeStyle = col(0.55); ctx.lineWidth = 1.2;
      const n0 = face(0, 0.62), n1 = face(0.01, 0.48), n2 = face(0.05, 0.45);
      ctx.beginPath(); ctx.moveTo(n0.x, n0.y); ctx.lineTo(n1.x, n1.y); ctx.lineTo(n2.x, n2.y); ctx.stroke();
      const gap = amp * 0.09;
      const mL = face(-0.12, 0.35), mR = face(0.12, 0.35), mT = face(0, 0.36 + gap * 0.2), mB = face(0, 0.34 - gap);
      ctx.strokeStyle = col(0.85); ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(mL.x, mL.y); ctx.quadraticCurveTo(mT.x, mT.y - 2, mR.x, mR.y); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(mL.x, mL.y); ctx.quadraticCurveTo(mB.x, mB.y + gap * S * 0.6, mR.x, mR.y); ctx.stroke();
      if (gap > 0.01) {
        ctx.fillStyle = col(0.18 + amp * 0.3);
        ctx.beginPath(); ctx.moveTo(mL.x, mL.y); ctx.quadraticCurveTo(mT.x, mT.y - 2, mR.x, mR.y);
        ctx.quadraticCurveTo(mB.x, mB.y + gap * S * 0.6, mL.x, mL.y); ctx.fill();
      }

      // horizontal scan lines across the figure (decoration)
      ctx.globalCompositeOperation = "source-over";
      ctx.fillStyle = "rgba(4,11,22,0.18)";
      for (let y = 0; y < H; y += 3) ctx.fillRect(0, y, W, 1);
    }

    function frame(now) {
      if (!alive) return;
      raf = requestAnimationFrame(frame);
      if (!open || document.hidden) return;
      draw(now);
    }

    function show() {
      if (open) return;
      open = true;
      wrap.hidden = false;
      document.body.classList.add("gx-holo-on");
      resize();
      setMode("idle");
      checkVoice();
      if (still) draw(performance.now());
      else { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); }
    }

    function close() {
      loop = false;
      stopListening(true);
      stopSpeaking();
      open = false;
      wrap.hidden = true;
      document.body.classList.remove("gx-holo-on");
      cancelAnimationFrame(raf);
    }

    window.__gxHolo = { get open() { return open; }, get mode() { return mode; } };

    return {
      open(listenNow) {
        show();
        if (listenNow && Rec) startLoop();
        else setTimeout(() => input.focus(), 50);
      },
      ask,
      close,
      stop() { close(); alive = false; ro.disconnect(); wrap.remove(); },
    };
  };
})();
