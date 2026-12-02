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
    return { deptId: d.id, floorId: d.floors[0]?.id ?? null, name: d.name,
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
