# ADR-130: the City in motion (walks, letters, follow cam, meetings)

## Status
Accepted

## Context
Steady asked to resume the City visuals: the agent farm walk, the mail letter on dispatch,
the follow cam, click-the-monitor and meetings. Rule Zero holds: every animation comes from
a real event in the log.

## Decision
- **Agents walk.** A real `agent.hired` event sends the new agent on foot from the Agent
  Factory to its building's door. It walks the street grid: out to the nearest street, along
  it, then up to the door. It takes 7 s, or 8x longer with `?fxslow`. The figure has a body,
  a head, moving legs and a glow underfoot; click it to follow. The old courier drone stays
  as the fallback when the department isn't known.
- **The letter on dispatch.** `command.routed` (Jaxon hands a command to an agent) now flies
  a sealed letter from the orb to that agent's floor. `task.created` keeps its own letter.
- **Follow cam rides along.** While the followed agent is walking, the camera tracks it
  smoothly. Otherwise it keeps moving between the agent's real stops, as in ADR-116.
- **Meetings.** When a meeting appears (two or more department agents really working the
  same run, ADR-118), its attendees walk in from their own buildings' doors to their seats
  around the table, then sit.
- **Click-the-monitor** already works (ADR-114): inside a floor each desk's monitor is a 3D
  object you can click, and `#open-monitor` opens the big screen.
- **Test hooks:** `window.__city.walkers` (how many are walking) and `walkerIds`.

## Tests
`city_shots.py::test_city_motion_shots`, desktop and phone:
- nobody walks before the event;
- approving a Factory proposal starts the walk;
- the follow cam keeps the walker on screen.

Screenshots: `docs/city-shots/69-motion/`.
