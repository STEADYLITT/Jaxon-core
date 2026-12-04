// ADR-132: free-roam walk mode. Pure helpers (testable without WebGL): obstacles from the
// real layout, collision push-out, and the doors you can walk through.
import { BUILDING_W, TOWER_W, buildingPos, facing, type Vec3 } from "./layout";
import type { Snapshot } from "./types";

export interface Box { x: number; z: number; hx: number; hz: number }
export interface Door {
  deptId: string; floorId: string | null; name: string; at: Vec3; inward: [number, number];
}

export const RADIUS = 0.7; // the walker's body

/** Every building footprint you can't walk through: the CEO tower and each department. */
export function obstacles(s: Snapshot): Box[] {
  const n = s.departments.length;
  const out: Box[] = [{ x: 0, z: 0, hx: TOWER_W / 2 + 0.8, hz: TOWER_W / 2 + 0.8 }];
  for (const d of s.departments) {
    const [x, , z] = buildingPos(d, n);
    out.push({ x, z, hx: BUILDING_W / 2 + 0.5, hz: BUILDING_W / 2 + 0.5 });
  }
  return out;
}

/** Each staffed building's front door (just outside its facade). */
export function doors(s: Snapshot): Door[] {
  const n = s.departments.length;
  return s.departments.filter((d) => d.staffed).map((d) => {
    const [x, , z] = buildingPos(d, n);
    const r = facing(d, n);
    const k = BUILDING_W / 2 + 0.5 + RADIUS + 0.2;
    // the door opens onto the first floor with people on it (ADR-144), else the ground floor
    const floor = d.floors.find((f) => f.agents.length > 0) ?? d.floors[0];
    return { deptId: d.id, floorId: floor?.id ?? null, name: d.name,
      at: [x + Math.sin(r) * k, 0, z + Math.cos(r) * k] as Vec3,
      inward: [-Math.sin(r), -Math.cos(r)] as [number, number] };
  });
}

/** Push a point out of any box it overlaps (along the shallowest side). */
export function collide(x: number, z: number, boxes: Box[]): [number, number] {
  for (const b of boxes) {
    const dx = x - b.x, dz = z - b.z;
    const px = b.hx + RADIUS - Math.abs(dx), pz = b.hz + RADIUS - Math.abs(dz);
    if (px > 0 && pz > 0) {
      if (px < pz) x += Math.sign(dx || 1) * px;
      else z += Math.sign(dz || 1) * pz;
    }
  }
  return [x, z];
}

/** The door the walker is pressing into: close to it and moving toward the building. */
export function doorAt(x: number, z: number, moveX: number, moveZ: number, ds: Door[]): Door | null {
  const m = Math.hypot(moveX, moveZ);
  if (m < 1e-3) return null;
  for (const d of ds) {
    if (Math.hypot(d.at[0] - x, d.at[2] - z) > 1.6) continue;
    if ((moveX * d.inward[0] + moveZ * d.inward[1]) / m > 0.5) return d;
  }
  return null;
}

/** Shared input from the phone's virtual joystick and look-drag (screen space, -1..1). */
export const roamInput = { moveX: 0, moveY: 0, look: 0, run: false };

// ---- Inside a floor (ADR-144): walk up to a desk ------------------------------------------

export const DESK_GAP = 6; // the Office lays desks out on a row this far apart
export interface DeskSpot { agentId: string; x: number; front: [number, number] }
export interface Room { half: number; back: number; front: number; desks: DeskSpot[]; boxes: Box[] }

/** The floor's room from its real agents, matching the Office layout: one desk per agent on
 *  a row at z=0, its robot beside it; walls all round, the door in the front wall. */
export function room(agentIds: string[]): Room {
  const n = agentIds.length;
  const width = Math.max(n * DESK_GAP + 6, 16);
  const desks = agentIds.map((agentId, i) => {
    const x = (i - (n - 1) / 2) * DESK_GAP;
    return { agentId, x, front: [x, 1.9] as [number, number] };
  });
  const boxes: Box[] = desks.flatMap((d) => [
    { x: d.x, z: 0, hx: 2.15, hz: 0.95 },          // the desk
    { x: d.x + 2.85, z: 0.7, hx: 0.6, hz: 0.6 },   // its robot
  ]);
  return { half: width / 2 - RADIUS, back: -4.4, front: 7.5, desks, boxes };
}

/** Where you stand when you come in: just inside the door, facing the desks. */
export function entrance(r: Room): { x: number; z: number; yaw: number } {
  return { x: 0, z: r.front - 1.2, yaw: 0 };
}

/** The desk you've walked up to: close to its front and facing it (not just passing by). */
export function deskAt(x: number, z: number, yaw: number, r: Room): DeskSpot | null {
  const fx = -Math.sin(yaw), fz = -Math.cos(yaw);
  let best: DeskSpot | null = null, bestD = 2.6;
  for (const d of r.desks) {
    const dx = d.x - x, dz = 0 - z;
    const dist = Math.hypot(d.front[0] - x, d.front[1] - z);
    if (dist > bestD) continue;
    const m = Math.hypot(dx, dz) || 1;
    if ((fx * dx + fz * dz) / m < 0.35) continue; // looking away from it
    best = d; bestD = dist;
  }
  return best;
}

/** Walking out through the front wall's door (the middle of the front wall). */
export function leaving(x: number, z: number, moveZ: number, r: Room): boolean {
  return moveZ > 0 && z >= r.front - 0.05 && Math.abs(x) < 2.5;
}

/** Keep the walker in the room: walls, desks and robots. */
export function inRoom(x: number, z: number, r: Room): [number, number] {
  [x, z] = collide(x, z, r.boxes);
  return [Math.max(-r.half, Math.min(r.half, x)), Math.max(r.back, Math.min(r.front, z))];
}
