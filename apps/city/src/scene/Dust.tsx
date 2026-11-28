// Subtle particle dust (ADR-073): a few hundred faint motes drifting slowly through the
// city's air. Scenery only; skipped in low-power mode (phones).
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { seeded } from "../lib/rand";

const N = 420;
const SPAN = 160;

export function Dust() {
  const ref = useRef<THREE.Points>(null);
  const geo = useMemo(() => {
    const r = seeded(73);
    const pos = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) {
      pos[i * 3] = (r() - 0.5) * SPAN;
      pos[i * 3 + 1] = 2 + r() * 40;
      pos[i * 3 + 2] = (r() - 0.5) * SPAN;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    return g;
  }, []);
  useFrame(({ clock }) => {
    if (ref.current) {
      ref.current.rotation.y = clock.elapsedTime * 0.006;
      ref.current.position.y = Math.sin(clock.elapsedTime * 0.15) * 0.8;
    }
  });
  return (
    <points ref={ref} geometry={geo} name="dust">
      <pointsMaterial size={0.16} color="#8fdcff" transparent opacity={0.35} depthWrite={false}
        sizeAttenuation toneMapped={false} />
    </points>
  );
}
