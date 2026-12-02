// The Jarvis core (ADR-103): a holographic reactor orb at the heart of the screen. Four
// states, each driven by something real: idle (slow breathing), listening (the mic is open:
// rings tighten), thinking (a question or command is in flight: rings spin and particles
// stream in), speaking (a spoken reply is playing: the orb pulses with its loudness).
// Click it to open the Jarvis panel. In performance mode (default on phones) it is drawn
// with SVG instead of a second WebGL canvas.
import { Canvas, useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { seeded } from "../lib/rand";
import { IdleGate } from "../scene/IdleGate";
import { useCity, type JarvisState } from "../lib/store";

const CYAN = new THREE.Color("#38e8ff");
const AMBER = new THREE.Color("#ffb020");
const GREEN = new THREE.Color("#40e0a0");
const VIOLET = new THREE.Color("#a98bff");
/** ADR-123: one colour per state, so the state reads at a glance. */
export const STATE_COLOR: Record<JarvisState, THREE.Color> = {
  idle: CYAN, listening: AMBER, thinking: VIOLET, speaking: GREEN,
};

function Ring({ r, seg, speed, tilt, tight }: {
  r: number; seg: number; speed: number; tilt: number; tight: number;
}) {
  const g = useRef<THREE.Group>(null);
  const parts = useMemo(() => Array.from({ length: seg }, (_, i) => i), [seg]);
  const arc = (Math.PI * 2) / seg * 0.72;
  useFrame((_, dt) => {
    const st = useCity.getState().jarvis.state;
    const s = st === "thinking" ? speed * 5 : st === "listening" ? speed * 2 : speed;
    if (g.current) {
      g.current.rotation.z += dt * s;
      const k = st === "listening" ? tight : 1;
      g.current.scale.lerp(new THREE.Vector3(k, k, k), Math.min(1, dt * 6));
    }
  });
  return (
    <group ref={g} rotation={[tilt, 0, 0]}>
      {parts.map((i) => (
        <mesh key={i} rotation={[0, 0, (i / seg) * Math.PI * 2]}>
          <torusGeometry args={[r, 0.022, 6, 24, arc]} />
          <meshBasicMaterial color={CYAN} transparent opacity={0.85} toneMapped={false} />
        </mesh>
      ))}
    </group>
  );
}

function Particles() {
  const N = 220;
  const pts = useRef<THREE.Points>(null);
  const seed = useMemo(() => {
    const a = new Float32Array(N * 3);
    const rand = seeded(103);
    for (let i = 0; i < N; i++) {
      const r = 1.6 + rand() * 1.4, t = rand() * Math.PI * 2;
      const p = Math.acos(2 * rand() - 1);
      a.set([r * Math.sin(p) * Math.cos(t), r * Math.sin(p) * Math.sin(t), r * Math.cos(p)], i * 3);
    }
    return a;
  }, []);
  const pos = useMemo(() => seed.slice(), [seed]);
  useFrame((_, dt) => {
    const st = useCity.getState().jarvis.state;
    const geo = pts.current?.geometry;
    if (!geo) return;
    const arr = geo.attributes.position!.array as Float32Array;
    for (let i = 0; i < N; i++) {
      const x = arr[i * 3]!, y = arr[i * 3 + 1]!, z = arr[i * 3 + 2]!;
      const d = Math.hypot(x, y, z);
      if (st === "thinking") {  // streaming in from the data
        const k = Math.max(0, 1 - dt * 1.6);
        if (d < 0.55) arr.set(seed.subarray(i * 3, i * 3 + 3), i * 3);
        else arr.set([x * k, y * k, z * k], i * 3);
      } else {  // drifting back out, slowly
        const o = seed.subarray(i * 3, i * 3 + 3);
        arr.set([x + (o[0]! - x) * dt, y + (o[1]! - y) * dt, z + (o[2]! - z) * dt], i * 3);
      }
    }
    geo.attributes.position!.needsUpdate = true;
  });
  return (
    <points ref={pts}>
      <bufferGeometry><bufferAttribute attach="attributes-position" args={[pos, 3]} /></bufferGeometry>
      <pointsMaterial size={0.035} color={CYAN} transparent opacity={0.7} toneMapped={false} />
    </points>
  );
}

function Core() {
  const core = useRef<THREE.Mesh>(null);
  const glass = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => {
    const { state, level } = useCity.getState().jarvis;
    const t = clock.elapsedTime;
    const pulse = state === "speaking" ? 1 + level * 0.6
      : state === "thinking" ? 1 + Math.sin(t * 9) * 0.06
      : 1 + Math.sin(t * 1.2) * 0.05;  // idle: slow breathing
    core.current?.scale.setScalar(pulse);
    const m = core.current?.material as THREE.MeshBasicMaterial | undefined;
    if (m) m.color.copy(STATE_COLOR[state]).multiplyScalar(1.4 + (pulse - 1) * 3);
    if (glass.current) glass.current.rotation.y = t * 0.2;
  });
  return (
    <>
      <mesh ref={core}><icosahedronGeometry args={[0.42, 2]} />
        <meshBasicMaterial color={CYAN} toneMapped={false} wireframe /></mesh>
      <mesh ref={glass}><sphereGeometry args={[0.7, 32, 24]} />
        <meshPhysicalMaterial color="#0b2a3a" transparent opacity={0.28} roughness={0.05}
          metalness={0.1} clearcoat={1} emissive="#0b3b52" emissiveIntensity={0.6} /></mesh>
      <Ring r={0.95} seg={12} speed={0.25} tilt={0.2} tight={0.82} />
      <Ring r={1.2} seg={20} speed={-0.15} tilt={1.2} tight={0.78} />
      <Ring r={1.45} seg={6} speed={0.1} tilt={-0.6} tight={0.85} />
      <Particles />
    </>
  );
}

function SvgOrb({ state }: { state: JarvisState }) {
  return (
    <svg viewBox="-50 -50 100 100" className={`jc-svg ${state}`} aria-hidden="true">
      <circle r="13" className="jc-core" />
      <circle r="22" className="jc-ring r1" />
      <circle r="31" className="jc-ring r2" />
      <circle r="40" className="jc-ring r3" />
    </svg>
  );
}

const LABEL: Record<JarvisState, string> = {
  idle: "JARVIS · IDLE", listening: "LISTENING", thinking: "THINKING", speaking: "SPEAKING",
};

export function JarvisCore() {
  const { state, open } = useCity((s) => s.jarvis);
  const perf = useCity((s) => s.perf);
  const setJarvis = useCity((s) => s.setJarvis);
  return (
    <button type="button" id="jarvis-core" className={`jarvis-core ${state}${open ? " open" : ""}`}
      data-state={state} aria-expanded={open} aria-controls="jarvis-console"
      aria-label={`Jarvis (${state}). ${open ? "Close" : "Open"} the Jarvis panel`}
      onClick={() => setJarvis({ open: !open })}>
      <span className="jc-stage">
        {perf ? <SvgOrb state={state} /> : (
          <Canvas dpr={[1, 1.5]} camera={{ position: [0, 0, 4.6], fov: 45 }}
            gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}>
            <IdleGate />
            <ambientLight intensity={0.6} /><pointLight position={[2, 3, 4]} intensity={20} />
            <Core />
          </Canvas>
        )}
      </span>
      <span className="jc-label">{LABEL[state]}</span>
      <span className="jc-states" aria-hidden="true">
        {(["idle", "listening", "thinking", "speaking"] as const).map((k) => (
          <i key={k} className={`s-${k}${k === state ? " on" : ""}`} data-jstate={k}>{k}</i>
        ))}
      </span>
    </button>
  );
}
