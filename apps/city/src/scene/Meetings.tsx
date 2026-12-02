// Meetings (City V3 part 7, ADR-118): when two or more department agents really work on the
// same run within 15 minutes, a table appears on the plaza with them around it and the
// run's topic. A line runs from each attendee's own floor to the table. When the work goes
// quiet the table goes away. Click a table to trace the run back to the command.
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { slowFactor } from "../lib/effects";
import { BUILDING_W, anchor, buildingPos, facing, windowColor, type Vec3 } from "../lib/layout";
import { pointAt, streetPath } from "../lib/walk";
import { useCity } from "../lib/store";
import type { Agent, Meeting } from "../lib/types";
import { Label } from "./labels";

const R = 11.5; // just outside the plaza ring
const ARRIVE_MS = 5000; // ADR-130: attendees walk in from their own buildings

/** One attendee: walks from their building's door to their seat when the meeting appears
 *  (a real snapshot change), then sits. Jaxon's own agents start at the plaza. */
function Attendee({ a, seat }: { a: Agent; seat: Vec3 }) {
  const s = useCity((st) => st.snapshot);
  const ref = useRef<THREE.Group>(null);
  const born = useRef(performance.now());
  const path = useMemo(() => {
    const d = s?.departments.find((x) => x.id === a.department_id);
    if (!s || !d) return [seat, seat] as Vec3[];
    const [bx, , bz] = buildingPos(d, s.departments.length);
    const r = facing(d, s.departments.length);
    return streetPath([bx + Math.sin(r) * (BUILDING_W / 2 + 0.8), 0,
      bz + Math.cos(r) * (BUILDING_W / 2 + 0.8)], seat);
  }, [s, a.department_id, seat]);
  const color = useMemo(() => new THREE.Color(windowColor(a)).multiplyScalar(2), [a]);
  useFrame(() => {
    const g = ref.current;
    if (!g) return;
    const t = Math.min((performance.now() - born.current) / (ARRIVE_MS * slowFactor()), 1);
    const { at, heading } = pointAt(path, t);
    g.position.set(at[0], t < 1 ? Math.abs(Math.sin(performance.now() / 110)) * 0.1 : 0, at[2]);
    if (t < 1) g.rotation.y = heading;
  });
  return (
    <group ref={ref} position={path[0]} name={`attendee-${a.id}`}>
      <mesh position-y={1.9}>
        <capsuleGeometry args={[0.37, 0.85, 4, 8]} />
        <meshBasicMaterial color={color} toneMapped={false} />
      </mesh>
    </group>
  );
}

export function tableAt(i: number, n: number): Vec3 {
  const a = Math.PI / 4 + (i / Math.max(n, 1)) * Math.PI * 2;
  return [Math.sin(a) * R, 0, Math.cos(a) * R];
}

function Table({ m, at, agents }: { m: Meeting; at: Vec3; agents: Agent[] }) {
  const s = useCity((st) => st.snapshot);
  const setFocus = useCity((st) => st.setFocus);
  const lines = useMemo(() => {
    if (!s) return null;
    const pts: number[] = [];
    agents.forEach((a) => {
      const from = a.department_id ? anchor(s, "department", a.department_id, a.id) : null;
      if (from) pts.push(...from, at[0], 1.2, at[2]);
    });
    return new Float32Array(pts);
  }, [s, agents, at]);
  return (
    <group name={`meeting-${m.run_id}`}>
      {agents.map((a, k) => {
        const t = (k / agents.length) * Math.PI * 2;
        const seat: Vec3 = [at[0] + Math.sin(t) * 3.1, 0, at[2] + Math.cos(t) * 3.1];
        return <Attendee key={a.id} a={a} seat={seat} />;
      })}
      {lines && lines.length > 0 && (
        <lineSegments>
          <bufferGeometry><bufferAttribute attach="attributes-position" args={[lines, 3]} /></bufferGeometry>
          <lineBasicMaterial color="#38e8ff" transparent opacity={0.35} />
        </lineSegments>
      )}
      <group position={at} scale={1.7} onClick={(e) => { e.stopPropagation(); setFocus({ kind: "trace", runId: m.run_id }); }}>
        <mesh position-y={0.9}>
          <cylinderGeometry args={[1.3, 1.3, 0.12, 32]} />
          <meshBasicMaterial color={new THREE.Color("#38e8ff").multiplyScalar(0.6)} transparent opacity={0.8} />
        </mesh>
        <Label position={[0, 3.2, 0]} className="label meeting-tag" always>
          <b data-meeting={m.run_id}>MEETING</b><span>{m.topic}</span>
          <small>{agents.map((a) => a.name).join(" · ")}</small>
        </Label>
      </group>
    </group>
  );
}

export function Meetings() {
  const s = useCity((st) => st.snapshot);
  const share = useCity((st) => st.shareToken);
  const replay = useCity((st) => !!st.replay);
  if (!s || share || replay) return null;
  const ms = (s.meetings ?? []).slice(0, 4);
  const byId = new Map(s.agents.map((a) => [a.id, a]));
  return (
    <group name="meetings">
      {ms.map((m, i) => {
        const agents = m.agents.map((id) => byId.get(id)).filter((a): a is Agent => !!a);
        return agents.length >= 2 ? <Table key={m.run_id} m={m} at={tableAt(i, ms.length)} agents={agents} /> : null;
      })}
    </group>
  );
}
