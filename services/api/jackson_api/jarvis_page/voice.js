// Jarvis's ears and voice (ADR-262). Ears: the browser's own speech recognition, free.
// Voice: the browser's voice, or ElevenLabs through Jackson when it is set up and picked.
// While Jarvis talks, only "stop" is listened to, so he never answers himself.
"use strict";

window.JarvisVoice = function ({ onHeard, onState, fetchAudio, onLevel = null }) {
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null, on = false, talking = false, deafUntil = 0, audio = null, turn = 0, premium = false;
  const state = (s, why) => onState(s, why);
  // How loud it is right now, for the picture only. The sound is measured here and goes nowhere.
  let ears = null, ctx = null, mic = null;
  function meter(stream) {
    ctx ||= new AudioContext(); ctx.resume?.();
    const src = ctx.createMediaStreamSource(stream), an = ctx.createAnalyser(), d = new Float32Array(512); an.fftSize = 512; src.connect(an); let go = true;
    const tick = () => { if (!go) return; an.getFloatTimeDomainData(d); let q = 0; for (const x of d) q += x * x; onLevel(Math.min(1, Math.sqrt(q / d.length) * 7)); requestAnimationFrame(tick); }; tick();
    return () => { go = false; src.disconnect(); onLevel(null); };
  }
  async function hear(yes) {
    if (!onLevel) return;
    if (!yes) { ears?.(); ears = null; mic?.getTracks().forEach((t) => t.stop()); mic = null; return; }
    if (mic) return;
    try { mic = await navigator.mediaDevices.getUserMedia({ audio: true }); if (!on) { hear(false); return; } if (!talking) ears = meter(mic); } catch (_) { mic = null; }
  }
  const rest = () => { if (mic && !ears && !talking) ears = meter(mic); state(on ? "listening" : "idle"); };

  function start() {
    if (!Rec) { state("idle", "This browser can't listen. Use Chrome on your computer."); return; }
    if (on) return;
    on = true; listen(); hear(true);
  }
  function listen() {
    if (!on || rec) return;
    const r = new Rec(); rec = r;
    r.lang = "en-US"; r.continuous = true; r.interimResults = false; r.maxAlternatives = 1;
    r.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i += 1) {
        if (!e.results[i].isFinal) continue;
        const alt = e.results[i][0], t = alt.transcript.trim();
        if (!t) continue;
        if (talking || Date.now() < deafUntil) {
          if (/^(jarvis,? )?(stop|quiet|enough|shut up)\b/i.test(t)) hush();
          continue;
        }
        onHeard(t, { spoken: true, confidence: alt.confidence || null });
      }
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        on = false; state("idle", "The mic is blocked. Allow it for this page in the address bar.");
      } else if (e.error === "audio-capture") { on = false; state("idle", "I can't find a mic."); }
    };
    r.onend = () => { rec = null; if (on) setTimeout(listen, 250); };  // Chrome ends it every minute or so
    try { r.start(); rest(); } catch (_) { rec = null; setTimeout(listen, 800); }
  }
  function stop() { on = false; hear(false); if (rec) { try { rec.abort(); } catch (_) { /* gone */ } } rec = null; rest(); }

  function hush() {
    turn += 1; talking = false; onLevel?.(null);
    try { window.speechSynthesis?.cancel(); } catch (_) { /* none */ }
    if (audio) { audio.pause(); URL.revokeObjectURL(audio.src); audio = null; }
    rest();
  }
  function pick() {
    const vs = window.speechSynthesis.getVoices();
    return vs.find((v) => /(ryan|thomas).*natural/i.test(v.name))
      || vs.find((v) => /en-GB/.test(v.lang) && /male|ryan|george|daniel/i.test(v.name))
      || vs.find((v) => /en-GB/.test(v.lang)) || vs.find((v) => /^en/.test(v.lang)) || null;
  }
  const free = (text) => new Promise((ok) => {
    if (!window.speechSynthesis) { ok(); return; }
    const u = new SpeechSynthesisUtterance(text); u.voice = pick(); u.rate = 1.04;
    if (onLevel) { onLevel(0.4); u.onboundary = () => { onLevel(0.95); setTimeout(() => talking && onLevel(0.3), 110); }; }
    u.onend = u.onerror = ok;
    window.speechSynthesis.cancel(); window.speechSynthesis.speak(u);
    setTimeout(ok, 2500 + text.length * 95);  // some browsers never say when they're done
  });
  // Jackson speaks at most 320 characters a call, so a long reading goes in parts: every word is
  // said, and an okay only ever follows the whole thing.
  function parts(text) {
    const out = [];
    for (const s of text.match(/[^.!?]+[.!?]*\s*/g) || [text]) {
      if (out.length && (out[out.length - 1] + s).trim().length <= 300) out[out.length - 1] += s;
      else out.push(s);
    }
    return out.flatMap((p) => (p.trim().length <= 300 ? [p.trim()] : p.trim().match(/.{1,300}(?:\s|$)|.{1,300}/g).map((x) => x.trim()))).filter(Boolean);
  }
  async function paid(blob) {
    const url = URL.createObjectURL(await blob); let quiet = null;
    await new Promise((ok, no) => {
      audio = new Audio(url); audio.onended = ok; audio.onerror = () => no(new Error("no sound"));
      audio.play().then(() => { if (onLevel && audio?.captureStream) { try { quiet = meter(audio.captureStream()); } catch (_) { /* moves on its own */ } } }).catch(no);
    }).finally(() => { quiet?.(); URL.revokeObjectURL(url); audio = null; });
  }
  async function say(text) {
    hush();
    if (!text) return;
    const mine = turn; talking = true; ears?.(); ears = null; state("speaking");
    try {
      if (premium) {
        const ps = parts(text);
        let next = fetchAudio(ps[0]), i = 0;
        try {
          for (; i < ps.length && mine === turn; i += 1) {
            const now = next; next = i + 1 < ps.length ? fetchAudio(ps[i + 1]) : null; next?.catch(() => {});
            await paid(now);
          }
        } catch (e) {
          if (mine === turn) { state("speaking", "Premium voice didn't answer, so this is the free one."); await free(ps.slice(i).join(" ")); }
        }
      } else await free(text);
    } finally {
      if (mine === turn) { talking = false; onLevel?.(null); deafUntil = Date.now() + 350; rest(); }
    }
  }
  return { start, stop, say, hush, toggle: () => (on ? stop() : start()), get on() { return on; },
    get can() { return !!Rec; }, usePremium: (v) => { premium = v; } };
};
