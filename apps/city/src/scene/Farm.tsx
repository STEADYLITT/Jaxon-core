// The Agent Farm (City V3 part 3, ADR-114): every real agent as a pod on one lot, in rows by
// department, lit in its real status colour. Working pods glow brighter; nothing moves unless
// an agent's status really changes. Click a pod to open that agent.
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";

import { BLOCK, farmPods, farmPos, windowColor } from "../lib/layout";
import { useCity } from "../lib/store";
import { Label, hoverProps } from "./labels";

export function AgentFarm({ count, extra }: { count: number; extra: number }) {
  const s = useCity((st) => st.snapshot);
  const share = useCity((st) => st.shareToken);
  const ref = useRef<THREE.InstancedMesh>(null);
  const pods = useMemo(() => (s ? farmPods(s.agents, s.departments.map((d) => d.id)) : []), [s]);
  const byId = useMemo(() => new Map((s?.agents ?? []).map((a) => [a.id, a])), [s]);
  useEffect(() => {  // re-coloured only when the snapshot changes (a real status change)
    const m = ref.current;
    if (!m) return;
    const tmp = new THREE.Object3D(), col = new THREE.Color();
    pods.forEach((p, i) => {
      tmp.position.set(p.x, 0.55, p.z); tmp.updateMatrix(); m.setMatrixAt(i, tmp.matrix);
      const a = byId.get(p.id);
      col.set(a ? windowColor(a) : "#000").multiplyScalar(a?.status === "working" ? 2.6 : a?.online ? 1.2 : 0.5);
      m.setColorAt(i, col);
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
  }, [pods, byId]);
  if (!s || share || !pods.length) return null;
  const [x, , z] = farmPos(count, extra);
  const working = s.agents.filter((a) => a.status === "working").length;
  return (
    <group position={[x, 0, z]} name="agent-farm" {...hoverProps("farm")}>
      <mesh rotation-x={-Math.PI / 2} position-y={0.27}
        onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "farm" }); }}>
        <planeGeometry args={[BLOCK - 1, BLOCK - 1]} />
        <meshBasicMaterial color="#0d1a2a" transparent opacity={0.6} />
      </mesh>
      <instancedMesh ref={ref} args={[undefined, undefined, pods.length]} name="farm-pods"
        onClick={(e) => {
          e.stopPropagation();
          const p = e.instanceId !== undefined ? pods[e.instanceId] : undefined;
          if (p) useCity.getState().setFocus({ kind: "agent", id: p.id, from: { kind: "farm" } });
        }}>
        <capsuleGeometry args={[0.32, 0.5, 4, 8]} />
        <meshBasicMaterial toneMapped={false} />
      </instancedMesh>
      <Label position={[0, 2.5, -BLOCK / 2 - 1]} className="label holo farm" owner="farm" near={120}>
        AGENT FARM<small className="floors" data-farm={pods.length}>
          {pods.length} agents · {working} working</small>
      </Label>
    </group>
  );
}
