import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { parseSse } from "../src/lib/api";
import { MAX_ENVELOPES, admit, describe as describeEvent, effectsFor, headline, isFirstSale, type Effect } from "../src/lib/effects";
import { CEO_TOP, ORB, STATUS_COLOR, anchor, buildingPos, windowColor, windows } from "../src/lib/layout";
import { seeded } from "../src/lib/rand";
import { useCity } from "../src/lib/store";
import { agent, ev, snapshot } from "./fixtures";

describe("windows", () => {
  it("one window per real agent, only in staffed buildings", () => {
    const w = windows(snapshot(), 1);
    expect(w.map((x) => x.agentId)).toEqual(["a1", "a2"]); // Jaxon's agent lives in the orb
    const all = windows(snapshot());
    expect(new Set(all.map((x) => x.agentId))).toEqual(new Set(["a1", "a2"])); // same 2 lights
    expect(all).toHaveLength(8); // seen from every side
  });
  it("colors follow the spec", () => {
    const now = Date.parse("2026-11-27T12:00:00Z");
    expect(windowColor(agent({ status: "working" }), now)).toBe(STATUS_COLOR.working);
    expect(windowColor(agent({ status: "waiting" }), now)).toBe(STATUS_COLOR.waiting);
    expect(windowColor(agent({ status: "failed" }), now)).toBe(STATUS_COLOR.failed);
    expect(windowColor(agent({ status: "working", online: false }), now)).toBe(STATUS_COLOR.offline);
    expect(windowColor(agent({ status: "done", status_changed_at: "2026-11-27T11:59:00Z" }), now))
      .toBe(STATUS_COLOR.just_done);
    expect(windowColor(agent({ status: "done", status_changed_at: "2026-11-27T11:00:00Z" }), now))
      .toBe(STATUS_COLOR.done);
    expect(windowColor(agent({ status: "idle" }), now)).toBe(STATUS_COLOR.idle); // dark = truth
  });
});

describe("envelopes and beams come only from events", () => {
  const s = snapshot();
  it("routes letters between the CEO tower, Jaxon and buildings", () => {
    const cmd = effectsFor(ev(11, "command.issued", { from: { kind: "ceo", id: "steady" },
      to: { kind: "jaxon", id: "jaxon" } }), s, 0);
    expect(cmd).toHaveLength(1);
    expect(cmd[0]).toMatchObject({ kind: "envelope", from: CEO_TOP, to: ORB });
    const appr = effectsFor(ev(12, "approval.requested", { agent_id: "a1",
      from: { kind: "department", id: "d-mkt" }, to: { kind: "ceo", id: "steady" } }), s, 0);
    expect(appr[0]).toMatchObject({ sealed: true, to: CEO_TOP });
    const done = effectsFor(ev(13, "task.completed", { agent_id: "a1",
      from: { kind: "department", id: "d-mkt" }, to: { kind: "jaxon", id: "jaxon" } }), s, 0);
    expect(done.map((e) => e.kind)).toEqual(["envelope", "beam", "walker"]); // ADR-220: plus the medal courier
    expect(done[1]).toMatchObject({ color: "#39ff88" });
    expect(effectsFor(ev(14, "revenue.recorded"), s, 0)[0]).toMatchObject({ kind: "beam", color: "#ffd166" });
  });
  it("routing reads as Jaxon's decision with its reason", () => {
    const e = ev(30, "command.routed", { payload: { agent: "Content Writer", reason: "the command mentions 'post'" } });
    expect(describeEvent(e)).toBe("Jaxon → Content Writer: the command mentions 'post'");
    expect(effectsFor(e, s, 0)).toEqual([]); // the task's own letter does the flying
  });
  it("logs and heartbeats only pulse the orb", () => {
    for (const t of ["agent.log", "tool.called", "agent.heartbeat", "cost.recorded"]) {
      expect(effectsFor(ev(20, t), s, 0)).toEqual([]);
    }
  });
  it("a department letter lands on the agent's floor", () => {
    const floor0 = anchor(s, "department", "d-mkt", "a1")!;
    const roof = anchor(s, "department", "d-mkt", null)!;
    expect(floor0[1]).toBeLessThan(roof[1]);
    const [bx, , bz] = buildingPos(s.departments[0]!);
    expect(Math.hypot(floor0[0], floor0[2])).toBeLessThan(Math.hypot(bx, bz));
  });
  it("caps flying envelopes at 60 and queues the rest", () => {
    const many: Effect[] = Array.from({ length: 75 }, (_, i) => ({ kind: "envelope", eventId: i,
      from: CEO_TOP, to: ORB, color: "#fff", sealed: false, start: 0, label: "x" }));
    const r = admit([], many, 0);
    expect(r.active).toHaveLength(MAX_ENVELOPES);
    expect(r.queue).toHaveLength(15);
    const later = admit(r.active, r.queue, 10_000); // first batch landed
    expect(later.active).toHaveLength(15);
    expect(later.queue).toHaveLength(0);
  });
});

describe("store", () => {
  it("ticker keeps recent real events (shown 20 at a time), newest first, no duplicates", async () => {
    const { TICKER_KEEP, collapse } = await import("../src/lib/effects");
    useCity.setState({ snapshot: snapshot(), ticker: [], queue: [], active: [], lastEventId: 0 });
    for (let i = 1; i <= TICKER_KEEP + 5; i++) useCity.getState().onEvent(ev(i, "agent.log"), i);
    useCity.getState().onEvent(ev(TICKER_KEEP + 5, "agent.log"), TICKER_KEEP + 6);
    const t = useCity.getState().ticker;
    expect(t).toHaveLength(TICKER_KEEP);
    expect(collapse(t)).toHaveLength(20);
    expect(t[0]!.id).toBe(TICKER_KEEP + 5);
    expect(useCity.getState().lastEventId).toBe(TICKER_KEEP + 5);
  });
});

describe("stream cursor", () => {
  it("only streamed events move it; a refetch never skips events", () => {
    useCity.setState({ snapshot: null, ticker: [], queue: [], active: [], lastEventId: 0 });
    useCity.getState().setSnapshot(snapshot({ last_event_id: 10 }));
    expect(useCity.getState().lastEventId).toBe(10);
    useCity.getState().setSnapshot(snapshot({ last_event_id: 15 })); // refetch, events 11-15 not streamed yet
    expect(useCity.getState().lastEventId).toBe(10);
    useCity.getState().onEvent(ev(11, "task.created", { from: { kind: "jaxon", id: "jaxon" },
      to: { kind: "department", id: "d-mkt" }, agent_id: "a1" }), 0);
    expect(useCity.getState().lastEventId).toBe(11);
    expect(useCity.getState().queue).toHaveLength(1);
  });
});

describe("sse", () => {
  it("parses complete events and keeps the partial tail", () => {
    const e = ev(5, "task.started");
    const { events, rest } = parseSse(`retry: 2000\n\nid: 5\nevent: task.started\ndata: ${JSON.stringify(e)}\n\nid: 6\ndata: {"id"`);
    expect(events.map((x) => x.id)).toEqual([5]);
    expect(rest).toBe('id: 6\ndata: {"id"');
  });
});

describe("rule zero", () => {
  it("our code never uses Math.random, faker or mock activity", () => {
    const files: string[] = [];
    const walk = (d: string) => readdirSync(d).forEach((f: string) => {
      const p = join(d, f);
      if (statSync(p).isDirectory()) walk(p); else if (/\.(ts|tsx)$/.test(p)) files.push(p);
    });
    walk(join(dirname(fileURLToPath(import.meta.url)), "../src"));
    for (const f of files) {
      const src = readFileSync(f, "utf8");
      expect(src, f).not.toMatch(/Math\.random|faker|setInterval\([^)]*onEvent/);
    }
  });
  it("decoration uses a seeded generator: the same stars every time", () => {
    const a = seeded(7), b = seeded(7);
    expect([a(), a(), a()]).toEqual([b(), b(), b()]);
  });
});

describe("replay any day (ADR-109)", () => {
  it("windows a local day and never runs past now", async () => {
    const { SPEEDS, localDay, windowFor } = await import("../src/lib/replay");
    expect(SPEEDS).toEqual([1, 4, 16, 60]);
    const now = new Date(2026, 11, 1, 15, 0).getTime();
    const [a, b] = windowFor("2026-11-30", now);
    expect(new Date(a).getDate()).toBe(30);
    expect(b - a).toBe(24 * 3600 * 1000);
    const [c, d] = windowFor("2026-12-01", now);
    expect(new Date(c).getHours()).toBe(0);
    expect(d).toBe(now);
    expect(windowFor(null, now)).toEqual([now - 24 * 3600 * 1000, now]);
    expect(localDay(now)).toBe("2026-12-01");
  });
});

describe("replay", () => {
  it("rebuilds statuses from events in order, and finds the moment", async () => {
    const { statusesAt, indexAt } = await import("../src/lib/replay");
    const evs = [
      ev(1, "task.started", { agent_id: "a1", ts: "2026-11-27T10:00:00Z" }),
      ev(2, "approval.requested", { agent_id: "a1", ts: "2026-11-27T10:01:00Z" }),
      ev(3, "task.completed", { agent_id: "a1", ts: "2026-11-27T10:05:00Z" }),
      ev(4, "agent.offline", { agent_id: "a2", ts: "2026-11-27T10:06:00Z" }),
    ];
    expect(statusesAt(evs, 0).get("a1")?.status).toBe("working");
    expect(statusesAt(evs, 1).get("a1")?.status).toBe("waiting");
    expect(statusesAt(evs, 3).get("a1")).toEqual({ status: "done", at: "2026-11-27T10:05:00Z" });
    expect(statusesAt(evs, 3).get("a2")?.status).toBe("offline");
    expect(indexAt(evs, Date.parse("2026-11-27T10:02:00Z"))).toBe(1);
    expect(indexAt(evs, Date.parse("2026-11-27T09:00:00Z"))).toBe(-1);
  });
  it("alerts fly as red sealed letters to the CEO tower", () => {
    const e = ev(40, "alert.raised", { from: { kind: "department", id: "d-mkt" },
      to: { kind: "ceo", id: "steady" }, agent_id: "a1", payload: { message: "over limit" } });
    expect(effectsFor(e, snapshot(), 0)[0]).toMatchObject({ sealed: true, to: CEO_TOP });
    expect(describeEvent(e)).toBe("⚠ over limit");
  });
});

describe("ticker collapse", () => {
  it("folds a burst of offline events into one counted line and keeps real work visible", async () => {
    const { collapse, describeItem } = await import("../src/lib/effects");
    const cmd = ev(1, "command.issued", { payload: { text: "Replay me later" } });
    const offline = Array.from({ length: 36 }, (_, i) => ev(100 + i, "agent.offline"));
    const items = collapse([...offline, cmd]); // newest first
    expect(items).toHaveLength(2);
    expect(describeItem(items[0]!)).toBe("36 agents went offline");
    expect(describeItem(items[1]!)).toBe("Steady → Jaxon: Replay me later");
  });

  it("never merges real work and caps the number of lines", async () => {
    const { collapse } = await import("../src/lib/effects");
    const done = Array.from({ length: 30 }, (_, i) =>
      ev(i, "task.completed", { payload: { title: `t${i}` } }));
    expect(collapse(done)).toHaveLength(20);
    expect(collapse(done, 3).map((x) => x.n)).toEqual([1, 1, 1]);
  });
});

describe("street grid (ADR-060)", () => {
  it("gives every department its own block around the plaza, with room to grow", async () => {
    const L = await import("../src/lib/layout");
    expect(L.ringsFor(15)).toBe(2);
    const cells = L.lotCells(L.ringsFor(15));
    expect(cells).toHaveLength(24);
    expect(new Set(cells.map((c) => c.join(","))).size).toBe(24);
    expect(cells.some(([i, j]) => i === 0 && j === 0)).toBe(false); // the plaza is the CEO's
    expect(L.freeLots(15)).toHaveLength(9);
    expect(L.ringsFor(21)).toBe(3); // a 21st company gets a new ring of blocks
  });
  it("company districts come right after the Factory; rings grow, departments never move", async () => {
    const L = await import("../src/lib/layout");
    const extra = L.extraLots({ companies: [1, 2, 3, 4, 5, 6], ventures: [1, 2] });
    expect(extra).toBe(8);
    expect(L.ringsFor(15 + extra)).toBe(3); // 23 lots + 4 spare need a third ring
    const d = { ...snapshot().departments[0]!, slot: 7 };
    expect(L.buildingPos(d, 15)).toEqual(L.buildingPos(d, 15 + extra)); // lots never move
    const lots = L.companyLots(15, extra, 6);
    expect(lots).toHaveLength(6);
    expect(lots[0]).toEqual(L.freeLots(15, extra)[1]);
    expect(L.ventureLots(15, extra, 6)[0]).toEqual(L.freeLots(15, extra)[7]);
  });
  it("venture sites take the lots after the Agent Factory and grow with real steps", async () => {
    const L = await import("../src/lib/layout");
    const lots = L.ventureLots(15);
    expect(lots).toHaveLength(6);
    expect(lots[0]).toEqual(L.freeLots(15)[1]); // lot 0 stays the Factory's
    expect(L.ventureProgress({ steps: 4, done: 2, failed: 1, skipped: 0 })).toBe(0.75);
    expect(L.ventureProgress({ steps: 0, done: 0, failed: 0, skipped: 0 })).toBe(0);
  });
  it("lots never move and every tower faces a street toward the plaza", async () => {
    const L = await import("../src/lib/layout");
    const d = (slot: number) => ({ ...snapshot().departments[0]!, slot });
    for (let slot = 0; slot < 15; slot++) {
      const [x, , z] = L.buildingPos(d(slot));
      expect(Math.max(Math.abs(x), Math.abs(z))).toBeGreaterThanOrEqual(L.PITCH);
      const r = L.facing(d(slot));
      const fx = Math.round(Math.sin(r)), fz = Math.round(Math.cos(r));
      expect(Math.abs(fx) + Math.abs(fz)).toBe(1); // square to the grid
      expect(fx * x + fz * z).toBeLessThan(0); // the front looks toward the plaza
    }
    expect(L.buildingPos(d(3))).toEqual(L.buildingPos(d(3)));
  });
  it("a tower gets taller with each floor, above its lobby", async () => {
    const L = await import("../src/lib/layout");
    const base = snapshot().departments[0]!;
    const one = { ...base, floors: base.floors.slice(0, 1) };
    const two = { ...base, floors: [...one.floors, { ...one.floors[0]!, id: "f2" }] };
    expect(L.buildingHeight(two) - L.buildingHeight(one)).toBeCloseTo(L.FLOOR_H);
    expect(L.buildingHeight(one)).toBeGreaterThan(L.LOBBY_H + L.FLOOR_H);
  });
});

describe("agent factory (ADR-062)", () => {
  it("stands on the first empty lot and a hire walks from it to its building (ADR-130)", async () => {
    const L = await import("../src/lib/layout");
    const E = await import("../src/lib/effects");
    const s = snapshot();
    const fp = L.factoryPos(s.departments.length);
    expect(L.freeLots(s.departments.length)[0]).toEqual(fp);
    const hire = E.effectsFor(ev(40, "agent.hired", { agent_id: "a1",
      from: { kind: "factory", id: "factory" }, to: { kind: "department", id: "d-mkt" },
      payload: { name: "scout", floor: "Content" } }), s, 0);
    expect(hire).toHaveLength(1);
    expect(hire[0]).toMatchObject({ kind: "walker", color: "#f0b040", agentId: "a1", name: "scout" });
    const w = hire[0] as { path: number[][] };
    expect([w.path[0]![0], w.path[0]![2]]).toEqual([fp[0], fp[2] + 6]); // out of the Factory door
    const dep = s.departments.find((d) => d.id === "d-mkt")!;
    const [bx, , bz] = L.buildingPos(dep, s.departments.length);
    const end = w.path[w.path.length - 1]!; // ...to its own building's front door
    expect(Math.hypot(end[0]! - bx, end[2]! - bz)).toBeCloseTo(L.BUILDING_W / 2 + 0.8, 5);
    for (let i = 1; i < w.path.length; i++) { // along the streets: straight legs only
      const a = w.path[i - 1]!, b = w.path[i]!;
      expect(a[0] === b[0] || a[2] === b[2]).toBe(true);
    }
    expect(E.effectsFor(ev(42, "task.created", {}), s, 0).some((e) => e.kind === "walker"))
      .toBe(false); // nobody walks without a hire
    expect(E.describe(ev(41, "agent.hired", { payload: { name: "scout", floor: "Content" } })))
      .toBe("New agent: scout → Content");
  });
});

describe("second brain layout (ADR-110)", () => {
  it("is deterministic, keeps Jackson at the centre and places every node", async () => {
    const { layout } = await import("../src/lib/brain");
    const g = {
      nodes: [{ id: "jackson", type: "core" as const, label: "JACKSON" },
        { id: "b:1", type: "business" as const, label: "STU" },
        { id: "k:lesson", type: "hub" as const, label: "Lessons" },
        { id: "m:1", type: "memory" as const, label: "price" }],
      edges: [["b:1", "jackson"], ["k:lesson", "jackson"], ["m:1", "k:lesson"], ["m:1", "b:1"]] as [string, string][],
    };
    const a = layout(g), b = layout(g);
    expect(a.get("jackson")).toEqual([0, 0, 0]);
    expect([...a.keys()].sort()).toEqual(["b:1", "jackson", "k:lesson", "m:1"]);
    expect(a.get("m:1")).toEqual(b.get("m:1"));
    expect(a.get("m:1")!.every(Number.isFinite)).toBe(true);
  });
});


describe("second brain fit (ADR-110)", () => {
  it("keeps every node inside the camera's sphere", async () => {
    const { FIT, layout } = await import("../src/lib/brain");
    const nodes = [{ id: "jackson", type: "core" as const, label: "J" },
      ...Array.from({ length: 40 }, (_, i) => ({ id: `m:${i}`, type: "memory" as const, label: String(i) }))];
    const edges = nodes.slice(1).map((n) => [n.id, "jackson"] as [string, string]);
    const pos = layout({ nodes, edges });
    const r = [...pos.values()].map((v) => Math.hypot(...v));
    expect(Math.max(...r)).toBeCloseTo(FIT, 5);
  });
});

describe("edge telemetry (ADR-111)", () => {
  it("comes from real snapshot numbers and uses red only for failures", async () => {
    const { gauges } = await import("../src/ui/EdgeGauges");
    const s = snapshot();
    s.hud = { ...s.hud, agents_online: 9, agents_total: 10, done_today: 4, failed_today: 0,
      waiting_on_yes: 2 };
    let g = gauges(s);
    expect(g.find((x) => x.key === "success")).toMatchObject({ value: "4/4", tone: "green" });
    expect(g.find((x) => x.key === "yes")).toMatchObject({ value: "2", tone: "amber" });
    expect(g.every((x) => x.tone !== "red")).toBe(true);
    s.hud = { ...s.hud, failed_today: 1 };
    g = gauges(s);
    expect(g.filter((x) => x.tone === "red").map((x) => x.key)).toEqual(["success"]);
  });
});

describe("navigation (ADR-112)", () => {
  it("splits the map into four quarters and builds crumbs and go-to", async () => {
    const { HOODS, back, crumbs, goTo, hoodAt, hoodOf } = await import("../src/lib/nav");
    expect(HOODS.map((h) => h.id)).toEqual(["front", "east", "back", "west"]);
    expect(hoodAt(0, 30).id).toBe("front");
    expect(hoodAt(30, 5).id).toBe("east");
    expect(hoodAt(-2, -30).id).toBe("back");
    expect(hoodAt(-30, 2).id).toBe("west");
    const s = snapshot();
    const d = s.departments.find((x) => x.key === "marketing")!;
    const h = hoodOf(d, s.departments.length);
    const c = crumbs({ kind: "building", id: d.id }, s).map((x) => x.label);
    expect(c).toEqual(["City", h.name, d.name]);
    expect(back({ kind: "building", id: d.id }, s)).toEqual({ kind: "hood", id: h.id });
    expect(back({ kind: "hood", id: h.id }, s)).toBeNull();
    expect(goTo("take me to marketing", s)).toEqual({ kind: "building", id: d.id });
    expect(goTo("go to back bay", s)).toEqual({ kind: "hood", id: "back" });
    expect(goTo("take me to the factory", s)).toEqual({ kind: "factory" });
    expect(goTo("take me to the city", s)).toBeNull();
    expect(goTo("take me to atlantis", s)).toBeUndefined();
  });
});

describe("building cutaway (ADR-113)", () => {
  it("places one desk per agent inside the slab and summarises real statuses", async () => {
    const { deskSpots, floorSummary } = await import("../src/scene/Cutaway");
    expect(deskSpots(0)).toEqual([]);
    const s = deskSpots(8, 4.8);
    expect(s).toHaveLength(8);
    expect(s.every(([x, z]) => Math.abs(x) < 2.4 && Math.abs(z) < 2.4)).toBe(true);
    expect(new Set(s.map((p) => p.join())).size).toBe(8);
    const a = agent({ status: "working" }), b = agent({ id: "a2", status: "waiting" });
    expect(floorSummary([a, b])).toBe("2 agents · 1 working · 1 waiting on you");
    expect(floorSummary([agent({ status: "idle" })])).toBe("1 agent · all quiet");
  });
});

describe("agent farm (ADR-114)", () => {
  it("gives every agent one pod on the lot, grouped by department", async () => {
    const { BLOCK, farmPods, farmPos, factoryPos, freeLots } = await import("../src/lib/layout");
    const agents = Array.from({ length: 50 }, (_, i) => ({ id: `a${i}`, name: `A${i}`,
      department_id: i % 2 ? "d2" : "d1" }));
    const pods = farmPods(agents, ["d1", "d2"]);
    expect(pods).toHaveLength(50);
    expect(new Set(pods.map((p) => `${p.x},${p.z}`)).size).toBe(50);
    expect(pods.every((p) => Math.abs(p.x) < BLOCK / 2 && Math.abs(p.z) < BLOCK / 2)).toBe(true);
    expect(pods.slice(0, 25).every((p) => Number(p.id.slice(1)) % 2 === 0)).toBe(true);
    expect(farmPos(14, 2)).toEqual(freeLots(14, 2)[3]);
    expect(farmPos(14, 2)).not.toEqual(factoryPos(14, 2));
  });
});

describe("mail letter (ADR-115)", () => {
  it("reads only the real event and never shows ids or secrets", async () => {
    const { letterOf } = await import("../src/lib/letter");
    const s = snapshot();
    const e = ev(7, "approval.requested", { from: { kind: "agent", id: "a1" }, to: { kind: "ceo", id: "x" },
      payload: { question: "Post the weekend offer?", amount_cents: 4900, approval_id: "abc",
        api_key: "SECRET", meta: { x: 1 }, issued_by: "44270f5a-63a6-41c0-941e-2f1e1e5a1b87" } });
    const l = letterOf(e, s);
    expect(l.to).toBe("Steady");
    expect(l.approval && l.sealed).toBe(true);
    expect(l.lines).toEqual([["Question", "Post the weekend offer?"], ["Amount", "$49.00"]]);
    expect(JSON.stringify(l)).not.toContain("SECRET");
  });
});

describe("follow cam (ADR-116)", () => {
  it("moves only on the followed agent's own events, to where its letter goes", async () => {
    const { deskOf, followTarget } = await import("../src/lib/follow");
    const { ORB } = await import("../src/lib/layout");
    const { goTo } = await import("../src/lib/nav");
    const s = snapshot();
    const a = s.agents[0]!;
    expect(deskOf(s, a.id)).not.toBeNull();
    expect(followTarget(s, a.id, ev(1, "task.started", { agent_id: "someone-else" }))).toBeNull();
    expect(followTarget(s, a.id, ev(2, "task.completed", { agent_id: a.id, to: { kind: "jaxon", id: "j" } }))).toEqual(ORB);
    expect(followTarget(s, a.id, ev(3, "agent.log", { agent_id: a.id }))).toEqual(deskOf(s, a.id));
    expect(goTo(`follow ${a.name}`, s)).toEqual({ kind: "follow", id: a.id });
    expect(goTo("follow nobody-here", s)).toBeUndefined();
  });
});

describe("meetings (ADR-118)", () => {
  it("places up to four tables just outside the plaza, apart from each other", async () => {
    const { tableAt } = await import("../src/scene/Meetings");
    const ps = [0, 1, 2, 3].map((i) => tableAt(i, 4));
    ps.forEach((p) => expect(Math.hypot(p[0], p[2])).toBeCloseTo(11.5, 5));
    for (let i = 0; i < 4; i++) for (let j = i + 1; j < 4; j++) {
      expect(Math.hypot(ps[i]![0] - ps[j]![0], ps[i]![2] - ps[j]![2])).toBeGreaterThan(10);
    }
  });
});

describe("phone list (ADR-119)", () => {
  it("filters by real status and search, and counts real statuses", async () => {
    const { counts, keep } = await import("../src/ui/ListView");
    const w = agent({ id: "w", name: "Writer", status: "working", current_task: { id: "t", title: "Weekend post", status: "running", started_at: null, run_id: "r", command: "" } });
    const i = agent({ id: "i", name: "Idle One", status: "idle" });
    expect(keep(w, "working", "")).toBe(true);
    expect(keep(i, "working", "")).toBe(false);
    expect(keep(w, "all", "weekend")).toBe(true);
    expect(keep(i, "all", "weekend")).toBe(false);
    expect(counts([w, i])).toBe("2 agents · 1 working");
  });
});

describe("idle costs nothing (ADR-120)", () => {
  it("stops drawing only when nothing real is happening", async () => {
    const { IDLE_MS, isIdle } = await import("../src/lib/idle");
    const base = { now: 100_000, lastInput: 0, lastEvent: 0, hidden: false, effects: 0,
      cameraBusy: false, replaying: false, walking: false };
    expect(isIdle(base)).toBe(true);
    expect(isIdle({ ...base, lastEvent: 100_000 - IDLE_MS + 1 })).toBe(false);
    expect(isIdle({ ...base, lastInput: 99_000 })).toBe(false);
    expect(isIdle({ ...base, effects: 1 })).toBe(false);
    expect(isIdle({ ...base, cameraBusy: true })).toBe(false);
    expect(isIdle({ ...base, replaying: true })).toBe(false);
    expect(isIdle({ ...base, lastInput: 99_000, hidden: true })).toBe(true);
  });
});

describe("effects (ADR-121)", () => {
  it("a ring only for a real decision or join, coloured by what happened", async () => {
    const E = await import("../src/lib/effects");
    const s = snapshot();
    const yes = E.effectsFor(ev(50, "approval.decided", { payload: { decision: "approved" } }), s, 0);
    expect(yes.find((x) => x.kind === "ring")).toMatchObject({ color: E.RING_COLOR.approved });
    const no = E.effectsFor(ev(51, "approval.decided", { payload: { decision: "rejected" } }), s, 0);
    expect(no.find((x) => x.kind === "ring")).toMatchObject({ color: E.RING_COLOR.rejected });
    expect(E.effectsFor(ev(52, "member.joined", {}), s, 0)).toEqual([
      expect.objectContaining({ kind: "ring", color: E.RING_COLOR.joined })]);
    expect(E.effectsFor(ev(53, "agent.log", {}), s, 0)).toEqual([]);
    const { active } = E.admit([], [...yes], 0);
    expect(active.some((x) => x.kind === "ring")).toBe(true);
    expect(E.admit(active, [], E.beamMs() + 1).active.some((x) => x.kind === "ring")).toBe(false);
  });
});

describe("walk up to a desk (ADR-144)", async () => {
  const { room, entrance, deskAt, leaving, inRoom } = await import("../src/lib/roam");
  const { lookAtDesk } = await import("../src/lib/store");
  it("lays out one desk per real agent, like the Office", () => {
    const r = room(["a", "b", "c"]);
    expect(r.desks.map((d) => d.x)).toEqual([-6, 0, 6]);
    expect(room([]).desks).toEqual([]);
  });
  it("finds the desk you walked up to only when you face it", () => {
    const r = room(["a", "b"]);
    const b = r.desks[1]!;
    expect(deskAt(b.x, 2.2, 0, r)?.agentId).toBe("b");      // in front of it, facing it
    expect(deskAt(b.x, 2.2, Math.PI, r)).toBeNull();          // turned away
    expect(deskAt(entrance(r).x, entrance(r).z, 0, r)).toBeNull(); // at the door: too far
  });
  it("desks and walls block; the front door lets you out", () => {
    const r = room(["a"]);
    const [, z] = inRoom(0, 0.2, r);
    expect(z).toBeGreaterThan(0.95);                          // pushed out of the desk
    const [x2, z2] = inRoom(999, -999, r);
    expect(x2).toBeLessThanOrEqual(r.half); expect(z2).toBe(r.back);
    expect(leaving(0, r.front, 0.1, r)).toBe(true);
    expect(leaving(0, r.front, -0.1, r)).toBe(false);        // walking back in
    expect(leaving(r.half, r.front, 0.1, r)).toBe(false);    // the wall, not the door
  });
  it("E opens the agent's screen only while walking at a desk", () => {
    const fl = { kind: "floor" as const, deptId: "d", floorId: "f" };
    useCity.setState({ walk: true, focus: fl, nearDesk: null, shareToken: null });
    expect(lookAtDesk()).toBe(false);
    useCity.setState({ nearDesk: "a" });
    expect(lookAtDesk()).toBe(true);
    expect(useCity.getState().focus).toEqual({ kind: "agent", id: "a", from: fl });
    useCity.setState({ walk: false, focus: fl, nearDesk: "a" });
    expect(lookAtDesk()).toBe(false);
  });
  it("Walk from inside a floor keeps you on that floor", () => {
    const fl = { kind: "floor" as const, deptId: "d", floorId: "f" };
    useCity.setState({ walk: false, focus: fl });
    useCity.getState().setWalk(true);
    expect(useCity.getState().focus).toEqual(fl);
    useCity.setState({ walk: false, focus: { kind: "ceo" } });
    useCity.getState().setWalk(true);
    expect(useCity.getState().focus).toBeNull();
  });
});

describe("first real sale (ADR-159)", () => {
  const paid = (id: number, over: Record<string, unknown> = {}) => ev(id, "revenue.recorded", {
    payload: { amount_cents: 2900, source: "whop", reference: "pay_1", first_sale: true, ...over } });
  it("only a provider-verified sale the server marked first counts", () => {
    expect(isFirstSale(paid(1))).toBe(true);
    expect(isFirstSale(paid(2, { first_sale: undefined }))).toBe(false); // later sale
    expect(isFirstSale(paid(3, { source: "manual" }))).toBe(false);
    expect(isFirstSale(paid(4, { source: "test" }))).toBe(false); // rehearsal TEST sale
    expect(isFirstSale(paid(5, { reference: "" }))).toBe(false);
    expect(isFirstSale(ev(6, "task.created", { payload: { first_sale: true } }))).toBe(false);
  });
  it("adds a gold plaza ring and says FIRST REAL SALE in the ticker", () => {
    const fx = effectsFor(paid(7), snapshot(), 0);
    expect(fx.map((x) => x.kind)).toEqual(["beam", "ring"]);
    expect(effectsFor(paid(8, { first_sale: undefined }), snapshot(), 0)).toHaveLength(1);
    expect(describeEvent(paid(7))).toMatch(/^FIRST REAL SALE Revenue \$29\.00/);
  });
  it("a live first-sale event celebrates with the real amount; plain sales do not", () => {
    useCity.setState({ snapshot: snapshot(), ticker: [], queue: [], active: [], lastEventId: 0,
      celebrate: null });
    useCity.getState().onEvent(paid(20, { first_sale: undefined }), 1);
    expect(useCity.getState().celebrate).toBeNull();
    useCity.getState().onEvent(paid(21, { amount_cents: 4700 }), 2);
    expect(useCity.getState().celebrate).toMatchObject({ eventId: 21, amountCents: 4700, source: "whop" });
    useCity.getState().dismissCelebrate();
    expect(useCity.getState().celebrate).toBeNull();
  });
  it("opening the City within a day of the first sale shows it once; old or client views do not", () => {
    const fs = (at: string) => ({ event_id: 30, amount_cents: 1500, source: "whop", at, business_id: null });
    useCity.setState({ snapshot: null, celebrate: null });
    useCity.getState().setSnapshot(snapshot({ first_sale: fs(new Date().toISOString()) }));
    expect(useCity.getState().celebrate).toMatchObject({ eventId: 30, amountCents: 1500 });
    useCity.setState({ snapshot: null, celebrate: null });
    useCity.getState().setSnapshot(snapshot({ first_sale: fs("2026-01-01T00:00:00Z") }));
    expect(useCity.getState().celebrate).toBeNull();
    useCity.setState({ snapshot: null, celebrate: null });
    useCity.getState().setSnapshot(snapshot({ first_sale: fs(new Date().toISOString()),
      client: { business: "b", read_only: true } }));
    expect(useCity.getState().celebrate).toBeNull();
  });
  it("the overlay has no audio", () => {
    const src = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "../src/ui/FirstSale.tsx"), "utf8");
    expect(src).not.toMatch(/Audio|\.play\(|speechSynthesis|AudioContext/);
  });
});

describe("approval headline (ADR-173)", () => {
  it("keeps a one-line approval as it is", () => {
    expect(headline("refund $15.00 to Sam")).toBe("refund $15.00 to Sam");
  });
  it("shows only the first line of a long approval, marked as shortened", () => {
    expect(headline("email to 300 members\n- a <a@x.io>\n\nHi all")).toBe("email to 300 members…");
  });
  it("cuts a very long first line", () => {
    const h = headline("x".repeat(500));
    expect(h.length).toBe(140);
    expect(h.endsWith("…")).toBe(true);
  });
  it("the ticker says an approval is waiting in one line", () => {
    const e = ev(1, "approval.requested", { payload: { question: "refund $15.00 to Sam\n\nReason:\nduplicate" } });
    expect(describeEvent(e)).toBe("Needs approval: refund $15.00 to Sam…");
  });
});

describe("the city feels alive, from real events only (ADR-220)", () => {
  it("a real event sends its agent across the street to Jackson's tower with a memo or medal", async () => {
    const E = await import("../src/lib/effects");
    const L = await import("../src/lib/layout");
    const s = snapshot();
    const a = s.agents.find((x) => x.department_id)!;
    const started = E.couriers(ev(70, "task.started", { agent_id: a.id }), s, 0);
    expect(started).toHaveLength(1);
    expect(started[0]).toMatchObject({ kind: "walker", agentId: a.id, carry: "memo" });
    const end = started[0]!.path[started[0]!.path.length - 1]!;
    expect([end[0], end[2]]).toEqual([E.TOWER_DOOR[0], E.TOWER_DOOR[2]]);
    const dep = s.departments.find((d) => d.id === a.department_id)!;
    const [bx, , bz] = L.buildingPos(dep, s.departments.length);
    const from = started[0]!.path[0]!;
    expect(Math.hypot(from[0]! - bx, from[2]! - bz)).toBeCloseTo(L.BUILDING_W / 2 + 0.8, 5);
    expect(E.couriers(ev(71, "task.completed", { agent_id: a.id }), s, 0)[0]!.carry).toBe("medal");
    expect(E.couriers(ev(72, "approval.requested", { agent_id: a.id }), s, 0)[0]!.color).toBe(E.COURIER_COLOR.approval);
  });

  it("Steady's yes sends a different agent from the tower to the building doing the work", async () => {
    const E = await import("../src/lib/effects");
    const s = snapshot();
    const a = s.agents.find((x) => x.department_id)!;
    const yes = E.couriers(ev(73, "approval.decided", { agent_id: a.id, payload: { decision: "approved" } }), s, 0);
    expect(yes).toHaveLength(1);
    expect(yes[0]!.agentId).toBe("runner-73");
    expect([yes[0]!.path[0]![0], yes[0]!.path[0]![2]]).toEqual([E.TOWER_DOOR[0], E.TOWER_DOOR[2]]);
    expect(E.couriers(ev(74, "approval.decided", { agent_id: a.id, payload: { decision: "rejected" } }), s, 0)).toHaveLength(0);
  });

  it("nothing walks without a real event, logs never walk, and an unknown building walks nowhere", async () => {
    const E = await import("../src/lib/effects");
    const s = snapshot();
    const a = s.agents.find((x) => x.department_id)!;
    for (const t of ["agent.log", "tool.called", "agent.heartbeat", "cost.recorded"])
      expect(E.couriers(ev(75, t, { agent_id: a.id }), s, 0)).toHaveLength(0);
    expect(E.couriers(ev(76, "task.started", { agent_id: "nobody" }), s, 0)).toHaveLength(0);
  });

  it("caps couriers (phones fewer, reduced motion none) and one walk per agent at a time", async () => {
    const E = await import("../src/lib/effects");
    const s = snapshot();
    const agents = s.agents.filter((x) => x.department_id);
    const many = agents.flatMap((a, i) => E.couriers(ev(100 + i, "task.started", { agent_id: a.id }), s, 0));
    const twice = E.couriers(ev(200, "task.completed", { agent_id: agents[0]!.id }), s, 0);
    E.setWalkerCap(2);
    const { active } = E.admit([], [...twice, ...many], 0);
    expect(active.filter((e) => e.kind === "walker").length).toBe(Math.min(2, agents.length));
    expect(new Set(active.map((e) => (e as { agentId: string }).agentId)).size).toBe(active.length);
    E.setWalkerCap(0);
    expect(E.effectsFor(ev(201, "task.started", { agent_id: agents[0]!.id }), s, 0)
      .some((e) => e.kind === "walker")).toBe(false);
    E.setWalkerCap(E.MAX_WALKERS);
  });

  it("the memo is the newest real approval; once approved it shows the delivery", async () => {
    const M = await import("../src/ui/MemoPop");
    const now = Date.parse("2026-12-10T12:00:00Z");
    const at = (s: number) => new Date(now - s * 1000).toISOString();
    const ask = { ...ev(300, "approval.requested", { payload: { question: "Spend $40 on clips?" } }), ts: at(5) };
    expect(M.latest([ask], now).memo?.id).toBe(300);
    const yes = { ...ev(301, "approval.decided", { payload: { decision: "approved" } }), ts: at(1) };
    const r = M.latest([yes, ask], now);
    expect(r.memo).toBeNull();
    expect(r.done?.id).toBe(301);
    expect(M.latest([], now)).toEqual({ memo: null, done: null }); // nothing real, nothing shown
    expect(M.latest([{ ...ask, ts: at(600) }], now).memo).toBeNull(); // old memos don't pop
  });
});
