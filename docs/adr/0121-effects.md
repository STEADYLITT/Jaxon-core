# ADR-121: Effects (City V3, part 10, last)

## Context
City V3's last part: effects, added only once navigation and the rest worked, and only
where a real event earns them.

## Decision
- **Decision ring:** when Steady decides an approval, a ring rolls out across the plaza
  from the CEO tower's foot: green for approved, grey for rejected, alongside the
  decision letter that already flies.
- **Join ring:** a real `member.joined` (Whop) sends a gold ring round the plaza.
- Rings live as long as a beam and then are gone. No event, no ring.
- Performance mode (phones by default, ADR-103) keeps only the essentials: envelopes
  without trails, no rings, no coin bursts; beams stay because they carry done/failed.
- `window.__city.rings` counts live rings for tests, like envelopes and beams.

## Consequences
With "idle costs nothing" (ADR-120), an effect wakes the canvas for its lifetime and the
City goes back to drawing nothing when it ends.
