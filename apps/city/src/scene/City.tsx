import { OrbitControls, PerformanceMonitor } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";

import {
  BUILDING_W, FLOOR_H, LOBBY_H, ORB, ORB_Y, PITCH, STREET, TOWER_H, TOWER_W, buildingHeight,
  buildingPos, cityHalf, companyLots, extraLots, facing, factoryPos, farmPos, freeLots, ringsFor, ventureLots,
  windowColor, windows, type Vec3,
} from "../lib/layout";
import type { Mode } from "../lib/mode";
import { seeded } from "../lib/rand";
import { statusesAt, type PastStatus } from "../lib/replay";
import { collide, deskAt, doorAt, doors, entrance, inRoom, leaving, obstacles, roamInput, room } from "../lib/roam";
import { walkerPos } from "../lib/walk";
import { lookAtDesk, useCity, type Focus } from "../lib/store";
import { slowFactor } from "../lib/effects";
import { BeamColumn, CoinBurst, EnvelopeFlight, RingPulse, WalkerFigure } from "./Life";
import { AgentFactory } from "./Factory";
import { IdeaBoard } from "./IdeaBoard";
import { Districts } from "./Districts";
import { VentureSites } from "./Ventures";
import { Streets, Streetscape } from "./Streets";
import { Cutaway } from "./Cutaway";
import { AgentFarm } from "./Farm";
import { Meetings } from "./Meetings";
import { IdleGate } from "./IdleGate";
import { deskOf } from "../lib/follow";
import { Neighborhoods } from "./Neighborhoods";
import { hoodAt, hoodOf } from "../lib/nav";
import { CeoTower, HoloLot, JaxonOrb, Tower as DeptTower, crownH } from "./Architecture";
import { Storefront, buildingKind, facadeMaterial } from "./Facade";
import { Office } from "./Office";
import { HAZE, Post, World } from "./World";
import type { Department, Snapshot } from "../lib/types";

import { Dust } from "./Dust";
import { Label, LabelDeclutter, LabelLayer, hoverProps } from "./labels";

type Pose = { pos: Vec3; target: Vec3; key: string };

/** How far back the overview camera stands: portrait phones need more room for the ring. */
function farFor(aspect: number): number {
  return aspect < 0.8 ? 1.95 : aspect < 1.2 ? 1.4 : 1;
}

/** Fog that starts behind the ring at whatever distance the camera stands. */
function AutoFog() {
  const { size } = useThree();
  const far = farFor(size.width / Math.max(size.height, 1));
  // the far ground melts into a dusk purple that sits under the nebula's horizon band
  // ADR-073: distant buildings fade sooner, so the eye lands on what's near and lit
  return <fog attach="fog" args={[HAZE, 110 * far, 380 * far]} />;
}

/** Where the camera should be for what Steady is looking at. Portrait phones need the
 *  camera further back to fit the ring. */
function poseFor(focus: Focus, s: Snapshot, aspect: number, inOffice: boolean): Pose | null {
  const far = farFor(aspect);
  if (inOffice) return { pos: [0, 7 * far, 15 * far], target: [0, 2.2, 0], key: "office" };
  // low enough that the horizon (and the galaxy above it) is in the shot
  // the whole downtown from above the front avenue, horizon (and the galaxy) in shot
  // ADR-123: aim a little nearer so the city sits higher and the hero orb has the bottom
  if (!focus) return { pos: [0, 92 * far, 168 * far], target: [0, 0, 26], key: "city" };
  if (focus.kind === "building") {
    const d = s.departments.find((x) => x.id === focus.id);
    if (!d) return null;
    const [x, , z] = buildingPos(d, s.departments.length);
    const h = buildingHeight(d);
    const r = facing(d, s.departments.length); // stand across the street, facing its front
    const back = 26 * far;
    return { pos: [x + Math.sin(r) * back, h + 9 * far, z + Math.cos(r) * back],
      target: [x, h / 2, z], key: `b${d.id}` };
  }
  if (focus.kind === "hood") { // ADR-112/122: above a neighborhood: its blocks and empty lots
    const n = s.departments.length;
    const pts = [...s.departments.filter((d) => hoodOf(d, n).id === focus.id)
      .map((d) => buildingPos(d, n)),
      ...freeLots(n, extraLots(s)).slice(2 + extraLots(s)).filter((p) => hoodAt(p[0], p[2]).id === focus.id)];
    if (!pts.length) return null;
    const x = pts.reduce((a, p) => a + p[0], 0) / pts.length;
    const z = pts.reduce((a, p) => a + p[2], 0) / pts.length;
    const spread = Math.max(...pts.map((p) => Math.hypot(p[0] - x, p[2] - z)), 12);
    const back = (spread * 1.9 + 40) * far;
    const r = Math.hypot(x, z);
    const dir = r > 1 ? [x / r, z / r] : [0, 1];
    return { pos: [x + dir[0]! * back * 0.55, back * 0.95, z + dir[1]! * back * 0.55],
      target: [x, 0, z], key: `h${focus.id}` };
  }
  if (focus.kind === "follow") { // ADR-116: with the agent; moves only on its real events
    const at = useCity.getState().followAt ?? deskOf(s, focus.id);
    if (!at) return null;
    const r = Math.hypot(at[0], at[2]);
    const out = r > 1 ? [at[0] / r, at[2] / r] : [0, 1]; // at the centre: look from the front
    return { pos: [at[0] + out[0]! * 16 * far, at[1] + 7 * far, at[2] + out[1]! * 16 * far],
      target: at, key: `f${focus.id}:${at.map((v) => v.toFixed(1)).join(",")}` };
  }
  if (focus.kind === "farm") { // ADR-114: above the Agent Farm
    const [x, , z] = farmPos(s.departments.length, extraLots(s));
    return { pos: [x, 26 * far, z + 22 * far], target: [x, 0, z], key: "farm" };
  }
  if (focus.kind === "factory") { // across the street from the Agent Factory
    const [x, , z] = factoryPos(s.departments.length, extraLots(s));
    return { pos: [x, 14 * far, z + 30 * far], target: [x, 3, z], key: "factory" };
  }
  if (focus.kind === "venture") { // across the street from a venture's build site
    const i = (s.ventures ?? []).findIndex((v) => v.id === focus.id);
    const at = ventureLots(s.departments.length, extraLots(s), s.companies?.length ?? 0)[i];
    if (!at) return null;
    const len = Math.hypot(at[0], at[2]) || 1; // stand outside the grid, looking in
    const back = 40 * far;
    return { pos: [at[0] + (at[0] / len) * back, 26 * far, at[2] + (at[2] / len) * back],
      target: [at[0], 11, at[2]], key: `v${focus.id}` };
  }
  if (focus.kind === "company") { // outside the grid, looking at the district
    const i = (s.companies ?? []).findIndex((c) => c.id === focus.id);
    const at = companyLots(s.departments.length, extraLots(s), s.companies?.length ?? 0)[i];
    if (!at) return null;
    const len = Math.hypot(at[0], at[2]) || 1;
    const back = 36 * far;
    return { pos: [at[0] + (at[0] / len) * back, 24 * far, at[2] + (at[2] / len) * back],
      target: [at[0], 6, at[2]], key: `c${focus.id}` };
  }
  if (focus.kind === "jaxon") return { pos: [0, ORB_Y + 4, 24 * far], target: ORB, key: "jaxon" };
  if (focus.kind === "board") return { pos: [26 * far, 14, 30 * far], target: [6.2, 4.5, 6.2], key: "board" };
  if (focus.kind === "ceo") return { pos: [0, TOWER_H + 6, 20 * far], target: [0, TOWER_H - 2, 0], key: "ceo" };
  return null; // an agent panel: stay where we are
}

const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const INTRO_MS = 3600;
const FLY_MS = 2300; // ADR-073: slower, smoother camera moves
const IDLE_DRIFT_MS = 12000;

/** Whether the opening fly-in plays: not for reduced motion, and not under automation unless
 *  a test asks for it with ?intro (so every other test starts at the overview, as before). */
function introWanted(): boolean {
  const q = new URLSearchParams(window.location.search);
  if (q.has("intro")) return true;
  if (q.has("nointro") || navigator.webdriver) return false;
  return !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** ADR-120: the idle orbit drift is off (motion with no event behind it); ?drift opts in. */
function driftWanted(): boolean {
  return new URLSearchParams(window.location.search).has("drift");
}

type Tween = { from: THREE.Vector3; to: THREE.Vector3; tFrom: THREE.Vector3; tTo: THREE.Vector3;
  via: THREE.Vector3 | null; start: number; ms: number };

/** The camera: a cinematic fly-in from deep space on first load (any key, click, touch or
 *  wheel skips it), eased fixed-length flights between views, and a slow orbit drift when
 *  Steady has left the overview alone for a while. Scenery motion only, never data. */
function CameraRig({ inOffice }: { inOffice: boolean }) {
  const { camera, size, controls } = useThree();
  const focus = useCity((st) => st.focus);
  useCity((st) => st.followAt); // re-pose when the follow cam's target moves
  const s = useCity((st) => st.snapshot);
  const pose = s ? poseFor(focus, s, size.width / Math.max(size.height, 1), inOffice) : null;
  const tween = useRef<Tween | null>(null);
  const lastKey = useRef("");
  const introDone = useRef(false);
  const lastInput = useRef(performance.now());
  const walk = useCity((st) => st.walk);
  const wasWalking = useRef(false);
  if (walk) { wasWalking.current = true; tween.current = null; }
  else if (wasWalking.current) { wasWalking.current = false; lastKey.current = "__walk"; }

  const begin = (p: Pose, ms: number, via: THREE.Vector3 | null, from?: THREE.Vector3) => {
    const c = controls as unknown as { target: THREE.Vector3 } | null;
    tween.current = {
      from: (from ?? camera.position).clone(), to: new THREE.Vector3(...p.pos),
      tFrom: c ? c.target.clone() : new THREE.Vector3(...p.target), tTo: new THREE.Vector3(...p.target),
      via, start: performance.now(), ms,
    };
  };

  if (!walk && pose && pose.key !== lastKey.current) {
    const first = lastKey.current === "";
    lastKey.current = pose.key;
    if (first && !introDone.current && introWanted()) {
      // from deep space, through the nebula band, swinging round onto the city
      const far = farFor(size.width / Math.max(size.height, 1));
      const startAt = new THREE.Vector3(-140 * far, 300 * far, 430 * far);
      camera.position.copy(startAt);
      begin(pose, INTRO_MS * slowFactor(), new THREE.Vector3(120 * far, 120 * far, 260 * far), startAt);
      document.documentElement.dataset.cityIntro = "playing";
    } else {
      if (!introDone.current) document.documentElement.dataset.cityIntro = "off";
      introDone.current = true;
      begin(pose, first ? 1 : FLY_MS, null);
    }
  }

  useEffect(() => {
    const touch = () => {
      lastInput.current = performance.now();
      const t = tween.current;
      if (t && t.ms === INTRO_MS * slowFactor()) { // skip: finish the fly-in in a quick beat
        const pose = { pos: t.to.toArray() as Vec3, target: t.tTo.toArray() as Vec3, key: "skip" };
        begin(pose, 350, null);
      }
    };
    const evs = ["pointerdown", "wheel", "keydown", "touchstart"] as const;
    evs.forEach((e) => window.addEventListener(e, touch, { passive: true }));
    return () => evs.forEach((e) => window.removeEventListener(e, touch));
  });

  const drift = useMemo(driftWanted, []);
  useFrame(() => {
    if (useCity.getState().walk) return; // the WalkRig drives the camera
    const c = controls as unknown as { target: THREE.Vector3; update(): void; autoRotate: boolean;
      autoRotateSpeed: number } | null;
    const t = tween.current;
    (window as unknown as { __cityCamBusy?: boolean }).__cityCamBusy = !!t; // tests: settled?
    if (c) {
      const idle = performance.now() - lastInput.current > IDLE_DRIFT_MS;
      c.autoRotate = drift && !t && !focus && !inOffice && idle;
      c.autoRotateSpeed = 0.25;
    }
    if (!t && focus?.kind === "follow") { // ADR-130: ride along while the agent walks
      const w = walkerPos.get(focus.id);
      if (w && c) {
        const goal = new THREE.Vector3(...w);
        c.target.lerp(goal, 0.12);
        const r = Math.hypot(w[0], w[2]);
        const out = r > 1 ? [w[0] / r, w[2] / r] : [0, 1];
        camera.position.lerp(new THREE.Vector3(w[0] + out[0]! * 14, 9, w[2] + out[1]! * 14), 0.06);
        c.update();
        return;
      }
    }
    if (!t) { if (c?.autoRotate) c.update(); return; }
    const k = Math.min((performance.now() - t.start) / t.ms, 1);
    const e = easeInOut(k);
    if (t.via) { // a quadratic arc through `via`
      const a = t.from.clone().lerp(t.via, e), b = t.via.clone().lerp(t.to, e);
      camera.position.copy(a.lerp(b, e));
    } else camera.position.lerpVectors(t.from, t.to, e);
    const target = t.tFrom.clone().lerp(t.tTo, e);
    if (c) { c.target.copy(target); c.update(); } else camera.lookAt(target);
    if (k >= 1) {
      tween.current = null;
      if (!introDone.current) {
        introDone.current = true;
        document.documentElement.dataset.cityIntro = "done";
      }
      lastInput.current = performance.now();
    }
  });
  return null;
}

/** ADR-132: free-roam walk mode, like a third-person game. W/S or ↑/↓ walk, A/D step
 *  sideways, ←/→ or a drag turns, Shift runs; on a phone the joystick walks and a drag
 *  looks. The camera follows behind. Buildings block the way; walk into a door to go
 *  inside. Scenery motion only: nothing it shows is invented. */
function WalkRig({ count, floor }: { count: number; floor: { deptId: string; floorId: string } | null }) {
  const { camera, gl, size } = useThree();
  const walk = useCity((st) => st.walk);
  const s = useCity((st) => st.snapshot);
  const half = cityHalf(count) - 2;
  const boxes = useMemo(() => (s ? obstacles(s) : []), [s]);
  const ds = useMemo(() => (s ? doors(s) : []), [s]);
  // ADR-144: inside a floor you keep walking, among its real agents' desks
  const agentIds = floor && s ? (s.departments.find((d) => d.id === floor.deptId)?.floors
    .find((f) => f.id === floor.floorId)?.agents ?? []) : [];
  const roomKey = floor ? `${floor.deptId}/${floor.floorId}/${agentIds.join(",")}` : "";
  const rm = useMemo(() => (floor ? room(agentIds) : null), [roomKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const inside = useRef<string>("");
  // start on the avenue just right of the plaza, looking up it toward the CEO tower
  const st = useRef({ x: PITCH / 2, z: half - 6, yaw: 0, pitch: 0, run: false, moving: false });
  const keys = useRef(new Set<string>());
  const avatar = useRef<THREE.Group>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  useEffect(() => {
    if (!walk) return;
    if (!useCity.getState().focus) st.current = { ...st.current, x: PITCH / 2, z: half - 6, yaw: 0, pitch: 0 };
    const map: Record<string, string> = { ArrowUp: "f", w: "f", W: "f", ArrowDown: "b", s: "b",
      S: "b", a: "sl", A: "sl", d: "sr", D: "sr", ArrowLeft: "tl", ArrowRight: "tr" };
    const down = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key === "Shift") { st.current.run = true; return; }
      if (e.key === "e" || e.key === "E" || e.key === "Enter") { // ADR-144: look at the screen
        if (lookAtDesk()) e.preventDefault();
        return;
      }
      const k = map[e.key];
      if (!k) return;
      e.preventDefault();
      keys.current.add(k);
    };
    const up = (e: KeyboardEvent) => {
      if (e.key === "Shift") st.current.run = false;
      const k = map[e.key];
      if (k) keys.current.delete(k);
    };
    const el = gl.domElement;
    const pd = (e: PointerEvent) => { drag.current = { x: e.clientX, y: e.clientY }; };
    const pm = (e: PointerEvent) => { // drag to look (mouse or a finger off the joystick)
      const o = drag.current;
      if (!o) return;
      st.current.yaw -= (e.clientX - o.x) * 0.006;
      st.current.pitch = Math.max(-0.5, Math.min(0.6, st.current.pitch - (e.clientY - o.y) * 0.004));
      drag.current = { x: e.clientX, y: e.clientY };
    };
    const pu = () => { drag.current = null; };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    el.addEventListener("pointerdown", pd);
    window.addEventListener("pointermove", pm);
    window.addEventListener("pointerup", pu);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      el.removeEventListener("pointerdown", pd);
      window.removeEventListener("pointermove", pm);
      window.removeEventListener("pointerup", pu);
      keys.current.clear();
    };
  }, [walk, half, gl]);
  useFrame((_, dt0) => {
    (window as unknown as { __cityWalk?: () => object }).__cityWalk = () => ({ ...st.current });
    (window as unknown as { __cityRoamTo?: (x: number, z: number, yaw: number) => void })
      .__cityRoamTo = (x, z, yaw) => { st.current.x = x; st.current.z = z; st.current.yaw = yaw; };
    (window as unknown as { __cityDoors?: () => object }).__cityDoors = () => ds;
    (window as unknown as { __cityRoom?: () => object | null }).__cityRoom = () => rm;
    if (avatar.current) avatar.current.visible = walk;
    if (!walk) { inside.current = ""; return; }
    if (rm && inside.current !== roomKey) { // just came in: stand inside the door
      if (!inside.current.startsWith(`${floor!.deptId}/${floor!.floorId}/`)) {
        const at = entrance(rm);
        Object.assign(st.current, { x: at.x, z: at.z, yaw: at.yaw, pitch: 0 });
        camera.position.set(at.x, 4, at.z + 7);
      }
      inside.current = roomKey;
    } else if (!rm && inside.current) {
      inside.current = "";
    }
    const dt = Math.min(dt0, 0.3); // a slow frame still moves the right distance
    const w = st.current;
    const k = keys.current;
    w.yaw += ((k.has("tl") ? 1 : 0) - (k.has("tr") ? 1 : 0)) * dt * 2.2 - roamInput.look * dt * 2.5;
    const fwd = (k.has("f") ? 1 : 0) - (k.has("b") ? 1 : 0) + roamInput.moveY;
    const side = (k.has("sr") ? 1 : 0) - (k.has("sl") ? 1 : 0) + roamInput.moveX;
    const speed = (w.run || roamInput.run ? 20 : 10) * dt;
    const fx = -Math.sin(w.yaw), fz = -Math.cos(w.yaw); // forward
    const rx = Math.cos(w.yaw), rz = -Math.sin(w.yaw);  // right
    const mx = (fx * fwd + rx * side) * speed, mz = (fz * fwd + rz * side) * speed;
    w.moving = Math.abs(mx) + Math.abs(mz) > 1e-4;
    if (w.moving && rm && floor) {
      if (leaving(w.x, w.z, mz, rm)) { // out the front door: back on the street at its door
        const door = ds.find((d) => d.deptId === floor.deptId);
        useCity.getState().setNearDesk(null);
        useCity.getState().setFocus(null);
        if (door) {
          const [ix, iz] = door.inward;
          Object.assign(st.current, { x: door.at[0] - ix * 1.5, z: door.at[2] - iz * 1.5,
            yaw: Math.atan2(ix, iz), pitch: 0 });
        }
        return;
      }
      const n = Math.max(1, Math.ceil(Math.hypot(mx, mz) / 0.25));
      for (let i = 0; i < n; i++) [w.x, w.z] = inRoom(w.x + mx / n, w.z + mz / n, rm);
    } else if (w.moving) {
      const door = doorAt(w.x, w.z, mx, mz, ds);
      if (door && door.floorId) { // walk through the door: inside that building's floor
        useCity.getState().setFocus({ kind: "floor", deptId: door.deptId, floorId: door.floorId });
        return;
      }
      // small steps, so a long (slow-frame or running) move can't tunnel through a wall
      const n = Math.max(1, Math.ceil(Math.hypot(mx, mz) / 0.4));
      for (let i = 0; i < n; i++) {
        const [nx, nz] = collide(w.x + mx / n, w.z + mz / n, boxes);
        w.x = Math.max(-half, Math.min(half, nx));
        w.z = Math.max(-half, Math.min(half, nz));
      }
    }
    if (rm) useCity.getState().setNearDesk(deskAt(w.x, w.z, w.yaw, rm)?.agentId ?? null);
    const a = avatar.current;
    if (a && a.userData.ghost !== !!rm) { // indoors you're see-through, so you never hide a screen
      a.userData.ghost = !!rm;
      a.traverse((o) => {
        const m = (o as THREE.Mesh).material as THREE.Material | undefined;
        if (m) { m.transparent = true; m.opacity = rm ? 0.3 : 1; m.depthWrite = !rm; m.needsUpdate = true; }
      });
    }
    if (a) {
      a.position.set(w.x, w.moving ? Math.abs(Math.sin(performance.now() / (w.run ? 70 : 110))) * 0.12 : 0, w.z);
      a.rotation.y = w.yaw;
    }
    // the camera follows behind and a little above
    const tall = size.height > size.width; // phones: further back, so the view isn't all you
    if (rm) { // inside a floor: over your right shoulder, eyes on the monitors (ADR-144)
      // a phone's narrow view needs more room to fit a whole monitor in
      const back = tall ? 6.2 : 3.6, side = tall ? 0 : 1.6;
      const goal = new THREE.Vector3(w.x - fx * back + rx * side, tall ? 4.4 : 4.1, w.z - fz * back + rz * side);
      camera.position.lerp(goal, 1 - Math.exp(-dt * 7));
      camera.lookAt(w.x + fx * 6, 2.3 + w.pitch * 6, w.z + fz * 6);
    } else {
      const back = tall ? 10 : 7, up = tall ? 4.8 : 3.4;
      const goal = new THREE.Vector3(w.x - fx * back, up, w.z - fz * back);
      camera.position.lerp(goal, 1 - Math.exp(-dt * 7));
      camera.lookAt(w.x + fx * 10, 1.9 + w.pitch * 10, w.z + fz * 10);
    }
  });
  return (
    <group ref={avatar} name="walker-you" visible={false}>
      <mesh position-y={1.45}><capsuleGeometry args={[0.42, 1, 4, 12]} />
        <meshStandardMaterial color="#1d2a44" emissive="#38e8ff" emissiveIntensity={0.45} /></mesh>
      <mesh position-y={2.55}><sphereGeometry args={[0.34, 16, 12]} />
        <meshStandardMaterial color="#f0f6ff" emissive="#38e8ff" emissiveIntensity={0.2} /></mesh>
      <mesh position-y={0.03} rotation-x={-Math.PI / 2}><ringGeometry args={[0.7, 0.95, 28]} />
        <meshBasicMaterial color={new THREE.Color("#38e8ff").multiplyScalar(2)} toneMapped={false}
          transparent opacity={0.6} /></mesh>
    </group>
  );
}

/** For the acceptance tests: where a named object is on screen, so a test can click it
 *  with the real mouse (and the real raycaster). Reads only; changes nothing. */
function ScreenProbe() {
  const { scene, camera, size } = useThree();
  useFrame(() => {
    (window as unknown as { __cityScreenOf?: (n: string) => [number, number] | null }).__cityScreenOf =
      (name: string) => {
        const o = scene.getObjectByName(name);
        if (!o) return null;
        const box = new THREE.Box3().setFromObject(o);
        const v = box.getCenter(new THREE.Vector3()).project(camera);
        return [(v.x + 1) / 2 * size.width, (1 - v.y) / 2 * size.height];
      };
    (window as unknown as { __cityCamera?: () => number[] }).__cityCamera = () => camera.position.toArray();
    // screenshots only: fly to a place a real click can't reach from the current view
    (window as unknown as { __cityFlyTo?: (f: Focus) => void }).__cityFlyTo =
      (f: Focus) => useCity.getState().setFocus(f);
    // screenshots only: show one of the orb's four states (ADR-123 state legend shots)
    (window as unknown as { __cityJarvisState?: (st: string) => void }).__cityJarvisState =
      (st: string) => useCity.getState().setJarvis({ state: st as "idle" });
  });
  return null;
}

/** A red glass shell that pulses only while the building's real failure siren sounds. */
function Siren({ id, h }: { id: string; h: number }) {
  const mat = useRef<THREE.MeshBasicMaterial>(null);
  useFrame(({ clock }) => {
    const on = (useCity.getState().snapshot?.sirens ?? []).includes(id);
    if (!mat.current) return;
    mat.current.visible = on;
    if (on) mat.current.opacity = 0.12 + ((Math.sin(clock.elapsedTime * 8) + 1) / 2) * 0.3;
  });
  return (
    <mesh position-y={h / 2 + 0.3}>
      <boxGeometry args={[BUILDING_W + 0.25, h + 0.2, BUILDING_W + 0.25]} />
      <meshBasicMaterial ref={mat} color="#ff2244" transparent opacity={0} visible={false}
        toneMapped={false} depthWrite={false} />
    </mesh>
  );
}

function pointer(on: boolean) {
  document.body.style.cursor = on ? "pointer" : "";
}

function Tower({ inbox }: { inbox: number }) {
  return (
    <group>
      <group name="ceo-tower"
        onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "ceo" }); }}
        onPointerOver={() => pointer(true)} onPointerOut={() => pointer(false)}>
        <CeoTower />
      </group>
      {Array.from({ length: Math.min(inbox, 12) }, (_, i) => (
        <mesh key={i} position={[-1.6 + (i % 4) * 1.05, TOWER_H + 0.35 + Math.floor(i / 4) * 0.35, 0]}
          rotation-x={-Math.PI / 2} name="inbox-letter">
          <planeGeometry args={[0.9, 0.6]} />
          <meshBasicMaterial color={new THREE.Color("#ff2244").multiplyScalar(2.2)} toneMapped={false}
            side={THREE.DoubleSide} />
        </mesh>
      ))}
    </group>
  );
}

function CeoLabel({ inbox }: { inbox: number }) {
  return (
    <Label position={[0, TOWER_H + 4.6, 0]} className="label ceo" always>
      CEO · Steady{inbox ? <b className="inbox-count"> {inbox}</b> : null}
      <small className="holding">Jackson Vale · holding company</small>
    </Label>
  );
}

function Orb() {
  return (
    <group position={ORB} {...hoverProps("jaxon")}>
      <JaxonOrb onClick={() => useCity.getState().setFocus({ kind: "jaxon" })} />
    </group>
  );
}

/** "2 floors · 5 agents": the tower grows a floor as the department adds one. */
function floorsLine(d: Department): string {
  const agents = d.floors.reduce((k, f) => k + f.agents.length, 0);
  const fl = d.floors.length;
  return `${fl} floor${fl === 1 ? "" : "s"} · ${agents} agent${agents === 1 ? "" : "s"}`;
}

function Building({ d, n }: { d: Department; n: number }) {
  const [x, , z] = buildingPos(d, n);
  const rot = facing(d, n);
  const open = useCity((st) => st.focus?.kind === "building" && st.focus.id === d.id);
  if (!d.staffed) {
    return (
      <group position={[x, 0, z]} rotation-y={rot} name={`lot-${d.key}`}
        onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "building", id: d.id }); }}
        {...hoverProps(`b:${d.id}`)}>
        {/* the lot itself is clickable: its line's playbook, proposed agents and keys */}
        <HoloLot color={d.color} />
        <Label position={[0, 5.2, 0]} className="label lot" owner={`b:${d.id}`}>{d.name}<br />not staffed</Label>
      </group>
    );
  }
  const h = buildingHeight(d);
  const kind = buildingKind(d.key);
  const skin = facadeMaterial(kind, h, d.color); // ADR-131: steel, glass and window rows
  if (open) {  // ADR-113: the cutaway replaces the tower while you're looking at it
    return (
      <group position={[x, 0, z]} rotation-y={rot} name={`building-${d.key}`}>
        <Cutaway d={d} h={h} />
        <Label position={[0, h + 1.6, 0]} className="label holo" always>{d.name}
          <small className="floors">{floorsLine(d)}</small></Label>
      </group>
    );
  }
  return (
    <group position={[x, 0, z]} rotation-y={rot} name={`building-${d.key}`}
      onClick={(e) => { e.stopPropagation(); useCity.getState().setFocus({ kind: "building", id: d.id }); }}
      {...hoverProps(`b:${d.id}`)}>
      <DeptTower h={h} color={d.color} slot={d.slot} kind={kind} skin={skin} />
      <Storefront name={d.name} kind={kind} h={h} color={d.color} slot={d.slot}
        crown={crownH(d.slot, kind)} />
      <Siren id={d.id} h={h} />
      <Label position={[0, h + crownH(d.slot, kind) + 3.6, 0]} className="label holo" owner={`b:${d.id}`}>{d.name}
        <small className="floors">{floorsLine(d)}</small></Label>
      {d.floors.map((f, i) => ( // a light band where each agent floor starts (above the lobby)
        <mesh key={f.id} position-y={LOBBY_H + i * FLOOR_H + 0.3}>
          <boxGeometry args={[BUILDING_W + 0.06, 0.07, BUILDING_W + 0.06]} />
          <meshBasicMaterial color={new THREE.Color(d.color).multiplyScalar(1.3)} toneMapped={false} />
        </mesh>
      ))}
    </group>
  );
}

function Windows({ s }: { s: Snapshot }) {
  const spots = useMemo(() => windows(s), [s]);
  const ref = useRef<THREE.InstancedMesh>(null);
  const tmp = useMemo(() => new THREE.Object3D(), []);
  const col = useMemo(() => new THREE.Color(), []);
  const byId = useMemo(() => new Map(s.agents.map((a) => [a.id, a])), [s]);
  const past = useRef<{ index: number; map: Map<string, PastStatus> } | null>(null);
  useFrame(({ clock }) => {
    const m = ref.current;
    if (!m) return;
    const t = clock.elapsedTime;
    const r = useCity.getState().replay;
    let now = Date.now();
    let map: Map<string, PastStatus> | null = null;
    if (r) {  // replay: statuses rebuilt from the events up to the replay clock
      if (!past.current || past.current.index !== r.index) {
        past.current = { index: r.index, map: statusesAt(r.events, r.index) };
      }
      map = past.current.map;
      now = r.clock;
    }
    const f = useCity.getState().focus;
    const opened = f?.kind === "building" ? f.id : null; // ADR-113: its cutaway shows the desks
    spots.forEach((w, i) => {
      tmp.position.set(...w.pos);
      tmp.rotation.set(0, w.rotY, 0);
      tmp.scale.setScalar(opened && byId.get(w.agentId)?.department_id === opened ? 0 : 1);
      tmp.updateMatrix();
      m.setMatrixAt(i, tmp.matrix);
      let a = byId.get(w.agentId);
      if (a && map) {
        const p = map.get(a.id);
        a = { ...a, status: p?.status ?? "idle", online: p?.status !== "offline",
              status_changed_at: p?.at ?? null };
      }
      col.set(a ? windowColor(a, now) : "#000");
      if (a) { // active states glow (they bloom); offline/idle stay dim. Only online agents flicker.
        const st = a.online || a.status === "paused" ? a.status : "offline";
        const gain = st === "working" || st === "waiting" || st === "failed" ? 2.6
          : st === "done" ? 1.6 : st === "offline" ? 0.7 : 2.2; // idle = online, lit softly
        const flick = a.online ? 0.92 + 0.08 * Math.sin(t * 3.1 + i * 1.7) : 1;
        col.multiplyScalar(gain * flick);
      }
      m.setColorAt(i, col);
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
  });
  if (!spots.length) return null;
  return (
    <instancedMesh ref={ref} args={[undefined, undefined, spots.length]} name="windows"
      onClick={(e) => {
        e.stopPropagation();
        const w = e.instanceId !== undefined ? spots[e.instanceId] : undefined;
        if (w) useCity.getState().setFocus({ kind: "agent", id: w.agentId, from: useCity.getState().focus });
      }}>
      <planeGeometry args={[1, 1.2]} />
      <meshBasicMaterial toneMapped={false} side={THREE.DoubleSide} />
    </instancedMesh>
  );
}

function Effects({ light }: { light: boolean }) {
  const active = useCity((st) => st.active);
  const perf = useCity((st) => st.perf); // ADR-121: performance mode keeps only the essentials
  useFrame(() => useCity.getState().step(performance.now()));
  return (
    <group>
      {active.map((e) => e.kind === "envelope"
        ? <EnvelopeFlight key={`e${e.eventId}-${e.label}`} e={e} light={light || perf} />
        : e.kind === "walker"
          ? <WalkerFigure key={`w${e.eventId}`} w={e} />
          : e.kind === "ring"
            ? (perf ? null : <RingPulse key={`r${e.eventId}`} r={e} />)
            : (
              <group key={`b${e.eventId}`}>
                <BeamColumn b={e} />
                {e.color === "#ffd166" && !light && !perf && <CoinBurst b={e} />}
              </group>
            ))}
    </group>
  );
}

export default function City({ mode }: { mode: Mode }) {
  const s = useCity((st) => st.snapshot);
  const focus = useCity((st) => st.focus);
  const layer = useRef<HTMLDivElement>(null);
  const floor = focus?.kind === "floor" ? focus
    : focus?.kind === "agent" && focus.from?.kind === "floor" ? focus.from : null;
  // A slow GPU drops to the light look on its own (no bloom, 1x pixels).
  const [slow, setSlow] = useState(false);
  const light = mode === "low" || slow;
  const walk = useCity((st) => st.walk);
  // Adaptive resolution: PerformanceMonitor's factor (0..1) scales the pixel ratio inside a
  // band, never above the screen's own. Desktop aims for 60 fps, phones (light) for 30.
  const [factor, setFactor] = useState(0.5);
  const maxDpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;
  const dpr = Math.min(maxDpr, Math.round((light ? 0.75 + 0.75 * factor : 1 + factor) * 4) / 4);
  useEffect(() => {
    document.documentElement.dataset.cityRender = light ? "light" : "full";
    document.documentElement.dataset.cityDpr = String(dpr);
  }, [light, dpr]);
  if (!s) return null;
  const n = s.departments.length;
  const extra = extraLots(s);
  return (
    <>
    <div ref={layer} className="label-layer" />
    <LabelLayer.Provider value={layer}>
    <Canvas dpr={dpr} camera={{ position: [0, 38, 62], fov: 50, far: 1400 }}
      gl={{ antialias: mode !== "low", powerPreference: "high-performance" }}>
      <color attach="background" args={["#07031a"]} />
      <AutoFog />
      <ambientLight intensity={0.22} />
      <pointLight position={ORB} intensity={60} color="#9b5cff" distance={80} />
      <PerformanceMonitor bounds={(hz) => (light ? [26, Math.min(hz, 45)] : [Math.min(hz, 60) * 0.83, Math.min(hz, 60)])}
        onChange={({ factor: f }) => setFactor(f)} onDecline={() => { if (!light) setSlow(true); }}
        flipflops={3} />
      <IdleGate />
      <CameraRig inOffice={!!floor} />
      <WalkRig count={n + extra} floor={floor} />
      <ScreenProbe />
      <LabelDeclutter />
      <World light={light} />
      {floor ? <Office deptId={floor.deptId} floorId={floor.floorId} layer={layer} light={light} /> : (
        <group name="city" onPointerMissed={() => useCity.getState().setFocus(null)}>
          <Streets count={n} light={light} extra={extra} />
          <Streetscape count={n} light={light} extra={extra} />
          <Neighborhoods count={n} extra={extra} />
          <IdeaBoard />
          <AgentFactory count={n} extra={extra} />
          <AgentFarm count={n} extra={extra} />
          <Meetings />
          <Districts count={n} extra={extra} />
          <VentureSites count={n} extra={extra} />
          <Tower inbox={s.inbox.approvals.length} />
          <CeoLabel inbox={s.inbox.approvals.length} />
          <Orb />
          {s.departments.map((d) => <Building key={d.id} d={d} n={n} />)}
          <Windows s={s} />
          {!light && <Dust />}
          <Effects light={light} />
        </group>
      )}
      <OrbitControls makeDefault enabled={!walk} target={[0, 13, 0]} enablePan={false} minDistance={20} maxDistance={340}
        maxPolarAngle={Math.PI / 2.1} />
      {!light && <Post />}
    </Canvas>
    </LabelLayer.Provider>
    </>
  );
}
