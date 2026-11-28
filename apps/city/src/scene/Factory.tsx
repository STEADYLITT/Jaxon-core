// The Agent Factory (ADR-062) on the first empty lot: proposed agents (real AgentSpec
// drafts) wait on its forecourt, amber eyes until a sandbox evaluation passes, then green.
// Steady approves them in its panel; the approved agent then flies to its department's
// floor (a real `agent.hired` event). Agents can only ever propose drafts; the cap holds.
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { factoryPos } from "../lib/layout";
import { useCity } from "../lib/store";
import { Label } from "./labels";

const GOLD = new THREE.Color("#f0b040");

function DraftBot({ x, ready }: { x: number; ready: boolean }) {
  const eyes = useMemo(() => new THREE.Color(ready ? "#39ff88" : "#ffb020").multiplyScalar(3),
    [ready]);
  return (
    <group position={[x, 0, 0]}>
      <mesh position-y={0.75}><cylinderGeometry args={[0.32, 0.4, 0.9, 6]} />
        <meshStandardMaterial color="#3b3290" metalness={0.7} roughness={0.3} /></mesh>
      <mesh position-y={1.45}><boxGeometry args={[0.6, 0.42, 0.42]} />
        <meshStandardMaterial color="#5c4fc0" metalness={0.6} roughness={0.25} /></mesh>
      {[-0.12, 0.12].map((ex) => (
        <mesh key={ex} position={[ex, 1.47, 0.22]}><sphereGeometry args={[0.055, 8, 6]} />
          <meshBasicMaterial color={eyes} toneMapped={false} /></mesh>
      ))}
    </group>
  );
}

export function AgentFactory({ count }: { count: number }) {
  const f = useCity((st) => st.snapshot?.factory);
  const share = useCity((st) => st.shareToken);
  const belt = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => { // the conveyor's light runs only while proposals are waiting
    const m = belt.current?.material as THREE.MeshBasicMaterial | undefined;
    if (m) m.opacity = f?.drafts.length ? 0.35 + Math.sin(clock.elapsedTime * 3) * 0.2 : 0.12;
  });
  if (share) return null; // a client's read-only link never sees Steady's agent pipeline
  const [x, , z] = factoryPos(count);
  const drafts = f?.drafts ?? [];
  const shown = drafts.slice(0, 8);
  return (
    <group position={[x, 0, z]} name="agent-factory"
      onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "factory" }); }}
      onPointerOver={() => { document.body.style.cursor = "pointer"; }}
      onPointerOut={() => { document.body.style.cursor = ""; }}>
      {/* a wide low hall with a saw-tooth roof, at the back of the lot */}
      <mesh position={[0, 2.6, -2.5]}>
        <boxGeometry args={[13, 5.2, 8]} />
        <meshPhysicalMaterial color="#12162e" metalness={0.6} roughness={0.15} clearcoat={1} />
      </mesh>
      {[-4.4, 0, 4.4].map((rx) => (
        <mesh key={rx} position={[rx, 6.1, -2.5]} rotation-z={Math.PI / 4}>
          <boxGeometry args={[2.6, 2.6, 7.8]} />
          <meshPhysicalMaterial color="#1b2244" metalness={0.6} roughness={0.2} clearcoat={1} />
        </mesh>
      ))}
      <mesh position={[0, 5.25, 1.52]}>
        <boxGeometry args={[13.05, 0.08, 0.08]} />
        <meshBasicMaterial color={GOLD.clone().multiplyScalar(2)} toneMapped={false} />
      </mesh>
      <mesh position={[0, 1.6, 1.52]}>
        <planeGeometry args={[4, 3.2]} />
        <meshBasicMaterial color="#5ee7ff" transparent opacity={0.25} toneMapped={false} />
      </mesh>
      {/* the conveyor out to the street, and the waiting proposals on the forecourt */}
      <mesh ref={belt} rotation-x={-Math.PI / 2} position={[0, 0.3, 4.6]}>
        <planeGeometry args={[12, 1.2]} />
        <meshBasicMaterial color="#f0b040" transparent opacity={0.2} toneMapped={false} />
      </mesh>
      {shown.map((d, i) => (
        <group key={d.id} position={[0, 0.25, 4.6]}>
          <DraftBot x={(i - (shown.length - 1) / 2) * 1.45} ready={d.evaluated} />
        </group>
      ))}
      <Label position={[0, 9.4, -2.5]} className="label holo factory">AGENT FACTORY
        <small className="floors">{drafts.length} proposed · {f?.active ?? 0}/{f?.cap ?? 25} active</small>
      </Label>
    </group>
  );
}
