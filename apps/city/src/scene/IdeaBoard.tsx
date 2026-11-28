// The plaza's holographic Opportunities board (ADR-061): Jackson's top sourced ideas, each
// with its probability and (when its numbers are sourced) its monthly profit. Real rows
// only; when there are none it says so. Clicking it opens Jackson's home in the console.
import { useFrame } from "@react-three/fiber";
import { useRef } from "react";
import * as THREE from "three";

import { useCity } from "../lib/store";
import { Label } from "./labels";

const GOLD = new THREE.Color("#f0b040").multiplyScalar(2);

export function IdeaBoard() {
  const ideas = useCity((st) => st.snapshot?.ideas) ?? [];
  const ventures = useCity((st) => st.snapshot?.ventures) ?? [];
  const share = useCity((st) => st.shareToken);
  const scan = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => { // a slow scan line: scenery, not data
    if (scan.current) scan.current.position.y = 1.4 + ((clock.elapsedTime * 0.6) % 1) * 6.2;
  });
  if (share) return null; // a client's read-only view never sees Steady's ideas
  return (
    <group position={[6.2, 0, 6.2]} rotation-y={-Math.PI / 5} name="idea-board"
      onClick={(e) => { e.stopPropagation(); window.location.assign("/console#jackson"); }}
      onPointerOver={() => { document.body.style.cursor = "pointer"; }}
      onPointerOut={() => { document.body.style.cursor = ""; }}>
      {[-3.1, 3.1].map((x) => (
        <mesh key={x} position={[x, 2.4, 0]}>
          <cylinderGeometry args={[0.07, 0.07, 4.8, 6]} />
          <meshStandardMaterial color="#2a2840" metalness={0.8} roughness={0.3} />
        </mesh>
      ))}
      <mesh position={[0, 4.6, 0]}>
        <planeGeometry args={[6.4, 6.6]} />
        <meshBasicMaterial color="#1a2a55" transparent opacity={0.28} side={THREE.DoubleSide}
          depthWrite={false} toneMapped={false} />
      </mesh>
      <mesh position={[0, 7.95, 0.01]}>
        <planeGeometry args={[6.4, 0.06]} />
        <meshBasicMaterial color={GOLD} toneMapped={false} />
      </mesh>
      <mesh ref={scan} position={[0, 1.4, 0.02]}>
        <planeGeometry args={[6.3, 0.03]} />
        <meshBasicMaterial color="#5ee7ff" transparent opacity={0.45} toneMapped={false} />
      </mesh>
      <Label position={[0, 4.7, 0.05]} className="label board">
        <b>OPPORTUNITIES</b>
        {ideas.length === 0
          ? <span className="none">No sourced ideas yet</span>
          : ideas.map((i) => (
            <span key={i.id} className="row">
              <em>{Math.round(i.probability * 100)}%</em> {i.title.slice(0, 34)}
              {i.monthly_profit_usd != null ? <i> ${Math.round(i.monthly_profit_usd).toLocaleString()}/mo</i> : null}
            </span>
          ))}
        {ventures.length > 0 && <b className="sub">VENTURES</b>}
        {ventures.slice(0, 4).map((v) => (
          <span key={v.id} className={`row venture ${v.status}`}>
            <em>{v.status === "proposed" ? "OK?" : `${v.done}/${v.steps}`}</em> {v.title.slice(0, 30)}
            {v.waiting > 0 ? <i className="ask"> needs you</i> : null}
          </span>
        ))}
      </Label>
    </group>
  );
}
