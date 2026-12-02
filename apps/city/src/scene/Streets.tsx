// The downtown street grid (ADR-060): asphalt avenues and streets, raised sidewalks, lane
// lines, zebra crosswalks at every intersection, street lamps on every block corner, avenue
// and street name signs, the CEO plaza, and empty lots waiting for new departments or
// companies. Scenery only: nothing here moves or counts anything (Rule Zero). The ring
// road's real ticker now runs along Wall St, in front of the plaza.
import { useFrame } from "@react-three/fiber";
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";

import { AVENUES, BLOCK, PITCH, STREET, STREETS, cityHalf, ringsFor } from "../lib/layout";
import { collapse, describeItem } from "../lib/effects";
import { seeded } from "../lib/rand";
import { useCity } from "../lib/store";
import { Label } from "./labels";

const ASPHALT = "#0b0a16";
const WALK = "#1b1830";
const LAMP = new THREE.Color("#ffd9a0").multiplyScalar(3.2);

function Instanced({ items, children }: {
  items: { p: [number, number, number]; s: [number, number, number]; r?: number }[];
  children: React.ReactNode;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const o = new THREE.Object3D();
    items.forEach((it, i) => {
      o.position.set(...it.p);
      o.scale.set(...it.s);
      o.rotation.set(0, it.r ?? 0, 0);
      o.updateMatrix();
      m.setMatrixAt(i, o.matrix);
    });
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [items]);
  return <instancedMesh ref={ref} args={[undefined, undefined, items.length]}>{children}</instancedMesh>;
}

export function Streets({ count, light, extra = 0 }: { count: number; light: boolean; extra?: number }) {
  const R = ringsFor(count + extra);
  const half = cityHalf(count, extra);
  const lines = useMemo(() => Array.from({ length: 2 * R + 2 }, (_, k) => (k - R - 0.5) * PITCH), [R]);
  const blocks = useMemo(() => {
    const out: [number, number][] = [];
    for (let i = -R; i <= R; i++) for (let j = -R; j <= R; j++) out.push([i * PITCH, j * PITCH]);
    return out;
  }, [R]);

  const dashes = useMemo(() => { // centre lane dashes along every avenue and street
    const out: { p: [number, number, number]; s: [number, number, number]; r?: number }[] = [];
    for (const c of lines) {
      for (let t = -half + 2; t < half - 2; t += 5) {
        const nearCross = lines.some((l) => Math.abs(t - l) < STREET / 2 + 1.5);
        if (nearCross) continue;
        out.push({ p: [c, 0.035, t], s: [0.18, 1, 2.2] });
        out.push({ p: [t, 0.035, c], s: [2.2, 1, 0.18] });
      }
    }
    return out;
  }, [lines, half]);

  const zebras = useMemo(() => { // a crosswalk on each side of every intersection
    const out: { p: [number, number, number]; s: [number, number, number]; r?: number }[] = [];
    const off = STREET / 2 + 1.3;
    for (const x of lines) for (const z of lines) {
      for (let k = -4; k <= 4; k++) {
        const w = k * 1.25;
        out.push({ p: [x + w, 0.04, z + off], s: [0.6, 1, 2] });
        out.push({ p: [x + w, 0.04, z - off], s: [0.6, 1, 2] });
        out.push({ p: [x + off, 0.04, z + w], s: [2, 1, 0.6] });
        out.push({ p: [x - off, 0.04, z + w], s: [2, 1, 0.6] });
      }
    }
    return out;
  }, [lines]);

  const lamps = useMemo(() => { // one lamp on each block corner
    const out: { p: [number, number, number]; s: [number, number, number]; r?: number }[] = [];
    const e = BLOCK / 2 + 0.6;
    for (const [x, z] of blocks) for (const [dx, dz] of [[1, 1], [1, -1], [-1, 1], [-1, -1]] as const) {
      out.push({ p: [x + dx * e, 0, z + dz * e], s: [1, 1, 1] });
    }
    return out.filter((_, i) => i % (light ? 4 : 2) === 0); // ADR-073: fewer lamps, calmer streets
  }, [blocks, light]);

  const walk = useCity((st) => st.walk); // ADR-073: road markings only at street level
  return (
    <group name="streets">
      {/* asphalt: one slab under the whole grid (blocks sit on raised sidewalks above it) */}
      <mesh rotation-x={-Math.PI / 2} position-y={0.02} receiveShadow>
        <planeGeometry args={[half * 2, half * 2]} />
        <meshStandardMaterial color={ASPHALT} metalness={0.4} roughness={0.55} />
      </mesh>
      {/* sidewalks: each block is a raised kerbed square; the centre one is the plaza */}
      <Instanced items={blocks.map(([x, z]) => ({ p: [x, 0.12, z] as [number, number, number],
        s: [BLOCK + 2.4, 0.24, BLOCK + 2.4] as [number, number, number] }))}>
        <boxGeometry />
        <meshStandardMaterial color={WALK} metalness={0.5} roughness={0.4} />
      </Instanced>
      <mesh rotation-x={-Math.PI / 2} position-y={0.25}>
        <ringGeometry args={[7.5, 8.1, 64]} />
        <meshBasicMaterial color={new THREE.Color("#f0b040").multiplyScalar(1.6)} toneMapped={false} />
      </mesh>
      {walk && <Instanced items={dashes}>
        <boxGeometry args={[1, 0.02, 1]} />
        <meshBasicMaterial color="#c9a24a" toneMapped={false} />
      </Instanced>}
      {walk && <Instanced items={zebras}>
        <boxGeometry args={[1, 0.02, 1]} />
        <meshBasicMaterial color="#cfd3e6" transparent opacity={0.55} />
      </Instanced>}
      {/* lamps: a dark pole and a warm glowing head (bloom does the light) */}
      <Instanced items={lamps.map((l) => ({ ...l, p: [l.p[0], 2.2, l.p[2]] as [number, number, number] }))}>
        <cylinderGeometry args={[0.08, 0.12, 4.4, 6]} />
        <meshStandardMaterial color="#2a2840" metalness={0.8} roughness={0.3} />
      </Instanced>
      <Instanced items={lamps.map((l) => ({ ...l, p: [l.p[0], 4.5, l.p[2]] as [number, number, number] }))}>
        <sphereGeometry args={[0.28, 10, 8]} />
        <meshBasicMaterial color={LAMP} toneMapped={false} />
      </Instanced>
      {/* empty lots: drawn as FOR LEASE by the Neighborhoods layer (ADR-112) */}
      {!light && <StreetSigns lines={lines} half={half} />}
    </group>
  );
}

/** Avenue names along the front edge, street names along the left edge. */
function StreetSigns({ lines, half }: { lines: number[]; half: number }) {
  const edge = half - STREET / 2;
  return (
    <group name="street-signs">
      {lines.map((x, k) => (
        <Label key={`a${k}`} position={[x, 0.6, edge]} className="label street" near={34}>
          {AVENUES[k % AVENUES.length]}</Label>
      ))}
      {lines.map((z, k) => (
        <Label key={`s${k}`} position={[-edge, 0.6, z]} className="label street" near={34}>
          {STREETS[k % STREETS.length]}</Label>
      ))}
    </group>
  );
}

/** The three newest real events float along Wall St, in front of the plaza. Not drawn since
 *  ADR-073 (the ticker at the bottom of the screen carries the same real events). */
function WallStTicker() {
  const ticker = useCity((st) => st.ticker);
  const replay = useCity((st) => st.replay);
  const items = collapse(replay
    ? replay.events.slice(Math.max(0, replay.index - 499), replay.index + 1).reverse() : ticker, 3);
  const glow = useRef<THREE.MeshBasicMaterial>(null);
  useFrame(({ clock }) => { if (glow.current) glow.current.opacity = 0.35 + Math.sin(clock.elapsedTime) * 0.05; });
  const z = PITCH / 2; // Wall St runs just in front of the plaza block
  return (
    <group name="wall-st-ticker">
      <mesh position={[0, 0.05, z]} rotation-x={-Math.PI / 2}>
        <planeGeometry args={[PITCH * 2, 0.4]} />
        <meshBasicMaterial ref={glow} color="#00e5ff" transparent toneMapped={false} />
      </mesh>
      {items.map((it, i) => (
        <Label key={it.e.id} position={[(i - 1) * 40, 2.4, z]} className="label holo ticker-holo">
          {describeItem(it).slice(0, 40)}</Label>
      ))}
    </group>
  );
}

/** ADR-131: street life that doesn't move: trees on the block corners and cars parked
 *  along the kerbs (fixed, seeded places: scenery only, never data, never animated). */
export function Streetscape({ count, light, extra = 0 }: { count: number; light: boolean; extra?: number }) {
  const R = ringsFor(count + extra);
  const { trees, cars, carColors } = useMemo(() => {
    const rnd = seeded(7300 + R);
    const t: { p: [number, number, number]; s: [number, number, number]; r?: number }[] = [];
    const c: { p: [number, number, number]; s: [number, number, number]; r?: number }[] = [];
    const colors: THREE.Color[] = [];
    const palette = ["#b8c2cc", "#2c3e66", "#7a1f2b", "#d9d4c7", "#1d2028", "#3d5c4a"];
    const corner = BLOCK / 2 - 1.1;
    for (let i = -R; i <= R; i++) for (let j = -R; j <= R; j++) {
      if (i === 0 && j === 0) continue; // the plaza
      for (const [sx, sz] of [[1, 1], [1, -1], [-1, 1], [-1, -1]] as const) {
        if (light && (i + j + sx) % 2) continue;
        const k = 0.85 + rnd() * 0.4;
        t.push({ p: [i * PITCH + sx * corner, 0, j * PITCH + sz * corner], s: [k, k, k] });
      }
    }
    const lines = Array.from({ length: 2 * R + 2 }, (_, k) => (k - R - 0.5) * PITCH);
    for (const line of lines) for (let k = -R; k <= R; k++) {
      for (const side of [1, -1]) {
        if (rnd() < (light ? 0.75 : 0.45)) continue;
        const off = side * (STREET / 2 - 1.7);
        const along = k * PITCH + (rnd() - 0.5) * 6;
        const across = rnd() < 0.5;
        c.push(across ? { p: [line + off, 0, along], s: [1, 1, 1], r: 0 }
          : { p: [along, 0, line + off], s: [1, 1, 1], r: Math.PI / 2 });
        colors.push(new THREE.Color(palette[Math.floor(rnd() * palette.length)]!));
      }
    }
    return { trees: t, cars: c, carColors: colors };
  }, [R, light]);
  const carRef = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = carRef.current;
    if (!m) return;
    carColors.forEach((col, i) => m.setColorAt(i, col));
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
  });
  return (
    <group name="streetscape">
      <Instanced items={trees.map((x) => ({ ...x, p: [x.p[0], 1.1 * x.s[1], x.p[2]] as [number, number, number] }))}>
        <cylinderGeometry args={[0.18, 0.26, 2.2, 6]} />
        <meshStandardMaterial color="#5a4030" roughness={0.9} />
      </Instanced>
      <Instanced items={trees.map((x) => ({ ...x, p: [x.p[0], 2.9 * x.s[1], x.p[2]] as [number, number, number] }))}>
        <icosahedronGeometry args={[1.35, 0]} />
        <meshStandardMaterial color="#2f7a52" emissive="#0f2a1c" roughness={0.8} flatShading />
      </Instanced>
      <CarBodies items={cars} innerRef={carRef} />
      <Instanced items={cars.map((x) => ({ ...x, p: [x.p[0], 1.15, x.p[2]] as [number, number, number] }))}>
        <boxGeometry args={[1.45, 0.55, 2]} />
        <meshStandardMaterial color="#0c111c" metalness={0.8} roughness={0.15} />
      </Instanced>
    </group>
  );
}

function CarBodies({ items, innerRef }: {
  items: { p: [number, number, number]; s: [number, number, number]; r?: number }[];
  innerRef: React.RefObject<THREE.InstancedMesh | null>;
}) {
  useLayoutEffect(() => {
    const m = innerRef.current;
    if (!m) return;
    const o = new THREE.Object3D();
    items.forEach((it, i) => {
      o.position.set(it.p[0], 0.55, it.p[2]);
      o.rotation.set(0, it.r ?? 0, 0);
      o.updateMatrix();
      m.setMatrixAt(i, o.matrix);
    });
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [items, innerRef]);
  return (
    <instancedMesh ref={innerRef} args={[undefined, undefined, items.length]}>
      <boxGeometry args={[1.8, 0.8, 4]} />
      <meshStandardMaterial metalness={0.7} roughness={0.3} />
    </instancedMesh>
  );
}
