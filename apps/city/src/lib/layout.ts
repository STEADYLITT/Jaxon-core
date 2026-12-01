// Where everything stands. Pure functions so the tests can check them.
import type { Agent, AgentStatus, Department, Snapshot } from "./types";

export type Vec3 = [number, number, number];

export const FLOOR_H = 3.2;
export const BUILDING_W = 6;
export const TOWER_H = 32; // the CEO tower: tallest on the skyline (ADR-060)
export const TOWER_W = 7.5;
export const ORB_Y = 48;
export const CEO_TOP: Vec3 = [0, TOWER_H + 0.6, 0];
export const ORB: Vec3 = [0, ORB_Y, 0];

export const STATUS_COLOR: Record<AgentStatus | "just_done", string> = {
  working: "#00e5ff",
  just_done: "#39ff88",
  done: "#1f6b4a",
  waiting: "#ffb020",
  failed: "#ff3355",
  offline: "#4a4f5c",
  killed: "#4a4f5c",
  paused: "#8a6cff",
  idle: "#2a6f9a",
};

const JUST_DONE_MS = 2 * 60 * 1000;

/** The window color the spec asks for: cyan working, green just finished, amber waiting
 *  for approval, red failed, gray offline. Idle windows stay dark. */
export function windowColor(a: Agent, now = Date.now()): string {
  if (!a.online && a.status !== "paused") return STATUS_COLOR.offline;
  if (a.status === "done") {
    const at = a.status_changed_at ? Date.parse(a.status_changed_at) : 0;
    return now - at <= JUST_DONE_MS ? STATUS_COLOR.just_done : STATUS_COLOR.done;
  }
  return STATUS_COLOR[a.status];
}

export function windowState(a: Agent, now = Date.now()): string {
  if (!a.online && a.status !== "paused") return "offline";
  if (a.status === "done") {
    const at = a.status_changed_at ? Date.parse(a.status_changed_at) : 0;
    return now - at <= JUST_DONE_MS ? "just_done" : "done";
  }
  return a.status;
}

// --- The street grid (ADR-060) -------------------------------------------------------------
// A downtown, not a ring: square blocks separated by avenues (running north-south, along z)
// and streets (east-west, along x). The CEO tower stands on the centre plaza block; each
// department gets its own block (lot) facing the street toward the plaza; the blocks that
// are left stay empty, ready for a new department or one of Steady's companies.
export const BLOCK = 18;      // a block's buildable square
export const STREET = 16;     // street width, kerb to kerb (ADR-073: more air)
export const PITCH = BLOCK + STREET;
export const LOBBY_H = 4;     // a tower's ground-floor lobby; agent floors stack above it
export const MIN_RINGS = 2;   // 5 x 5 blocks: 24 lots around the plaza

export const AVENUES = ["1st Ave", "2nd Ave", "Broadway", "Jaxon Ave", "5th Ave", "6th Ave",
  "7th Ave", "8th Ave"];
export const STREETS = ["Pearl St", "Water St", "Wall St", "Pine St", "Liberty St", "Cedar St",
  "Rector St", "Fulton St"];

/** Block cells around the plaza, nearest first; within a ring, starting in front of the
 *  plaza (toward the default camera) and going round. Deterministic, so a department's
 *  lot never moves. */
export function lotCells(rings: number): [number, number][] {
  const out: [number, number][] = [];
  for (let r = 1; r <= rings; r++) {
    const ring: [number, number][] = [];
    for (let i = -r; i <= r; i++) for (let j = -r; j <= r; j++) {
      if (Math.max(Math.abs(i), Math.abs(j)) === r) ring.push([i, j]);
    }
    const ang = ([i, j]: [number, number]) => {
      const a = Math.atan2(i, j); // 0 = straight toward the camera (+z)
      return (a + Math.PI * 2) % (Math.PI * 2);
    };
    ring.sort((p, q) => ang(p) - ang(q));
    out.push(...ring);
  }
  return out;
}

/** How many rings of blocks the city needs for `count` departments, keeping spare lots. */
export function ringsFor(count: number): number {
  let r = MIN_RINGS;
  while (lotCells(r).length < count + 4) r++; // always at least 4 empty lots to grow into
  return r;
}

export function cellOf(slot: number, count = 15): [number, number] {
  return lotCells(ringsFor(count))[slot] ?? [0, 0];
}

export function buildingPos(d: Department, count = 15): Vec3 {
  const [i, j] = cellOf(d.slot, count);
  return [i * PITCH, 0, j * PITCH];
}

/** Lots with no department yet (room for new departments or companies). */
export function freeLots(count: number, extra = 0): Vec3[] {
  const cells = lotCells(ringsFor(count + extra));
  return cells.slice(count).map(([i, j]) => [i * PITCH, 0, j * PITCH] as Vec3);
}

/** The Agent Factory (ADR-062) stands on the first empty lot. */
export function factoryPos(count: number, extra = 0): Vec3 {
  return freeLots(count, extra)[0] ?? [0, 0, 0];
}

/** The Agent Farm (ADR-114): the first lot after company districts and venture sites.
 *  (ringsFor always keeps 4 spare lots, so it always exists; the rest stay FOR LEASE.) */
export function farmPos(count: number, extra = 0): Vec3 {
  return freeLots(count, extra)[1 + extra] ?? [0, 0, 0];
}

/** Every agent's pod on the farm lot: rows in department order, then by name. */
export function farmPods(agents: { id: string; department_id: string | null; name: string }[],
  deptOrder: string[]): { id: string; x: number; z: number }[] {
  const rank = new Map(deptOrder.map((d, i) => [d, i]));
  const sorted = [...agents].sort((a, b) =>
    (rank.get(a.department_id ?? "") ?? 99) - (rank.get(b.department_id ?? "") ?? 99)
    || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
  const cols = Math.max(1, Math.ceil(Math.sqrt(sorted.length * 1.2)));
  const gap = Math.min(2.2, (BLOCK - 3) / cols);
  const rows = Math.ceil(sorted.length / cols);
  return sorted.map((a, i) => ({ id: a.id, x: ((i % cols) - (cols - 1) / 2) * gap,
    z: (Math.floor(i / cols) - (rows - 1) / 2) * gap }));
}

/** Company districts (ADR-070): the lots right after the Agent Factory's. */
export function companyLots(count: number, extra: number, companies: number): Vec3[] {
  return freeLots(count, extra).slice(1, 1 + companies);
}

/** Lots beyond the departments that the City needs: company districts + venture sites. */
export function extraLots(s: { companies?: unknown[]; ventures?: unknown[] }): number {
  return (s.companies?.length ?? 0) + Math.min(s.ventures?.length ?? 0, MAX_VENTURE_SITES);
}

/** Venture build sites (ADR-066): the empty lots after the Agent Factory's. */
export const MAX_VENTURE_SITES = 6;
export function ventureLots(count: number, extra = 0, companies = 0): Vec3[] {
  return freeLots(count, extra).slice(1 + companies, 1 + companies + MAX_VENTURE_SITES);
}

/** Share of a venture's plan that is finished (done, failed or skipped), 0..1. */
export function ventureProgress(v: { steps: number; done: number; failed: number;
  skipped: number }): number {
  return v.steps ? (v.done + v.failed + v.skipped) / v.steps : 0;
}

/** Half the size of the street grid, kerb of the outer street included. */
export function cityHalf(count: number, extra = 0): number {
  return (ringsFor(count + extra) + 0.5) * PITCH + STREET / 2;
}

export function buildingHeight(d: Department): number {
  return LOBBY_H + Math.max(d.floors.length, 1) * FLOOR_H + 1.2;
}

/** Rotation (around Y) that turns a building's front onto the street toward the plaza. */
export function facing(d: Department, count = 15): number {
  const [x, , z] = buildingPos(d, count);
  if (Math.abs(x) >= Math.abs(z)) return Math.atan2(-Math.sign(x), 0);
  return Math.atan2(0, -Math.sign(z));
}

export interface WindowSpot { agentId: string; pos: Vec3; rotY: number }

/** One window per agent on its floor. The same window shows on all four faces so it is
 *  visible from any angle (it is still one agent, one light). */
export function windows(s: Snapshot, faces = 4): WindowSpot[] {
  const out: WindowSpot[] = [];
  const n = s.departments.length;
  for (const d of s.departments) {
    if (!d.staffed) continue;
    const [bx, , bz] = buildingPos(d, n);
    for (let face = 0; face < faces; face++) {
      const rot = facing(d, n) + (face * Math.PI) / 2;
      const fx = Math.sin(rot), fz = Math.cos(rot); // face normal
      const rx = Math.cos(rot), rz = -Math.sin(rot); // along the facade
      d.floors.forEach((f, i) => {
        const y = LOBBY_H + i * FLOOR_H + FLOOR_H * 0.55;
        const k = f.agents.length;
        f.agents.forEach((id, j) => {
          const off = (j - (k - 1) / 2) * 1.25;
          out.push({ agentId: id, rotY: rot, pos: [
            bx + fx * (BUILDING_W / 2 + 0.03) + rx * off, y,
            bz + fz * (BUILDING_W / 2 + 0.03) + rz * off,
          ] });
        });
      });
    }
  }
  return out;
}

/** Where an envelope addressed to (kind, id) goes. Departments: the agent's floor if we
 *  know the agent, else the roof. */
export function anchor(s: Snapshot, kind: string | undefined, id: string | undefined,
  agentId?: string | null): Vec3 | null {
  if (kind === "ceo") return CEO_TOP;
  if (kind === "jaxon") return ORB;
  if (kind === "factory") {
    const [x, , z] = factoryPos(s.departments.length, extraLots(s));
    return [x, 7, z];
  }
  if (kind === "department") {
    const d = s.departments.find((x) => x.id === id);
    if (!d) return null;
    const [x, , z] = buildingPos(d, s.departments.length);
    const ag = agentId ? s.agents.find((a) => a.id === agentId) : undefined;
    const fi = ag ? d.floors.findIndex((f) => f.id === ag.floor_id) : -1;
    const y = fi >= 0 ? LOBBY_H + fi * FLOOR_H + FLOOR_H * 0.6 : buildingHeight(d) + 0.3;
    const r = facing(d, s.departments.length); // just outside the front facade
    return [x + Math.sin(r) * (BUILDING_W / 2 + 0.6), y, z + Math.cos(r) * (BUILDING_W / 2 + 0.6)];
  }
  return null;
}

export function roof(s: Snapshot, departmentId: string | null | undefined): Vec3 | null {
  const d = s.departments.find((x) => x.id === departmentId);
  if (!d) return null;
  const [x, , z] = buildingPos(d, s.departments.length);
  return [x, buildingHeight(d), z];
}
