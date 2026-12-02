// ADR-130: agents walk the streets. A walk is drawn only for a real event (an agent hired
// at the Factory walks to its building; meeting attendees walk to the table). The path
// follows the street grid: out to the nearest street, along it, and up to the door.
import { PITCH, type Vec3 } from "./layout";

/** The street line nearest a coordinate (streets run between blocks: (k + 0.5) * PITCH). */
export function streetLine(v: number): number {
  return (Math.round(v / PITCH - 0.5) + 0.5) * PITCH;
}

/** A walk from `a` to `b` along streets (all on the ground). */
export function streetPath(a: Vec3, b: Vec3): Vec3[] {
  const sx = streetLine(a[0]);
  const sz = streetLine(b[2]);
  const pts: Vec3[] = [[a[0], 0, a[2]], [sx, 0, a[2]], [sx, 0, sz], [b[0], 0, sz], [b[0], 0, b[2]]];
  return pts.filter((p, i) => i === 0 || Math.hypot(p[0] - pts[i - 1]![0], p[2] - pts[i - 1]![2]) > 0.01);
}

export function pathLength(p: Vec3[]): number {
  let n = 0;
  for (let i = 1; i < p.length; i++) n += Math.hypot(p[i]![0] - p[i - 1]![0], p[i]![2] - p[i - 1]![2]);
  return n;
}

/** The point at fraction t (0..1) of the way, and the heading there (radians, about y). */
export function pointAt(p: Vec3[], t: number): { at: Vec3; heading: number } {
  if (p.length < 2) return { at: p[0] ?? [0, 0, 0], heading: 0 };
  let left = Math.max(0, Math.min(1, t)) * pathLength(p);
  for (let i = 1; i < p.length; i++) {
    const a = p[i - 1]!, b = p[i]!;
    const seg = Math.hypot(b[0] - a[0], b[2] - a[2]);
    const heading = Math.atan2(b[0] - a[0], b[2] - a[2]);
    if (left <= seg || i === p.length - 1) {
      const k = seg > 0 ? Math.min(left / seg, 1) : 1;
      return { at: [a[0] + (b[0] - a[0]) * k, 0, a[2] + (b[2] - a[2]) * k], heading };
    }
    left -= seg;
  }
  return { at: p[p.length - 1]!, heading: 0 };
}

/** Where each walking agent is right now (the follow cam rides along). */
export const walkerPos = new Map<string, Vec3>();
