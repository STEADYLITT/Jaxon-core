// Life in the City: everything here moves ONLY because a real event happened (Rule Zero).
// Envelopes ride courier drones with light trails, beams rise from roofs, revenue bursts
// into coins. (The real ticker now runs along Wall St: see Streets.tsx.)
import { Trail } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { beamMs, envelopeMs, walkMs, type Beam, type Envelope, type Ring, type Walker } from "../lib/effects";
import { pointAt, walkerPos } from "../lib/walk";
import { useCity } from "../lib/store";

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

function bright(hex: string, k: number) {
  return new THREE.Color(hex).multiplyScalar(k);
}

/** A small low-poly courier drone: body, four glowing rotors, and the envelope it carries. */
function Drone({ color, sealed }: { color: string; sealed: boolean }) {
  const rotors = useRef<THREE.Group>(null);
  useFrame((_, dt) => { if (rotors.current) rotors.current.rotation.y += dt * 30; });
  const glow = useMemo(() => bright(color, 2.6), [color]);
  return (
    <group>
      <mesh>
        <octahedronGeometry args={[0.42, 0]} />
        <meshStandardMaterial color="#1a1c2e" metalness={0.8} roughness={0.3} emissive={color}
          emissiveIntensity={0.4} />
      </mesh>
      <group ref={rotors} position-y={0.18}>
        {[0, 1, 2, 3].map((i) => (
          <mesh key={i} position={[Math.cos(i * Math.PI / 2) * 0.62, 0, Math.sin(i * Math.PI / 2) * 0.62]}
            rotation-x={-Math.PI / 2}>
            <ringGeometry args={[0.12, 0.22, 12]} />
            <meshBasicMaterial color={glow} toneMapped={false} side={THREE.DoubleSide} />
          </mesh>
        ))}
      </group>
      {/* the envelope hangs below: a glowing card; approvals carry a red wax seal */}
      <group position-y={-0.75}>
        <mesh>
          <boxGeometry args={[1.5, 0.95, 0.06]} />
          <meshStandardMaterial color="#141018" emissive={color} emissiveIntensity={1.4}
            metalness={0.2} roughness={0.4} toneMapped={false} />
        </mesh>
        <mesh position-z={0.04}>
          <planeGeometry args={[1.3, 0.75]} />
          <meshBasicMaterial color={bright(color, 1.8)} toneMapped={false} transparent opacity={0.35} />
        </mesh>
        {sealed && (
          <mesh position-z={0.06}>
            <circleGeometry args={[0.26, 24]} />
            <meshBasicMaterial color={bright("#ff2244", 3.2)} toneMapped={false} />
          </mesh>
        )}
      </group>
    </group>
  );
}

export function EnvelopeFlight({ e, light }: { e: Envelope; light: boolean }) {
  const ref = useRef<THREE.Group>(null);
  const { camera } = useThree();
  const curve = useMemo(() => {
    const a = new THREE.Vector3(...e.from), b = new THREE.Vector3(...e.to);
    const mid = a.clone().lerp(b, 0.5);
    mid.y = Math.max(a.y, b.y) + 3 + a.distanceTo(b) * 0.08; // a visible arc
    return new THREE.QuadraticBezierCurve3(a, mid, b);
  }, [e]);
  const look = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    if (!ref.current) return;
    const t = ease(Math.min((performance.now() - e.start) / envelopeMs(), 1));
    ref.current.position.copy(curve.getPoint(t));
    look.copy(camera.position).setY(ref.current.position.y);
    ref.current.lookAt(look); // the card faces the viewer, the drone stays level
  });
  const trail = useMemo(() => bright(e.color, 2), [e.color]);
  const body = (
    <group ref={ref} position={e.from} name="envelope"
      onClick={(ev) => { ev.stopPropagation(); useCity.getState().setFocus({ kind: "letter", eventId: e.eventId }); }}>
      <group scale={2.6}><Drone color={e.color} sealed={e.sealed} /></group>
    </group>
  );
  if (light) return body; // phones: no trail geometry
  return (
    <Trail width={2.6} length={6} color={trail} attenuation={(w) => w * w} decay={1.2}>
      {body}
    </Trail>
  );
}

/** Task done / failed: a light column from the roof with a shockwave ring at its base. */
export function BeamColumn({ b }: { b: Beam }) {
  const group = useRef<THREE.Group>(null);
  const core = useRef<THREE.MeshBasicMaterial>(null);
  const halo = useRef<THREE.MeshBasicMaterial>(null);
  const ring = useRef<THREE.Mesh>(null);
  const H = 30;
  const c = useMemo(() => bright(b.color, 3), [b.color]);
  useFrame(() => {
    const t = Math.min((performance.now() - b.start) / beamMs(), 1);
    const fade = t < 0.55 ? 1 : 1 - (t - 0.55) / 0.45;
    if (group.current) group.current.scale.y = Math.min(0.05 + t * 3.2, 1);
    if (core.current) core.current.opacity = 0.95 * fade;
    if (halo.current) halo.current.opacity = 0.4 * fade;
    if (ring.current) {
      ring.current.scale.setScalar(1 + t * 6);
      (ring.current.material as THREE.MeshBasicMaterial).opacity = 0.8 * (1 - t);
    }
  });
  return (
    <group position={b.at} name="beam">
      <group ref={group}>
        <mesh position-y={H / 2}>
          <cylinderGeometry args={[0.55, 0.9, H, 12, 1, true]} />
          <meshBasicMaterial ref={core} color={c} transparent toneMapped={false}
            side={THREE.DoubleSide} depthWrite={false} blending={THREE.AdditiveBlending} />
        </mesh>
        <mesh position-y={H / 2}>
          <cylinderGeometry args={[1.8, 3.0, H, 16, 1, true]} />
          <meshBasicMaterial ref={halo} color={c} transparent toneMapped={false}
            side={THREE.DoubleSide} depthWrite={false} blending={THREE.AdditiveBlending} />
        </mesh>
      </group>
      <mesh ref={ring} rotation-x={-Math.PI / 2} position-y={0.1}>
        <ringGeometry args={[1.6, 2.0, 48]} />
        <meshBasicMaterial color={c} transparent toneMapped={false} depthWrite={false}
          side={THREE.DoubleSide} />
      </mesh>
    </group>
  );
}

/** Revenue: the gold beam plus a burst of coins that rise and fall back. */
export function CoinBurst({ b }: { b: Beam }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const N = 36;
  const seeds = useMemo(() => Array.from({ length: N }, (_, i) => {
    const a = (i / N) * Math.PI * 2 * 3.7; // a fixed spiral, not random
    const r = 0.35 + ((i * 37) % 11) / 11;
    return { dx: Math.cos(a) * r, dz: Math.sin(a) * r, up: 9 + ((i * 53) % 7), spin: 4 + (i % 5) };
  }), []);
  const tmp = useMemo(() => new THREE.Object3D(), []);
  useFrame(() => {
    const m = ref.current;
    if (!m) return;
    const t = Math.min((performance.now() - b.start) / beamMs(), 1) * 1.6;
    seeds.forEach((s, i) => {
      tmp.position.set(s.dx * t * 4, s.up * t - 9.8 * t * t * 1.2, s.dz * t * 4);
      tmp.rotation.set(t * s.spin, t * s.spin * 0.7, 0);
      tmp.scale.setScalar(t < 1.45 ? 1 : 0.001);
      tmp.updateMatrix();
      m.setMatrixAt(i, tmp.matrix);
    });
    m.instanceMatrix.needsUpdate = true;
  });
  return (
    <group position={b.at} name="coins">
      <instancedMesh ref={ref} args={[undefined, undefined, N]}>
        <cylinderGeometry args={[0.28, 0.28, 0.06, 14]} />
        <meshStandardMaterial color="#f0b040" metalness={1} roughness={0.25}
          emissive="#f0b040" emissiveIntensity={0.9} toneMapped={false} />
      </instancedMesh>
    </group>
  );
}

/** ADR-121: a real decision or join: a ring that rolls out across the plaza and fades. */
export function RingPulse({ r }: { r: Ring }) {
  const ref = useRef<THREE.Mesh>(null);
  const mat = useRef<THREE.MeshBasicMaterial>(null);
  const c = useMemo(() => bright(r.color, 2.5), [r.color]);
  useFrame(() => {
    const t = Math.min((performance.now() - r.start) / beamMs(), 1);
    if (ref.current) ref.current.scale.setScalar(1 + t * 9);
    if (mat.current) mat.current.opacity = 0.9 * (1 - t);
  });
  return (
    <mesh ref={ref} position={r.at} rotation-x={-Math.PI / 2} name="ring-pulse">
      <ringGeometry args={[1.6, 2.0, 64]} />
      <meshBasicMaterial ref={mat} color={c} transparent opacity={0.9} toneMapped={false}
        depthWrite={false} side={THREE.DoubleSide} />
    </mesh>
  );
}


/** ADR-130: a real agent walking the streets to its building: a small figure with a lamp,
 *  its name above. Moves only because a real event (agent.hired) happened. */
export function WalkerFigure({ w }: { w: Walker }) {
  const ref = useRef<THREE.Group>(null);
  const legs = useRef<THREE.Group>(null);
  const glow = useMemo(() => bright(w.color, 2.4), [w.color]);
  useFrame(() => {
    const g = ref.current;
    if (!g) return;
    const t = Math.min((performance.now() - w.start) / walkMs(), 1);
    const { at, heading } = pointAt(w.path, t);
    const step = Math.sin(performance.now() / 110);
    g.position.set(at[0], Math.abs(step) * 0.12, at[2]);
    g.rotation.y = heading;
    if (legs.current) legs.current.rotation.x = step * 0.5;
    walkerPos.set(w.agentId, [at[0], 1.6, at[2]]);
    if (t >= 1) walkerPos.delete(w.agentId);
  });
  return (
    <group ref={ref} name={`walker-${w.agentId}`} position={w.path[0]}
      onClick={(ev) => { ev.stopPropagation(); useCity.getState().setFocus({ kind: "follow", id: w.agentId }); }}>
      <mesh position-y={1.45}>
        <capsuleGeometry args={[0.38, 0.9, 4, 10]} />
        <meshStandardMaterial color="#1b2236" emissive={w.color} emissiveIntensity={0.55} />
      </mesh>
      <mesh position-y={2.45}>
        <sphereGeometry args={[0.32, 14, 10]} />
        <meshStandardMaterial color="#e8f6ff" emissive={glow} emissiveIntensity={0.35} />
      </mesh>
      <group ref={legs} position-y={0.75}>
        <mesh position={[0.16, -0.35, 0]}><boxGeometry args={[0.16, 0.7, 0.16]} />
          <meshStandardMaterial color="#141a2a" /></mesh>
        <mesh position={[-0.16, -0.35, 0]}><boxGeometry args={[0.16, 0.7, 0.16]} />
          <meshStandardMaterial color="#141a2a" /></mesh>
      </group>
      {w.carry === "memo" && ( /* ADR-220: the memo it carries */
        <mesh position={[0, 1.55, 0.5]}>
          <boxGeometry args={[0.7, 0.48, 0.05]} />
          <meshBasicMaterial color={glow} toneMapped={false} />
        </mesh>
      )}
      {w.carry === "medal" && (
        <mesh position={[0, 1.65, 0.48]}>
          <cylinderGeometry args={[0.3, 0.3, 0.06, 18]} />
          <meshStandardMaterial color="#f0b040" emissive="#f0b040" emissiveIntensity={1.2}
            metalness={1} roughness={0.25} toneMapped={false} />
        </mesh>
      )}
      <mesh position-y={0.02} rotation-x={-Math.PI / 2}>
        <circleGeometry args={[0.9, 20]} />
        <meshBasicMaterial color={glow} transparent opacity={0.35} toneMapped={false} />
      </mesh>
    </group>
  );
}
