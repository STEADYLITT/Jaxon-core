// City V3 navigation (ADR-112): neighborhoods, zoom levels with a breadcrumb and Back, and
// "take me to …" go-to. Pure functions over the real snapshot; nothing here is invented.
import type { Focus } from "./store";
import { buildingPos } from "./layout";
import type { Department, Snapshot } from "./types";

export interface Hood { id: string; name: string; color: string }

/** The City's four neighborhoods: the quarters of the map around the plaza, so each one
 *  is a contiguous area (buildings never move, so a quarter never changes). */
export const HOODS: Hood[] = [
  { id: "front", name: "Front Street", color: "#38e8ff" },
  { id: "east", name: "East Side", color: "#ffb020" },
  { id: "back", name: "Back Bay", color: "#ff5fd2" },
  { id: "west", name: "West Side", color: "#7dffb0" },
];

/** Which quarter a point on the ground is in (+z is the front, toward the default camera). */
export function hoodAt(x: number, z: number): Hood {
  if (Math.abs(z) >= Math.abs(x)) return z >= 0 ? HOODS[0]! : HOODS[2]!;
  return x >= 0 ? HOODS[1]! : HOODS[3]!;
}

export function hoodOf(d: Department, count: number): Hood {
  const [x, , z] = buildingPos(d, count);
  return hoodAt(x, z);
}

export interface Crumb { label: string; focus: Focus }

/** City › Neighborhood › Building › Floor › Agent, for whatever is focused. */
export function crumbs(f: Focus, s: Snapshot | null): Crumb[] {
  const out: Crumb[] = [{ label: "City", focus: null }];
  if (!f || !s) return out;
  const dept = (id: string) => s.departments.find((d) => d.id === id);
  const addDept = (id: string) => {
    const d = dept(id);
    if (!d) return;
    const h = hoodOf(d, s.departments.length);
    out.push({ label: h.name, focus: { kind: "hood", id: h.id } });
    out.push({ label: d.name, focus: { kind: "building", id: d.id } });
  };
  if (f.kind === "hood") {
    const h = HOODS.find((x) => x.id === f.id);
    if (!h) return out;
    out.push({ label: h.name, focus: f });
  } else if (f.kind === "building") addDept(f.id);
  else if (f.kind === "floor") {
    addDept(f.deptId);
    const fl = dept(f.deptId)?.floors.find((x) => x.id === f.floorId);
    out.push({ label: fl?.name ?? "Floor", focus: f });
  } else if (f.kind === "agent") {
    const a = s.agents.find((x) => x.id === f.id);
    if (a?.department_id) addDept(a.department_id);
    if (a?.department_id && a.floor_id) {
      const fl = dept(a.department_id)?.floors.find((x) => x.id === a.floor_id);
      if (fl) out.push({ label: fl.name, focus: { kind: "floor", deptId: a.department_id, floorId: fl.id } });
    }
    out.push({ label: a?.name ?? "Agent", focus: f });
  } else {
    const names: Record<string, string> = { ceo: "CEO tower", jaxon: "Jaxon", board: "Idea board",
      factory: "Agent Factory", farm: "Agent Farm", letter: "Letter", follow: "Following", monitor: "Monitor", readiness: "Launch readiness", livedata: "Live data",
      activity: "Work timeline", safety: "Safety", brain: "Second Brain", trace: "Trace",
      venture: "Venture", company: "Company" };
    out.push({ label: names[f.kind] ?? f.kind, focus: f });
  }
  return out;
}

/** One level up from the current focus (Back). */
export function back(f: Focus, s: Snapshot | null): Focus {
  if (f && (f.kind === "agent" || f.kind === "monitor") && f.from) return f.from;
  const c = crumbs(f, s);
  return c.length >= 2 ? c[c.length - 2]!.focus : null;
}

const norm = (t: string) => t.toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();

/** "take me to marketing" / "go to the factory" → a focus (null = the whole city), or
 *  undefined when nothing in the City matches. */
export function goTo(text: string, s: Snapshot | null): Focus | undefined {
  if (!s) return undefined;
  const q = norm(text).replace(/^(please )?(take me to|go to|show me|show|open|fly to|zoom to)( the)? /, "");
  if (!q) return undefined;
  const fo = /^follow (.+)$/.exec(norm(text).replace(/^(please )?/, ""));
  if (fo) {
    const n = fo[1]!;
    const a = s.agents.find((x) => norm(x.name) === n) ?? s.agents.find((x) => norm(x.name).includes(n));
    return a ? { kind: "follow", id: a.id } : undefined;
  }
  if (/^(city|home|overview|everything)$/.test(q)) return null;
  const fixed: [RegExp, Focus][] = [[/^(ceo|ceo tower|inbox|my inbox)$/, { kind: "ceo" }],
    [/^(agent )?factory$/, { kind: "factory" }], [/^(agent )?farm|all agents$/, { kind: "farm" }], [/^(idea )?board|ideas$/, { kind: "board" }],
    [/^jaxon|orb$/, { kind: "jaxon" }], [/^(second )?brain|memory$/, { kind: "brain" }]];
  for (const [re, f] of fixed) if (re.test(q)) return f;
  const h = HOODS.find((x) => norm(x.name) === q || norm(x.name).startsWith(q) || x.id === q);
  if (h) return { kind: "hood", id: h.id };
  const d = s.departments.find((x) => norm(x.name) === q || x.key === q)
    ?? s.departments.find((x) => norm(x.name).startsWith(q) || norm(x.name).includes(q));
  if (d) return { kind: "building", id: d.id };
  const a = s.agents.find((x) => norm(x.name) === q) ?? s.agents.find((x) => norm(x.name).includes(q));
  if (a) return { kind: "agent", id: a.id };
  return undefined;
}
