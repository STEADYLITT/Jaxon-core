# ADR-070: Company districts in the City (operating model, phase 4)

## Context
Steady's spec (§6):
- Each business is a district: its CEO tower is surrounded by 4 chief towers, and floors stack with agents.
- The Jackson Vale holding company sits on the centre plaza.
- Glowing lines show work flowing between buildings.
- The "waiting on your yes" counter is always visible.

## Decision
- **Snapshot** (owner view only; a client's share link gets none of it):
  - `companies`: for each active business (up to 12), the Brain's status, ready/total agents per chief, running tasks, 30-day revenue (null when there are no sales), and waiting on your yes;
  - `hud.waiting_on_yes`: the holding company's total (approvals, venture asks, proposed launches, plus open interrupts once phase 2 lands).
- **Layout.** Company districts take the lots right after the Agent Factory; venture sites (ADR-066) follow them.
  - The grid grows rings as needed (`ringsFor(departments + extra)`).
  - Department lots never move: lot order is fixed ring by ring (tested).
- **District.**
  - A gold-edged **CEO tower** (the Brain) stands in the centre of the lot.
  - Four **chief towers** stand at the corners: CMO pink, CRO cyan, COO green, CFO gold.
  - Each chief tower has **one lit floor per agent that is really ready** (built, connected, not switched off), inside a faint 12-floor frame. Towers grow as Steady connects hands; switching an agent off removes its floor (tested).
  - An amber beacon shows while the company waits on Steady.
  - The label shows the name, 30-day revenue or "no sales yet", agents ready out of 48, and anything waiting.
  - Clicking flies the camera to the district.
- **Work lines.** Glowing lines run from Jackson Vale (the plaza) to each CEO tower and on to its four chiefs. They pulse only while that company has tasks running; otherwise they stay faint.
- **Jackson Vale.** The centre tower's sign reads "CEO · Steady / Jackson Vale · holding company". The 15 department buildings stay as its shared services.
- **HUD.** "Waiting on your yes" is the first stat, gold, always on screen (desktop and phone).

## Consequences
- The City now shows each company as its own district, built from real rows. Districts grow as agents become real, and work visibly flows when it actually runs.

## Update: fitted to the JARVIS redesign (ADR-073)
- **One accent per company.** The CEO tower, the four chief towers, the floors and the flow lines all share one colour, picked steadily from the company id, so each district reads as one company.
- **Labels on demand.** A district's sign shows only when it is hovered, selected or the camera is close. The Jackson Vale CEO label stays visible.
- **Quiet lines.** A flow line is almost invisible while idle and pulses only while that company has real work running.
- **More air.** Streets are 16 units wide instead of 12, so districts sit further apart.
- **Jarvis.** "Show me <company>" flies to that company's district when it has one. Otherwise it flies to the line's department building, as before.
