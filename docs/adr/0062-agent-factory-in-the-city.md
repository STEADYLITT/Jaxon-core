# ADR-062: The Agent Factory, visible in the City

## Context
Steady wants to see the agent pipeline. A proposed agent should appear in a Factory building on the street. When he approves it, it should travel to its department tower and take a floor and desk. The rules stay: Steady approves, agents can't create agents, and the cap holds.

## Decision
- **The building.** The Agent Factory stands on the first empty lot of the street grid (ADR-060): a low hall with a saw-tooth roof and a conveyor out to the street. Its sign reads "N proposed · A/25 active".
- **What it shows.** These are real AgentSpec drafts: Jaxon's proposals per line, factory drafts, or imports.
  - The City snapshot carries `factory = {drafts, active, cap}`, with the newest version of each draft.
  - Each draft lists its line, tools, and whether a sandbox evaluation passed.
  - Up to 8 drafts wait on the forecourt as robots: amber eyes until their evaluation passes, then green.
  - Client links never see it.
- **The Factory panel.** Clicking the Factory flies the camera there and opens a panel with **Evaluate** and **Approve**, which call the existing endpoints. Every existing rule still applies:
  - only the owner activates
  - only after a passing evaluation of that exact version
  - only with tools Steady has already granted
  - only within `MAX_ACTIVE_SPECS` (25)

  The worker role can still only insert drafts (RLS), so agents can't create agents.
- **The hire.** Activation now emits a real `agent.hired` event, from `factory` to the agent's department, with the agent's id, name and floor.
  - The registry places the agent on its floor first (`ensure_agent`), so the City's floor and desk come from the database.
  - The City flies a gold courier drone from the Factory to that floor.
  - The ticker reads "New agent: clip-hunter → Scouting".
  - Nothing animates without that event.
- **Floors.** Floors already stack inside towers from real data; the building panel lists "Floor N · Name: k agents". With the lobby plus one storey per floor (ADR-060), a tower grows a storey when its department gains a floor.

## Proof
`docs/city-shots/9-factory/`: the Factory with proposals waiting and its panel, then the hire in flight (desktop and phone).
