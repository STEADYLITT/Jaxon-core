// The Second Brain (ADR-110): Jackson's real memory as a 3D graph. Jackson at the centre,
// businesses, one hub per kind of memory, each memory, and customers (names for the owner
// only; everyone else sees one "N customers" node). Click a node to read it. Performance
// mode draws the same layout flat in SVG instead of a WebGL canvas.
import { Canvas, useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";

import { api } from "../lib/api";
import { NODE_COLOR, NODE_SIZE, layout, type Brain, type BrainNode } from "../lib/brain";
import { useCity } from "../lib/store";
import { RunHistory } from "./RunHistory";

function Graph({ g, pos, pick, picked }: {
  g: Brain; pos: Map<string, [number, number, number]>; pick(n: BrainNode): void; picked: string | null;
}) {
  const root = useRef<THREE.Group>(null);
  useFrame((_, dt) => { if (root.current) root.current.rotation.y += dt * 0.08; });
  const lines = useMemo(() => {
    const a: number[] = [];
    for (const [x, y] of g.edges) {
      const p = pos.get(x), q = pos.get(y);
      if (p && q) a.push(...p, ...q);
    }
    return new Float32Array(a);
  }, [g, pos]);
  return (
    <group ref={root}>
      <lineSegments>
        <bufferGeometry><bufferAttribute attach="attributes-position" args={[lines, 3]} /></bufferGeometry>
        <lineBasicMaterial color="#38e8ff" transparent opacity={0.22} />
      </lineSegments>
      {g.nodes.map((n) => {
        const p = pos.get(n.id);
        if (!p) return null;
        const s = NODE_SIZE[n.type] * (picked === n.id ? 1.6 : 1);
        return (
          <mesh key={n.id} position={p} userData={{ id: n.id }}
            onClick={(e) => { e.stopPropagation(); pick(n); }}>
            <sphereGeometry args={[s, 16, 12]} />
            <meshBasicMaterial color={NODE_COLOR[n.type]} toneMapped={false}
              transparent opacity={n.type === "memory" ? 0.85 : 1} />
          </mesh>
        );
      })}
    </group>
  );
}

function Flat({ g, pos, pick, picked }: {
  g: Brain; pos: Map<string, [number, number, number]>; pick(n: BrainNode): void; picked: string | null;
}) {
  const xy = (id: string) => { const p = pos.get(id); return p ? [p[0] * 26, p[1] * 26] : [0, 0]; };
  return (
    <svg viewBox="-100 -100 200 200" className="brain-svg" role="img" aria-label="Memory graph">
      {g.edges.map(([a, b]) => {
        const [x1, y1] = xy(a), [x2, y2] = xy(b);
        return <line key={`${a}-${b}`} x1={x1} y1={y1} x2={x2} y2={y2} />;
      })}
      {g.nodes.map((n) => {
        const [x, y] = xy(n.id);
        return <circle key={n.id} cx={x} cy={y} r={NODE_SIZE[n.type] * 9 * (picked === n.id ? 1.6 : 1)}
          fill={NODE_COLOR[n.type]} onClick={() => pick(n)} data-node={n.id} />;
      })}
    </svg>
  );
}

export function SecondBrain() {
  const setFocus = useCity((s) => s.setFocus);
  const perf = useCity((s) => s.perf);
  const [g, setG] = useState<Brain | null>(null);
  const [err, setErr] = useState("");
  const [picked, setPicked] = useState<BrainNode | null>(null);
  useEffect(() => { api<Brain>("/city/brain").then(setG).catch((e) => setErr((e as Error).message)); }, []);
  const pos = useMemo(() => (g ? layout(g) : new Map()), [g]);
  const pick = (n: BrainNode) => setPicked(n);
  return (
    <aside className="panel-side brain-panel hud-panel" aria-label="second brain" data-panel="brain">
      <header>
        <h2>SECOND BRAIN</h2>
        <button className="close" onClick={() => setFocus(null)} aria-label="Close">×</button>
      </header>
      <div className="panel-body">
        {err && <p className="muted">Couldn't load the memory graph ({err}).</p>}
        {!g && !err && <p className="muted">Loading…</p>}
        {g && (
          <>
            <p className="muted brain-counts">
              {g.counts.memory ?? 0} memories · {g.counts.hub ?? 0} kinds · {g.counts.business ?? 0} businesses
              {g.names_shown ? ` · ${g.counts.customer ?? 0} customers (names: you only)` : " · customer names: owner only"}
            </p>
            <div className="brain-stage" data-nodes={g.nodes.length}>
              {perf ? <Flat g={g} pos={pos} pick={pick} picked={picked?.id ?? null} /> : (
                <Canvas dpr={[1, 1.5]} camera={{ position: [0, 0, 9], fov: 50 }}
                  gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}>
                  <Graph g={g} pos={pos} pick={pick} picked={picked?.id ?? null} />
                </Canvas>
              )}
            </div>
            {g.counts.memory === 0 && <p className="muted">No memories yet. Jackson remembers what you tell it and what its runs learn.</p>}
            <ul className="brain-legend">
              {(["business", "hub", "memory", g.names_shown ? "customer" : "customers"] as const).map((t) => (
                <li key={t}><span style={{ background: NODE_COLOR[t] }} />{t}</li>))}
            </ul>
            <div className="brain-list" aria-label="Memories">
              {g.nodes.filter((n) => n.type !== "core").map((n) => (
                <button key={n.id} type="button" className={`bn t-${n.type}${picked?.id === n.id ? " on" : ""}`}
                  data-node={n.id} onClick={() => pick(n)}>{n.label}</button>
              ))}
            </div>
            {picked && (
              <div className="brain-pick" role="status" data-picked={picked.id}>
                <b>{picked.label}</b>
                {picked.content && <p>{picked.content}</p>}
                <small>
                  {picked.type}{picked.kind ? ` · ${picked.kind}` : ""}
                  {picked.epistemic ? ` · ${picked.epistemic}` : ""}
                  {picked.confidence != null ? ` · ${Math.round(picked.confidence * 100)}% confidence` : ""}
                  {picked.source ? ` · from ${picked.source}` : ""}
                  {picked.owner_only ? " · owner only" : ""}
                  {picked.purchases != null ? ` · ${picked.purchases} purchase(s) · ${picked.status}` : ""}
                  {picked.note ? ` · ${picked.note}` : ""}
                  {picked.at ? ` · ${new Date(picked.at).toLocaleDateString()}` : ""}
                </small>
              </div>
            )}
          </>
        )}
        <RunHistory />
      </div>
    </aside>
  );
}
