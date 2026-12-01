// The follow cam's bar (ADR-116): who you're following, their real status and last action,
// and Stop. The camera itself moves only on that agent's real events.
import { describe } from "../lib/effects";
import { useCity } from "../lib/store";

export function FollowBar() {
  const f = useCity((st) => st.focus);
  const s = useCity((st) => st.snapshot);
  const last = useCity((st) => (f?.kind === "follow" ? st.ticker.find((e) => e.agent_id === f.id) : undefined));
  const setFocus = useCity((st) => st.setFocus);
  if (f?.kind !== "follow" || !s) return null;
  const a = s.agents.find((x) => x.id === f.id);
  return (
    <div className="follow-bar" role="status" id="follow-bar" data-following={f.id}>
      <b>FOLLOWING</b> <span className="who">{a?.name ?? "agent"}</span>
      <span className={`st st-${a?.status ?? "idle"}`}>{a?.status ?? "unknown"}</span>
      <span className="what" data-last={last?.id}>{last ? describe(last) : "no events yet: the camera waits for its next real action"}</span>
      <button type="button" onClick={() => setFocus({ kind: "agent", id: f.id })}>Agent →</button>
      <button type="button" id="follow-stop" onClick={() => setFocus(null)}>Stop</button>
    </div>
  );
}
