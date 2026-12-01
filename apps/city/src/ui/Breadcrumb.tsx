// Zoom levels (ADR-112): City › Neighborhood › Building › Floor › Agent, always on screen
// while zoomed in, with Back (and the Escape key) going up one level.
import { useEffect } from "react";

import { back, crumbs } from "../lib/nav";
import { useCity } from "../lib/store";

export function Breadcrumb() {
  const focus = useCity((st) => st.focus);
  const s = useCity((st) => st.snapshot);
  const setFocus = useCity((st) => st.setFocus);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.key !== "Escape" || !useCity.getState().focus) return;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      const st = useCity.getState();
      st.setFocus(back(st.focus, st.snapshot));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  if (!focus) return null;
  const c = crumbs(focus, s);
  return (
    <nav className="crumbs" aria-label="Where you are" id="crumbs">
      <button type="button" className="crumb-back" id="crumb-back"
        onClick={() => setFocus(back(focus, s))} aria-label="Back one level">← Back</button>
      <ol>
        {c.map((x, i) => (
          <li key={`${i}-${x.label}`}>
            {i < c.length - 1
              ? <button type="button" onClick={() => setFocus(x.focus)}>{x.label}</button>
              : <span aria-current="location">{x.label}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
}
