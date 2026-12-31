// Jarvis's ears and voice (ADR-262). Ears: the browser's own speech recognition, free.
// Voice: the browser's voice, or ElevenLabs through Jackson when it is set up and picked.
// While Jarvis talks, only "stop" is listened to, so he never answers himself.
"use strict";

window.JarvisVoice = function ({ onHeard, onState, fetchAudio }) {
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null, on = false, talking = false, deafUntil = 0, audio = null, turn = 0, premium = false;
  const state = (s, why) => onState(s, why);
  const rest = () => state(on ? "listening" : "idle");

  function start() {
    if (!Rec) { state("idle", "This browser can't listen. Use Chrome on your computer."); return; }
    if (on) return;
    on = true; listen();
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
  function stop() { on = false; if (rec) { try { rec.abort(); } catch (_) { /* gone */ } } rec = null; rest(); }

  function hush() {
    turn += 1; talking = false;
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
    u.onend = u.onerror = ok;
    window.speechSynthesis.cancel(); window.speechSynthesis.speak(u);
    setTimeout(ok, 2500 + text.length * 95);  // some browsers never say when they're done
  });
  async function paid(text) {
    const url = URL.createObjectURL(await fetchAudio(text));
    await new Promise((ok, no) => {
      audio = new Audio(url); audio.onended = ok; audio.onerror = () => no(new Error("no sound"));
      audio.play().catch(no);
    }).finally(() => { URL.revokeObjectURL(url); audio = null; });
  }
  async function say(text) {
    hush();
    if (!text) return;
    const mine = turn; talking = true; state("speaking");
    try {
      if (premium) {
        try { await paid(text); }
        catch (e) { if (mine === turn) { state("speaking", "Premium voice didn't answer, so this is the free one."); await free(text); } }
      } else await free(text);
    } finally {
      if (mine === turn) { talking = false; deafUntil = Date.now() + 350; rest(); }
    }
  }
  return { start, stop, say, hush, toggle: () => (on ? stop() : start()), get on() { return on; },
    get can() { return !!Rec; }, usePremium: (v) => { premium = v; } };
};
