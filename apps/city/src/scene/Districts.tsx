// Company districts (ADR-070): every business is its own company. On its lot stand the
// company's CEO tower (the Brain) and four chief towers (CMO, CRO, COO, CFO). A chief tower
// has one floor per agent that is really ready (built, connected, switched on), so towers
// grow as Steady connects hands. Glowing lines run from Jackson Vale (the holding company on
// the centre plaza) to each CEO tower and on to its chiefs; they pulse only while that
// company has work running. Every number comes from real rows (Rule Zero).
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { companyLots } from "../lib/layout";
import { seeded } from "../lib/rand";
import { useCity } from "../lib/store";
import type { CompanyDistrict } from "../lib/types";
import { Label, hoverProps } from "./labels";

/** ADR-073: one accent colour per company (stable from its id), shared by all five towers. */
const ACCENTS = ["#5ee7ff", "#ff5fd2", "#7dff9a", "#ffd24a", "#a98bff", "#ff8a5e", "#4dd0ff",
  "#e0ff6a"];
export function accentOf(id: string): string {
  let h = 0;
  for (const ch of id) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return ACCENTS[Math.floor(seeded(h)() * ACCENTS.length)] ?? ACCENTS[0]!;
}
const CHIEF_AT: Record<string, [number, number]> = {
  cmo: [-4.6, -4.6], cro: [4.6, -4.6], coo: [-4.6, 4.6], cfo: [4.6, 4.6],
};
const FLOOR = 0.9;
const CEO_H = 14;

function FlowLine({ from, to, live, color }: {
  from: THREE.Vector3; to: THREE.Vector3; live: boolean; color: string;
}) {
  const line = useMemo(() => {
    const g = new THREE.BufferGeometry().setFromPoints([from, to]);
    const m = new THREE.LineBasicMaterial({ color: new THREE.Color(color).multiplyScalar(2),
      transparent: true, opacity: 0.05, toneMapped: false });
    return new THREE.Line(g, m);
  }, [from, to, color]);
  useFrame(({ clock }) => {
    const m = line.material as THREE.LineBasicMaterial;
    m.opacity = live ? 0.4 + Math.sin(clock.elapsedTime * 4) * 0.3 : 0.05; // calm unless working
  });
  return <primitive object={line} />;
}

const CEO_EDGES = new THREE.EdgesGeometry(new THREE.BoxGeometry(3.4, CEO_H, 3.4));
const CHIEF_FRAME = new THREE.EdgesGeometry(new THREE.BoxGeometry(2.4, 12 * FLOOR, 2.4));

function District({ c, at }: { c: CompanyDistrict; at: [number, number, number] }) {
  const beacon = useRef<THREE.Mesh>(null);
  const live = c.running > 0;
  const accent = accentOf(c.id);
  useFrame(({ clock }) => {
    const m = beacon.current?.material as THREE.MeshBasicMaterial | undefined;
    if (m) m.opacity = 0.5 + Math.sin(clock.elapsedTime * 4) * 0.4;
  });
  const top = new THREE.Vector3(at[0], CEO_H + 0.3, at[2]);
  return (
    <>
      <FlowLine from={new THREE.Vector3(0, 8, 0)} to={top} live={live} color={accent} />
      {Object.entries(CHIEF_AT).map(([k, [dx, dz]]) => (
        <FlowLine key={k} from={top} live={live} color={accent}
          to={new THREE.Vector3(at[0] + dx, 0.6 + Math.max(1, c.chiefs[k]?.ready ?? 0) * FLOOR, at[2] + dz)} />
      ))}
      <group position={at} name={`district-${c.id}`}
        onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "company", id: c.id }); }}
        {...hoverProps(`c:${c.id}`)}>
        <mesh position-y={0.3}>
          <boxGeometry args={[15, 0.12, 15]} />
          <meshStandardMaterial color="#232238" metalness={0.4} roughness={0.7} />
        </mesh>
        {/* the Brain: the company's CEO tower */}
        <mesh position-y={CEO_H / 2 + 0.3}>
          <boxGeometry args={[3.4, CEO_H, 3.4]} />
          <meshPhysicalMaterial color="#1d1a3a" metalness={0.7} roughness={0.15} clearcoat={1}
            emissive={c.brain === "ready" ? "#3a2a7a" : "#1a1630"} />
        </mesh>
        <lineSegments geometry={CEO_EDGES} position-y={CEO_H / 2 + 0.3}>
          <lineBasicMaterial color={new THREE.Color(accent).multiplyScalar(1.8)} toneMapped={false} />
        </lineSegments>
        <mesh position-y={CEO_H + 0.5}>
          <boxGeometry args={[3.6, 0.3, 3.6]} />
          <meshBasicMaterial color={new THREE.Color(accent).multiplyScalar(1.6)} toneMapped={false} />
        </mesh>
        {/* four chiefs: one floor per ready agent (of 12) */}
        {Object.entries(CHIEF_AT).map(([k, [dx, dz]]) => {
          const n = c.chiefs[k]?.ready ?? 0;
          const col = new THREE.Color(accent);
          return (
            <group key={k} position={[dx, 0.36, dz]} name={`chief-${c.id}-${k}`}
              onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "company", id: c.id, chief: k }); }}>
              <mesh position-y={0.15}>
                <boxGeometry args={[2.6, 0.3, 2.6]} />
                <meshStandardMaterial color="#2c2a44" />
              </mesh>
              {/* room for 12 agents: a faint frame, filled floor by floor as they're ready */}
              <lineSegments geometry={CHIEF_FRAME} position-y={0.3 + 6 * FLOOR}>
                <lineBasicMaterial color={col} transparent opacity={0.28} toneMapped={false} />
              </lineSegments>
              {Array.from({ length: n }, (_, i) => (
                <mesh key={i} position-y={0.3 + FLOOR * i + FLOOR / 2}>
                  <boxGeometry args={[2.3, FLOOR * 0.82, 2.3]} />
                  <meshStandardMaterial color="#141a33" emissive={col} emissiveIntensity={0.35}
                    metalness={0.5} roughness={0.3} />
                </mesh>
              ))}
            </group>
          );
        })}
        {c.waiting_on_yes > 0 && (
          <mesh ref={beacon} position-y={CEO_H + 1.6}>
            <sphereGeometry args={[0.5, 12, 10]} />
            <meshBasicMaterial color={new THREE.Color("#ffb020").multiplyScalar(3)} transparent toneMapped={false} />
          </mesh>
        )}
        <Label position={[0, CEO_H + 3.2, 0]} className="label district" owner={`c:${c.id}`}>
          <b>{c.name.slice(0, 32)}</b>
          <span className="dim">
            {c.revenue_30d === null ? "no sales yet" : `$${Math.round(c.revenue_30d).toLocaleString()} / 30d`}
            {` · ${Object.values(c.chiefs).reduce((a, x) => a + x.ready, 0)}/${Object.values(c.chiefs).reduce((a, x) => a + x.total, 0)} agents ready`}
          </span>
          {c.waiting_on_yes > 0 ? <span className="ask">{c.waiting_on_yes} waiting on your yes</span> : null}
        </Label>
      </group>
    </>
  );
}

export function Districts({ count, extra }: { count: number; extra: number }) {
  const companies = useCity((st) => st.snapshot?.companies) ?? [];
  const share = useCity((st) => st.shareToken);
  if (share) return null; // a client's read-only link never sees the other companies
  const lots = companyLots(count, extra, companies.length);
  return (
    <group name="districts">
      {companies.slice(0, lots.length).map((c, i) => <District key={c.id} c={c} at={lots[i]!} />)}
    </group>
  );
}
