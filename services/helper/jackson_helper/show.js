// Runs first in every page Jackson opens. It covers the page until the helper says it is safe to
// show, draws the "Jackson is browsing" strip, Jackson's own pointer and a ring on each press,
// and covers up again at once if a sign-in or card box appears, in the page or in a frame of it.
// Built without innerHTML or style tags, because strict sites block both.
(() => {
  if (window.__jackson) return;
  const PRIVATE = 'input[type=password],input[autocomplete="one-time-code"],input[autocomplete^="cc-"],input[autocomplete="current-password"],input[autocomplete="new-password"]';
  const secret = () => [...document.querySelectorAll(PRIVATE)].some((e) => e.type !== "hidden" && e.getClientRects().length);
  const WATCH = { childList: true, subtree: true, attributes: true, attributeFilter: ["type", "autocomplete", "style", "class", "hidden"] };
  if (window.top !== window) {
    const look = () => { if (secret()) { watch.disconnect(); window.top.postMessage("jackson:private", "*"); } };
    const watch = new MutationObserver(look); watch.observe(document, WATCH); return;
  }
  const CSS = `:host{all:initial} *{box-sizing:border-box}
    .cover{position:fixed;inset:0;background:#020c11;color:#eafaff;display:grid;place-content:center;justify-items:center;gap:14px;font:600 30px/1.2 "Segoe UI",system-ui,sans-serif;text-align:center;padding:40px}
    .cover p{margin:0;font-weight:400;font-size:18px;color:#9cc3d1;max-width:26em}
    .dot{width:64px;height:64px;border-radius:50%;background:radial-gradient(circle,#eaffff,#5fe3ff 40%,#07202b 72%);animation:b 2.4s ease-in-out infinite}
    @keyframes b{50%{transform:scale(1.12)}}
    .strip{position:fixed;left:50%;bottom:14px;transform:translateX(-50%);background:#020c11e6;color:#eafaff;border:1px solid #5fe3ff;border-radius:22px;padding:9px 20px;font:600 17px/1.2 "Segoe UI",system-ui,sans-serif;white-space:nowrap;max-width:94vw;overflow:hidden;text-overflow:ellipsis}
    .strip span{color:#5fe3ff;font-weight:400}
    .at{position:fixed;left:0;top:0;width:34px;height:34px;margin:-3px 0 0 -3px;transition:transform .09s linear;filter:drop-shadow(0 2px 3px #0009)}
    .ring{position:fixed;width:26px;height:26px;margin:-13px;border:4px solid #5fe3ff;border-radius:50%;animation:r .7s ease-out forwards}
    @keyframes r{to{transform:scale(3.4);opacity:0}}
    [hidden]{display:none!important}`;
  const put = (cls, text) => { const e = document.createElement("div"); e.className = cls; if (text) e.textContent = text; return e; };
  const host = document.createElement("div");
  for (const [k, v] of [["all", "initial"], ["position", "fixed"], ["inset", "0"], ["z-index", "2147483647"], ["pointer-events", "none"]]) host.style.setProperty(k, v, "important");
  const root = host.attachShadow({ mode: "closed" }), sheet = new CSSStyleSheet();
  sheet.replaceSync(CSS); root.adoptedStyleSheets = [sheet];
  const cover = put("cover"), why = document.createElement("p"), strip = put("strip", "Jackson is browsing"), doing = document.createElement("span");
  cover.append(put("dot"), put("t", "Jackson"), why); strip.append(doing);
  const NS = "http://www.w3.org/2000/svg", at = document.createElementNS(NS, "svg"), arrow = document.createElementNS(NS, "path");
  at.setAttribute("class", "at"); at.setAttribute("viewBox", "0 0 24 24"); at.setAttribute("hidden", "");
  for (const [k, v] of [["d", "M3 2l7 19 2.6-7.4L20 11z"], ["fill", "#5fe3ff"], ["stroke", "#01222c"], ["stroke-width", "1.4"], ["stroke-linejoin", "round"]]) arrow.setAttribute(k, v);
  at.append(arrow); root.append(cover, at, strip);
  const J = window.__jackson = { shown: false, open: false, framed: false };
  const hide = () => { J.cover("Sign-in page, kept off camera."); window.jacksonCovered?.("sign-in"); };
  J.cover = (text) => { J.shown = false; cover.hidden = false; why.textContent = text || ""; };
  J.show = () => { if (!J.open && (J.framed || secret())) { J.cover("Sign-in page, kept off camera."); return "sign-in"; } J.shown = host.isConnected; cover.hidden = J.shown; return J.shown ? "shown" : "none"; };
  J.say = (t) => { doing.textContent = t ? `, ${t}` : ""; };
  const place = () => { if (document.documentElement && !host.isConnected) document.documentElement.append(host); };
  place(); J.cover("");
  new MutationObserver(() => { place(); if (J.shown && !J.open && secret()) hide(); }).observe(document, WATCH);
  addEventListener("message", (e) => { if (e.data === "jackson:private") { J.framed = true; if (J.shown && !J.open) hide(); } });
  addEventListener("mousemove", (e) => { at.removeAttribute("hidden"); at.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; }, true);
  addEventListener("mousedown", (e) => { const r = put("ring"); r.style.left = `${e.clientX}px`; r.style.top = `${e.clientY}px`; root.append(r); setTimeout(() => r.remove(), 800); }, true);
})();
