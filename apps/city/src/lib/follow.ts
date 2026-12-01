// Follow cam (City V3 part 5, ADR-116): the camera stays with one agent. It moves only when
// that agent has a real event: to where its letter goes (Jaxon, Steady, a department), and
// back to its desk on the next one. No event, no camera move.
import { ORB, anchor, type Vec3 } from "./layout";
import type { CityEvent, Snapshot } from "./types";

/** The agent's own spot: its floor, just outside its building's facade. */
export function deskOf(s: Snapshot, agentId: string): Vec3 | null {
  const a = s.agents.find((x) => x.id === agentId);
  if (!a) return null;
  if (!a.department_id) return ORB; // Jaxon's own agents work at the orb
  return anchor(s, "department", a.department_id, a.id);
}

/** Where a real event by the followed agent takes the camera (null: stay where it is). */
export function followTarget(s: Snapshot, agentId: string, e: CityEvent): Vec3 | null {
  if (e.agent_id !== agentId) return null;
  const to = e.to ? anchor(s, e.to.kind, e.to.id, e.agent_id) : null;
  return to ?? deskOf(s, agentId);
}
