# ADR-076: The visible Agent Factory gives each new hire a real floor and desk

## Context
The Agent Factory (ADR-062) already worked like this:
- An AgentSpec draft appears in the Factory building.
- Steady evaluates it in the sandbox and approves it, as owner, within the cap of 25 active agents.
- A real `agent.hired` event flies the agent to its department tower.
- Towers show "N floors · M agents".

Steady's brief asks that the new agent take *a floor and a desk*. Before this change, every hire landed on the department's first floor, and the desk was only implied by the drawing.

## Decision
- **Floor.** A new AgentSpec agent takes the department floor with the most free desks, which is the fewest agents (the lowest floor on a tie). An agent that already has a floor in that department keeps it, so nobody is shuffled.
- **Desk.** A hire's desk number is its position among that floor's agents, counted the way the City draws desks (by name).
- The `agent.hired` event carries `floor`, `floor_id`, `level` and `desk`. The ticker reads "New agent: clip-hunter → Cutting & Captions, desk 1".
- **Unchanged.** Agents can only draft specs (`created_by="factory"`, `status="draft"`). Only the owner activates, after a passing sandbox evaluation, within `MAX_ACTIVE_SPECS = 25`. A viewer's activation is refused (tested).

## Consequences
- Screenshots: `docs/city-shots/22-factory/`.
