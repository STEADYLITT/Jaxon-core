# ADR-116: Follow cam (City V3, part 5)

## Context
City V3 part 5: pick an agent and let the camera stay with it while it works.

## Decision
"Follow <name> →" on an agent's panel, or "follow <name>" typed to Jarvis, starts the
follow cam:
- the camera sits just outside the agent's own floor;
- it moves only when that agent has a real event. If the event goes somewhere (a report
  to Jaxon, a question to Steady, a hand-off to a department), the camera flies to where
  the letter lands; any other event by the agent brings it back to its desk. Events by
  other agents never move it;
- a bar shows who you're following, its real status and its last real action (or "no
  events yet: the camera waits for its next real action"), with "Agent →" and **Stop**;
- choosing anything else (Back, a building, the city) ends the follow.
No idle motion is added: an agent with nothing to do keeps the camera still.
