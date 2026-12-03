// Jarvis, built into the City (ADR-073). Steady types or speaks; Jackson answers here from
// real rows, and the camera flies to what he's talking about. Jarvis only reads and
// proposes: "Ask" never changes anything; "Send" is Steady's own command, which goes through
// planning, policy and approvals like every command. Voice input uses the browser's speech
// recognition; spoken replies use ElevenLabs only when Steady turns voice on.
import { useEffect, useRef, useState } from "react";

import { api, post, postAudio } from "../lib/api";
import { crumbs, goTo } from "../lib/nav";
import { ask as ask44 } from "../lib/ask";
import { useCity, type Focus } from "../lib/store";

interface Answer {
  answer: string; items: string[]; read_only: boolean;
  focus: { kind: string; id?: string; key?: string; line?: string | null } | null;
  propose?: { action: "scan" | "command"; label: string; text?: string };
}

const VOICE_KEY = "jarvis-voice";

function flyTo(f: Answer["focus"]) {
  if (!f) return;
  const st = useCity.getState();
  const depts = st.snapshot?.departments ?? [];
  let to: Focus = null;
  if (f.kind === "ceo") to = { kind: "ceo" };
  else if (f.kind === "board") to = { kind: "board" };
  else if (f.kind === "company" && f.id && (st.snapshot?.companies ?? []).some((c) => c.id === f.id)) {
    to = { kind: "company", id: f.id };
  } else if (f.kind === "department" || f.kind === "company") {
    const key = f.kind === "department" ? f.key : f.line;
    const d = depts.find((x) => x.key === key);
    to = d ? { kind: "building", id: d.id } : { kind: "ceo" };
  }
  if (to) st.setFocus(to);
}

type Recognition = { start(): void; stop(): void; lang: string; interimResults: boolean;
  onresult: ((e: { results: { 0: { transcript: string } }[] }) => void) | null;
  onend: (() => void) | null; onerror: (() => void) | null };

function recognizer(): Recognition | null {
  const w = window as unknown as Record<string, new () => Recognition>;
  const C = w.SpeechRecognition || w.webkitSpeechRecognition;
  return C ? new C() : null;
}

export function JarvisPanel() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [ans, setAns] = useState<Answer | null>(null);
  const [listening, setListening] = useState(false);
  const [voice, setVoice] = useState(() => {
    try { return localStorage.getItem(VOICE_KEY) === "on"; } catch { return false; }
  });
  const rec = useRef<Recognition | null>(null);
  const { open } = useCity((s) => s.jarvis);
  const setJarvis = useCity((s) => s.setJarvis);
  const perf = useCity((s) => s.perf);
  const setPerf = useCity((s) => s.setPerf);
  const input = useRef<HTMLInputElement>(null);
  const [voiceLine, setVoiceLine] = useState<{ mode: string; line: string } | null>(null);
  useEffect(() => { // ADR-135: a clear voice status line
    if (!open) return;
    api<{ mode: string; line: string }>("/jarvis/voice").then(setVoiceLine).catch(() => undefined);
  }, [open]);
  useEffect(() => {  // ADR-103: the orb's state follows what is really happening
    setJarvis({ state: listening ? "listening" : busy ? "thinking"
      : useCity.getState().jarvis.state === "speaking" ? "speaking" : "idle" });
  }, [listening, busy, setJarvis]);
  useEffect(() => { if (open) input.current?.focus(); }, [open]);

  async function speak(say: string) {
    if (!voice) return;
    try {
      const blob = await postAudio("/jarvis/speak", { text: say });
      const audio = new Audio(URL.createObjectURL(blob));
      let raf = 0;
      try {  // the orb pulses with the voice's real loudness
        const ctx = new AudioContext();
        const an = ctx.createAnalyser(); an.fftSize = 256;
        ctx.createMediaElementSource(audio).connect(an); an.connect(ctx.destination);
        const buf = new Uint8Array(an.frequencyBinCount);
        const tick = () => {
          an.getByteTimeDomainData(buf);
          let peak = 0;
          for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
          setJarvis({ level: peak / 128 });
          raf = requestAnimationFrame(tick);
        };
        tick();
      } catch { /* no Web Audio: a steady pulse */ }
      setJarvis({ state: "speaking" });
      audio.onended = () => { cancelAnimationFrame(raf); setJarvis({ state: "idle", level: 0 }); };
      audio.play().catch(() => setJarvis({ state: "idle", level: 0 }));
    } catch (e) { setMsg(`Voice off: ${(e as Error).message}`); }
  }

  async function ask(q: string) {
    const t = q.trim();
    if (!t || busy) return;
    if (/^(please )?(take me to|go to|fly to|zoom to|go back to|follow)\b/i.test(t)) {  // ADR-112
      const st = useCity.getState();
      const to = goTo(t, st.snapshot);
      if (to === undefined) { setMsg("I couldn't find that in the City."); return; }
      st.setFocus(to);
      const c = crumbs(to, st.snapshot);
      setMsg(`Taking you to ${c[c.length - 1]!.label}.`); setText("");
      return;
    }
    setBusy(true); setMsg("");
    try {
      const a = await post<Answer>("/jarvis/ask", { text: t });
      setAns(a); flyTo(a.focus); void speak(a.answer);
    } catch (err) { setMsg(`Jarvis couldn't answer: ${(err as Error).message}`); }
    setBusy(false);
  }

  async function send(objective: string) {
    const t = objective.trim();
    if (!t || busy) return;
    setBusy(true); setMsg("");
    try {
      await post("/commands", { type: "PLAN", objective: t, route: true,
        idempotency_key: `city-${Date.now()}-${t.length}` });
      setText(""); setMsg("Sent to Jaxon.");
    } catch (err) { setMsg(`Not sent: ${(err as Error).message}`); }
    setBusy(false);
  }

  async function act(p: NonNullable<Answer["propose"]>) {
    if (p.action === "command") return send(p.text || text);
    setBusy(true);
    try {
      await post("/ideas/scan", { web_search: true });
      setMsg("Scan started. Any paid search waits for your approval.");
    } catch (err) { setMsg(`Not started: ${(err as Error).message}`); }
    setBusy(false);
  }

  function talkStart() {  // push-to-talk: hold to speak, release to send
    if (listening) return;
    mic();
  }
  function talkEnd() { if (listening) rec.current?.stop(); }

  function mic() {
    if (listening) { rec.current?.stop(); return; }
    const r = recognizer();
    if (!r) { setMsg("Voice input isn't available in this browser."); return; }
    rec.current = r;
    r.lang = navigator.language || "en-US"; r.interimResults = false;
    r.onresult = (e) => {
      const said = e.results[0]?.[0].transcript ?? "";
      setText(said); void ask(said);
    };
    r.onend = () => setListening(false);
    r.onerror = () => setListening(false);
    setListening(true); r.start();
  }

  async function testVoice() { // ADR-135: one short spoken line (a few ElevenLabs characters)
    if (!(await ask44("Test Jarvis's voice?", "Jarvis says one short line. It costs a few " +
      "ElevenLabs characters.", "Speak"))) return;
    setMsg("Testing voice…");
    try {
      const blob = await postAudio("/jarvis/speak", { text: "Voice check. This is Jarvis." });
      if (!blob.size) { setMsg("Voice is MOCK: nothing was spoken"); return; }
      await new Audio(URL.createObjectURL(blob)).play().catch(() => undefined);
      setMsg("Voice works.");
    } catch (e) { setMsg(`Voice test failed: ${(e as Error).message}`); }
  }

  function toggleVoice() {
    const on = !voice;
    setVoice(on);
    try { localStorage.setItem(VOICE_KEY, on ? "on" : "off"); } catch { /* private mode */ }
  }

  if (!open) return null;
  return (
    <section className="jarvis hud-panel" id="jarvis-console" aria-label="Jarvis">
      <header className="jv-head"><span className="hud-title">JARVIS</span>
        <span className="hud-dim">reads real rows · proposes · never sends without your yes</span>
        <button type="button" className="jv-x" aria-label="Close Jarvis"
          onClick={() => setJarvis({ open: false })}>×</button></header>
      {ans && (
        <div className="jv-answer" role="status" data-jarvis="answer">
          <p>{ans.answer}</p>
          {ans.items.length > 0 && <ul>{ans.items.map((x) => <li key={x}>{x}</li>)}</ul>}
          {ans.propose && <button type="button" className="jv-act" onClick={() => act(ans.propose!)}
            disabled={busy}>{ans.propose.label}</button>}
          <small>Jarvis reads and proposes; spending, sending and publishing still need your approval.</small>
        </div>
      )}
      <form className="command-bar" onSubmit={(e) => { e.preventDefault(); void ask(text); }}
        aria-label="Ask Jarvis or command Jaxon">
        <input id="command" ref={input} value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
          placeholder="Ask Jarvis… what's waiting on me? · how is revenue? · show me CSW Trades"
          aria-label="Ask Jarvis" autoComplete="off" enterKeyHint="send" />
        <button type="button" className={`jv-mic${listening ? " on" : ""}`}
          onPointerDown={talkStart} onPointerUp={talkEnd} onPointerLeave={talkEnd}
          onKeyDown={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); mic(); } }}
          title="Hold to talk" aria-label={listening ? "Release to send" : "Hold to talk to Jarvis"}
          aria-pressed={listening}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a3 3 0 0 1 3 3v6a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zm-6 9a6 6 0 0 0 12 0M12 18v3" /></svg>
        </button>
        <button type="submit" className="ask" disabled={busy || !text.trim()}>Ask</button>
        <button type="button" className="send" disabled={busy || !text.trim()}
          onClick={() => send(text)} title="Send as a command (goes through approvals)">
          {busy ? "…" : "Send"}</button>
        <button type="button" className={`jv-voice${voice ? " on" : ""}`} onClick={toggleVoice}
          aria-pressed={voice} title="Spoken replies (ElevenLabs, capped)">{voice ? "Voice on" : "Voice off"}</button>
        <button type="button" className="jv-brain" id="brain-open"
          onClick={() => useCity.getState().setFocus({ kind: "brain" })}>Second Brain</button>
        <button type="button" className={`jv-perf${perf ? " on" : ""}`} aria-pressed={perf}
          onClick={() => setPerf(!perf)} title="Lighter effects for phones and slower devices">
          {perf ? "Performance on" : "Performance off"}</button>
        {msg && <span className="cmd-msg" role="status">{msg}</span>}
      </form>
      {voiceLine && (
        <p className={`jv-voice-line ${voiceLine.mode.toLowerCase()}`} id="jarvis-voice-line">
          {voiceLine.line}
          {voiceLine.mode === "LIVE" && (
            <button type="button" id="jarvis-voice-test" onClick={() => void testVoice()}>Test voice</button>)}
        </p>
      )}
    </section>
  );
}
