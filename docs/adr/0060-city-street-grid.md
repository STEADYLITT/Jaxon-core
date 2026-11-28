# ADR-060: The City becomes a downtown street grid

## Context
Steady: "it feels crammed". Fifteen towers on a 36-unit ring left no room to grow, and there was nowhere to put a new department or company.

## Decision
- **Grid.** Square blocks (18 units) separated by 12-unit streets: avenues run north–south, streets east–west.
- **Plaza.** The CEO tower stands on the centre block, gold ring inlay. It is now the tallest on the skyline: 32 units, with the Jaxon orb above it.
- **Lots.**
  - Each department owns one block, chosen by its slot from `lotCells()`. Ring 1 comes first, then ring 2, starting in front of the plaza and going round.
  - The order is deterministic, so a lot never moves.
  - Every tower turns its front square onto the street that faces the plaza.
  - `ringsFor(n)` always keeps at least 4 empty lots, adding a ring of blocks when needed. With 15 departments that is 5×5 blocks: 24 lots, 9 empty. Empty lots show a faint outline, ready for a new department or one of Steady's companies.
- **Towers grow with real data.** Each tower has a 4-unit lobby with one 3.2-unit storey per real floor above it. Its sign reads "N floors · M agents" from the snapshot.
- **Streets (scenery only, nothing moves or counts).** All drawn with instanced meshes:
  - asphalt and raised kerbed sidewalks
  - centre lane dashes and zebra crosswalks on all four sides of every intersection
  - a lamp on every block corner (half the lamps in low mode)
  - avenue names (1st Ave, 2nd Ave, Broadway, Jaxon Ave…) and street names (Pearl St, Water St, Wall St…), desktop only
- **Ticker.** The real ticker now floats along Wall St, in front of the plaza, replacing the ring road.
- **Walk mode.**
  - A **Walk** button (a **Fly** button returns to the orbit) moves the camera to eye height on an avenue.
  - ↑/↓ or W/S (on a phone, drag up or down) walks the avenue. ←/→ or A/D (a sideways flick) turns at the next crossing.
  - The heading eases round, and the walk is kept inside the grid.
  - Orbit controls are off while walking. Leaving walk mode flies back to the overview.
  - `window.__cityWalk()` exposes the walk position for tests.
- **Camera.** The overview stands further back so the whole grid is in shot. Fog moves out and the orbit max distance becomes 340. Low-power mode on phones is unchanged.

## Proof
`docs/city-shots/7-streets/`: desktop and phone at idle, after a real command, and walking an avenue.
