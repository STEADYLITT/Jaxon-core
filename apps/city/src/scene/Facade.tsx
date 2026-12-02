// ADR-131: believable buildings. Steel-and-glass facades with rows of window panes, a
// ground-floor entrance with a door, awning and plaque, rooftop plant (AC units), a sign on
// every building, soft ground shading, and a style per kind of business: a university
// campus, a sales tower, an agency studio, an e-commerce warehouse. Scenery only: the LIT
// windows are still only the real agents (layout.windows); these panes stay dark glass.
// Neon is kept for edge lighting and status lights.
import { useFrame, useThree } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { BUILDING_W, FLOOR_H, LOBBY_H } from "../lib/layout";
import { bright } from "./Architecture";

export type Kind = "campus" | "tower" | "studio" | "warehouse" | "office";

/** A department's line decides how its building looks. */
export function buildingKind(key: string): Kind {
  if (key === "courses") return "campus";
  if (["sales", "finance", "legal"].includes(key)) return "tower";
  if (["agency", "marketing", "creators", "influencers", "clips"].includes(key)) return "studio";
  if (key === "ecommerce") return "warehouse";
  return "office";
}

const FACADE: Record<Kind, { base: string; frame: string; pane: string; cols: number }> = {
  campus: { base: "#4a3a33", frame: "#6b5546", pane: "#121826", cols: 4 },      // brick, deep panes
  tower: { base: "#1d2433", frame: "#8a97ab", pane: "#0c1424", cols: 8 },       // steel and glass
  studio: { base: "#262236", frame: "#4b4366", pane: "#141a2e", cols: 3 },      // big studio panes
  warehouse: { base: "#2b2f36", frame: "#565d68", pane: "#1a1f27", cols: 6 },   // ribbed metal
  office: { base: "#1f2534", frame: "#5f6b80", pane: "#0e1626", cols: 6 },
};

const texCache = new Map<string, THREE.CanvasTexture>();

/** Rows of dark window panes in a steel (or brick) frame, one floor per row. */
function facadeTexture(kind: Kind): THREE.CanvasTexture | null {
  if (typeof document === "undefined") return null;
  let t = texCache.get(kind);
  if (t) return t;
  const f = FACADE[kind];
  const c = document.createElement("canvas");
  c.width = 256; c.height = 128; // one floor high
  const g = c.getContext("2d");
  if (!g) return null;
  g.fillStyle = f.base; g.fillRect(0, 0, 256, 128);
  const w = 256 / f.cols;
  for (let i = 0; i < f.cols; i++) {
    g.fillStyle = f.frame; g.fillRect(i * w, 0, 3, 128); // mullions
    const grad = g.createLinearGradient(0, 18, 0, 108); // a sky reflection down each pane
    grad.addColorStop(0, "#2a3552"); grad.addColorStop(0.45, f.pane); grad.addColorStop(1, "#05070d");
    g.fillStyle = grad;
    if (kind === "campus") { // arched windows
      g.beginPath(); g.moveTo(i * w + 10, 108); g.lineTo(i * w + 10, 40);
      g.arc(i * w + w / 2, 40, w / 2 - 10, Math.PI, 0); g.lineTo(i * w + w - 10, 108); g.fill();
    } else if (kind === "warehouse") { // ribbed cladding with a high clerestory strip
      for (let k = 0; k < w; k += 6) { g.fillStyle = "#353b45"; g.fillRect(i * w + k, 0, 2, 128); }
      g.fillStyle = grad; g.fillRect(i * w + 8, 10, w - 16, 26);
    } else g.fillRect(i * w + 6, 16, w - 12, 92);
  }
  g.fillStyle = f.frame; g.fillRect(0, 120, 256, 8); // the floor slab line
  t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  texCache.set(kind, t);
  return t;
}

const matCache = new Map<string, THREE.MeshStandardMaterial>();

/** The facade skin for a shaft h high (repeats one row per floor). */
export function facadeMaterial(kind: Kind, h: number, color: string): THREE.MeshStandardMaterial {
  const rows = Math.max(1, Math.round(h / FLOOR_H));
  const key = `${kind}|${rows}|${color}`;
  let m = matCache.get(key);
  if (!m) {
    const tex = facadeTexture(kind)?.clone() ?? null;
    if (tex) { tex.repeat.set(1, rows); tex.needsUpdate = true; }
    m = new THREE.MeshStandardMaterial({
      map: tex, color: "#ffffff", metalness: kind === "tower" ? 0.75 : 0.35,
      roughness: kind === "campus" ? 0.8 : 0.28, emissive: new THREE.Color(color),
      emissiveIntensity: 0.025,
    });
    matCache.set(key, m);
  }
  return m;
}

const signCache = new Map<string, THREE.CanvasTexture>();

/** A lit sign with the building's name (drawn once per name and colour). */
function signTexture(text: string, color: string, plaque = false): THREE.CanvasTexture | null {
  if (typeof document === "undefined") return null;
  const key = `${text}|${color}|${plaque}`;
  let t = signCache.get(key);
  if (t) return t;
  const c = document.createElement("canvas");
  c.width = 512; c.height = plaque ? 192 : 128;
  const g = c.getContext("2d");
  if (!g) return null;
  g.fillStyle = plaque ? "#d8c79a" : "#070a14"; g.fillRect(0, 0, c.width, c.height);
  g.strokeStyle = plaque ? "#7a6532" : color; g.lineWidth = plaque ? 10 : 6;
  g.strokeRect(4, 4, c.width - 8, c.height - 8);
  g.fillStyle = plaque ? "#2b2210" : color;
  g.textAlign = "center"; g.textBaseline = "middle";
  let size = plaque ? 44 : 64;
  g.font = `bold ${size}px sans-serif`;
  while (g.measureText(text).width > c.width - 40 && size > 18) {
    size -= 2; g.font = `bold ${size}px sans-serif`;
  }
  g.fillText(text, c.width / 2, c.height / 2 + (plaque ? -18 : 0));
  if (plaque) { g.font = "28px sans-serif"; g.fillText("Jackson Vale · agents at work", c.width / 2, c.height / 2 + 34); }
  t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  signCache.set(key, t);
  return t;
}

/** Shows its children only when the camera is close (signs read up close, vanish far). */
function Near({ dist, children }: { dist: number; children: React.ReactNode }) {
  const g = useRef<THREE.Group>(null);
  const { camera } = useThree();
  const p = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    if (!g.current) return;
    g.current.getWorldPosition(p);
    g.current.visible = camera.position.distanceTo(p) < dist;
  });
  return <group ref={g}>{children}</group>;
}

function Sign({ text, color, w, h, plaque = false }: {
  text: string; color: string; w: number; h: number; plaque?: boolean;
}) {
  const tex = useMemo(() => signTexture(text, color, plaque), [text, color, plaque]);
  return (
    <mesh>
      <planeGeometry args={[w, h]} />
      <meshBasicMaterial map={tex ?? undefined} toneMapped={false}
        color={plaque ? "#ffffff" : new THREE.Color("#ffffff").multiplyScalar(1.6)} />
    </mesh>
  );
}

/** Rooftop plant: AC units and a vent stack (every building has some). */
function RoofPlant({ y, seed }: { y: number; seed: number }) {
  const spots: [number, number][] = [[-1.6, -1.4], [1.3, -1.6], [-1.2, 1.5]];
  return (
    <group position-y={y}>
      {spots.slice(0, 2 + (seed % 2)).map(([x, z], i) => (
        <group key={i} position={[x, 0, z]}>
          <mesh position-y={0.35}><boxGeometry args={[1.1, 0.7, 0.9]} />
            <meshStandardMaterial color="#5d6573" metalness={0.6} roughness={0.5} /></mesh>
          <mesh position-y={0.71} rotation-x={-Math.PI / 2}><circleGeometry args={[0.3, 16]} />
            <meshStandardMaterial color="#2a2f38" /></mesh>
        </group>
      ))}
    </group>
  );
}

/** Soft shading on the ground around the base (a cheap ambient-occlusion look). */
let aoTex: THREE.CanvasTexture | null = null;
function aoTexture(): THREE.CanvasTexture | null {
  if (aoTex || typeof document === "undefined") return aoTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  if (!g) return null;
  const grad = g.createRadialGradient(64, 64, 20, 64, 64, 64);
  grad.addColorStop(0, "rgba(0,0,0,0.75)"); grad.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = grad; g.fillRect(0, 0, 128, 128);
  aoTex = new THREE.CanvasTexture(c);
  return aoTex;
}

/** Everything at street level and on the roof that makes a tower read as a real building.
 *  Local coordinates: the building's front faces +z (the group is already rotated). */
export function Storefront({ name, kind, h, color, slot, crown }: {
  name: string; kind: Kind; h: number; color: string; slot: number; crown: number;
}) {
  const W = BUILDING_W;
  const front = W / 2 + 0.02;
  const ao = useMemo(aoTexture, []);
  const tall = h > LOBBY_H + FLOOR_H * 2;
  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position-y={0.31}>
        <planeGeometry args={[W * 2.4, W * 2.4]} />
        <meshBasicMaterial map={ao ?? undefined} transparent depthWrite={false} />
      </mesh>
      {/* the entrance: a recessed door with a glowing frame, an awning above it */}
      <group position={[0, 0.3, front]}>
        <mesh position-y={1.3}><boxGeometry args={[2.1, 2.6, 0.12]} />
          <meshStandardMaterial color="#0a0d16" metalness={0.8} roughness={0.2} /></mesh>
        <mesh position={[0, 1.3, 0.07]}><planeGeometry args={[1.9, 2.4]} />
          <meshBasicMaterial color={bright("#ffd9a0", 0.55)} transparent opacity={0.55} toneMapped={false} /></mesh>
        <mesh position={[0, 2.95, 0.7]} rotation-x={0.22}>
          <boxGeometry args={[kind === "studio" ? W : 3.2, 0.12, 1.5]} />
          <meshStandardMaterial color={new THREE.Color(color).multiplyScalar(0.45)} roughness={0.6} />
        </mesh>
        <Near dist={70}>
          <group position={[1.75, 1.5, 0.08]}><Sign text={name} color={color} w={1.2} h={0.45} plaque /></group>
        </Near>
      </group>
      {kind === "campus" && ( // a stone portico with columns in front of the door
        <group position={[0, 0.3, front + 1.4]}>
          {[-1.8, -0.6, 0.6, 1.8].map((x) => (
            <mesh key={x} position={[x, 1.6, 0]}><cylinderGeometry args={[0.18, 0.2, 3.2, 12]} />
              <meshStandardMaterial color="#cfc6b4" roughness={0.8} /></mesh>
          ))}
          <mesh position-y={3.35}><boxGeometry args={[4.6, 0.3, 1.2]} />
            <meshStandardMaterial color="#cfc6b4" roughness={0.8} /></mesh>
        </group>
      )}
      {kind === "warehouse" && ( // a low loading annex with roll-up doors
        <group position={[W * 0.95, 0.3, 0]}>
          <mesh position-y={1.6}><boxGeometry args={[W * 0.9, 3.2, W * 1.1]} />
            <meshStandardMaterial color="#3a4048" metalness={0.5} roughness={0.55} /></mesh>
          {[-1.4, 1.4].map((z) => (
            <mesh key={z} position={[W * 0.46, 1.2, z]} rotation-y={Math.PI / 2}>
              <planeGeometry args={[2, 2.2]} />
              <meshStandardMaterial color="#6b737e" metalness={0.6} roughness={0.4} side={THREE.DoubleSide} />
            </mesh>
          ))}
        </group>
      )}
      <RoofPlant y={h + 0.3} seed={slot} />
      <Near dist={140}>
        {tall ? ( // a rooftop sign on towers
          <group position={[0, h + crown + 1.3, 0]}>
            <mesh position-y={-0.9}><boxGeometry args={[0.12, 1.4, 0.12]} />
              <meshStandardMaterial color="#2a2f3a" /></mesh>
            <group position-z={0.06}><Sign text={name} color={color} w={W * 1.05} h={W * 0.26} /></group>
            <group rotation-y={Math.PI} position-z={-0.06}><Sign text={name} color={color} w={W * 1.05} h={W * 0.26} /></group>
          </group>
        ) : ( // a wall sign on smaller buildings
          <group position={[0, Math.max(h - 0.9, LOBBY_H - 0.6), front + 0.05]}>
            <Sign text={name} color={color} w={W * 0.9} h={W * 0.22} />
          </group>
        )}
      </Near>
    </group>
  );
}
