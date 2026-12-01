// The Second Brain graph (ADR-110): types and a deterministic 3D layout. Same graph in,
// same picture out: the force layout is seeded, so nothing moves unless the data changes.
import { seeded } from "./rand";

export type BrainNodeType = "core" | "business" | "hub" | "memory" | "customer" | "customers";
export interface BrainNode {
  id: string; type: BrainNodeType; label: string; kind?: string; content?: string;
  epistemic?: string; confidence?: number; source?: string; owner_only?: boolean; at?: string;
  purchases?: number; status?: string; note?: string;
}
export interface Brain {
  nodes: BrainNode[]; edges: [string, string][];
  counts: Record<string, number>; names_shown: boolean;
}

export const NODE_COLOR: Record<BrainNodeType, string> = {
  core: "#38e8ff", business: "#ffb020", hub: "#7dffb0", memory: "#9eefff",
  customer: "#ffd24a", customers: "#ffd24a",
};
export const NODE_SIZE: Record<BrainNodeType, number> = {
  core: 0.5, business: 0.32, hub: 0.26, memory: 0.1, customer: 0.12, customers: 0.2,
};

export const FIT = 3.4;

/** Positions for every node (x, y, z), from a seeded force layout. Jackson stays at 0. */
export function layout(b: Pick<Brain, "nodes" | "edges">, iters = 160): Map<string, [number, number, number]> {
  const rand = seeded(110);
  const ids = b.nodes.map((n) => n.id);
  const idx = new Map(ids.map((id, i) => [id, i]));
  const p = ids.map((id) => (id === "jackson" ? [0, 0, 0]
    : [(rand() - 0.5) * 6, (rand() - 0.5) * 6, (rand() - 0.5) * 6]) as [number, number, number]);
  const links = b.edges.map(([a, c]) => [idx.get(a), idx.get(c)])
    .filter((e): e is [number, number] => e[0] !== undefined && e[1] !== undefined);
  const n = p.length;
  type V = [number, number, number];
  const P = p as V[];
  for (let t = 0; t < iters; t++) {
    const cool = 1 - t / iters;
    const f: V[] = P.map(() => [0, 0, 0]);
    for (let i = 0; i < n; i++) {
      const a = P[i]!, fa = f[i]!;
      for (let j = i + 1; j < n; j++) {  // repulsion
        const b = P[j]!, fb = f[j]!;
        const dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
        const k = 0.6 / Math.max(0.04, dx * dx + dy * dy + dz * dz);
        fa[0] += dx * k; fa[1] += dy * k; fa[2] += dz * k;
        fb[0] -= dx * k; fb[1] -= dy * k; fb[2] -= dz * k;
      }
    }
    for (const [i, j] of links) {  // springs
      const a = P[i]!, b = P[j]!, fa = f[i]!, fb = f[j]!;
      const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2];
      const d = Math.max(0.01, Math.hypot(dx, dy, dz));
      const k = (d - 1.4) * 0.08 / d;
      fa[0] += dx * k; fa[1] += dy * k; fa[2] += dz * k;
      fb[0] -= dx * k; fb[1] -= dy * k; fb[2] -= dz * k;
    }
    for (let i = 0; i < n; i++) {
      if (ids[i] === "jackson") continue;
      const a = P[i]!, fa = f[i]!;
      for (let c = 0; c < 3; c++) a[c] = a[c]! + Math.max(-0.5, Math.min(0.5, fa[c]!)) * cool;
    }
  }
  // fit the whole graph inside a sphere of radius FIT around Jackson
  const far = Math.max(1e-6, ...P.map((v) => Math.hypot(v[0], v[1], v[2])));
  const k = FIT / far;
  return new Map(ids.map((id, i) => [id, P[i]!.map((c) => c * k) as [number, number, number]]));
}
