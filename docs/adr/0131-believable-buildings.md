# ADR-131: believable buildings with signs

## Status
Accepted

## Context
Steady: replace the plain neon boxes with believable buildings:
- glass-and-steel facades with rows of windows;
- rooftops, entrances with doors and awnings;
- street detail;
- a style per kind of business;
- a sign on every building, readable up close and hidden at world view.

Neon stays only as edge lighting and status lights.

## Decision
- **Facades:** each shaft is clad in a drawn facade, one row of window panes per floor in a
  steel (or brick) frame, with a sky reflection down each pane. **The panes stay dark.**
  Lit windows are still only the real agents (Rule Zero), so no fake activity is drawn.
  The edge neon is dimmed to an accent.
- **A style per business** (`buildingKind` from the department's line):
  - university campus (courses): brick with arched windows, a stone portico with columns,
    a stepped roof;
  - sales/finance/legal tower: steel and glass, a spire or helipad;
  - agency studio (agency, marketing, creators, influencers, clips): big panes, a
    full-width awning, a crown;
  - e-commerce warehouse: ribbed metal, a clerestory strip, a loading annex with roll-up
    doors, antennas;
  - everything else: an office tower in its slot's silhouette.
- **Entrance:** a door with a warm lit glass panel, an awning, and a brass door plaque
  with the name.
- **Rooftops:** AC units on every roof, plus the existing antennas, helipads and crowns.
- **Signs:**
  - a lit rooftop sign on towers, two-sided;
  - a wall sign over the entrance on smaller buildings;
  - the door plaque.
  - Signs draw only within reading distance, so the world view stays calm. Unstaffed lots
    keep FOR LEASE.
- **Street detail and shading:** trees on the block corners and cars parked along the
  kerbs, at fixed seeded places; scenery that never moves and never counts anything. Soft
  ground shading (a cheap ambient-occlusion look) sits around each base.

## Tests
`city_shots.py::test_buildings_shots`: the world view, a neighborhood, and street level, on
desktop and phone. Screenshots: `docs/city-shots/70-buildings/`.
