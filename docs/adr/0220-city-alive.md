# ADR-220: The City feels alive (real events only)

## Context
Steady wants agents to walk between buildings and carry work to Jackson, with pings along the
lines, a memo when an approval is needed and a runner when he says yes. Rule Zero: nothing
fake, no invented events or counts. Smooth on a phone.

## Decision (apps/city, behind the existing City flag, ADR-210)
- `effects.couriers()`: a real event in a building sends its agent across the street to
  Jackson's tower door: a memo for task.started, a red memo for task.failed and
  approval.requested, a gold medal for task.completed. The existing letter (drone) still arcs
  along the line to the tower and the roof beam still fires: the "pings" travel the line.
- Steady's yes (`approval.decided` approved) sends a different agent, Jackson's runner, out of
  the tower to the building that does the work; the console job chip (ADR-217) shows the job
  going Queued → Running → Done.
- `ui/MemoPop.tsx`: the newest real approval.requested (last 2 minutes, not yet answered)
  pops up as "NEW MEMO FOR YOU" with Open approvals; an approval shows "APPROVED: Jackson's
  runner is taking it…" for 9 s.
- Caps: at most 10 couriers at once (4 on phones and low-power), one walk per agent at a
  time; walks that can't start are dropped (their event still shows as a letter and a ticker
  line). Reduced motion (the OS setting or the new "Motion: calm" toggle) shows no couriers.
- Calm ambient movement stays the existing decoration (dust, the orb, the lit windows); it
  never shows a walker, letter or number without a real event, and the idle gate still stops
  drawing after 20 s on its own.

## MOCK vs LIVE
Everything the City shows comes from the live event log; there is no demo data path here.
