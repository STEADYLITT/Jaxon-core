// Meetings (City V3 part 7, ADR-118): when two or more department agents really work on the
// same run within 15 minutes, a table appears on the plaza with them around it and the
// run's topic. A line runs from each attendee's own floor to the table. When the work goes
// quiet the table goes away. Click a table to trace the run back to the command.
import { useMemo } from "react";
import * as THREE from "three";

import { anchor, windowColor, type Vec3 } from "../lib/layout";
import { useCity } from "../lib/store";
import type { Agent, Meeting } from "../lib/types";
import { Label } from "./labels";

const R = 11.5; // just outside the plaza ring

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
        {agents.map((a, k) => {
          const t = (k / agents.length) * Math.PI * 2;
          return (
            <mesh key={a.id} position={[Math.sin(t) * 1.8, 1.1, Math.cos(t) * 1.8]}>
              <capsuleGeometry args={[0.22, 0.5, 4, 8]} />
              <meshBasicMaterial color={new THREE.Color(windowColor(a)).multiplyScalar(2)} toneMapped={false} />
            </mesh>
          );
        })}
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
