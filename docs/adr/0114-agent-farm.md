# ADR-114: The Agent Farm (City V3, part 3)

## Context
City V3 part 3: one place to see every agent at once, not just floor by floor.

## Decision
The Agent Farm stands on the first lot after the company districts and venture sites (the
City always keeps spare lots, so it always has one; the rest stay FOR LEASE). Every real
agent is one pod, in rows by department (in the City's department order), then by name.
Each pod is lit in the agent's real status colour, the same colours as the windows:
working pods glow brightest, offline pods are dim. The pods are re-coloured only when the
snapshot changes, so an idle farm draws nothing new. A label says how many agents there are
and how many are working. Click a pod to open that agent (Back returns to the farm);
"take me to the farm" flies there. Client share views don't show it.
