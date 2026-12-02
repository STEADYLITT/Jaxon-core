// Neighborhoods (ADR-112): each department's block is tinted with its neighborhood's colour
// and every neighborhood has its name on the ground (the tint never takes a click
// from a building; the breadcrumb, Jarvis and the list zoom to a neighborhood). Empty lots say FOR LEASE:
// room for the next department, company or venture. Nothing moves here; it is a map.
import { useMemo } from "react";
import * as THREE from "three";

import { BLOCK, buildingPos, freeLots } from "../lib/layout";
import { HOODS, hoodAt, hoodOf, type Hood } from "../lib/nav";
import { useCity } from "../lib/store";
import type { Department } from "../lib/types";
import { Label } from "./labels";

/** Each neighborhood's departments and the centre of their blocks. */
export function hoodsOf(depts: Department[]): { hood: Hood; depts: Department[]; centre: [number, number, number] }[] {
  const n = depts.length;
  return HOODS.map((hood) => {
    const ds = depts.filter((d) => hoodOf(d, n).id === hood.id);
    const ps = ds.map((d) => buildingPos(d, n));
    const c: [number, number, number] = ps.length
      ? [ps.reduce((a, p) => a + p[0], 0) / ps.length, 0, ps.reduce((a, p) => a + p[2], 0) / ps.length]
      : [0, 0, 0];
    return { hood, depts: ds, centre: c };
  }).filter((h) => h.depts.length > 0);
}

/** Name plate: pushed out from the plaza past the quarter's centre, so names never pile up. */
function labelAt(c: [number, number, number], id: string): [number, number, number] {
  // Back Bay sits behind the CEO tower from the default camera: push it well back so its
  // name never lands on the tower's label; the side quarters stay close so phones fit them.
  const r = Math.hypot(c[0], c[2]) || 1;
  if (id === "back") return [c[0] + 30, 0.6, c[2] * (r + 6) / r]; // beside the tower, not on it
  const k = (r + (id === "front" ? 16 : 6)) / r;
  return [c[0] * k, 0.6, c[2] * k];
}

export function Neighborhoods({ count, extra }: { count: number; extra: number }) {
  const depts = useCity((st) => st.snapshot?.departments);
  const hoods = useMemo(() => hoodsOf(depts ?? []), [depts]);
  const focus = useCity((st) => st.focus);
  const inHood = focus?.kind === "hood" ? focus.id : null;  // ADR-122: no lease signs in the world view
  const lease = useMemo(() => (inHood ? freeLots(count, extra).slice(2 + extra)
    .filter((p) => hoodAt(p[0], p[2]).id === inHood) : []), [count, extra, inHood]);
  if (!depts) return null;
  return (
    <group name="neighborhoods">
      {hoods.map(({ hood, depts: ds, centre }) => (
        <group key={hood.id}>
          {ds.map((d) => {
            const [x, , z] = buildingPos(d, count);
            return (
              <mesh key={d.id} position={[x, 0.255, z]} rotation-x={-Math.PI / 2}
                name={`hood-${hood.id}`} raycast={() => null}>
                <planeGeometry args={[BLOCK + 2, BLOCK + 2]} />
                <meshBasicMaterial color={hood.color} transparent opacity={0.1} depthWrite={false} />
              </mesh>
            );
          })}
          {ds.map((d) => {  // a lit kerb outline marks the district's blocks
            const [x, , z] = buildingPos(d, count);
            return (
              <lineSegments key={`o${d.id}`} position={[x, 0.3, z]} raycast={() => null}>
                <edgesGeometry args={[new THREE.BoxGeometry(BLOCK + 2, 0.01, BLOCK + 2)]} />
                <lineBasicMaterial color={hood.color} transparent opacity={0.55} />
              </lineSegments>
            );
          })}
          <Label position={labelAt(centre, hood.id)} className="hood-label" always>
            <span style={{ color: hood.color }} data-hood={hood.id}>{hood.name}</span>
          </Label>
        </group>
      ))}
      {lease.map((p, i) => (
        <group key={i} position={[p[0], 0, p[2]]} name="for-lease">
          <mesh position-y={0.26} rotation-x={-Math.PI / 2}>
            <ringGeometry args={[BLOCK / 2 - 1.4, BLOCK / 2 - 1.1, 4, 1, Math.PI / 4]} />
            <meshBasicMaterial color="#5a5590" transparent opacity={0.7} />
          </mesh>
          <Label position={[0, 1.2, 0]} className="lease-label" always>
            <span data-lease={i}>FOR LEASE</span>
          </Label>
        </group>
      ))}
    </group>
  );
}
