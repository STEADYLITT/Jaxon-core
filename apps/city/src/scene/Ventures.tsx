// Venture build sites (ADR-066): each of Jackson's ventures stands on its own empty lot.
// A proposed venture is a blue hologram of the building, waiting for Steady's one OK. Once
// approved, the real building rises floor by floor with its plan: its height is the share
// of steps finished (real LaunchStep rows). An amber beacon means it is waiting on Steady for
// one thing. Clicking a site flies the camera to it.
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { ventureLots, ventureProgress } from "../lib/layout";
import { useCity } from "../lib/store";
import type { Venture } from "../lib/types";
import { Label, hoverProps } from "./labels";

const FULL_H = 24; // a finished venture's height
const W = 8;
const HOLO = new THREE.Color("#5ec8ff").multiplyScalar(1.6);
const AMBER = new THREE.Color("#ffb020").multiplyScalar(3);

function Site({ v, at }: { v: Venture; at: [number, number, number] }) {
  const crane = useRef<THREE.Group>(null);
  const beacon = useRef<THREE.Mesh>(null);
  const built = v.status === "proposed" ? 0 : ventureProgress(v);
  const h = Math.max(v.status === "proposed" ? 0.6 : 2.4, built * FULL_H); // approved: ground floor up
  const frame = useMemo(() => new THREE.EdgesGeometry(new THREE.BoxGeometry(W + 0.6, FULL_H,
    W + 0.6)), []);
  useFrame(({ clock }) => { // scenery motion only: the crane turns while work is underway
    if (crane.current && v.status === "active" && built < 1) {
      crane.current.rotation.y = Math.sin(clock.elapsedTime * 0.25) * 1.2;
    }
    const m = beacon.current?.material as THREE.MeshBasicMaterial | undefined;
    if (m) m.opacity = 0.55 + Math.sin(clock.elapsedTime * 4) * 0.4;
  });
  const dim = v.status === "paused";
  return (
    <group position={at} name={`venture-${v.id}`}
      onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "venture", id: v.id }); }}
      {...hoverProps(`v:${v.id}`)}>
      <mesh position-y={0.3}>
        <boxGeometry args={[W + 2, 0.12, W + 2]} />
        <meshStandardMaterial color="#2b2a3a" metalness={0.3} roughness={0.8} />
      </mesh>
      {v.status === "proposed" ? (
        <mesh position-y={FULL_H / 2 + 0.3}>
          <boxGeometry args={[W, FULL_H, W]} />
          <meshBasicMaterial color={HOLO} transparent opacity={0.12} depthWrite={false}
            toneMapped={false} />
        </mesh>
      ) : (
        <mesh position-y={h / 2 + 0.3}>
          <boxGeometry args={[W, h, W]} />
          <meshPhysicalMaterial color={dim ? "#2a2c3a" : "#16204a"} metalness={0.6}
            roughness={0.2} clearcoat={1} emissive={dim ? "#000000" : "#0c1840"} />
        </mesh>
      )}
      {/* scaffolding: the outline of the finished building */}
      <lineSegments geometry={frame} position-y={FULL_H / 2 + 0.3}>
        <lineBasicMaterial color={v.status === "proposed" ? HOLO : "#6d6a86"} transparent
          opacity={v.status === "proposed" ? 0.8 : 0.45} toneMapped={false} />
      </lineSegments>
      {v.status !== "proposed" && built < 1 && (
        <group ref={crane} position={[W / 2 + 0.8, 0, -W / 2 - 0.8]}>
          <mesh position-y={(FULL_H + 4) / 2}>
            <boxGeometry args={[0.35, FULL_H + 4, 0.35]} />
            <meshStandardMaterial color="#d8a020" metalness={0.5} roughness={0.4} />
          </mesh>
          <mesh position={[-4, FULL_H + 3.8, 0]}>
            <boxGeometry args={[10, 0.3, 0.3]} />
            <meshStandardMaterial color="#d8a020" metalness={0.5} roughness={0.4} />
          </mesh>
        </group>
      )}
      {v.waiting > 0 && (
        <mesh ref={beacon} position-y={Math.max(h, 1) + 1.2}>
          <sphereGeometry args={[0.55, 12, 10]} />
          <meshBasicMaterial color={AMBER} transparent toneMapped={false} />
        </mesh>
      )}
      <Label position={[0, (v.status === "proposed" ? FULL_H : Math.max(h, 4)) + 3, 0]}
        className="label venture" owner={`v:${v.id}`}>
        <b>{v.title.slice(0, 40)}</b>
        {v.status === "proposed"
          ? <span className="dim">Proposed: waiting for your OK</span>
          : <>
            <span className="bar"><span style={{ width: `${Math.round(built * 100)}%` }} /></span>
            <span className="dim">{v.done}/{v.steps} steps done{v.status === "paused" ? " · paused" : ""}
              {v.failed ? ` · ${v.failed} failed` : ""}{v.skipped ? ` · ${v.skipped} skipped` : ""}</span>
          </>}
        {v.ask ? <span className="ask">Needs you: {v.ask.slice(0, 80)}</span> : null}
      </Label>
    </group>
  );
}

export function VentureSites({ count, extra = 0 }: { count: number; extra?: number }) {
  const ventures = useCity((st) => st.snapshot?.ventures) ?? [];
  const share = useCity((st) => st.shareToken);
  const companies = useCity((st) => st.snapshot?.companies?.length ?? 0);
  const lots = ventureLots(count, extra, companies);
  if (share) return null; // a client's read-only link never sees Steady's ventures
  return (
    <group name="venture-sites">
      {ventures.slice(0, lots.length).map((v, i) => <Site key={v.id} v={v} at={lots[i]!} />)}
    </group>
  );
}
