// Building cutaway (City V3 part 2, ADR-113): when you zoom to a building its shell turns to
// glass and every floor opens up: a slab per floor, one desk per real agent coloured by its
// real status (working agents get a lit figure at the desk), and a label with the floor's
// name and how many are working. Click a floor to go inside. Nothing here is staged.
import { useMemo } from "react";
import * as THREE from "three";

import { BUILDING_W, FLOOR_H, LOBBY_H, windowColor } from "../lib/layout";
import { useCity } from "../lib/store";
import type { Agent, Department } from "../lib/types";
import { Label } from "./labels";

/** Desk spots on one floor slab: a near-square grid, centred. */
export function deskSpots(n: number, w = BUILDING_W - 1.2): [number, number][] {
  if (n <= 0) return [];
  const cols = Math.ceil(Math.sqrt(n));
  const rows = Math.ceil(n / cols);
  const gx = w / cols, gz = w / rows;
  return Array.from({ length: n }, (_, i) => {
    const c = i % cols, r = Math.floor(i / cols);
    return [-w / 2 + gx * (c + 0.5), -w / 2 + gz * (r + 0.5)] as [number, number];
  });
}

export function floorSummary(agents: Agent[]): string {
  const working = agents.filter((a) => a.status === "working").length;
  const waiting = agents.filter((a) => a.status === "waiting").length;
  const failed = agents.filter((a) => a.status === "failed").length;
  const parts = [`${agents.length} agent${agents.length === 1 ? "" : "s"}`];
  if (working) parts.push(`${working} working`);
  if (waiting) parts.push(`${waiting} waiting on you`);
  if (failed) parts.push(`${failed} failed`);
  if (!working && !waiting && !failed) parts.push("all quiet");
  return parts.join(" · ");
}

export function Cutaway({ d, h }: { d: Department; h: number }) {
  const agents = useCity((st) => st.snapshot?.agents);
  const setFocus = useCity((st) => st.setFocus);
  const byId = useMemo(() => new Map((agents ?? []).map((a) => [a.id, a])), [agents]);
  const glass = useMemo(() => new THREE.Color(d.color), [d.color]);
  return (
    <group name={`cutaway-${d.key}`}>
      {/* the shell, as glass */}
      <mesh position-y={h / 2}>
        <boxGeometry args={[BUILDING_W + 0.1, h, BUILDING_W + 0.1]} />
        <meshBasicMaterial color={glass} transparent opacity={0.06} depthWrite={false} />
      </mesh>
      <lineSegments position-y={h / 2}>
        <edgesGeometry args={[new THREE.BoxGeometry(BUILDING_W + 0.1, h, BUILDING_W + 0.1)]} />
        <lineBasicMaterial color={glass} transparent opacity={0.7} />
      </lineSegments>
      {d.floors.map((f, i) => {
        const y = LOBBY_H + i * FLOOR_H;
        const people = f.agents.map((id) => byId.get(id)).filter((a): a is Agent => !!a);
        const spots = deskSpots(people.length);
        return (
          <group key={f.id} position-y={y} name={`floor-${f.key}`}>
            <lineSegments position-y={0.1}>
              <edgesGeometry args={[new THREE.BoxGeometry(BUILDING_W, 0.01, BUILDING_W)]} />
              <lineBasicMaterial color={glass} />
            </lineSegments>
            <mesh position-y={0.05} data-floor={f.id}
              onClick={(e) => { e.stopPropagation(); setFocus({ kind: "floor", deptId: d.id, floorId: f.id }); }}>
              <boxGeometry args={[BUILDING_W, 0.1, BUILDING_W]} />
              <meshBasicMaterial color="#0b0a24" transparent opacity={0.55} depthWrite={false} />
            </mesh>
            {people.map((a, k) => {
              const [x, z] = spots[k]!;
              const c = windowColor(a);
              const working = a.status === "working";
              return (
                <group key={a.id} position={[x, 0.1, z]}>
                  <mesh position-y={0.25}>
                    <boxGeometry args={[0.7, 0.5, 0.45]} />
                    <meshBasicMaterial color={new THREE.Color(c).multiplyScalar(a.status === "idle" ? 0.9 : 1.8)}
                      toneMapped={false} />
                  </mesh>
                  {working && (
                    <mesh position={[0, 0.75, 0.45]}>
                      <capsuleGeometry args={[0.14, 0.35, 4, 8]} />
                      <meshBasicMaterial color={c} toneMapped={false} />
                    </mesh>
                  )}
                </group>
              );
            })}
            <Label position={[BUILDING_W / 2 + 0.4, 1.2, 0]} className="label floor-tag" always>
              <b>{f.name}</b><small>{floorSummary(people)}</small>
            </Label>
          </group>
        );
      })}
    </group>
  );
}
